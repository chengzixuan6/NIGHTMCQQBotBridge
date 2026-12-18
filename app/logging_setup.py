"""结构化日志：轮转文件 + 内存环 + 实时订阅 + 脱敏。"""
from __future__ import annotations

import asyncio
import logging
import re
import threading
import time
from collections import deque
from logging.handlers import RotatingFileHandler
from typing import Any, Callable

from .paths import LOG_FILE, ensure_dirs

RING: deque[dict] = deque(maxlen=3000)
_ring_lock = threading.Lock()
_listeners: list[Callable[[dict], None]] = []
_secret_values: list[str] = []
_configured = False

_SECRET_KEY_RE = re.compile(
    r'(?i)(access[_-]?token|authorization|app[_-]?secret|appsecret|client[_-]?secret|password|token|secret)'
    r'(["\']?\s*[:=]\s*["\']?)([^\s"\'&,}]+)'
)
_BEARER_RE = re.compile(r"(?i)(bearer\s+)([A-Za-z0-9._\-+/=]{6,})")
_QQBOT_RE = re.compile(r"(?i)(QQBot\s+)([A-Za-z0-9._\-+/=]{6,})")


def set_secret_values(values: list[str]) -> None:
    global _secret_values
    _secret_values = [v for v in values if v and len(v) >= 3]


def redact(text: str) -> str:
    if not text:
        return text
    text = str(text)
    for s in _secret_values:
        if s in text:
            text = text.replace(s, "***")
    text = _BEARER_RE.sub(r"\1***", text)
    text = _QQBOT_RE.sub(r"\1***", text)
    text = _SECRET_KEY_RE.sub(r"\1\2***", text)
    return text


class _RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
            record.msg = redact(msg)
            record.args = ()
        except Exception:
            pass
        return True


def setup_logging(level: str = "INFO") -> None:
    global _configured
    ensure_dirs()
    if _configured:
        logging.getLogger("qqbridge").setLevel(getattr(logging, level.upper(), logging.INFO))
        return
    logger = logging.getLogger("qqbridge")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.propagate = False
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")
    fh = RotatingFileHandler(LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt)
    fh.addFilter(_RedactFilter())
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    sh.addFilter(_RedactFilter())
    logger.addHandler(fh)
    logger.addHandler(sh)
    # 降低第三方库噪音
    for name in ("httpx", "httpcore", "websockets", "asyncio", "uvicorn.access"):
        logging.getLogger(name).setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    _configured = True


def set_log_level(level: str) -> None:
    logging.getLogger("qqbridge").setLevel(getattr(logging, level.upper(), logging.INFO))


def add_log_listener(cb: Callable[[dict], None]) -> None:
    if cb not in _listeners:
        _listeners.append(cb)


def remove_log_listener(cb: Callable[[dict], None]) -> None:
    if cb in _listeners:
        _listeners.remove(cb)


def emit(category: str, message: str, level: str = "INFO", **extra: Any) -> dict:
    """记录一条结构化日志，进入文件与内存环，并通知实时订阅者。"""
    level = level.upper()
    message = redact(message)
    entry: dict[str, Any] = {"ts": time.time(), "level": level, "category": category, "message": message}
    for k, v in extra.items():
        if v is not None:
            entry[k] = v
    with _ring_lock:
        RING.append(entry)
    logger = logging.getLogger(f"qqbridge.{category}")
    log_level = getattr(logging, level, logging.INFO)
    if logger.isEnabledFor(log_level):
        logger.log(log_level, "%s", message)
    for cb in list(_listeners):
        try:
            cb(entry)
        except Exception:
            pass
    return entry


def get_ring() -> list[dict]:
    with _ring_lock:
        return list(RING)


def clear_ring() -> None:
    with _ring_lock:
        RING.clear()


def query_logs(
    page: int = 1,
    page_size: int = 50,
    q: str = "",
    level: str = "",
    category: str = "",
) -> tuple[int, list[dict]]:
    entries = get_ring()
    if q:
        ql = q.lower()
        entries = [e for e in entries if ql in str(e.get("message", "")).lower() or ql in str(e.get("category", "")).lower()]
    if level:
        levels = {x.strip().upper() for x in level.split(",") if x.strip()}
        entries = [e for e in entries if e.get("level") in levels]
    if category:
        cats = {x.strip() for x in category.split(",") if x.strip()}
        entries = [e for e in entries if any(str(e.get("category", "")).startswith(c) for c in cats)]
    total = len(entries)
    entries = list(reversed(entries))
    start = max(0, (page - 1) * page_size)
    return total, entries[start:start + page_size]
