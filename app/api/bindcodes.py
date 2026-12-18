"""绑定码管理 API。"""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException, Query

from ..runtime import get_runtime
from ..util import safe_int
from .deps import require_auth

router = APIRouter(prefix="/api/bindcodes", tags=["bindcodes"])


@router.get("")
async def list_bindcodes(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200), status: str = "", sid: str = Depends(require_auth)):
    rt = get_runtime()
    total, items = rt.bridge.bindcodes.list(page, page_size, status)
    return {"total": total, "items": items, "page": page, "page_size": page_size}


@router.post("/revoke")
async def revoke_bindcode(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    code_id = safe_int(body.get("id"))
    if code_id is None:
        raise HTTPException(400, "缺少 id")
    if not rt.bridge.bindcodes.revoke(code_id):
        raise HTTPException(404, "绑定码不存在")
    return {"ok": True}


@router.post("/create")
async def create_bindcode(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    kind = str(body.get("kind") or "group")
    openid = str(body.get("openid") or "").strip()
    if kind not in ("group", "user") or not openid:
        raise HTTPException(400, "参数错误：需要 kind(group/user) 与 openid")
    bc = rt.bridge.bindcodes.create(kind, openid, str(body.get("openid_type") or "unknown"), str(body.get("group_openid") or ""))
    return {"ok": True, "item": bc}
