"""WebUI「在线对话」与群管理 API：会话列表、历史消息、管理员发消息、群资料 / 成员 / 公告 / 入群申请 / 禁言 / 撤回，以及官方与野机两套群管理通道。"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select

from ..bridge.offline_notice import NoticeTarget
from ..db import db_session
from ..logging_setup import emit
from ..models import MessageRecord, MetaKV
from ..onebot.events import build_sender
from ..onebot.segments import clean_segment_for_output, normalize_segments, segments_to_text
from ..runtime import get_runtime
from ..util import clamp_text, safe_int
from .deps import require_auth

router = APIRouter(prefix="/api/chat", tags=["chat"])

_CHAT_STATUSES = ("pushed", "sent", "failed")
_CHAT_DIRECTIONS = ("inbound", "outbound")
_PIN_KEY = "chat_pins"
_CST = timezone(timedelta(hours=8))


# ================================================================== 工具
def _qq_avatar(qq: int | str) -> str:
    return f"https://q1.qlogo.cn/g?b=qq&nk={qq}&s=100"


def _group_avatar(group_id: int | str) -> str:
    return f"https://p.qlogo.cn/gh/{group_id}/{group_id}/100"


def _rfc3339(ts: float) -> str:
    return datetime.fromtimestamp(ts, _CST).isoformat(timespec="seconds")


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
        "wild_message_id": extra.get("wild_message_id") or "",
        "reply_to": extra.get("reply_to") or None,
        "recalled": bool(extra.get("recalled")),
        "recalled_via": extra.get("recalled_via") or "",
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


def _normalize_announces(data: Any) -> tuple[list[dict], str]:
    """把官方 /announces 的返回整理成统一结构。

    官方返回：{"announces": [{type, content, publish_time, pinned, publisher_openid, publisher_name, read_count, images}], "next_cursor": ""}；
    兼容旧格式（数组、字符串化 JSON、{"announcements": [...]}）。
    """
    items: Any = None
    next_cursor = ""
    if isinstance(data, dict):
        items = data.get("announces")
        if items is None:
            items = data.get("announcements")
        if items is None and ("content" in data or "publish_time" in data):
            items = [data]
        next_cursor = str(data.get("next_cursor") or "")
    elif isinstance(data, list):
        items = data
    elif isinstance(data, str):
        try:
            return _normalize_announces(json.loads(data))
        except Exception:
            items = [data]
    out: list[dict] = []
    for it in items or []:
        if isinstance(it, str):
            try:
                it = json.loads(it)
            except Exception:
                it = {"content": it}
        if not isinstance(it, dict):
            continue
        imgs = it.get("images") or []
        if isinstance(imgs, str):
            imgs = [imgs] if imgs else []
        out.append({
            "type": str(it.get("type") or "announcement"),
            "content": str(it.get("content") or ""),
            "publish_time": str(it.get("publish_time") or ""),
            "pinned": bool(it.get("pinned")),
            "publisher_openid": str(it.get("publisher_openid") or ""),
            "publisher_name": str(it.get("publisher_name") or ""),
            "read_count": safe_int(it.get("read_count"), 0) or 0,
            "images": [str(x) for x in imgs if x],
        })
    return out, next_cursor


# ================================================================== 置顶
def _get_pins() -> list[str]:
    try:
        with db_session() as s:
            row = s.get(MetaKV, _PIN_KEY)
            val = row.value if row else None
        if isinstance(val, list):
            return [str(x) for x in val if x][:50]
    except Exception:
        pass
    return []


def _set_pins(keys: list[str]) -> list[str]:
    keys = list(dict.fromkeys([str(k) for k in keys if k]))[:50]
    with db_session() as s:
        row = s.get(MetaKV, _PIN_KEY)
        if row is None:
            s.add(MetaKV(key=_PIN_KEY, value=keys))
        else:
            row.value = keys
    return keys


@router.get("/pins")
async def get_pins(sid: str = Depends(require_auth)):
    return {"keys": _get_pins()}


@router.post("/pins")
async def set_pin(body: dict = Body(...), sid: str = Depends(require_auth)):
    key = str((body or {}).get("key") or "").strip()
    pinned = bool((body or {}).get("pinned"))
    if not key:
        raise HTTPException(400, "缺少 key")
    keys = _get_pins()
    if pinned:
        if key not in keys:
            keys.insert(0, key)
    else:
        keys = [k for k in keys if k != key]
    return {"ok": True, "keys": _set_pins(keys)}


# ================================================================== 会话列表
@router.get("/conversations")
async def conversations(q: str = "", chat_type: str = "", sid: str = Depends(require_auth)):
    rt = get_runtime()
    bridge = rt.bridge
    mapping = bridge.mapping
    pins = _get_pins()
    pin_index = {k: i for i, k in enumerate(pins)}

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
            "avatar_url": _group_avatar(gid),
            "pinned": key in pin_index,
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
            "avatar_url": _qq_avatar(qq),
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
    for qq, entry in priv.items():
        if not entry["title"]:
            entry["title"] = f"QQ {qq}"
        lm = last.get(entry["key"])
        entry.update({"last_text": "", "last_ts": 0.0, "last_direction": "", "last_status": "", "pinned": entry["key"] in pin_index})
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

    items.sort(key=lambda i: (
        0 if i.get("pinned") else 1,
        pin_index.get(i["key"], 0),
        -(float(i.get("last_ts") or 0)),
        -(float(i.get("last_seen_at") or 0)),
        str(i.get("title") or ""),
    ))
    groups_n = sum(1 for i in items if i["type"] == "group")
    return {"items": items, "total": len(items), "groups": groups_n, "privates": len(items) - groups_n, "pins": pins}


# ================================================================== 历史消息 / 导出
@router.get("/history")
async def history(
    chat_type: str = Query(...),
    target_id: int = Query(...),
    limit: int = Query(50, ge=1, le=200),
    before_id: int = Query(0, ge=0),
    q: str = "",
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
    if q and q.strip():
        stmt = stmt.where(MessageRecord.text_summary.ilike(f"%{q.strip()}%"))
    if before_id:
        stmt = stmt.where(MessageRecord.id < int(before_id))
    stmt = stmt.order_by(MessageRecord.id.desc()).limit(limit + 1)
    with db_session() as s:
        rows = s.execute(stmt).scalars().all()
    has_more = len(rows) > limit
    rows = rows[:limit]
    items = [_chat_item(r) for r in reversed(rows)]
    return {"items": items, "has_more": has_more, "oldest_id": items[0]["id"] if items else 0}


@router.get("/export")
async def export_chat(
    chat_type: str = Query(...),
    target_id: int = Query(...),
    sid: str = Depends(require_auth),
):
    if chat_type not in ("group", "private"):
        raise HTTPException(400, "chat_type 必须为 group 或 private")
    stmt = select(MessageRecord).where(
        MessageRecord.direction.in_(("inbound", "outbound", "notice")), MessageRecord.status.in_(_CHAT_STATUSES)
    )
    if chat_type == "group":
        stmt = stmt.where(MessageRecord.group_id == int(target_id))
    else:
        stmt = stmt.where(MessageRecord.group_id.is_(None), MessageRecord.user_id == int(target_id))
    stmt = stmt.order_by(MessageRecord.id.asc()).limit(20000)
    with db_session() as s:
        rows = s.execute(stmt).scalars().all()
    lines: list[str] = []
    for r in rows:
        it = _chat_item(r)
        ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(it["ts"] or 0))
        if it["direction"] == "notice":
            lines.append(f"[{ts}] [系统] {it['text']}")
            continue
        if it["direction"] == "outbound":
            who = f"管理员/机器人（{it['mode'] or '已发送'}）"
        else:
            snd = it.get("sender") or {}
            name = snd.get("card") or snd.get("nickname") or ""
            uid = snd.get("user_id") or it.get("user_id") or ""
            who = f"{name}({uid})" if name else f"用户 {uid}"
        extra_note = "（已撤回）" if it.get("recalled") else ""
        lines.append(f"[{ts}] {who}{extra_note}: {it['text']}")
    data = "\ufeff" + "\n".join(lines) + "\n"
    filename = f"chat_{chat_type}_{target_id}_{time.strftime('%Y%m%d_%H%M%S')}.txt"
    return Response(
        content=data.encode("utf-8"), media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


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
    reply_msg_id = str(body.get("reply_msg_id") or "").strip()
    reply_label = str(body.get("reply_label") or "").strip()
    message_reference = {"message_id": reply_msg_id} if reply_msg_id else None
    meta: dict | None = None
    if reply_msg_id or reply_label:
        meta = {"reply_to": {"msg_id": reply_msg_id, "label": reply_label}}
    if via == "onebot":
        res = await _send_via_onebot(bridge, chat_type, int(target_id), segments, meta=meta)
    else:
        if chat_type == "group":
            res = await bridge.outbound_send_group(
                int(target_id), segments, auto_escape=False, keyboard=keyboard, markdown=markdown,
                message_reference=message_reference, meta=meta,
            )
        else:
            res = await bridge.outbound_send_private(
                int(target_id), segments, auto_escape=False, keyboard=keyboard, markdown=markdown,
                message_reference=message_reference, meta=meta,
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


async def _send_via_onebot(bridge, chat_type: str, target_id: int, segments: list[dict], meta: dict | None = None) -> dict:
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
        ok, data, err = await bridge.uplink.send_group_msg(real_gid, send_segments)
        target = NoticeTarget(is_group=True, group_openid=gm.get("group_openid") or "", real_group_id=real_gid)
    else:
        um = mapping.resolve_user(target_id)
        if not um or um.get("status") != "confirmed" or not um.get("qq_id"):
            return {"ok": False, "retcode": 1404, "message": "该用户未绑定真实 QQ 号，无法通过野机发送", "mode": "none"}
        qq = int(um["qq_id"])
        ok, data, err = await bridge.uplink.send_private_msg(qq, send_segments)
        target = NoticeTarget(is_group=False, user_openid=(um.get("openid") or ""), real_user_id=qq)

    summary = segments_to_text(send_segments) or "[媒体消息]"
    display = _display_segments(send_segments)
    sender = build_sender(user_id=bridge.get_self_id(), nickname=bridge.bot_nickname(), role="member")
    mid = mapping.alloc_message_id(
        official_msg_id=None, payload={}, source="onebot",
        group_openid=target.group_openid or "", sender_openid=target.user_openid or "",
    )
    mapping.set_message_payload(mid, bridge._outbound_payload(mid, target, summary, source="onebot"))
    extra_meta = dict(meta or {})
    extra_meta["wild_message_id"] = (data.get("message_id") if isinstance(data, dict) else None)
    bridge._record(
        direction="outbound", source="onebot", status="sent" if ok else "failed", onebot_message_id=mid,
        group_openid=target.group_openid or "", group_id=target.real_group_id,
        sender_openid=target.user_openid or "", user_id=target.real_user_id,
        text_summary=clamp_text(summary, 200), error=("" if ok else (err or "野机发送失败"))[:512],
        extra={**extra_meta, "mode": "manual_onebot", "label": f"{'群' if chat_type == 'group' else 'QQ'} {target_id}",
               "segments": display, "sender": sender},
    )
    if ok:
        return {"ok": True, "mode": "manual_onebot", "message_id": mid, "retcode": 0, "message": ""}
    return {"ok": False, "mode": "manual_onebot", "message_id": mid, "retcode": 1404, "message": err or "野机发送失败"}


# ================================================================== 撤回消息
@router.post("/recall")
async def chat_recall(body: dict = Body(...), sid: str = Depends(require_auth)):
    """撤回一条消息：优先官方撤回接口（2 分钟内，群内需机器人是管理员才能撤回成员消息），失败时尝试野机 delete_msg。"""
    rt = get_runtime()
    bridge = rt.bridge
    mapping = bridge.mapping
    rec_id = safe_int(body.get("record_id"))
    if rec_id is None:
        raise HTTPException(400, "缺少 record_id")
    with db_session() as s:
        rec = s.get(MessageRecord, int(rec_id))
        if not rec:
            raise HTTPException(404, "消息不存在")
        group_id = rec.group_id
        user_id = rec.user_id
        official_msg_id = rec.official_msg_id or ""
        extra = dict(rec.extra or {})
    chat_type = str(body.get("chat_type") or ("group" if group_id else "private"))
    target_id = safe_int(body.get("target_id")) or (int(group_id) if group_id else user_id)
    attempts: list[str] = []
    done = False
    via = ""

    # 1) 官方撤回接口
    if official_msg_id:
        if not bridge.gateway.connected:
            attempts.append("官方机器人不在线")
        elif chat_type == "group" and group_id:
            gm = mapping.resolve_group(int(group_id))
            if gm and gm.get("group_openid"):
                r = await bridge.sender.recall_group_message(gm["group_openid"], official_msg_id)
                if r.ok:
                    done, via = True, "official"
                else:
                    attempts.append(f"官方撤回失败：{r.message}")
            else:
                attempts.append("群未绑定映射，无法使用官方撤回")
        elif chat_type == "private" and target_id:
            openid = ""
            try:
                for u in mapping.list_users(page=1, page_size=100000)[1]:
                    if u.get("status") == "confirmed" and safe_int(u.get("qq_id")) == int(target_id) and u.get("openid_type") == "user_openid":
                        openid = u.get("openid") or ""
                        break
            except Exception:
                openid = ""
            if openid:
                r = await bridge.sender.recall_c2c_message(openid, official_msg_id)
                if r.ok:
                    done, via = True, "official"
                else:
                    attempts.append(f"官方撤回失败：{r.message}")
            else:
                attempts.append("该用户没有 user_openid 映射，无法官方撤回单聊消息")

    # 2) 野机 delete_msg（野机入站消息 / 经野机或回退发出的消息才有野机消息 ID）
    wild_mid = extra.get("wild_message_id")
    if not done:
        if wild_mid and bridge.uplink.is_connected:
            ok, _d, err = await bridge.uplink.call_action_safe("delete_msg", {"message_id": safe_int(wild_mid) or wild_mid}, timeout=10)
            if ok:
                done, via = True, "onebot"
            else:
                attempts.append(f"野机撤回失败：{err or '无响应'}")
        elif not wild_mid:
            attempts.append("该消息没有野机消息 ID，无法用野机撤回")
        else:
            attempts.append("OneBot 野机不在线")

    if not done:
        msg = "撤回失败：" + ("；".join(attempts) or "没有可用的撤回渠道")
        emit("chat", f"[WebUI 对话] 撤回消息 #{rec_id} 失败：{msg}", "WARNING")
        raise HTTPException(400, msg)
    with db_session() as s:
        rec = s.get(MessageRecord, int(rec_id))
        if rec:
            ex = dict(rec.extra or {})
            ex["recalled"] = True
            ex["recalled_via"] = via
            rec.extra = ex
    try:
        rt.ws_hub.emit_from_thread({"type": "chat_recalled", "data": {"record_id": int(rec_id), "via": via}})
    except Exception:
        pass
    emit("chat", f"[WebUI 对话] 已撤回消息 #{rec_id}（经{'官方接口' if via == 'official' else '野机 OneBot'}）", "INFO")
    return {"ok": True, "via": via, "message": f"已撤回（{'官方接口' if via == 'official' else '野机'}）"}


# ================================================================== 群资料 / 成员 / 公告
def _confirmed_users_by_qq(mapping) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}
    for u in mapping.list_users(page=1, page_size=100000)[1]:
        if u.get("status") == "confirmed" and u.get("qq_id"):
            out.setdefault(int(u["qq_id"]), []).append(u)
    return out


def _member_openid_for(bridge, gm: dict, uid: int) -> str:
    """找一个群成员的 member_openid（用于官方群管理接口）：优先绑定且在该群出现过的 member_openid 映射。"""
    gm_openid = gm.get("group_openid") or ""
    try:
        for u in bridge.mapping.list_users(page=1, page_size=100000)[1]:
            if u.get("status") != "confirmed" or safe_int(u.get("qq_id")) != int(uid):
                continue
            if u.get("openid_type") == "member_openid":
                seen = [x.get("group_openid") for x in ((u.get("meta") or {}).get("seen_groups") or []) if isinstance(x, dict)]
                if gm_openid in seen:
                    return str(u.get("openid") or "")
        for u in bridge.mapping.list_users(page=1, page_size=100000)[1]:
            if u.get("status") == "confirmed" and safe_int(u.get("qq_id")) == int(uid) and u.get("openid_type") == "member_openid":
                return str(u.get("openid") or "")
    except Exception:
        pass
    return ""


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
            "avatar_url": _qq_avatar(uid),
            "remark": str(m.get("remark") or ""),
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
                "avatar_url": u.get("avatar_url") or _qq_avatar(uid), "remark": "",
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
        "avatar_url": _group_avatar(real_gid) if real_gid else "",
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
async def group_announces(
    group_id: int = Query(...),
    cursor: str = "",
    limit: int = Query(20, ge=1, le=50),
    sid: str = Depends(require_auth),
):
    rt = get_runtime()
    bridge = rt.bridge
    gm = bridge.mapping.resolve_group(int(group_id))
    if not gm:
        raise HTTPException(404, "未找到该群映射")
    if not bridge.gateway.connected:
        return {"ok": False, "items": [], "next_cursor": "", "data": None, "error": "官方机器人不在线"}
    ok, data, err = await bridge.sender.get_group_announces(gm.get("group_openid") or "", cursor or None, limit)
    if not ok:
        return {"ok": False, "items": [], "next_cursor": "", "data": None, "error": err}
    items, next_cursor = _normalize_announces(data)
    return {"ok": True, "items": items, "next_cursor": next_cursor, "data": data, "error": ""}


# ================================================================== 入群申请 / 群禁言（官方接口）
@router.get("/group/join_requests")
async def group_join_requests(group_id: int = Query(...), cursor: str = "", limit: int = Query(20, ge=1, le=50), sid: str = Depends(require_auth)):
    rt = get_runtime()
    bridge = rt.bridge
    gm = bridge.mapping.resolve_group(int(group_id))
    if not gm:
        raise HTTPException(404, "未找到该群映射")
    if not bridge.gateway.connected:
        return {"ok": False, "items": [], "next_cursor": "", "error": "官方机器人不在线"}
    ok, data, err = await bridge.sender.get_join_requests(gm.get("group_openid") or "", cursor or "", limit)
    if not ok:
        return {"ok": False, "items": [], "next_cursor": "", "error": err}
    body = data if isinstance(data, dict) else {}
    items = body.get("list")
    if items is None:
        items = body.get("requests") or body.get("join_requests") or []
    return {"ok": True, "items": items if isinstance(items, list) else [], "next_cursor": str(body.get("next_cursor") or ""), "error": ""}


@router.post("/group/join_request_action")
async def group_join_request_action(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    bridge = rt.bridge
    gid = safe_int(body.get("group_id"))
    member_openid = str(body.get("member_openid") or "").strip()
    op = str(body.get("op") or "").strip()
    if gid is None or not member_openid:
        raise HTTPException(400, "缺少 group_id / member_openid")
    if op not in ("approve", "decline"):
        raise HTTPException(400, "op 必须为 approve 或 decline")
    gm = bridge.mapping.resolve_group(gid)
    if not gm:
        raise HTTPException(404, "未找到该群映射")
    if not bridge.gateway.connected:
        raise HTTPException(400, "官方机器人不在线，入群申请审批需要通过官方接口执行")
    r = await bridge.sender.approve_join_request(
        gm.get("group_openid") or "", member_openid, op,
        join_request_id=(str(body.get("join_request_id")) if body.get("join_request_id") else None),
        reject_reason=(str(body.get("reject_reason")) if body.get("reject_reason") else None),
        add_to_member_blacklist=bool(body.get("add_to_member_blacklist", False)),
    )
    if not r.ok:
        raise HTTPException(400, r.message or "入群申请审批失败")
    emit("chat", f"[群管理·官方] 群 {gid} 入群申请 {member_openid} → {'已通过' if op == 'approve' else '已拒绝'}", "INFO")
    return {"ok": True, "message": "已通过" if op == "approve" else "已拒绝"}


@router.get("/group/mute_state")
async def group_mute_state(group_id: int = Query(...), sid: str = Depends(require_auth)):
    """查询群禁言状态：优先官方 restrict_chat_setting（需要机器人是管理员），失败时尝试野机 get_group_shut_list。"""
    rt = get_runtime()
    bridge = rt.bridge
    gm = bridge.mapping.resolve_group(int(group_id))
    if not gm:
        raise HTTPException(404, "未找到该群映射")
    attempts: list[str] = []
    if bridge.gateway.connected and gm.get("group_openid"):
        ok, data, err = await bridge.sender.get_mute_state(gm["group_openid"])
        if ok:
            body = data if isinstance(data, dict) else {}
            return {
                "ok": True, "source": "official",
                "global_rule": body.get("global_rule") or {},
                "members": body.get("members") or [],
                "raw": body,
            }
        attempts.append(f"官方接口：{err}")
    else:
        attempts.append("官方机器人不在线")
    if bridge.uplink.is_connected and gm.get("group_id"):
        ok, data, err = await bridge.uplink.call_action_safe("get_group_shut_list", {"group_id": int(gm["group_id"])}, timeout=10)
        if ok:
            return {"ok": True, "source": "onebot", "global_rule": {}, "members": data if isinstance(data, list) else [], "raw": data}
        attempts.append(f"野机 get_group_shut_list：{err or '不支持或无响应'}")
    else:
        attempts.append("OneBot 野机不在线")
    return {"ok": False, "source": "", "global_rule": {}, "members": [], "error": "；".join(attempts)}


# ================================================================== 群成员管理（官方优先 → 野机回退）
@router.post("/group/member_action")
async def group_member_action(body: dict = Body(...), sid: str = Depends(require_auth)):
    """群成员管理。

    ban（禁言/解禁）：优先官方 POST /v2/groups/{openid}/restrict_chat_setting（需要机器人是管理员且该成员有 member_openid 映射），失败回退野机 set_group_ban；
    kick（移出）：优先官方 batch_remove_members，失败回退野机 set_group_kick；
    set_card（群名片）：仅野机 set_group_card。
    """
    rt = get_runtime()
    bridge = rt.bridge
    gid = safe_int(body.get("group_id"))
    uid = safe_int(body.get("user_id"))
    action = str(body.get("action") or "")
    via_pref = str(body.get("via") or "auto")  # auto / official / onebot
    if gid is None or uid is None:
        raise HTTPException(400, "缺少 group_id / user_id")
    gm = bridge.mapping.resolve_group(gid)
    if not gm or gm.get("status") != "confirmed" or not gm.get("group_id"):
        raise HTTPException(400, "该群未绑定真实群号，无法执行群管理动作")
    real_gid = int(gm["group_id"])
    gm_openid = gm.get("group_openid") or ""
    mo = _member_openid_for(bridge, gm, uid) if gm_openid else ""
    attempts: list[str] = []
    ok = False
    data: Any = None
    used = ""
    desc = ""

    async def _try_official(coro_factory):
        nonlocal ok, data, used
        if via_pref == "onebot" or not bridge.gateway.connected or not gm_openid:
            if via_pref != "onebot" and not bridge.gateway.connected:
                attempts.append("官方机器人不在线")
            return
        if not mo:
            attempts.append("该成员没有 member_openid 映射，无法使用官方接口")
            return
        try:
            r = await coro_factory()
        except Exception as exc:
            attempts.append(f"官方接口异常：{type(exc).__name__}: {exc}")
            return
        if getattr(r, "ok", False):
            ok, data, used = True, getattr(r, "data", None), "official"
        else:
            attempts.append(f"官方接口失败：{getattr(r, 'message', None) or '未知错误'}")

    if action == "ban":
        duration = safe_int(body.get("duration"), 600) or 0
        if duration < 0:
            duration = 0
        desc = f"禁言 {duration} 秒" if duration > 0 else "解除禁言"

        async def _off_ban():
            item: dict[str, Any] = {"op": "add" if duration > 0 else "del", "member_openid": mo}
            if duration > 0:
                item["mute_expire_at"] = _rfc3339(time.time() + duration)
            else:
                item["mute_expire_at"] = ""
            return await bridge.sender.set_restrict_chat_setting(gm_openid, [item])

        await _try_official(_off_ban)
        if not ok and bridge.uplink.is_connected:
            ok, data, err = await bridge.uplink.call_action_safe(
                "set_group_ban", {"group_id": real_gid, "user_id": uid, "duration": duration}, timeout=10
            )
            if ok:
                used = "onebot"
            else:
                attempts.append(f"野机 set_group_ban 失败：{err or '无响应'}")
        elif not ok and not bridge.uplink.is_connected:
            attempts.append("OneBot 野机不在线")
    elif action == "kick":
        desc = "移出本群"

        async def _off_kick():
            return await bridge.sender.batch_remove_members(gm_openid, [mo])

        await _try_official(_off_kick)
        if not ok and bridge.uplink.is_connected:
            ok, data, err = await bridge.uplink.call_action_safe(
                "set_group_kick", {"group_id": real_gid, "user_id": uid, "reject_add_request": bool(body.get("reject_add_request", False))}, timeout=10
            )
            if ok:
                used = "onebot"
            else:
                attempts.append(f"野机 set_group_kick 失败：{err or '无响应'}")
        elif not ok and not bridge.uplink.is_connected:
            attempts.append("OneBot 野机不在线")
    elif action == "set_card":
        card = str(body.get("card") or "").strip()[:60]
        desc = f"设置群名片为「{clamp_text(card, 20)}」"
        if not bridge.uplink.is_connected:
            attempts.append("OneBot 野机不在线（改群名片只能经野机 OneBot 接口）")
        else:
            ok, data, err = await bridge.uplink.call_action_safe(
                "set_group_card", {"group_id": real_gid, "user_id": uid, "card": card}, timeout=10
            )
            if ok:
                used = "onebot"
            else:
                attempts.append(f"野机 set_group_card 失败：{err or '无响应'}")
    else:
        raise HTTPException(400, "不支持的群管理动作（支持 ban / kick / set_card）")

    if not ok:
        msg = f"{desc}失败：" + ("；".join(attempts) or "没有可用的群管理渠道")
        emit("chat", f"[群管理] 群 {real_gid} 成员 {uid} {msg}", "WARNING")
        raise HTTPException(400, msg)

    emit(
        "chat",
        f"[群管理·经{'官方接口' if used == 'official' else '野机'}] 群 {real_gid} 成员 {uid} {desc} → 成功",
        "INFO",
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
    return {"ok": True, "via": used, "error": "", "data": data, "message": f"已{desc}（{'官方接口' if used == 'official' else '野机'}）"}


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
    dedup: dict[str, dict] = {}
    for s in seen_list:
        key = s["group_openid"] or str(s.get("group_id") or "")
        if key not in dedup or (s.get("ts") or 0) > (dedup[key].get("ts") or 0):
            dedup[key] = s
    official_user = None
    for u in users:
        ou = (u.get("meta") or {}).get("official_user")
        if ou:
            official_user = ou
            break
    return {
        "qq_id": int(qq_id),
        "users": users,
        "friend": friend,
        "has_user_openid": any(u.get("openid_type") == "user_openid" for u in users),
        "groups": sorted(dedup.values(), key=lambda x: -(x.get("ts") or 0)),
        "avatar_url": next((u.get("avatar_url") for u in users if u.get("avatar_url")), "") or _qq_avatar(qq_id),
        "official_user": official_user,
        "component": {"official_online": bool(bridge.health.official_online), "onebot_online": bool(bridge.health.onebot_online)},
    }


@router.post("/private/user_info")
async def private_user_info(body: dict = Body(...), sid: str = Depends(require_auth)):
    """调用官方 GET /v2/users/{user_openid}/info 获取用户信息（昵称、头像、是否接收主动消息），并写回映射。"""
    rt = get_runtime()
    bridge = rt.bridge
    qq = safe_int(body.get("qq_id"))
    if qq is None:
        raise HTTPException(400, "缺少 qq_id")
    if not bridge.gateway.connected:
        raise HTTPException(400, "官方机器人不在线")
    mapping = bridge.mapping
    users = [u for u in mapping.list_users(page=1, page_size=100000)[1] if u.get("status") == "confirmed" and safe_int(u.get("qq_id")) == qq]
    if not users:
        raise HTTPException(404, "未找到该用户的已确认映射")
    pick = next((u for u in users if u.get("openid_type") == "user_openid"), users[0])
    openid = pick.get("openid") or ""
    ok, data, err = await bridge.sender.get_user_info(openid)
    if not ok:
        return {"ok": False, "error": err, "data": None}
    body_data = data if isinstance(data, dict) else {}
    try:
        mapping.ensure_user(
            openid,
            nickname=str(body_data.get("username") or "") or None,
            avatar_url=str(body_data.get("avatar") or "") or None,
            union_openid=str(body_data.get("union_openid") or "") or None,
            touch=False,
        )
        mapping.update_user_meta(openid, {"official_user": {
            "username": body_data.get("username") or "",
            "avatar": body_data.get("avatar") or "",
            "allow_proactive_msg": body_data.get("allow_proactive_msg"),
            "union_openid": body_data.get("union_openid") or "",
            "ts": time.time(),
        }})
    except Exception as exc:
        emit("chat", f"写回官方用户信息失败：{type(exc).__name__}: {exc}", "WARNING")
    return {"ok": True, "data": body_data, "error": ""}
