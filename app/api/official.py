"""官方机器人连接控制 API（连接 / 断开 / 刷新 token / 自身信息）。"""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException

from ..logging_setup import emit
from ..official import endpoints as official_endpoints
from ..official.auth import OfficialAuthError
from ..runtime import get_runtime
from .deps import require_auth

router = APIRouter(prefix="/api/official", tags=["official"])


@router.post("/connect")
async def official_connect(sid: str = Depends(require_auth)):
    rt = get_runtime()
    bridge = rt.bridge
    o = rt.config.section("official")
    if not (o.get("app_id") and o.get("app_secret")):
        raise HTTPException(400, "请先在「官方机器人」页面填写并保存 AppID / AppSecret")
    bridge.gateway.last_error = ""
    bridge.gateway.session_id = None
    bridge.gateway.seq = 0
    await bridge.gateway.restart()
    emit("official", "管理员手动触发：连接官方机器人网关", "INFO")
    return {"ok": True, "message": "已发起连接，请稍候查看状态"}


@router.post("/disconnect")
async def official_disconnect(sid: str = Depends(require_auth)):
    rt = get_runtime()
    await rt.bridge.gateway.stop()
    emit("official", "管理员手动触发：断开官方机器人网关", "INFO")
    return {"ok": True, "message": "已断开官方机器人网关"}


@router.post("/refresh_token")
async def official_refresh_token(sid: str = Depends(require_auth)):
    rt = get_runtime()
    try:
        await rt.bridge.official_auth.refresh()
    except OfficialAuthError as exc:
        raise HTTPException(400, exc.message)
    return {"ok": True, "token_status": rt.bridge.official_auth.status()}


@router.post("/me")
async def official_me(sid: str = Depends(require_auth)):
    rt = get_runtime()
    ok, data, err = await rt.bridge.sender.get_me()
    if ok and isinstance(data, dict):
        gb = rt.bridge.gateway.bot_info or {}
        gb["me"] = data
        rt.bridge.gateway.bot_info = gb
    return {"ok": ok, "data": data if ok else None, "error": err}


# ================================================================== 官方 API 接口目录 / 通用调用
@router.get("/endpoints")
async def official_endpoints_list(sid: str = Depends(require_auth)):
    """返回已适配的全部 QQ 官方 OpenAPI 接口（供「官方 API 工具箱」选择调用）。"""
    return {"items": official_endpoints.get_catalog()}


@router.post("/call")
async def official_call(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    endpoint_id = str((body or {}).get("endpoint_id") or "")
    values = (body or {}).get("values") or {}
    if not endpoint_id:
        raise HTTPException(400, "缺少 endpoint_id")
    res = await official_endpoints.call_endpoint(rt.bridge.sender, endpoint_id, values if isinstance(values, dict) else {})
    emit(
        "official",
        f"官方 API 调用 {endpoint_id}（{res.get('method')} {res.get('path')}）→ "
        + ("成功" if res.get("ok") else f"失败：{res.get('error')}"),
        "INFO" if res.get("ok") else "WARNING",
    )
    return res


@router.post("/share_link")
async def official_share_link(body: dict = Body(default={}), sid: str = Depends(require_auth)):
    rt = get_runtime()
    ok, data, err = await rt.bridge.sender.generate_url_link(str((body or {}).get("callback_data") or "") or None)
    if not ok:
        raise HTTPException(400, err or "生成分享链接失败")
    url = ""
    if isinstance(data, dict):
        d = data.get("data") if isinstance(data.get("data"), dict) else data
        url = str(d.get("url") or "")
    return {"ok": True, "url": url, "data": data}
