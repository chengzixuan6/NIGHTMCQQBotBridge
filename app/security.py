"""管理员密码、会话 Cookie、CSRF、登录限速。"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time
from pathlib import Path
from typing import Any

import bcrypt

from .config import ConfigStore

SESSION_COOKIE = "qqb_session"


class AuthManager:
    def __init__(self, auth_file: Path, secret_file: Path, config: ConfigStore):
        self.auth_file = Path(auth_file)
        self.secret_file = Path(secret_file)
        self.config = config
        self._lock = threading.RLock()
        self._secret = b""
        self._password_hash: str = ""
        self._sessions: dict[str, float] = {}
        self._login_failures: dict[str, list[float]] = {}
        self._load()

    # ---- 持久化 ----
    def _load(self) -> None:
        self.secret_file.parent.mkdir(parents=True, exist_ok=True)
        if self.secret_file.exists():
            self._secret = self.secret_file.read_bytes().strip()
        if len(self._secret) < 32:
            self._secret = secrets.token_bytes(32)
            self.secret_file.write_bytes(self._secret)
        if self.auth_file.exists():
            try:
                data = json.loads(self.auth_file.read_text(encoding="utf-8"))
                self._password_hash = data.get("password_hash", "")
            except Exception:
                self._password_hash = ""

    def _save_password(self) -> None:
        self.auth_file.parent.mkdir(parents=True, exist_ok=True)
        self.auth_file.write_text(json.dumps({"password_hash": self._password_hash}, ensure_ascii=False, indent=2), encoding="utf-8")

    @property
    def initialized(self) -> bool:
        return bool(self._password_hash)

    # ---- 密码 ----
    def set_password(self, password: str) -> None:
        if not password or len(password) < 6:
            raise ValueError("密码至少 6 位")
        if len(password) > 128:
            raise ValueError("密码过长")
        pw = password.encode("utf-8")[:72]
        hashed = bcrypt.hashpw(pw, bcrypt.gensalt(rounds=12)).decode("ascii")
        with self._lock:
            self._password_hash = hashed
            self._save_password()
            self._sessions.clear()

    def verify_password(self, password: str) -> bool:
        if not self._password_hash:
            return False
        try:
            return bcrypt.checkpw(password.encode("utf-8")[:72], self._password_hash.encode("ascii"))
        except Exception:
            return False

    # ---- 登录限速 ----
    def login_rate_ok(self, ip: str) -> tuple[bool, int]:
        window = int(self.config.get("security", "login_window_seconds", default=60) or 60)
        limit = int(self.config.get("security", "login_max_failures", default=5) or 5)
        now = time.time()
        with self._lock:
            arr = [t for t in self._login_failures.get(ip, []) if now - t < window]
            self._login_failures[ip] = arr
            if len(arr) >= limit:
                retry = max(1, int(window - (now - arr[0])) + 1)
                return False, retry
        return True, 0

    def record_login_failure(self, ip: str) -> None:
        with self._lock:
            self._login_failures.setdefault(ip, []).append(time.time())

    def clear_login_failures(self, ip: str) -> None:
        with self._lock:
            self._login_failures.pop(ip, None)

    # ---- 会话 ----
    def _sign(self, value: str) -> str:
        return hmac.new(self._secret, value.encode("utf-8"), hashlib.sha256).hexdigest()

    def create_session(self) -> tuple[str, str, str]:
        sid = secrets.token_hex(16)
        ttl = int(self.config.get("security", "session_ttl_hours", default=72) or 72) * 3600
        with self._lock:
            now = time.time()
            # 清理过期会话
            for k in [k for k, exp in self._sessions.items() if exp < now]:
                self._sessions.pop(k, None)
            self._sessions[sid] = now + ttl
        cookie = f"{sid}.{self._sign(sid)}"
        return sid, cookie, self.csrf_for(sid)

    def verify_cookie(self, cookie: str | None) -> str | None:
        if not cookie or "." not in cookie:
            return None
        sid, sig = cookie.rsplit(".", 1)
        if not hmac.compare_digest(sig, self._sign(sid)):
            return None
        with self._lock:
            exp = self._sessions.get(sid)
            if not exp or exp < time.time():
                self._sessions.pop(sid, None)
                return None
        return sid

    def destroy_session(self, sid: str | None) -> None:
        if sid:
            with self._lock:
                self._sessions.pop(sid, None)

    def csrf_for(self, sid: str) -> str:
        return hmac.new(self._secret, ("csrf:" + sid).encode("utf-8"), hashlib.sha256).hexdigest()[:40]

    def verify_csrf(self, sid: str | None, token: str | None) -> bool:
        if not sid or not token:
            return False
        return hmac.compare_digest(self.csrf_for(sid), token)

    def session_count(self) -> int:
        now = time.time()
        with self._lock:
            return sum(1 for exp in self._sessions.values() if exp > now)
