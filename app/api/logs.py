"""日志查询与导出（内存环，实时尾随走 /api/ws）。"""
from __future__ import annotations

import time
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from ..logging_setup import clear_ring, query_logs
from .deps import require_auth

router = APIRouter(prefix="/api/logs", tags=["logs"])


@router.get("")
async def get_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    q: str = "",
    level: str = "",
    category: str = "",
    sid: str = Depends(require_auth),
):
    total, items = query_logs(page, page_size, q, level, category)
    return {"total": total, "items": items, "page": page, "page_size": page_size}


@router.get("/export")
async def export_logs(q: str = "", level: str = "", category: str = "", limit: int = Query(5000, ge=1, le=20000), sid: str = Depends(require_auth)):
    total, items = query_logs(1, limit, q, level, category)
    lines = []
    for e in reversed(items):
        t = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(e.get("ts") or 0))
        lines.append(f"{t} [{e.get('level')}] [{e.get('category')}] {e.get('message')}")
    data = "\ufeff" + "\n".join(lines) + "\n"
    filename = f"qqbridge_logs_{time.strftime('%Y%m%d_%H%M%S')}.txt"
    return Response(
        content=data.encode("utf-8"), media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


@router.post("/clear")
async def clear_logs(sid: str = Depends(require_auth)):
    clear_ring()
    return {"ok": True}
