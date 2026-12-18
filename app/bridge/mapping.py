"""ID 映射服务：真实 QQ 号/群号的唯一来源（人工绑定 + 身份码 + 自动配对），以及稳定的虚拟 ID。"""
from __future__ import annotations

import threading
import time
from typing import Any

from sqlalchemy import String, cast, delete, func, or_, select

from ..config import ConfigStore
from ..db import db_session
from ..logging_setup import emit
from ..models import (
    GroupMap,
    MsgIdMap,
    OneBotFriend,
    OneBotGroup,
    UserMap,
    VirtualId,
)

# 虚拟 ID 号段：
# - 真实 QQ 号最多 10 位，数值可达 42.9 亿（例如 2345678901），群号也可能是 10 位；
#   旧号段 2000000000 / 2100000000 会与真实号码重叠，导致 10 位真实 QQ 无法绑定（已废弃为新分配）。
# - 新号段使用 11 位数字：群 20000000000 起、用户 21000000000 起，避开所有 10 位（<= 9999999999）真实号码。
# - 旧版本已经分配并落库的 2000000000~2147483647 虚拟 ID 继续保留为别名，查询逻辑兼容两种号段。
GROUP_VIRTUAL_START = 20000000000
USER_VIRTUAL_START = 21000000000
LEGACY_GROUP_VIRTUAL_START = 2000000000
LEGACY_USER_VIRTUAL_START = 2100000000
LEGACY_VIRTUAL_END = 2147483647
VIRTUAL_END = 2147483647
MSG_ID_START = 100000001
REAL_ID_MAX = 9999999999  # 真实 QQ 号 / 群号最多 10 位


def _is_group_virtual(v: int) -> bool:
    return (GROUP_VIRTUAL_START <= v < USER_VIRTUAL_START) or (LEGACY_GROUP_VIRTUAL_START <= v < LEGACY_USER_VIRTUAL_START)


def _is_user_virtual(v: int) -> bool:
    return v >= USER_VIRTUAL_START or (LEGACY_USER_VIRTUAL_START <= v <= LEGACY_VIRTUAL_END)


class MappingService:
    def __init__(self, config: ConfigStore):
        self.config = config
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ 虚拟 ID
    def _alloc_virtual(self, s, kind: str) -> int:
        start = GROUP_VIRTUAL_START if kind == "group" else USER_VIRTUAL_START
        maxv = s.execute(select(func.max(VirtualId.virtual_id)).where(VirtualId.kind == kind)).scalar()
        return max(start, int(maxv or (start - 1)) + 1)

    @staticmethod
    def _group_virtual_conflict(s, group_id: int, exclude_id: int | None) -> int | None:
        """真实群号是否与另一个群的虚拟 ID（别名）冲突，返回冲突行的主键。"""
        stmt = select(GroupMap.id).where(GroupMap.virtual_id == int(group_id))
        if exclude_id is not None:
            stmt = stmt.where(GroupMap.id != int(exclude_id))
        return s.execute(stmt).scalars().first()

    @staticmethod
    def _user_virtual_conflict(s, qq_id: int, exclude_id: int | None) -> int | None:
        """真实 QQ 号是否与另一位用户的虚拟 ID（别名）冲突，返回冲突行的主键。"""
        stmt = select(UserMap.id).where(UserMap.virtual_id == int(qq_id))
        if exclude_id is not None:
            stmt = stmt.where(UserMap.id != int(exclude_id))
        return s.execute(stmt).scalars().first()

    # ------------------------------------------------------------------ 群映射
    def get_group(self, group_openid: str) -> dict | None:
        with db_session() as s:
            gm = s.execute(select(GroupMap).where(GroupMap.group_openid == group_openid)).scalar_one_or_none()
            return gm.to_dict() if gm else None

    def get_user(self, openid: str) -> dict | None:
        with db_session() as s:
            um = s.execute(select(UserMap).where(UserMap.openid == openid)).scalar_one_or_none()
            return um.to_dict() if um else None

    def get_group_by_row(self, row_id: int) -> dict | None:
        with db_session() as s:
            gm = s.get(GroupMap, int(row_id))
            return gm.to_dict() if gm else None

    def get_user_by_row(self, row_id: int) -> dict | None:
        with db_session() as s:
            um = s.get(UserMap, int(row_id))
            return um.to_dict() if um else None

    def update_user_meta(self, openid: str, updates: dict) -> None:
        """把额外信息合并进 user_map.meta（不改动其它字段）。"""
        with self._lock, db_session() as s:
            um = s.execute(select(UserMap).where(UserMap.openid == openid)).scalar_one_or_none()
            if um is None:
                return
            meta = dict(um.meta or {})
            meta.update(updates or {})
            um.meta = meta
            um.updated_at = time.time()

    def ensure_group(
        self,
        group_openid: str,
        *,
        official_name: str | None = None,
        member_count: int | None = None,
        meta_update: dict | None = None,
    ) -> dict:
        with self._lock, db_session() as s:
            gm = s.execute(select(GroupMap).where(GroupMap.group_openid == group_openid)).scalar_one_or_none()
            if gm is None:
                vid = self._alloc_virtual(s, "group")
                s.add(VirtualId(kind="group", ref_openid=group_openid, virtual_id=vid))
                gm = GroupMap(group_openid=group_openid, virtual_id=vid, status="virtual", source="auto", meta={}, confidence=0.0)
                s.add(gm)
                s.flush()
            meta = dict(gm.meta or {})
            off = dict(meta.get("official") or {})
            changed = False
            if official_name:
                if gm.group_name != official_name:
                    gm.group_name = official_name
                if off.get("group_name") != official_name:
                    off["group_name"] = official_name
                    changed = True
            if member_count is not None and member_count > 0:
                gm.member_count = int(member_count)
                if off.get("member_count") != int(member_count):
                    off["member_count"] = int(member_count)
                    changed = True
            if meta_update:
                for k, v in meta_update.items():
                    if k == "official" and isinstance(v, dict):
                        off.update(v)
                    else:
                        meta[k] = v
                    changed = True
            if off:
                meta["official"] = off
            if changed or gm.meta is None:
                gm.meta = meta
                gm.updated_at = time.time()
            s.flush()
            return gm.to_dict()

    def bind_group(
        self,
        group_openid: str,
        group_id: int | None,
        *,
        source: str = "manual",
        status: str = "confirmed",
        confidence: float = 1.0,
        group_name: str | None = None,
    ) -> dict:
        group_id = int(group_id) if group_id is not None else None
        with self._lock, db_session() as s:
            gm = s.execute(select(GroupMap).where(GroupMap.group_openid == group_openid)).scalar_one_or_none()
            if gm is None:
                vid = self._alloc_virtual(s, "group")
                s.add(VirtualId(kind="group", ref_openid=group_openid, virtual_id=vid))
                gm = GroupMap(group_openid=group_openid, virtual_id=vid, status="virtual", meta={})
                s.add(gm)
                s.flush()
            if group_id is not None:
                conflict_id = self._group_virtual_conflict(s, group_id, gm.id)
                if conflict_id is not None:
                    raise ValueError(f"真实群号 {group_id} 与另一个群的虚拟 ID（映射行 id={conflict_id}）冲突，无法绑定")
                others = s.execute(select(GroupMap).where(GroupMap.group_id == group_id, GroupMap.group_openid != group_openid)).scalars().all()
                for other in others:
                    if other.status == "confirmed":
                        raise ValueError(f"真实群号 {group_id} 已绑定到其他群（openid={other.group_openid}）")
                    if other.status == "candidate":
                        other.group_id = None
                        other.status = "virtual"
                        other.confidence = 0.0
            meta = dict(gm.meta or {})
            if status == "confirmed":
                meta.pop("candidate", None)
            gm.group_id = group_id
            gm.status = status if group_id is not None else "virtual"
            gm.source = source
            gm.confidence = float(confidence if group_id is not None else 0.0)
            if group_name:
                gm.group_name = group_name
            gm.meta = meta
            gm.updated_at = time.time()
            s.flush()
            result = gm.to_dict()
        emit("mapping", f"群映射已更新：openid={group_openid} → 群号 {group_id}（{source}/{status}）", "INFO")
        return result

    def unbind_group(self, group_openid: str) -> dict | None:
        with self._lock, db_session() as s:
            gm = s.execute(select(GroupMap).where(GroupMap.group_openid == group_openid)).scalar_one_or_none()
            if gm is None:
                return None
            meta = dict(gm.meta or {})
            meta.pop("candidate", None)
            gm.group_id = None
            gm.status = "virtual"
            gm.source = "manual"
            gm.confidence = 0.0
            gm.meta = meta
            gm.updated_at = time.time()
            s.flush()
            result = gm.to_dict()
        emit("mapping", f"群映射已解绑：openid={group_openid}（保留虚拟 ID {result.get('virtual_id')} 作为别名）", "INFO")
        return result

    def propose_group(self, group_openid: str, group_id: int, score: float, *, auto_confirm: bool = False, detail: dict | None = None) -> dict | None:
        """自动配对提议：绝不覆盖已 confirmed 的映射。"""
        with self._lock, db_session() as s:
            gm = s.execute(select(GroupMap).where(GroupMap.group_openid == group_openid)).scalar_one_or_none()
            if gm is None or gm.status == "confirmed":
                return None
            existing = s.execute(select(GroupMap).where(GroupMap.group_id == group_id, GroupMap.group_openid != group_openid)).scalars().all()
            for other in existing:
                if other.status in ("confirmed", "candidate"):
                    return None
            meta = dict(gm.meta or {})
            meta["candidate"] = {"group_id": int(group_id), "score": round(float(score), 4), "detail": detail or {}, "ts": time.time()}
            gm.group_id = int(group_id)
            gm.confidence = float(score)
            gm.source = "auto"
            gm.status = "confirmed" if auto_confirm else "candidate"
            if auto_confirm:
                meta.pop("candidate", None)
            gm.meta = meta
            gm.updated_at = time.time()
            s.flush()
            return gm.to_dict()

    # ------------------------------------------------------------------ 用户映射
    def ensure_user(
        self,
        openid: str,
        *,
        openid_type: str = "unknown",
        nickname: str | None = None,
        card: str | None = None,
        role: str | None = None,
        avatar_url: str | None = None,
        union_openid: str | None = None,
        group_openid: str | None = None,
        group_name: str | None = None,
        touch: bool = True,
    ) -> dict:
        with self._lock, db_session() as s:
            um = s.execute(select(UserMap).where(UserMap.openid == openid)).scalar_one_or_none()
            now = time.time()
            if um is None:
                vid = self._alloc_virtual(s, "user")
                s.add(VirtualId(kind="user", ref_openid=openid, virtual_id=vid))
                um = UserMap(openid=openid, virtual_id=vid, openid_type=openid_type or "unknown", status="virtual", source="auto", meta={}, confidence=0.0)
                s.add(um)
                s.flush()
            if openid_type and openid_type != "unknown":
                um.openid_type = openid_type
            if nickname:
                um.nickname = nickname[:255]
            if card:
                um.card = card[:255]
            if role:
                um.role = role
            if avatar_url:
                um.avatar_url = avatar_url[:512]
            meta = dict(um.meta or {})
            changed = False
            if union_openid and meta.get("union_openid") != union_openid:
                meta["union_openid"] = union_openid
                changed = True
            if group_openid:
                seen = list(meta.get("seen_groups") or [])
                entry = {"group_openid": group_openid, "group_name": group_name or "", "ts": now}
                seen = [x for x in seen if not (isinstance(x, dict) and x.get("group_openid") == group_openid)]
                seen.append(entry)
                meta["seen_groups"] = seen[-10:]
                changed = True
            if touch:
                um.last_seen_at = now
            if changed:
                um.meta = meta
            um.updated_at = now
            s.flush()
            return um.to_dict()

    def bind_user(
        self,
        openid: str,
        qq_id: int | None,
        *,
        source: str = "manual",
        status: str = "confirmed",
        confidence: float = 1.0,
        nickname: str | None = None,
        card: str | None = None,
        role: str | None = None,
    ) -> dict:
        qq_id = int(qq_id) if qq_id is not None else None
        with self._lock, db_session() as s:
            um = s.execute(select(UserMap).where(UserMap.openid == openid)).scalar_one_or_none()
            if um is None:
                vid = self._alloc_virtual(s, "user")
                s.add(VirtualId(kind="user", ref_openid=openid, virtual_id=vid))
                um = UserMap(openid=openid, virtual_id=vid, status="virtual", meta={})
                s.add(um)
                s.flush()
            if qq_id is not None:
                conflict_id = self._user_virtual_conflict(s, qq_id, um.id)
                if conflict_id is not None:
                    raise ValueError(f"QQ 号 {qq_id} 与另一位用户的虚拟 ID（映射行 id={conflict_id}）冲突，无法绑定")
            meta = dict(um.meta or {})
            if status == "confirmed":
                meta.pop("candidate", None)
            um.qq_id = qq_id
            um.status = status if qq_id is not None else "virtual"
            um.source = source
            um.confidence = float(confidence if qq_id is not None else 0.0)
            if nickname:
                um.nickname = nickname[:255]
            if card:
                um.card = card[:255]
            if role:
                um.role = role
            um.meta = meta
            um.updated_at = time.time()
            s.flush()
            result = um.to_dict()
        emit("mapping", f"用户映射已更新：openid={openid} → QQ {qq_id}（{source}/{status}）", "INFO")
        return result

    def unbind_user(self, openid: str) -> dict | None:
        with self._lock, db_session() as s:
            um = s.execute(select(UserMap).where(UserMap.openid == openid)).scalar_one_or_none()
            if um is None:
                return None
            meta = dict(um.meta or {})
            meta.pop("candidate", None)
            um.qq_id = None
            um.status = "virtual"
            um.source = "manual"
            um.confidence = 0.0
            um.meta = meta
            um.updated_at = time.time()
            s.flush()
            result = um.to_dict()
        emit("mapping", f"用户映射已解绑：openid={openid}（保留虚拟 ID {result.get('virtual_id')} 作为别名）", "INFO")
        return result

    def propose_user(self, openid: str, qq_id: int, score: float, *, auto_confirm: bool = False, detail: dict | None = None) -> dict | None:
        with self._lock, db_session() as s:
            um = s.execute(select(UserMap).where(UserMap.openid == openid)).scalar_one_or_none()
            if um is None or um.status == "confirmed":
                return None
            meta = dict(um.meta or {})
            if auto_confirm and self._user_virtual_conflict(s, int(qq_id), um.id) is not None:
                auto_confirm = False  # 与另一个用户的虚拟 ID 冲突时只进候选，绝不自动确认
            meta["candidate"] = {"qq_id": int(qq_id), "score": round(float(score), 4), "detail": detail or {}, "ts": time.time()}
            um.qq_id = int(qq_id)
            um.confidence = float(score)
            um.source = "auto"
            um.status = "confirmed" if auto_confirm else "candidate"
            if auto_confirm:
                meta.pop("candidate", None)
            um.meta = meta
            um.updated_at = time.time()
            s.flush()
            return um.to_dict()

    def confirm_candidate(self, kind: str, row_id: int) -> dict | None:
        with self._lock, db_session() as s:
            if kind == "group":
                gm = s.get(GroupMap, row_id)
                if not gm or gm.group_id is None or gm.status != "candidate":
                    return None
                meta = dict(gm.meta or {})
                cand = meta.pop("candidate", None) or {}
                gm.status = "confirmed"
                gm.source = "auto"
                gm.confidence = float(cand.get("score") or gm.confidence or 1.0)
                gm.meta = meta
                gm.updated_at = time.time()
                s.flush()
                res = gm.to_dict()
            else:
                um = s.get(UserMap, row_id)
                if not um or um.qq_id is None or um.status != "candidate":
                    return None
                if self._user_virtual_conflict(s, int(um.qq_id), um.id) is not None:
                    raise ValueError(f"QQ 号 {int(um.qq_id)} 与另一位用户的虚拟 ID 冲突，无法确认该候选")
                meta = dict(um.meta or {})
                cand = meta.pop("candidate", None) or {}
                um.status = "confirmed"
                um.source = "auto"
                um.confidence = float(cand.get("score") or um.confidence or 1.0)
                um.meta = meta
                um.updated_at = time.time()
                s.flush()
                res = um.to_dict()
        emit("mapping", f"已确认候选映射（{kind} id={row_id}）", "INFO")
        return res

    def reject_candidate(self, kind: str, row_id: int) -> dict | None:
        with self._lock, db_session() as s:
            if kind == "group":
                gm = s.get(GroupMap, row_id)
                if not gm or gm.status != "candidate":
                    return None
                meta = dict(gm.meta or {})
                rejected = list(meta.get("rejected_candidates") or [])
                if gm.group_id:
                    rejected.append(gm.group_id)
                meta["rejected_candidates"] = rejected[-30:]
                meta.pop("candidate", None)
                gm.group_id = None
                gm.status = "virtual"
                gm.confidence = 0.0
                gm.meta = meta
                gm.updated_at = time.time()
                s.flush()
                return gm.to_dict()
            um = s.get(UserMap, row_id)
            if not um or um.status != "candidate":
                return None
            meta = dict(um.meta or {})
            rejected = list(meta.get("rejected_candidates") or [])
            if um.qq_id:
                rejected.append(um.qq_id)
            meta["rejected_candidates"] = rejected[-30:]
            meta.pop("candidate", None)
            um.qq_id = None
            um.status = "virtual"
            um.confidence = 0.0
            um.meta = meta
            um.updated_at = time.time()
            s.flush()
            return um.to_dict()

    # ------------------------------------------------------------------ 查询与反查
    def resolve_group(self, group_id: int) -> dict | None:
        try:
            gid = int(group_id)
        except (TypeError, ValueError):
            return None
        if gid <= 0:
            return None
        with db_session() as s:
            # 先按真实群号（已确认）查，再按虚拟 ID 查（兼容新号段 20000000000+ 与旧号段 2000000000+ 别名）
            gm = s.execute(
                select(GroupMap).where(GroupMap.group_id == gid, GroupMap.status == "confirmed")
            ).scalars().first()
            if gm is None:
                gm = s.execute(select(GroupMap).where(GroupMap.virtual_id == gid)).scalar_one_or_none()
            return gm.to_dict() if gm else None

    def group_by_real_id(self, group_id: int) -> dict | None:
        with db_session() as s:
            gm = s.execute(select(GroupMap).where(GroupMap.group_id == int(group_id), GroupMap.status == "confirmed")).scalars().first()
            return gm.to_dict() if gm else None

    def resolve_user(self, user_id: int) -> dict | None:
        """真实 QQ 号 / 虚拟 ID → user_map。优先返回 user_openid 类型的映射。"""
        try:
            uid = int(user_id)
        except (TypeError, ValueError):
            return None
        if uid <= 0:
            return None
        with db_session() as s:
            # 先按真实 QQ 号（已确认）查，再按虚拟 ID 查（兼容新号段 21000000000+ 与旧号段 2100000000+ 别名）
            rows = s.execute(select(UserMap).where(UserMap.qq_id == uid, UserMap.status == "confirmed")).scalars().all()
            if rows:
                rows.sort(key=lambda r: (1 if r.openid_type == "user_openid" else 0, r.last_seen_at or 0), reverse=True)
                return rows[0].to_dict()
            um = s.execute(select(UserMap).where(UserMap.virtual_id == uid)).scalar_one_or_none()
            return um.to_dict() if um else None

    def user_by_qq(self, qq_id: int) -> dict | None:
        return self.resolve_user(qq_id)

    def user_openid_for_qq_in_group(self, qq_id: int, group_openid: str) -> dict | None:
        with db_session() as s:
            rows = s.execute(select(UserMap).where(UserMap.qq_id == int(qq_id), UserMap.status == "confirmed")).scalars().all()
            best = None
            for r in rows:
                seen = [x.get("group_openid") for x in ((r.meta or {}).get("seen_groups") or []) if isinstance(x, dict)]
                if group_openid in seen:
                    best = r
                    break
            if best is None and rows:
                best = rows[0]
            return best.to_dict() if best else None

    # ------------------------------------------------------------------ 展示 ID
    @staticmethod
    def display_group_id(gm: dict) -> int:
        if gm.get("status") == "confirmed" and gm.get("group_id"):
            return int(gm["group_id"])
        return int(gm["virtual_id"])

    @staticmethod
    def display_user_id(um: dict) -> int:
        if um.get("status") == "confirmed" and um.get("qq_id"):
            return int(um["qq_id"])
        return int(um["virtual_id"])

    # ------------------------------------------------------------------ 野机目录
    def update_wild_group(self, group_id: int, info: dict | None = None, members: list | None = None) -> dict | None:
        """只更新某一个群的野机资料 / 成员列表（不删除其它群的缓存）。用于在线对话的「刷新成员」。"""
        now = time.time()
        with self._lock, db_session() as s:
            og = s.get(OneBotGroup, int(group_id))
            if og is None:
                og = OneBotGroup(group_id=int(group_id), member_count=0, members=[])
                s.add(og)
            if info:
                if info.get("group_name"):
                    og.group_name = str(info.get("group_name"))
                try:
                    if info.get("member_count") is not None:
                        og.member_count = int(info.get("member_count") or 0)
                    if info.get("owner_id"):
                        og.owner_id = int(info.get("owner_id"))
                except (TypeError, ValueError):
                    pass
            if members is not None:
                og.members = members
                if not og.member_count:
                    og.member_count = len(members)
            og.updated_at = now
            s.flush()
            return og.to_dict()

    def learn_from_directory(self, data: dict) -> dict:
        groups = data.get("groups") or []
        friends = data.get("friends") or []
        members_by_group = data.get("members") or {}
        now = time.time()
        with self._lock, db_session() as s:
            seen_gids: list[int] = []
            for g in groups:
                if not isinstance(g, dict):
                    continue
                try:
                    gid = int(g.get("group_id"))
                except (TypeError, ValueError):
                    continue
                seen_gids.append(gid)
                members = members_by_group.get(gid) or []
                og = s.get(OneBotGroup, gid)
                if og is None:
                    og = OneBotGroup(group_id=gid)
                    s.add(og)
                og.group_name = str(g.get("group_name") or "")
                og.member_count = int(g.get("member_count") or len(members) or 0)
                try:
                    og.owner_id = int(g.get("owner_id")) if g.get("owner_id") else None
                except (TypeError, ValueError):
                    og.owner_id = None
                og.members = members
                og.updated_at = now
            if seen_gids:
                s.execute(delete(OneBotGroup).where(OneBotGroup.group_id.notin_(seen_gids)))

            seen_friends: list[int] = []
            for f in friends:
                if not isinstance(f, dict):
                    continue
                try:
                    uid = int(f.get("user_id"))
                except (TypeError, ValueError):
                    continue
                seen_friends.append(uid)
                fr = s.get(OneBotFriend, uid)
                if fr is None:
                    fr = OneBotFriend(user_id=uid)
                    s.add(fr)
                fr.nickname = str(f.get("nickname") or "")
                fr.remark = str(f.get("remark") or "")
                fr.updated_at = now
            if seen_friends:
                s.execute(delete(OneBotFriend).where(OneBotFriend.user_id.notin_(seen_friends)))
            s.flush()

            # 用野机资料补齐已绑定映射的名称
            for gm in s.execute(select(GroupMap).where(GroupMap.group_id.is_not(None))).scalars().all():
                og = s.get(OneBotGroup, gm.group_id)
                if og:
                    meta = dict(gm.meta or {})
                    meta["wild"] = {"group_name": og.group_name, "member_count": og.member_count, "owner_id": og.owner_id}
                    gm.meta = meta
                    if not gm.group_name:
                        gm.group_name = og.group_name
                    if not gm.member_count:
                        gm.member_count = og.member_count

            # 用野机群成员资料补齐已确认用户的群名片/角色（按 QQ 号匹配）
            member_index: dict[int, dict] = {}
            for gid, members in members_by_group.items():
                if not isinstance(members, list):
                    continue
                for m in members:
                    if not isinstance(m, dict):
                        continue
                    try:
                        uid = int(m.get("user_id"))
                    except (TypeError, ValueError):
                        continue
                    if uid not in member_index:
                        member_index[uid] = m
            if member_index:
                for um in s.execute(select(UserMap).where(UserMap.qq_id.is_not(None), UserMap.status == "confirmed")).scalars().all():
                    m = member_index.get(int(um.qq_id or 0))
                    if not m:
                        continue
                    meta = dict(um.meta or {})
                    meta["wild"] = {
                        "nickname": str(m.get("nickname") or ""),
                        "card": str(m.get("card") or ""),
                        "role": str(m.get("role") or "member"),
                        "group_id": m.get("group_id"),
                    }
                    um.meta = meta
                    if not um.card and m.get("card"):
                        um.card = str(m.get("card"))[:255]
                    if not um.nickname and m.get("nickname"):
                        um.nickname = str(m.get("nickname"))[:255]
                    if m.get("role") in ("owner", "admin", "member"):
                        um.role = str(m.get("role"))
            s.flush()
            return {"groups": len(seen_gids), "friends": len(seen_friends), "members": sum(len(v or []) for v in members_by_group.values())}

    # ------------------------------------------------------------------ 列表查询（WebUI）
    def list_groups(
        self, page: int = 1, page_size: int = 20, q: str = "", status: str = "", sort: str = "updated_at", order: str = "desc"
    ) -> tuple[int, list[dict]]:
        with db_session() as s:
            stmt = select(GroupMap)
            if q:
                like = f"%{q}%"
                conds = [GroupMap.group_name.ilike(like), GroupMap.group_openid.ilike(like), cast(GroupMap.meta, String).ilike(like)]
                try:
                    conds.append(GroupMap.group_id == int(q))
                except ValueError:
                    pass
                stmt = stmt.where(or_(*conds))
            if status:
                stmt = stmt.where(GroupMap.status == status)
            col = {"updated_at": GroupMap.updated_at, "created_at": GroupMap.created_at, "confidence": GroupMap.confidence, "group_id": GroupMap.group_id, "group_name": GroupMap.group_name}.get(sort, GroupMap.updated_at)
            stmt = stmt.order_by(col.desc() if order == "desc" else col.asc())
            total = s.execute(select(func.count()).select_from(stmt.subquery())).scalar() or 0
            rows = s.execute(stmt.offset(max(0, (page - 1) * page_size)).limit(page_size)).scalars().all()
            return total, [r.to_dict() for r in rows]

    def list_users(
        self, page: int = 1, page_size: int = 20, q: str = "", status: str = "", sort: str = "last_seen_at", order: str = "desc"
    ) -> tuple[int, list[dict]]:
        with db_session() as s:
            stmt = select(UserMap)
            if q:
                like = f"%{q}%"
                conds = [UserMap.nickname.ilike(like), UserMap.card.ilike(like), UserMap.openid.ilike(like)]
                try:
                    conds.append(UserMap.qq_id == int(q))
                except ValueError:
                    pass
                stmt = stmt.where(or_(*conds))
            if status:
                stmt = stmt.where(UserMap.status == status)
            col = {"last_seen_at": UserMap.last_seen_at, "created_at": UserMap.created_at, "confidence": UserMap.confidence, "qq_id": UserMap.qq_id, "nickname": UserMap.nickname}.get(sort, UserMap.last_seen_at)
            stmt = stmt.order_by(col.desc() if order == "desc" else col.asc())
            total = s.execute(select(func.count()).select_from(stmt.subquery())).scalar() or 0
            rows = s.execute(stmt.offset(max(0, (page - 1) * page_size)).limit(page_size)).scalars().all()
            return total, [r.to_dict() for r in rows]

    def list_candidates(self, kind: str = "group") -> list[dict]:
        with db_session() as s:
            if kind == "group":
                rows = s.execute(select(GroupMap).where(GroupMap.status == "candidate")).scalars().all()
            else:
                rows = s.execute(select(UserMap).where(UserMap.status == "candidate")).scalars().all()
            return [r.to_dict() for r in rows]

    def list_all_groups(self) -> list[dict]:
        with db_session() as s:
            return [r.to_dict() for r in s.execute(select(GroupMap)).scalars().all()]

    # ------------------------------------------------------------------ 消息 ID 映射
    def alloc_message_id(self, *, official_msg_id: str | None, payload: dict, source: str = "official", group_openid: str = "", sender_openid: str = "") -> int:
        with self._lock, db_session() as s:
            if official_msg_id:
                existing = s.execute(select(MsgIdMap).where(MsgIdMap.official_msg_id == official_msg_id)).scalar_one_or_none()
                if existing:
                    return int(existing.onebot_message_id)
            max_id = s.execute(select(func.max(MsgIdMap.onebot_message_id))).scalar() or (MSG_ID_START - 1)
            new_id = int(max(MSG_ID_START, int(max_id) + 1))
            # 避免与旧虚拟 ID 号段（2000000000~2147483647）冲突；新虚拟号段为 11 位，不会碰到
            if LEGACY_GROUP_VIRTUAL_START <= new_id <= LEGACY_VIRTUAL_END:
                new_id = MSG_ID_START + (new_id - LEGACY_GROUP_VIRTUAL_START)
            now = time.time()
            hours = int(self.config.get("policy", "msg_id_retention_hours", default=72) or 72)
            s.add(MsgIdMap(
                official_msg_id=official_msg_id or None,
                onebot_message_id=new_id,
                source=source,
                group_openid=group_openid,
                sender_openid=sender_openid,
                payload=payload or {},
                created_at=now,
                expires_at=now + hours * 3600,
            ))
            return new_id

    def set_message_payload(self, onebot_message_id: int, payload: dict) -> None:
        with self._lock, db_session() as s:
            row = s.execute(select(MsgIdMap).where(MsgIdMap.onebot_message_id == int(onebot_message_id))).scalar_one_or_none()
            if row is not None:
                row.payload = payload or {}

    def get_message_payload(self, onebot_message_id: int) -> dict | None:
        with db_session() as s:
            row = s.execute(select(MsgIdMap).where(MsgIdMap.onebot_message_id == int(onebot_message_id))).scalar_one_or_none()
            return (row.payload or {}) if row else None

    def official_id_for(self, onebot_message_id: int) -> str | None:
        with db_session() as s:
            row = s.execute(select(MsgIdMap).where(MsgIdMap.onebot_message_id == int(onebot_message_id))).scalar_one_or_none()
            return row.official_msg_id if row else None

    def onebot_id_for_official(self, official_msg_id: str) -> int | None:
        with db_session() as s:
            row = s.execute(select(MsgIdMap).where(MsgIdMap.official_msg_id == official_msg_id)).scalar_one_or_none()
            return int(row.onebot_message_id) if row else None

    def cleanup_expired_msg_ids(self) -> int:
        now = time.time()
        with self._lock, db_session() as s:
            res = s.execute(delete(MsgIdMap).where(MsgIdMap.expires_at < now))
            return int(res.rowcount or 0)

    # ------------------------------------------------------------------ 野机目录读取
    def directory_groups(self) -> list[dict]:
        with db_session() as s:
            return [r.to_dict() for r in s.execute(select(OneBotGroup)).scalars().all()]

    def directory_group(self, group_id: int) -> dict | None:
        with db_session() as s:
            r = s.get(OneBotGroup, int(group_id))
            return r.to_dict() if r else None

    def directory_friends(self) -> list[dict]:
        with db_session() as s:
            return [{"user_id": r.user_id, "nickname": r.nickname, "remark": r.remark} for r in s.execute(select(OneBotFriend)).scalars().all()]

    def member_info(self, group_id: int, user_id: int) -> dict | None:
        g = self.directory_group(group_id)
        if not g:
            return None
        for m in g.get("members") or []:
            if isinstance(m, dict) and str(m.get("user_id")) == str(user_id):
                return m
        return None

    # ------------------------------------------------------------------ 统计数据（内部）
    def count_maps(self) -> dict:
        with db_session() as s:
            return {
                "groups_total": s.execute(select(func.count(GroupMap.id))).scalar() or 0,
                "groups_confirmed": s.execute(select(func.count(GroupMap.id)).where(GroupMap.status == "confirmed")).scalar() or 0,
                "groups_candidate": s.execute(select(func.count(GroupMap.id)).where(GroupMap.status == "candidate")).scalar() or 0,
                "groups_virtual": s.execute(select(func.count(GroupMap.id)).where(GroupMap.status == "virtual")).scalar() or 0,
                "users_total": s.execute(select(func.count(UserMap.id))).scalar() or 0,
                "users_confirmed": s.execute(select(func.count(UserMap.id)).where(UserMap.status == "confirmed")).scalar() or 0,
                "users_candidate": s.execute(select(func.count(UserMap.id)).where(UserMap.status == "candidate")).scalar() or 0,
                "users_virtual": s.execute(select(func.count(UserMap.id)).where(UserMap.status == "virtual")).scalar() or 0,
            }
