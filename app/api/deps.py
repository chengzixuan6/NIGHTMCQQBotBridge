"""API 通用依赖：鉴权、CSRF、客户端 IP。"""
from __future__ import annotations

from fastapi import HTTPException, Request

from ..runtime import get_runtime
from ..security import SESSION_COOKIE


def client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def require_auth(request: Request) -> str:
    rt = get_runtime()
    sid = rt.auth.verify_cookie(request.cookies.get(SESSION_COOKIE))
    if not sid:
        raise HTTPException(status_code=401, detail="未登录或会话已过期")
    if request.method.upper() not in ("GET", "HEAD", "OPTIONS"):
        token = request.headers.get("x-csrf-token") or ""
        if not rt.auth.verify_csrf(sid, token):
            raise HTTPException(status_code=403, detail="CSRF 校验失败，请刷新页面后重试")
    return sid
