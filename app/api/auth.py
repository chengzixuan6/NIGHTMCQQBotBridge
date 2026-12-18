"""管理员认证：首次设密码、登录、退出、改密码。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import __version__
from ..logging_setup import emit
from ..runtime import get_runtime
from ..security import SESSION_COOKIE
from .deps import client_ip, require_auth

router = APIRouter(prefix="/api/auth", tags=["auth"])


class PasswordBody(BaseModel):
    password: str = Field(min_length=1, max_length=200)


class ChangePasswordBody(BaseModel):
    old_password: str = ""
    new_password: str = Field(min_length=6, max_length=128)


def _cookie_ttl() -> int:
    rt = get_runtime()
    return int(rt.config.get("security", "session_ttl_hours", default=72) or 72) * 3600


def _set_session_cookie(response: Response, cookie: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        cookie,
        max_age=_cookie_ttl(),
        httponly=True,
        samesite="lax",
        path="/",
    )


@router.get("/state")
async def auth_state(request: Request):
    rt = get_runtime()
    sid = rt.auth.verify_cookie(request.cookies.get(SESSION_COOKIE))
    return {
        "initialized": rt.auth.initialized,
        "authenticated": bool(sid),
        "csrf_token": rt.auth.csrf_for(sid) if sid else "",
        "version": __version__,
    }


@router.post("/setup")
async def auth_setup(body: PasswordBody, request: Request, response: Response):
    rt = get_runtime()
    if rt.auth.initialized:
        raise HTTPException(status_code=400, detail="管理员密码已设置，请直接登录")
    try:
        rt.auth.set_password(body.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    sid, cookie, csrf = rt.auth.create_session()
    _set_session_cookie(response, cookie)
    emit("auth", f"首次启动：管理员密码已设置（来自 {client_ip(request)}）", "INFO")
    return {"ok": True, "csrf_token": csrf}


@router.post("/login")
async def auth_login(body: PasswordBody, request: Request, response: Response):
    rt = get_runtime()
    ip = client_ip(request)
    if not rt.auth.initialized:
        raise HTTPException(status_code=400, detail="尚未设置管理员密码，请先完成首次设置")
    ok, retry = rt.auth.login_rate_ok(ip)
    if not ok:
        raise HTTPException(status_code=429, detail=f"登录失败次数过多，请 {retry} 秒后再试")
    if not rt.auth.verify_password(body.password):
        rt.auth.record_login_failure(ip)
        emit("auth", f"管理员登录失败（来自 {ip}）", "WARNING")
        raise HTTPException(status_code=401, detail="密码错误")
    rt.auth.clear_login_failures(ip)
    sid, cookie, csrf = rt.auth.create_session()
    _set_session_cookie(response, cookie)
    emit("auth", f"管理员登录成功（来自 {ip}）", "INFO")
    return {"ok": True, "csrf_token": csrf}


@router.post("/logout")
async def auth_logout(request: Request, response: Response):
    rt = get_runtime()
    sid = rt.auth.verify_cookie(request.cookies.get(SESSION_COOKIE))
    rt.auth.destroy_session(sid)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.post("/password")
async def auth_change_password(body: ChangePasswordBody, request: Request, sid: str = Depends(require_auth)):
    rt = get_runtime()
    if not rt.auth.verify_password(body.old_password):
        raise HTTPException(status_code=400, detail="原密码不正确")
    try:
        rt.auth.set_password(body.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    emit("auth", "管理员密码已修改，所有会话已失效，请重新登录", "INFO")
    return {"ok": True, "message": "密码已修改，请重新登录"}
