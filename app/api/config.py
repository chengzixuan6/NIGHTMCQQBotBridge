"""配置读写 API（密钥掩码显示，掩码值提交时保持不变）。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException

from ..logging_setup import emit
from ..runtime import get_runtime
from .deps import require_auth

router = APIRouter(prefix="/api/config", tags=["config"])


@router.get("")
async def get_config(sid: str = Depends(require_auth)):
    rt = get_runtime()
    return {"config": rt.config.masked()}


@router.put("")
async def put_config(body: Any = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    patch = body.get("patch") if isinstance(body, dict) and "patch" in body else body
    if not isinstance(patch, dict):
        raise HTTPException(status_code=400, detail="请求体必须是配置对象或 {patch: {...}}")
    old = rt.config.data()
    try:
        rt.config.update(patch)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"配置校验失败：{exc}")
    new = rt.config.data()
    emit("config", "配置已通过 WebUI 更新：" + "、".join(k for k in patch.keys()), "INFO")
    applied = await rt.bridge.apply_config(old, new)
    rt.ws_hub.emit_from_thread({"type": "config_changed"})
    return {"config": rt.config.masked(), "applied": applied}
