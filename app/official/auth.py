"""QQ 官方机器人 access_token 管理。"""
from __future__ import annotations

import asyncio
import time

import httpx

from ..config import ConfigStore
from ..logging_setup import emit
from .models import explain_error


class OfficialAuthError(Exception):
    def __init__(self, message: str, code: int = 0):
        super().__init__(message)
        self.message = message
        self.code = code


class OfficialAuth:
    def __init__(self, config: ConfigStore):
        self.config = config
        self._token: str = ""
        self._expires_at: float = 0.0
        self._lock = asyncio.Lock()
        self.last_error: str = ""
        self.last_code: int = 0

    @property
    def token_valid(self) -> bool:
        ahead = int(self.config.get("official", "token_refresh_ahead", default=60) or 60)
        return bool(self._token) and time.time() < self._expires_at - ahead

    @property
    def expires_in(self) -> int:
        return max(0, int(self._expires_at - time.time())) if self._token else 0

    def invalidate(self) -> None:
        self._token = ""
        self._expires_at = 0.0

    def status(self) -> dict:
        return {
            "has_token": bool(self._token) and self._expires_at > time.time(),
            "expires_in": self.expires_in,
            "error": self.last_error,
        }

    async def get_token(self, force: bool = False) -> str:
        if not force and self.token_valid:
            return self._token
        async with self._lock:
            if not force and self.token_valid:
                return self._token
            await self._refresh_locked()
            return self._token

    async def refresh(self) -> str:
        async with self._lock:
            await self._refresh_locked()
            return self._token

    async def _refresh_locked(self) -> None:
        official = self.config.section("official")
        app_id = str(official.get("app_id") or "").strip()
        app_secret = str(official.get("app_secret") or "").strip()
        if not app_id or not app_secret:
            self.last_error = "未配置 AppID / AppSecret"
            self.last_code = 0
            raise OfficialAuthError(self.last_error)
        base = self.config.resolved_official_base()
        timeout = float(official.get("request_timeout", 15) or 15)
        url = f"{base}/app/getAppAccessToken"
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(url, json={"appId": app_id, "clientSecret": app_secret})
        except Exception as exc:
            self.last_error = f"获取 token 网络错误：{type(exc).__name__}"
            raise OfficialAuthError(self.last_error) from exc
        # 响应体可能 HTTP 200 但 code 非 0
        try:
            body = resp.json()
        except Exception:
            body = {}
        if not isinstance(body, dict):
            body = {}
        code = body.get("code")
        if code not in (None, 0, "0"):
            try:
                code_int = int(code)
            except (TypeError, ValueError):
                code_int = -1
            self.last_code = code_int
            self.last_error = explain_error(code_int, str(body.get("message") or ""))
            emit("official", f"获取 access_token 失败：{self.last_error}", "ERROR")
            raise OfficialAuthError(self.last_error, code_int)
        token = body.get("access_token") or body.get("accessToken") or ""
        if not token:
            self.last_error = f"获取 access_token 失败：响应缺少 access_token（HTTP {resp.status_code}）"
            emit("official", self.last_error, "ERROR")
            raise OfficialAuthError(self.last_error)
        try:
            expires_in = int(body.get("expires_in") or body.get("expiresIn") or 7200)
        except (TypeError, ValueError):
            expires_in = 7200
        self._token = str(token)
        self._expires_at = time.time() + expires_in
        self.last_error = ""
        self.last_code = 0
        emit("official", f"已获取官方 access_token，有效期 {expires_in} 秒", "INFO")
