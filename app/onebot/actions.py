"""OneBot v11 下联动作处理：只读模式判定、查询动作、代发动作。"""
from __future__ import annotations

import time
from typing import Any

from .. import __version__
from ..logging_setup import emit
from ..util import clamp_text, safe_int
from .segments import normalize_segments

SEND_ACTIONS = {
    "send_msg", "send_group_msg", "send_private_msg", "send_like", "send_group_poke", "send_group_forward_msg",
    "send_private_forward_msg", "send_group_sign", "send_group_msg_async", "upload_group_file", "upload_private_file",
    "set_group_ban", "set_group_whole_ban", "set_group_kick", "set_group_card", "set_group_name", "set_group_leave",
    "set_group_special_title", "set_friend_add_request", "set_group_add_request", "set_restart", "set_group_remark",
    "set_group_anonymous_ban", "mark_group_msg_as_read", "mark_private_msg_as_read", "delete_msg", ".handle_group_request",
}


def ok(data: Any = None) -> dict:
    return {"status": "ok", "retcode": 0, "data": data}


def fail(retcode: int, message: str) -> dict:
    return {"status": "failed", "retcode": int(retcode), "data": None, "message": message, "wording": message}


def is_send_action(action: str) -> bool:
    return action in SEND_ACTIONS or action.startswith("send_") or action.startswith("upload_")


class Actions:
    def __init__(self, bridge):
        self.bridge = bridge

    async def handle(self, action: str, params: dict, client: dict) -> dict:
        action = (action or "").strip()
        params = params if isinstance(params, dict) else {}
        bridge = self.bridge
        cfg = bridge.config
        dl = cfg.section("downlink")
        policy = cfg.section("policy")

        if not action:
            return fail(1400, "缺少 action")

        try:
            # ---------------- 发送类动作：只读 / 代发 ----------------
            if is_send_action(action):
                send_allowed = (not bool(dl.get("readonly", True))) and bool(dl.get("allow_downstream_send", False))
                if not send_allowed:
                    wording = str(dl.get("readonly_wording") or "本接口为只读，发送已禁用")
                    emit("action", f"下游动作 {action} 被拒绝（只读模式）：{clamp_text(str(params), 120)}", "INFO")
                    return fail(1403, wording)
                if action in ("send_group_msg", "send_private_msg", "send_msg"):
                    return await self._handle_send(action, params)
                if action == "delete_msg":
                    message_id = safe_int(params.get("message_id"))
                    payload = bridge.mapping.get_message_payload(message_id) if message_id else None
                    if payload is None:
                        return fail(1404, "消息不存在或已过期")
                    emit("action", f"忽略 delete_msg（官方接口不支持撤回，message_id={message_id}）", "INFO")
                    return ok(None)
                return fail(1403, f"动作 {action} 不支持通过官方机器人代发")

            # ---------------- 查询类动作 ----------------
            if action == "get_login_info":
                return ok({"user_id": bridge.get_self_id(), "nickname": bridge.bot_nickname()})

            if action == "get_status":
                h = bridge.health
                return ok({"online": bool(h.official_online or h.onebot_online), "good": bool(h.official_online and h.onebot_online)})

            if action == "get_version_info":
                return ok({
                    "app_name": "NIGHTMCQQBotBridge",
                    "app_version": __version__,
                    "protocol_version": "v11",
                    "app_full_name": f"NIGHTMCQQBotBridge {__version__} / OneBot v11",
                    "version": __version__,
                })

            if action == "get_group_list":
                groups = bridge.mapping.list_all_groups()
                data = []
                for g in groups:
                    if g.get("status") != "confirmed" or not g.get("group_id"):
                        continue
                    data.append(self._group_brief(g))
                return ok(data)

            if action == "get_group_info":
                gid = safe_int(params.get("group_id"))
                gm = bridge.mapping.resolve_group(gid) if gid is not None else None
                if not gm:
                    return fail(1404, f"群 {params.get('group_id')} 不存在或未绑定")
                d = self._group_brief(gm)
                d["owner_id"] = self._group_owner(gm)
                return ok(d)

            if action == "get_group_member_list":
                gid = safe_int(params.get("group_id"))
                gm = bridge.mapping.resolve_group(gid) if gid is not None else None
                if not gm:
                    return fail(1404, f"群 {params.get('group_id')} 不存在或未绑定")
                return ok(self._group_member_list(gm))

            if action == "get_group_member_info":
                gid = safe_int(params.get("group_id"))
                uid = safe_int(params.get("user_id"))
                gm = bridge.mapping.resolve_group(gid) if gid is not None else None
                if not gm:
                    return fail(1404, f"群 {params.get('group_id')} 不存在或未绑定")
                info = self._member_info(gm, uid)
                if not info:
                    return fail(1404, "未找到群成员信息")
                return ok(info)

            if action == "get_friend_list":
                return ok(bridge.mapping.directory_friends())

            if action == "get_stranger_info":
                uid = safe_int(params.get("user_id"))
                um = bridge.mapping.resolve_user(uid) if uid is not None else None
                if not um:
                    return fail(1404, f"未找到用户 {params.get('user_id')} 的信息")
                return ok({
                    "user_id": bridge.mapping.display_user_id(um),
                    "nickname": um.get("nickname") or "",
                    "sex": "unknown",
                    "age": 0,
                    "card": um.get("card") or "",
                    "remark": "",
                })

            if action == "get_msg":
                mid = safe_int(params.get("message_id"))
                payload = bridge.mapping.get_message_payload(mid) if mid else None
                if payload is None:
                    return fail(1404, "消息不存在或已过期")
                return ok(payload)

            if action == "get_image":
                return self._get_image(params)

            if action == "can_send_image":
                return ok({"yes": True})
            if action == "can_send_record":
                return ok({"yes": False})

            if action == "get_cookies":
                return ok({"cookies": ""})
            if action == "get_csrf_token":
                return ok({"token": ""})

            emit("action", f"下游调用未实现的动作：{action} {clamp_text(str(params), 120)}", "WARNING")
            return fail(1404, f"不支持的动作：{action}")
        except Exception as exc:
            emit("action", f"处理动作 {action} 时出错：{type(exc).__name__}: {exc}", "ERROR")
            return fail(1500, f"内部错误：{type(exc).__name__}")

    # ------------------------------------------------------------------ 发送
    async def _handle_send(self, action: str, params: dict) -> dict:
        bridge = self.bridge
        if action == "send_msg":
            mtype = str(params.get("message_type") or "")
            if not mtype:
                mtype = "group" if params.get("group_id") is not None else "private"
            action = "send_group_msg" if mtype == "group" else "send_private_msg"
        message_raw = params.get("message")
        if message_raw is None:
            message_raw = params.get("raw_message", "")
        segments = normalize_segments(message_raw)
        if not segments:
            text = str(params.get("content") or "").strip()
            if text:
                segments = [{"type": "text", "data": {"text": text}}]
        if not segments:
            return fail(1400, "消息内容为空")

        auto_escape = bool(params.get("auto_escape", False))
        # 非 OneBot v11 标准字段（QQ 官方扩展，可选）：
        #   keyboard：按钮键盘 JSON 对象；markdown：字符串或 {"content": "..."}
        # 两者会透传给官方机器人（markdown 走 msg_type=2，keyboard 随文本消息一起发送）；不带时行为与原实现完全一致
        keyboard = params.get("keyboard")
        if keyboard is not None and not isinstance(keyboard, dict):
            return fail(1400, "keyboard 必须为 JSON 对象")
        markdown = params.get("markdown")
        if markdown is not None and not isinstance(markdown, (str, dict)):
            return fail(1400, "markdown 必须为字符串或对象")
        if action == "send_group_msg":
            gid = safe_int(params.get("group_id"))
            if gid is None:
                return fail(1400, "缺少 group_id")
            res = await bridge.outbound_send_group(gid, segments, auto_escape=auto_escape, keyboard=keyboard, markdown=markdown)
        else:
            uid = safe_int(params.get("user_id"))
            if uid is None:
                return fail(1400, "缺少 user_id")
            res = await bridge.outbound_send_private(uid, segments, auto_escape=auto_escape, keyboard=keyboard, markdown=markdown)
        if not res.get("ok"):
            return fail(int(res.get("retcode") or 1404), str(res.get("message") or "发送失败"))
        return ok({"message_id": res.get("message_id")})

    # ------------------------------------------------------------------ 查询辅助
    def _group_brief(self, gm: dict) -> dict:
        meta = gm.get("meta") or {}
        wild = meta.get("wild") or {}
        off = meta.get("official") or {}
        gm = dict(gm)
        disp = self.bridge.mapping.display_group_id(gm)
        count = int(wild.get("member_count") or gm.get("member_count") or off.get("member_count") or 0)
        return {
            "group_id": disp,
            "group_name": gm.get("group_name") or wild.get("group_name") or off.get("group_name") or f"群{disp}",
            "member_count": count,
            "max_member_count": count,
        }

    def _group_owner(self, gm: dict) -> int:
        meta = gm.get("meta") or {}
        wild = meta.get("wild") or {}
        try:
            return int(wild.get("owner_id") or 0)
        except (TypeError, ValueError):
            return 0

    def _group_member_list(self, gm: dict) -> list[dict]:
        bridge = self.bridge
        disp_gid = bridge.mapping.display_group_id(gm)
        real_gid = gm.get("group_id") if gm.get("status") == "confirmed" else None
        members: list[dict] = []
        seen: set[int] = set()
        if real_gid:
            g = bridge.mapping.directory_group(int(real_gid))
            for m in (g or {}).get("members") or []:
                if not isinstance(m, dict):
                    continue
                uid = safe_int(m.get("user_id"))
                if uid is None or uid in seen:
                    continue
                seen.add(uid)
                members.append(self._format_member(disp_gid, uid, m))
        if not members:
            # 回退：用 user_map 中在该群出现过的已确认用户
            users = bridge.mapping.list_users(page=1, page_size=100000)[1]
            for um in users:
                if um.get("status") != "confirmed" or not um.get("qq_id"):
                    continue
                meta = um.get("meta") or {}
                seen_groups = [x.get("group_openid") for x in (meta.get("seen_groups") or []) if isinstance(x, dict)]
                if gm.get("group_openid") not in seen_groups:
                    continue
                uid = int(um["qq_id"])
                if uid in seen:
                    continue
                seen.add(uid)
                members.append({
                    "group_id": disp_gid,
                    "user_id": uid,
                    "nickname": um.get("nickname") or "",
                    "card": um.get("card") or "",
                    "sex": "unknown",
                    "age": 0,
                    "area": "",
                    "join_time": 0,
                    "last_sent_time": int(um.get("last_seen_at") or 0),
                    "level": "",
                    "role": "member" if um.get("role") not in ("owner", "admin") else um.get("role"),
                    "unfriendly": False,
                    "title": "",
                    "title_expire_time": 0,
                    "card_changeable": False,
                })
        return members

    def _format_member(self, disp_gid: int, uid: int, m: dict) -> dict:
        return {
            "group_id": disp_gid,
            "user_id": uid,
            "nickname": str(m.get("nickname") or ""),
            "card": str(m.get("card") or ""),
            "sex": str(m.get("sex") or "unknown") if m.get("sex") in ("male", "female", "unknown") else "unknown",
            "age": safe_int(m.get("age"), 0) or 0,
            "area": str(m.get("area") or ""),
            "join_time": safe_int(m.get("join_time"), 0) or 0,
            "last_sent_time": safe_int(m.get("last_sent_time"), 0) or 0,
            "level": str(m.get("level") or ""),
            "role": str(m.get("role") or "member") if m.get("role") in ("owner", "admin", "member") else "member",
            "unfriendly": False,
            "title": str(m.get("title") or ""),
            "title_expire_time": 0,
            "card_changeable": False,
        }

    def _member_info(self, gm: dict, uid: int | None) -> dict | None:
        if uid is None:
            return None
        bridge = self.bridge
        disp_gid = bridge.mapping.display_group_id(gm)
        real_gid = gm.get("group_id") if gm.get("status") == "confirmed" else None
        if real_gid:
            m = bridge.mapping.member_info(int(real_gid), uid)
            if m:
                return self._format_member(disp_gid, uid, m)
        for item in self._group_member_list(gm):
            if int(item["user_id"]) == uid:
                return item
        return None

    def _get_image(self, params: dict) -> dict:
        bridge = self.bridge
        key = str(params.get("file") or params.get("url") or "")
        entry = bridge.image_cache.get(key) if key else None
        if entry is None and key:
            for v in bridge.image_cache.values():
                if v.get("url") == key:
                    entry = v
                    break
        if not entry:
            return fail(1404, "未找到该图片缓存（仅保留本次运行期间收到过的图片）")
        return ok({"file": entry.get("file", ""), "url": entry.get("url", ""), "size": int(entry.get("size") or 0)})
