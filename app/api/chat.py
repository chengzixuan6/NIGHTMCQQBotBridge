"""WebUI「在线对话」与群管理 API：会话列表、历史消息、管理员发消息、群资料 / 成员 / 公告、经野机执行群管理动作。"""
from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy import select

from ..bridge.offline_notice import NoticeTarget
from ..db import db_session
from ..logging_setup import emit
from ..models import MessageRecord, OneBotFriend
from ..onebot.events import build_sender
from ..onebot.segments import clean_segment_for_output, normalize_segments, segments_to_text
from ..runtime import get_runtime
from ..util import clamp_text, safe_int
from .deps import require_auth

router = APIRouter(prefix="/api/chat", tags=["chat"])

_CHAT_STATUSES = ("pushed", "sent", "failed")
_CHAT_DIRECTIONS = ("inbound", "outbound")


# ================================================================== 工具
def _chat_key_of_record(r: MessageRecord) -> str | None:
    """消息记录属于哪个会话：群 → g:<真实群号>；私聊 → p:<QQ号>。"""
    if r.group_id:
        return f"g:{int(r.group_id)}"
    if r.user_id and not r.group_id:
        return f"p:{int(r.user_id)}"
    return None


def _chat_item(r: MessageRecord) -> dict:
    d = r.to_dict()
    extra = d.get("extra") or {}
    return {
        "id": d["id"],
        "ts": d["created_at"],
        "direction": d["direction"],
        "source": d["source"],
        "status": d["status"],
        "error": d["error"],
        "text": d["text_summary"],
        "segments": extra.get("segments") or None,
        "sender": extra.get("sender") or None,
        "mode": extra.get("mode") or "",
        "message_id": d["onebot_message_id"],
        "label": extra.get("label") or "",
        "group_id": d["group_id"],
        "user_id": d["user_id"],
        "official_msg_id": d.get("official_msg_id") or "",
        "sender_openid": d.get("sender_openid") or "",
        "scenario": extra.get("scenario") or "",
    }


def _display_segments(segments: list[dict]) -> list[dict]:
    """把发送用消息段整理成前端气泡展示用（去掉内部字段，补齐 image url）。"""
    out: list[dict] = []
    for seg in segments or []:
        t = str(seg.get("type") or "text")
        data = {k: v for k, v in (seg.get("data") or {}).items() if not str(k).startswith("_")}
        if t == "image":
            f = str(data.get("file") or "")
            if f.lower().startswith(("base64://", "data:")):
                data["file"] = "base64://…"
                data.pop("url", None)
            elif not data.get("url") and f.lower().startswith(("http://", "https://")):
                data["url"] = f
        out.append({"type": t, "data": data})
    return out


def _segments_for_onebot(segments: list[dict]) -> list[dict]:
    """把消息段整理成可直接发给野机 OneBot 的数组格式。"""
    out: list[dict] = []
    for seg in segments or []:
        t = str(seg.get("type") or "text")
        d = seg.get("data") if isinstance(seg.get("data"), dict) else {}
        if t == "text":
            text = str(d.get("text", ""))
            if text:
                out.append({"type": "text", "data": {"text": text}})
        elif t == "at":
            qq = str(d.get("qq", "")).strip()
            if qq:
                out.append({"type": "at", "data": {"qq": qq}})
        elif t == "image":
            f = str(d.get("file") or d.get("url") or "").strip()
            if f.lower().startswith("data:") and "," in f:
                f = "base64://" + f.split(",", 1)[1]
            if not f:
                continue
            nd: dict[str, Any] = {"file": f}
            if f.lower().startswith(("http://", "https://")):
                nd["url"] = f
            out.append({"type": "image", "data": nd})
        else:
            clean = {k: v for k, v in d.items() if not str(k).startswith("_")}
            out.append({"type": t, "data": clean})
    return out


def _normalize_incoming_segments(body: dict) -> list[dict]:
    raw = body.get("segments")
    if isinstance(raw, list) and raw:
        return normalize_segments(raw)
    segments: list[dict] = []
    at_list = body.get("at") or []
    if isinstance(at_list, (str, int)):
        at_list = [at_list]
    for q in at_list:
        qs = str(q).strip()
        if qs:
            segments.append({"type": "at", "data": {"qq": qs}})
    text = str(body.get("text") or "")
    if text.strip():
        segments.append({"type": "text", "data": {"text": text}})
    images = body.get("images") or []
    if isinstance(images, str):
        images = [images]
    for img in images:
        s = str(img or "").strip()
        if not s:
            continue
        low = s.lower()
        if low.startswith("data:") and "," in s:
            b64 = s.split(",", 1)[1].strip()
            if b64:
                segments.append({"type": "image", "data": {"file": "base64://" + b64}})
        elif low.startswith(("http://", "https://")):
            segments.append({"type": "image", "data": {"file": s, "url": s}})
        elif low.startswith("base64://"):
            segments.append({"type": "image", "data": {"file": s}})
        else:
            segments.append({"type": "image", "data": {"file": s}})
    return segments


# ================================================================== 会话列表
@router.get("/conversations")
async def conversations(q: str = "", chat_type: str = "", sid: str = Depends(require_auth)):
    rt = get_runtime()
    bridge = rt.bridge
    mapping = bridge.mapping

    # 最近消息（用于每个会话的「最后一条」）
    last: dict[str, dict] = {}
    with db_session() as s:
        rows = s.execute(
            select(MessageRecord)
            .where(MessageRecord.direction.in_(("inbound", "outbound", "notice")), MessageRecord.status.in_(_CHAT_STATUSES))
            .order_by(MessageRecord.id.desc())
            .limit(1500)
        ).scalars().all()
    for r in rows:
        key = _chat_key_of_record(r)
        if key and key not in last:
            last[key] = {"text": r.text_summary or "", "ts": r.created_at, "direction": r.direction, "status": r.status}

    items: list[dict] = []
    groups = mapping.list_all_groups()
    for g in groups:
        if g.get("status") != "confirmed" or not g.get("group_id"):
            continue
        gid = int(g["group_id"])
        key = f"g:{gid}"
        meta = g.get("meta") or {}
        off = meta.get("official") or {}
        wild = meta.get("wild") or {}
        title = g.get("group_name") or off.get("group_name") or wild.get("group_name") or f"群 {gid}"
        item = {
            "key": key, "type": "group", "id": gid, "title": title,
            "group_openid": g.get("group_openid") or "",
            "member_count": int(g.get("member_count") or off.get("member_count") or wild.get("member_count") or 0),
            "virtual_id": g.get("virtual_id"),
            "bot_is_admin": off.get("bot_is_admin"),
            "source": g.get("source") or "",
            "last_text": "", "last_ts": 0.0, "last_direction": "", "last_status": "",
        }
        lm = last.get(key)
        if lm:
            item.update({"last_text": lm["text"], "last_ts": lm["ts"], "last_direction": lm["direction"], "last_status": lm["status"]})
        items.append(item)

    # 私聊：按真实 QQ 聚合（可能同时存在 member_openid 与 user_openid 映射）
    users = mapping.list_users(page=1, page_size=100000)[1]
    priv: dict[int, dict] = {}
    for u in users:
        if u.get("status") != "confirmed" or not u.get("qq_id"):
            continue
        qq = int(u["qq_id"])
        entry = priv.setdefault(qq, {
            "key": f"p:{qq}", "type": "private", "id": qq, "title": "", "card": "",
            "openids": [], "has_user_openid": False, "last_seen_at": 0.0, "bound_ts": 0.0,
        })
        entry["openids"].append({"openid": u.get("openid"), "openid_type": u.get("openid_type"), "status": u.get("status")})
        if u.get("openid_type") == "user_openid":
            entry["has_user_openid"] = True
            if not entry["title"]:
                entry["title"] = u.get("nickname") or ""
                entry["card"] = u.get("card") or ""
        if not entry["title"]:
            entry["title"] = u.get("nickname") or u.get("card") or ""
            entry["card"] = entry["card"] or u.get("card") or ""
        entry["last_seen_at"] = max(float(entry["last_seen_at"] or 0), float(u.get("last_seen_at") or 0))
        entry["bound_ts"] = max(float(entry["bound_ts"] or 0), float(u.get("updated_at") or 0))
        entry["avatar_url"] = u.get("avatar_url") or entry.get("avatar_url") or ""
    for qq, entry in priv.items():
        if not entry["title"]:
            entry["title"] = f"QQ {qq}"
        lm = last.get(entry["key"])
        entry.update({"last_text": "", "last_ts": 0.0, "last_direction": "", "last_status": ""})
        if lm:
            entry.update({"last_text": lm["text"], "last_ts": lm["ts"], "last_direction": lm["direction"], "last_status": lm["status"]})
        items.append(entry)

    if chat_type in ("group", "private"):
        items = [i for i in items if i["type"] == chat_type]
    if q:
        kw = q.strip().lower()

        def _match(it: dict) -> bool:
            hay = " ".join(str(x) for x in [
                it.get("title"), it.get("id"), it.get("group_openid"), it.get("card"),
                " ".join(str(o.get("openid")) for o in it.get("openids") or []),
            ]).lower()
            return kw in hay

        items = [i for i in items if _match(i)]

    items.sort(key=lambda i: (-(float(i.get("last_ts") or 0)), -(float(i.get("last_seen_at") or 0)), str(i.get("title") or "")))
    groups_n = sum(1 for i in items if i["type"] == "group")
    return {"items": items, "total": len(items), "groups": groups_n, "privates": len(items) - groups_n}


# ================================================================== 历史消息
@router.get("/history")
async def history(
    chat_type: str = Query(...),
    target_id: int = Query(...),
    limit: int = Query(50, ge=1, le=200),
    before_id: int = Query(0, ge=0),
    sid: str = Depends(require_auth),
):
    if chat_type not in ("group", "private"):
        raise HTTPException(400, "chat_type 必须为 group 或 private")
    # 入站 / 出站消息 + 掉线提示（notice，在对话里以系统行显示）
    stmt = select(MessageRecord).where(
        MessageRecord.direction.in_(("inbound", "outbound", "notice")), MessageRecord.status.in_(_CHAT_STATUSES)
    )
    if chat_type == "group":
        stmt = stmt.where(MessageRecord.group_id == int(target_id))
    else:
        stmt = stmt.where(MessageRecord.group_id.is_(None), MessageRecord.user_id == int(target_id))
    if before_id:
        stmt = stmt.where(MessageRecord.id < int(before_id))
    stmt = stmt.order_by(MessageRecord.id.desc()).limit(limit + 1)
    with db_session() as s:
        rows = s.execute(stmt).scalars().all()
    has_more = len(rows) > limit
    rows = rows[:limit]
    items = [_chat_item(r) for r in reversed(rows)]
    return {"items": items, "has_more": has_more, "oldest_id": items[0]["id"] if items else 0}


# ================================================================== 发送消息
@router.post("/send")
async def chat_send(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    bridge = rt.bridge
    chat_type = str(body.get("chat_type") or "group")
    target_id = safe_int(body.get("target_id"))
    if target_id is None:
        raise HTTPException(400, "缺少 target_id")
    if chat_type not in ("group", "private"):
        raise HTTPException(400, "chat_type 必须为 group 或 private")

    segments = _normalize_incoming_segments(body if isinstance(body, dict) else {})
    if not segments:
        raise HTTPException(400, "消息内容为空")

    keyboard = body.get("keyboard")
    if keyboard is not None and not isinstance(keyboard, dict):
        raise HTTPException(400, "keyboard 必须为 JSON 对象")
    markdown = body.get("markdown")
    if markdown is not None and not isinstance(markdown, (str, dict)):
        raise HTTPException(400, "markdown 必须为字符串或对象")

    via = str(body.get("via") or "auto")
    # 可选：回复（引用）某条官方消息 —— 传该消息的官方 msg_id（历史记录里的 official_msg_id）
    reply_msg_id = str(body.get("reply_msg_id") or body.get("message_reference") or "").strip()
    message_reference = {"message_id": reply_msg_id} if reply_msg_id else None
    if message_reference and not isinstance(body.get("message_reference"), dict):
        message_reference = {"message_id": reply_msg_id}
    if via == "onebot":
        res = await _send_via_onebot(bridge, chat_type, int(target_id), segments)
    else:
        if chat_type == "group":
            res = await bridge.outbound_send_group(
                int(target_id), segments, auto_escape=False, keyboard=keyboard, markdown=markdown, message_reference=message_reference
            )
        else:
            res = await bridge.outbound_send_private(
                int(target_id), segments, auto_escape=False, keyboard=keyboard, markdown=markdown, message_reference=message_reference
            )

    ok = bool(res.get("ok"))
    mode = str(res.get("mode") or "none")
    summary = segments_to_text(segments) or "[媒体消息]"
    where = f"群 {target_id}" if chat_type == "group" else f"QQ {target_id}"
    emit(
        "chat",
        f"[WebUI 对话] 向{where}发送（{mode}）：{clamp_text(summary, 120)} → "
        + ("成功" if ok else f"失败：{res.get('message') or '未知错误'}"),
        "INFO" if ok else "WARNING",
    )
    return {
        "ok": ok,
        "mode": mode,
        "message_id": res.get("message_id"),
        "retcode": int(res.get("retcode") or (0 if ok else 1404)),
        "message": str(res.get("message") or ("" if ok else "发送失败")),
    }


async def _send_via_onebot(bridge, chat_type: str, target_id: int, segments: list[dict]) -> dict:
    """管理员强制经野机发送（不经过官方机器人）。"""
    mapping = bridge.mapping
    if not bridge.uplink.is_connected:
        return {"ok": False, "retcode": 1404, "message": "OneBot 野机不在线，无法通过野机发送", "mode": "none"}
    send_segments = _segments_for_onebot(segments)
    if not send_segments:
        return {"ok": False, "retcode": 1400, "message": "消息内容为空", "mode": "none"}
    if chat_type == "group":
        gm = mapping.resolve_group(target_id)
        if not gm or gm.get("status") != "confirmed" or not gm.get("group_id"):
            return {"ok": False, "retcode": 1404, "message": "该群未绑定真实群号，无法通过野机发送", "mode": "none"}
        real_gid = int(gm["group_id"])
        ok, _data, err = await bridge.uplink.send_group_msg(real_gid, send_segments)
        target = NoticeTarget(is_group=True, group_openid=gm.get("group_openid") or "", real_group_id=real_gid)
    else:
        um = mapping.resolve_user(target_id)
        if not um or um.get("status") != "confirmed" or not um.get("qq_id"):
            return {"ok": False, "retcode": 1404, "message": "该用户未绑定真实 QQ 号，无法通过野机发送", "mode": "none"}
        qq = int(um["qq_id"])
        ok, _data, err = await bridge.uplink.send_private_msg(qq, send_segments)
        target = NoticeTarget(is_group=False, user_openid=(um.get("openid") or ""), real_user_id=qq)

    summary = segments_to_text(send_segments) or "[媒体消息]"
    display = _display_segments(send_segments)
    sender = build_sender(user_id=bridge.get_self_id(), nickname=bridge.bot_nickname(), role="member")
    mid = mapping.alloc_message_id(
        official_msg_id=None, payload={}, source="onebot",
        group_openid=target.group_openid or "", sender_openid=target.user_openid or "",
    )
    mapping.set_message_payload(mid, bridge._outbound_payload(mid, target, summary, source="onebot"))
    bridge._record(
        direction="outbound", source="onebot", status="sent" if ok else "failed", onebot_message_id=mid,
        group_openid=target.group_openid or "", group_id=target.real_group_id,
        sender_openid=target.user_openid or "", user_id=target.real_user_id,
        text_summary=clamp_text(summary, 200), error=("" if ok else (err or "野机发送失败"))[:512],
        extra={"mode": "manual_onebot", "label": f"{'群' if chat_type == 'group' else 'QQ'} {target_id}",
               "segments": display, "sender": sender},
    )
    if ok:
        return {"ok": True, "mode": "manual_onebot", "message_id": mid, "retcode": 0, "message": ""}
    return {"ok": False, "mode": "manual_onebot", "message_id": mid, "retcode": 1404, "message": err or "野机发送失败"}


# ================================================================== 群资料 / 成员 / 公告
def _confirmed_users_by_qq(mapping) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}
    for u in mapping.list_users(page=1, page_size=100000)[1]:
        if u.get("status") == "confirmed" and u.get("qq_id"):
            out.setdefault(int(u["qq_id"]), []).append(u)
    return out


def _build_group_detail(bridge, gm: dict) -> dict:
    mapping = bridge.mapping
    real_gid = gm.get("group_id")
    gm_openid = gm.get("group_openid") or ""
    wild = mapping.directory_group(int(real_gid)) if real_gid else None
    by_qq = _confirmed_users_by_qq(mapping)
    members: list[dict] = []
    seen: set[int] = set()
    wild_members = (wild or {}).get("members") or []
    for m in wild_members:
        if not isinstance(m, dict):
            continue
        uid = safe_int(m.get("user_id"))
        if uid is None or uid in seen:
            continue
        seen.add(uid)
        us = by_qq.get(uid, [])
        pick = None
        for u in us:
            seen_groups = [x.get("group_openid") for x in ((u.get("meta") or {}).get("seen_groups") or []) if isinstance(x, dict)]
            if gm_openid in seen_groups:
                pick = u
                break
        if pick is None and us:
            pick = us[0]
        members.append({
            "user_id": uid,
            "nickname": str(m.get("nickname") or ""),
            "card": str(m.get("card") or ""),
            "role": str(m.get("role") or "member") if m.get("role") in ("owner", "admin", "member") else "member",
            "title": str(m.get("title") or ""),
            "join_time": safe_int(m.get("join_time"), 0) or 0,
            "last_sent_time": safe_int(m.get("last_sent_time"), 0) or 0,
            "level": str(m.get("level") or ""),
            "bound": bool(pick),
            "openid": pick.get("openid") if pick else "",
            "openid_type": pick.get("openid_type") if pick else "",
        })
    if not members:
        # 野机目录里没有该群成员：回退为「在该群出现过的已确认用户」
        for u in mapping.list_users(page=1, page_size=100000)[1]:
            if u.get("status") != "confirmed" or not u.get("qq_id"):
                continue
            seen_groups = [x.get("group_openid") for x in ((u.get("meta") or {}).get("seen_groups") or []) if isinstance(x, dict)]
            if gm_openid not in seen_groups:
                continue
            uid = int(u["qq_id"])
            if uid in seen:
                continue
            seen.add(uid)
            members.append({
                "user_id": uid, "nickname": u.get("nickname") or "", "card": u.get("card") or "",
                "role": u.get("role") or "member", "title": "", "join_time": 0, "last_sent_time": 0, "level": "",
                "bound": True, "openid": u.get("openid") or "", "openid_type": u.get("openid_type") or "",
            })
    members.sort(key=lambda m: ({"owner": 0, "admin": 1, "member": 2}.get(m["role"], 3), m["join_time"] or 0, m["user_id"]))
    meta = gm.get("meta") or {}
    official = meta.get("official") or {}
    return {
        "group": gm,
        "official": official,
        "wild": {
            "group_name": (wild or {}).get("group_name") or "",
            "member_count": (wild or {}).get("member_count") or 0,
            "owner_id": (wild or {}).get("owner_id"),
            "updated_at": (wild or {}).get("updated_at") or 0,
            "has_data": bool(wild),
        },
        "members": members,
        "members_source": "wild" if wild_members else ("user_map" if members else "none"),
        "component": {
            "official_online": bool(bridge.health.official_online),
            "onebot_online": bool(bridge.health.onebot_online),
            "self_id": bridge.get_self_id(),
            "wild_self_id": int(bridge.uplink.self_id or 0),
        },
    }


@router.get("/group/detail")
async def group_detail(group_id: int = Query(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    bridge = rt.bridge
    gm = bridge.mapping.resolve_group(int(group_id))
    if not gm:
        raise HTTPException(404, "未找到该群映射（可能尚未绑定真实群号）")
    return _build_group_detail(bridge, gm)


@router.post("/group/refresh")
async def group_refresh(body: dict = Body(default={}), sid: str = Depends(require_auth)):
    rt = get_runtime()
    bridge = rt.bridge
    gid = safe_int((body or {}).get("group_id"))
    if gid is None:
        raise HTTPException(400, "缺少 group_id")
    gm = bridge.mapping.resolve_group(gid)
    if not gm:
        raise HTTPException(404, "未找到该群映射")
    openid = gm.get("group_openid") or ""
    real_gid = gm.get("group_id")
    notes: list[str] = []
    changed = False

    if bool((body or {}).get("official", True)):
        if bridge.gateway.connected:
            try:
                await bridge.fetch_official_group_meta(openid)
                notes.append("已刷新官方群资料（/info + /bot_state）")
                changed = True
            except Exception as exc:
                notes.append(f"官方群资料刷新失败：{type(exc).__name__}: {exc}")
        else:
            notes.append("官方机器人不在线，跳过官方群资料刷新")

    if bool((body or {}).get("members", True)):
        if bridge.uplink.is_connected and real_gid:
            ok_m, members, err_m = await bridge.uplink.call_action_safe(
                "get_group_member_list", {"group_id": int(real_gid)}, timeout=25
            )
            ok_i, info, _err_i = await bridge.uplink.call_action_safe(
                "get_group_info", {"group_id": int(real_gid)}, timeout=10
            )
            info_dict = info if (ok_i and isinstance(info, dict)) else None
            if ok_m and isinstance(members, list):
                bridge.mapping.update_wild_group(int(real_gid), info=info_dict, members=members)
                notes.append(f"已从野机刷新 {len(members)} 名群成员")
                changed = True
            else:
                notes.append(f"野机 get_group_member_list 失败：{err_m or '无响应'}")
        elif not real_gid:
            notes.append("该群未绑定真实群号，跳过野机成员刷新")
        else:
            notes.append("OneBot 野机不在线，跳过成员刷新")

    gm2 = bridge.mapping.resolve_group(gid) or gm
    detail = _build_group_detail(bridge, gm2)
    if changed:
        try:
            rt.ws_hub.emit_from_thread({"type": "mappings_changed"})
        except Exception:
            pass
    return {"ok": True, "notes": notes, **detail}


@router.get("/group/announces")
async def group_announces(group_id: int = Query(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    bridge = rt.bridge
    gm = bridge.mapping.resolve_group(int(group_id))
    if not gm:
        raise HTTPException(404, "未找到该群映射")
    ok, data, err = await bridge.sender.get_group_announces(gm.get("group_openid") or "")
    return {"ok": ok, "data": data if ok else None, "error": err}


@router.post("/group/member_action")
async def group_member_action(body: dict = Body(...), sid: str = Depends(require_auth)):
    """经野机 OneBot 执行群管理动作：ban（禁言/解禁）、kick（移出）、set_card（群名片）。"""
    rt = get_runtime()
    bridge = rt.bridge
    gid = safe_int(body.get("group_id"))
    uid = safe_int(body.get("user_id"))
    action = str(body.get("action") or "")
    if gid is None or uid is None:
        raise HTTPException(400, "缺少 group_id / user_id")
    gm = bridge.mapping.resolve_group(gid)
    if not gm or gm.get("status") != "confirmed" or not gm.get("group_id"):
        raise HTTPException(400, "该群未绑定真实群号，无法执行群管理动作")
    real_gid = int(gm["group_id"])
    if not bridge.uplink.is_connected:
        raise HTTPException(400, "OneBot 野机不在线：群管理动作（禁言 / 踢人 / 改名片）通过野机 OneBot 接口执行，需要上联在线")
    if action == "ban":
        duration = safe_int(body.get("duration"), 600) or 0
        if duration < 0:
            duration = 0
        ok, data, err = await bridge.uplink.call_action_safe(
            "set_group_ban", {"group_id": real_gid, "user_id": uid, "duration": duration}, timeout=10
        )
        desc = f"禁言 {duration} 秒" if duration > 0 else "解除禁言"
    elif action == "kick":
        ok, data, err = await bridge.uplink.call_action_safe(
            "set_group_kick", {"group_id": real_gid, "user_id": uid, "reject_add_request": bool(body.get("reject_add_request", False))}, timeout=10
        )
        desc = "移出本群"
    elif action == "set_card":
        card = str(body.get("card") or "").strip()[:60]
        ok, data, err = await bridge.uplink.call_action_safe(
            "set_group_card", {"group_id": real_gid, "user_id": uid, "card": card}, timeout=10
        )
        desc = f"设置群名片为「{clamp_text(card, 20)}」"
    else:
        raise HTTPException(400, "不支持的群管理动作（支持 ban / kick / set_card）")
    emit(
        "chat",
        f"[群管理·经野机] 群 {real_gid} 成员 {uid} {desc} → {'成功' if ok else '失败：' + (err or '')}",
        "INFO" if ok else "WARNING",
    )
    # 群名片变化后刷新本地野机目录中的该成员（best-effort）
    if ok and action == "set_card":
        try:
            g = bridge.mapping.directory_group(real_gid)
            if g and isinstance(g.get("members"), list):
                members = []
                for m in g["members"]:
                    if isinstance(m, dict) and safe_int(m.get("user_id")) == uid:
                        m = {**m, "card": str(body.get("card") or "").strip()[:60]}
                    members.append(m)
                bridge.mapping.update_wild_group(real_gid, members=members)
        except Exception:
            pass
    return {"ok": bool(ok), "error": err or "", "data": data, "message": f"已{desc}" if ok else (err or f"{desc}失败")}


# ================================================================== 私聊资料
@router.get("/private/detail")
async def private_detail(qq_id: int = Query(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    bridge = rt.bridge
    mapping = bridge.mapping
    users = [u for u in mapping.list_users(page=1, page_size=100000)[1] if u.get("status") == "confirmed" and safe_int(u.get("qq_id")) == int(qq_id)]
    if not users:
        raise HTTPException(404, "未找到该用户的已确认映射")
    friend = None
    for f in mapping.directory_friends():
        if safe_int(f.get("user_id")) == int(qq_id):
            friend = f
            break
    groups = mapping.list_all_groups()
    seen_list: list[dict] = []
    for u in users:
        for g in (u.get("meta") or {}).get("seen_groups") or []:
            if not isinstance(g, dict):
                continue
            go = g.get("group_openid") or ""
            gm = next((x for x in groups if x.get("group_openid") == go), None)
            seen_list.append({
                "group_openid": go,
                "group_name": (gm or {}).get("group_name") or g.get("group_name") or "",
                "group_id": (gm or {}).get("group_id") if gm else None,
                "ts": g.get("ts") or 0,
                "bound": bool(gm and gm.get("status") == "confirmed"),
            })
    # 去重（同群保留最新）
    dedup: dict[str, dict] = {}
    for s in seen_list:
        key = s["group_openid"] or str(s.get("group_id") or "")
        if key not in dedup or (s.get("ts") or 0) > (dedup[key].get("ts") or 0):
            dedup[key] = s
    return {
        "qq_id": int(qq_id),
        "users": users,
        "friend": friend,
        "has_user_openid": any(u.get("openid_type") == "user_openid" for u in users),
        "groups": sorted(dedup.values(), key=lambda x: -(x.get("ts") or 0)),
        "component": {"official_online": bool(bridge.health.official_online), "onebot_online": bool(bridge.health.onebot_online)},
    }
