"""测试工具 API：测试发送、官方资料查询、野机动作查询、伪造事件注入、掉线提示测试。"""
from __future__ import annotations

import time

from fastapi import APIRouter, Body, Depends, HTTPException

from ..bridge.offline_notice import NoticeTarget
from ..runtime import get_runtime
from ..util import safe_int
from .deps import require_auth

router = APIRouter(prefix="/api/test", tags=["test"])

ALLOWED_UPLINK_ACTIONS = {
    "get_login_info", "get_status", "get_group_list", "get_group_member_list", "get_group_member_info",
    "get_friend_list", "get_stranger_info", "get_msg",
}


@router.post("/send")
async def test_send(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    dl = rt.config.section("downlink")
    if bool(dl.get("readonly", True)) or not bool(dl.get("allow_downstream_send", False)):
        raise HTTPException(403, "当前为只读模式 / 未开启「允许下游发送消息」，无法测试发送。请先在「OneBot 下联」页打开对应开关。")
    text = str(body.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "测试文本不能为空")
    is_group = bool(body.get("is_group", True))
    segments = [{"type": "text", "data": {"text": text}}]
    if is_group:
        gid = safe_int(body.get("group_id"))
        if gid is None:
            raise HTTPException(400, "缺少 group_id")
        res = await rt.bridge.outbound_send_group(gid, segments)
    else:
        uid = safe_int(body.get("user_id"))
        if uid is None:
            raise HTTPException(400, "缺少 user_id")
        res = await rt.bridge.outbound_send_private(uid, segments)
    return {"ok": bool(res.get("ok")), "result": res}


@router.post("/official/query")
async def test_official_query(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    bridge = rt.bridge
    kind = str(body.get("kind") or "group_info")
    openid = str(body.get("openid") or "").strip()
    if kind == "me":
        ok, data, err = await bridge.sender.get_me()
    elif kind == "group_info":
        if not openid:
            raise HTTPException(400, "缺少 openid（group_openid）")
        ok, data, err = await bridge.sender.get_group_info(openid)
    elif kind == "bot_state":
        if not openid:
            raise HTTPException(400, "缺少 openid（group_openid）")
        ok, data, err = await bridge.sender.get_group_bot_state(openid)
    elif kind == "user_info":
        if not openid:
            raise HTTPException(400, "缺少 openid（user_openid）")
        ok, data, err = await bridge.sender.get_user_info(openid)
    elif kind == "announces":
        if not openid:
            raise HTTPException(400, "缺少 openid（group_openid）")
        ok, data, err = await bridge.sender.get_group_announces(openid)
    else:
        raise HTTPException(400, f"不支持的查询类型：{kind}")
    refreshed = None
    if ok and kind in ("group_info", "bot_state") and openid and body.get("apply", True):
        try:
            refreshed = await bridge.fetch_official_group_meta(openid)
        except Exception as exc:
            refreshed = {"error": f"{type(exc).__name__}: {exc}"}
    return {"ok": ok, "kind": kind, "data": data if ok else None, "error": err, "group": refreshed}


@router.post("/uplink")
async def test_uplink(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    action = str(body.get("action") or "get_login_info")
    if action not in ALLOWED_UPLINK_ACTIONS:
        raise HTTPException(400, f"测试工具仅允许查询类野机动作，已拒绝：{action}")
    params = body.get("params") if isinstance(body.get("params"), dict) else {}
    ok, data, err = await rt.bridge.uplink.call_action_safe(action, params, timeout=20)
    return {"ok": ok, "action": action, "data": data, "error": err}


@router.post("/pull_directory")
async def test_pull_directory(body: dict = Body(default={}), sid: str = Depends(require_auth)):
    rt = get_runtime()
    try:
        summary = await rt.bridge.uplink.pull_directory()
        res = await rt.bridge.scan_mappings(pull=False)
        return {"ok": True, "summary": summary, "match": {k: res.get("match", {}).get(k) for k in ("groups_proposed", "users_proposed")}}
    except Exception as exc:
        raise HTTPException(400, f"拉取失败：{exc}")


@router.post("/inject_event")
async def test_inject_event(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    if not bool(rt.config.get("dev", "enable_fake_event_injection", default=False)):
        raise HTTPException(403, "伪造事件注入未开启。请在「配置/诊断」或 config.json 中将 dev.enable_fake_event_injection 设为 true 后再试。")
    source = str(body.get("source") or "onebot")
    if source == "official":
        event_type = str(body.get("event_type") or "")
        data = body.get("data") if isinstance(body.get("data"), dict) else {}
        if not event_type:
            raise HTTPException(400, "缺少 event_type")
        await rt.bridge._on_official_event(event_type, data, 0)
        return {"ok": True, "message": f"已注入官方事件 {event_type}"}
    if source == "onebot":
        payload = body.get("payload") if isinstance(body.get("payload"), dict) else body.get("event")
        if not isinstance(payload, dict):
            raise HTTPException(400, "缺少 payload（OneBot 事件 JSON 对象）")
        await rt.bridge._on_onebot_event(payload, None)
        return {"ok": True, "message": f"已注入 OneBot 事件 {payload.get('post_type')}"}
    raise HTTPException(400, "source 必须为 official 或 onebot")


@router.post("/offline_notice")
async def test_offline_notice(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    scenario = str(body.get("scenario") or "official_down")
    if scenario not in ("official_down", "onebot_down", "both_down"):
        raise HTTPException(400, "scenario 必须为 official_down / onebot_down / both_down")
    is_group = bool(body.get("is_group", True))
    target = NoticeTarget(
        is_group=is_group,
        group_openid=(str(body.get("group_openid")) if body.get("group_openid") else None),
        user_openid=str(body.get("user_openid") or ""),
        msg_id=(str(body.get("msg_id")) if body.get("msg_id") else None),
        real_group_id=safe_int(body.get("real_group_id")),
        real_user_id=safe_int(body.get("real_user_id")),
    )
    if is_group and target.group_openid and not target.real_group_id:
        gm = rt.bridge.mapping.get_group(target.group_openid)
        if gm and gm.get("status") == "confirmed":
            target.real_group_id = int(gm["group_id"])
    text_override = str(body.get("text")) if body.get("text") else None
    res = await rt.bridge.notice.handle(target, test=True, force_scenario=scenario, text_override=text_override)
    return {"ok": True, "result": res}
