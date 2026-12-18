"""自动配对：用群名/人数/管理员身份/成员资料/头像 dHash 打分，生成候选。"""
from __future__ import annotations

import asyncio
import io
import time
from difflib import SequenceMatcher
from typing import Any, Callable

import httpx
from PIL import Image

from ..config import ConfigStore
from ..logging_setup import emit
from .mapping import MappingService

_AVATAR_CACHE: dict[str, tuple[str | None, float]] = {}
_AVATAR_TTL = 6 * 3600


def name_similarity(a: str, b: str) -> float:
    a = (a or "").strip().lower()
    b = (b or "").strip().lower()
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def dhash_bytes(data: bytes) -> str | None:
    try:
        img = Image.open(io.BytesIO(data)).convert("L").resize((9, 8))
        px = list(img.getdata())
        bits = 0
        for row in range(8):
            for col in range(8):
                left = px[row * 9 + col]
                right = px[row * 9 + col + 1]
                bits = (bits << 1) | (1 if left > right else 0)
        return format(bits, "016x")
    except Exception:
        return None


def dhash_similarity(a: str | None, b: str | None) -> float | None:
    if not a or not b:
        return None
    try:
        dist = bin(int(a, 16) ^ int(b, 16)).count("1")
        return 1.0 - dist / 64.0
    except Exception:
        return None


def official_avatar_url(app_id: str, openid: str) -> str:
    return f"https://q.qlogo.cn/qqapp/{app_id}/{openid}/100"


def qq_avatar_url(qq_id: int) -> str:
    return f"https://q1.qlogo.cn/g?b=qq&nk={qq_id}&s=100"


async def fetch_dhash(client: httpx.AsyncClient, url: str) -> str | None:
    now = time.time()
    cached = _AVATAR_CACHE.get(url)
    if cached and now - cached[1] < _AVATAR_TTL:
        return cached[0]
    try:
        resp = await client.get(url)
        if resp.status_code != 200 or not resp.content:
            _AVATAR_CACHE[url] = (None, now)
            return None
        h = dhash_bytes(resp.content)
        _AVATAR_CACHE[url] = (h, now)
        return h
    except Exception:
        _AVATAR_CACHE[url] = (None, now)
        return None


class AutoMatcher:
    def __init__(self, config: ConfigStore, mapping: MappingService, self_id_provider: Callable[[], int] | None = None):
        self.config = config
        self.mapping = mapping
        self.self_id_provider = self_id_provider or (lambda: 0)

    # ---- 群打分 ----
    def score_group(self, gm: dict, wild: dict, self_id: int) -> tuple[float, dict]:
        meta = gm.get("meta") or {}
        off = meta.get("official") or {}
        off_name = str(off.get("group_name") or gm.get("group_name") or "")
        wild_name = str(wild.get("group_name") or "")
        name_sim = name_similarity(off_name, wild_name)

        off_count = int(off.get("member_count") or gm.get("member_count") or 0)
        wild_count = int(wild.get("member_count") or 0)
        count_sim: float | None = None
        if off_count > 0 and wild_count > 0:
            count_sim = max(0.0, 1.0 - abs(off_count - wild_count) / max(off_count, wild_count))

        admin_sim: float | None = None
        off_admin = off.get("bot_is_admin")
        if off_admin is not None and self_id:
            me = None
            for m in wild.get("members") or []:
                if isinstance(m, dict) and str(m.get("user_id")) == str(self_id):
                    me = m
                    break
            if me is not None:
                wild_admin = me.get("role") in ("admin", "owner")
                admin_sim = 1.0 if bool(off_admin) == bool(wild_admin) else 0.0

        comps: list[tuple[float, float]] = [(name_sim, 0.55)]
        if count_sim is not None:
            comps.append((count_sim, 0.25))
        if admin_sim is not None:
            comps.append((admin_sim, 0.20))
        total_w = sum(w for _, w in comps) or 1.0
        score = sum(s * w for s, w in comps) / total_w
        detail = {
            "name": round(name_sim, 3),
            "count": round(count_sim, 3) if count_sim is not None else None,
            "admin": admin_sim,
            "official_name": off_name,
            "wild_name": wild_name,
            "official_count": off_count,
            "wild_count": wild_count,
        }
        return score, detail

    # ---- 用户打分 ----
    def score_user(self, um: dict, member: dict, avatar_sim: float | None = None) -> tuple[float, dict]:
        uname = [str(um.get("nickname") or ""), str(um.get("card") or "")]
        # 注意：好友备注名（remark）不参与匹配 —— 备注是用户自己起的，往往与本人昵称/群名片无关，会把匹配分数带偏
        mnames = [str(member.get("nickname") or ""), str(member.get("card") or "")]
        best_name = 0.0
        for a in uname:
            for b in mnames:
                best_name = max(best_name, name_similarity(a, b))
        role_a = str(um.get("role") or "member")
        role_b = str(member.get("role") or "member")
        role_sim = 1.0 if role_a == role_b else (0.5 if "member" in (role_a, role_b) else 0.0)
        comps: list[tuple[float, float]] = [(best_name, 0.55), (role_sim, 0.15)]
        if avatar_sim is not None:
            comps.append((avatar_sim, 0.30))
        total_w = sum(w for _, w in comps) or 1.0
        score = sum(s * w for s, w in comps) / total_w
        detail = {
            "name": round(best_name, 3),
            "role": role_sim,
            "avatar": round(avatar_sim, 3) if avatar_sim is not None else None,
            "official_nickname": um.get("nickname") or "",
            "official_card": um.get("card") or "",
            "wild_nickname": member.get("nickname") or "",
            "wild_card": member.get("card") or "",
        }
        return score, detail

    # ---- 扫描 ----
    async def scan(self, auto_confirm_group: bool | None = None, auto_confirm_user: bool | None = None) -> dict:
        """扫描并生成候选。auto_confirm_group / auto_confirm_user 为 None 时使用配置值（「一键自动配对所有人」会传 True 覆盖）。"""
        matching_cfg = self.config.section("matching")
        policy = self.config.section("policy")
        g_threshold = float(matching_cfg.get("group_threshold", 0.8) or 0.8)
        u_threshold = float(matching_cfg.get("user_threshold", 0.8) or 0.8)
        if auto_confirm_group is None:
            auto_confirm_group = bool(matching_cfg.get("auto_confirm_group", True))
        if auto_confirm_user is None:
            auto_confirm_user = bool(matching_cfg.get("auto_confirm_user", False))
        enable_avatar = bool(matching_cfg.get("enable_avatar_hash", True))
        app_id = str(self.config.get("official", "app_id", default="") or "")
        self_id = int(self.self_id_provider() or 0)

        groups = self.mapping.list_all_groups()
        wild_groups = self.mapping.directory_groups()
        wild_by_id = {int(w["group_id"]): w for w in wild_groups}
        result: dict[str, Any] = {"groups_proposed": 0, "users_proposed": 0, "groups": [], "users": []}

        # ---------- 群配对 ----------
        used_wild = {int(g["group_id"]) for g in groups if g["status"] == "confirmed" and g["group_id"]}
        for gm in groups:
            if gm.get("status") != "virtual" or gm.get("group_id"):
                continue
            meta = gm.get("meta") or {}
            rejected = set(meta.get("rejected_candidates") or [])
            best: tuple[float, dict, dict] | None = None
            for w in wild_groups:
                wid = int(w["group_id"])
                if wid in used_wild or wid in rejected:
                    continue
                score, detail = self.score_group(gm, w, self_id)
                if best is None or score > best[0]:
                    best = (score, w, detail)
            if best is None:
                continue
            score, w, detail = best
            if score < g_threshold * 0.6:
                continue
            confirm = bool(auto_confirm_group and score >= g_threshold)
            updated = self.mapping.propose_group(
                gm["group_openid"], int(w["group_id"]), score, auto_confirm=confirm, detail=detail
            )
            if updated:
                result["groups_proposed"] += 1
                if confirm:
                    used_wild.add(int(w["group_id"]))
                result["groups"].append({
                    "group_openid": gm["group_openid"],
                    "wild_group_id": int(w["group_id"]),
                    "score": round(score, 4),
                    "confirmed": confirm,
                    "detail": detail,
                    "group_name": w.get("group_name") or "",
                })

        # ---------- 用户配对 ----------
        # 群阶段可能刚把某些候选/虚拟群自动确认为 confirmed，这里重新读取一次
        groups = self.mapping.list_all_groups()
        all_users = self.mapping.list_users(page=1, page_size=100000)[1]
        ignore_ids: set[int] = set()
        uplink_cfg = self.config.section("uplink")
        for x in uplink_cfg.get("ignore_sender_ids") or []:
            try:
                ignore_ids.add(int(x))
            except (TypeError, ValueError):
                pass
        if self_id:
            ignore_ids.add(self_id)
        # 已被确认绑定的 QQ 号（按群路径维度：同一 member_openid 只对应一个人，但同一真人可有多个群 openid，因此允许同一 QQ 映射多个 openid）
        try:
            timeout = httpx.Timeout(6.0)
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                for g in groups:
                    if g.get("status") != "confirmed" or not g.get("group_id"):
                        continue
                    w = wild_by_id.get(int(g["group_id"]))
                    if not w:
                        continue
                    members = [m for m in (w.get("members") or []) if isinstance(m, dict)]
                    if not members:
                        continue
                    assigned_qq: set[int] = set()
                    official_users = []
                    for um in all_users:
                        if um.get("status") != "virtual" or um.get("qq_id"):
                            continue
                        seen = [x.get("group_openid") for x in ((um.get("meta") or {}).get("seen_groups") or []) if isinstance(x, dict)]
                        if g["group_openid"] in seen:
                            official_users.append(um)
                    for um in official_users:
                        meta = um.get("meta") or {}
                        rejected = set(meta.get("rejected_candidates") or [])
                        off_hash = None
                        if enable_avatar and app_id:
                            off_hash = await fetch_dhash(client, official_avatar_url(app_id, um["openid"]))
                        best: tuple[float, dict, dict] | None = None
                        for m in members:
                            try:
                                qq = int(m.get("user_id"))
                            except (TypeError, ValueError):
                                continue
                            if qq in ignore_ids or qq in assigned_qq or qq in rejected:
                                continue
                            avatar_sim = None
                            if enable_avatar and off_hash:
                                wh = await fetch_dhash(client, qq_avatar_url(qq))
                                avatar_sim = dhash_similarity(off_hash, wh)
                            score, detail = self.score_user(um, m, avatar_sim)
                            if best is None or score > best[0]:
                                best = (score, m, detail)
                        if best is None:
                            continue
                        score, m, detail = best
                        if score < u_threshold * 0.7:
                            continue
                        qq = int(m["user_id"])
                        confirm = bool(auto_confirm_user and score >= u_threshold)
                        updated = self.mapping.propose_user(um["openid"], qq, score, auto_confirm=confirm, detail=detail)
                        if updated:
                            result["users_proposed"] += 1
                            if confirm:
                                assigned_qq.add(qq)
                            result["users"].append({
                                "openid": um["openid"],
                                "qq_id": qq,
                                "score": round(score, 4),
                                "confirmed": confirm,
                                "detail": detail,
                                "nickname": um.get("nickname") or "",
                            })
        except Exception as exc:
            emit("matcher", f"自动配对用户阶段异常：{type(exc).__name__}: {exc}", "WARNING")

        if result["groups_proposed"] or result["users_proposed"]:
            emit(
                "matcher",
                f"自动配对完成：群候选 {result['groups_proposed']} 个、用户候选 {result['users_proposed']} 个",
                "INFO",
            )
        else:
            emit("matcher", "自动配对扫描完成：没有新的候选", "INFO")
        return result
