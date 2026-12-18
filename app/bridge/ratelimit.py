"""滑动窗口限流器（自动回复频率限制、提示冷却等）。"""
from __future__ import annotations

import time
from collections import deque


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}

    def allow(self, key: str, limit: int, window: float = 60.0) -> bool:
        """limit <= 0 表示不限制。"""
        if limit <= 0:
            return True
        now = time.monotonic()
        dq = self._hits.setdefault(key, deque())
        while dq and now - dq[0] > window:
            dq.popleft()
        if len(dq) >= limit:
            return False
        dq.append(now)
        return True

    def count(self, key: str, window: float = 60.0) -> int:
        now = time.monotonic()
        dq = self._hits.get(key)
        if not dq:
            return 0
        while dq and now - dq[0] > window:
            dq.popleft()
        return len(dq)

    def clear(self, key: str | None = None) -> None:
        if key is None:
            self._hits.clear()
        else:
            self._hits.pop(key, None)


class Cooldown:
    """按 key 的冷却计时。"""

    def __init__(self) -> None:
        self._last: dict[str, float] = {}

    def ready(self, key: str, cooldown_seconds: float) -> bool:
        if cooldown_seconds <= 0:
            return True
        now = time.monotonic()
        last = self._last.get(key)
        if last is not None and now - last < cooldown_seconds:
            return False
        return True

    def mark(self, key: str) -> None:
        self._last[key] = time.monotonic()

    def remaining(self, key: str, cooldown_seconds: float) -> float:
        last = self._last.get(key)
        if last is None:
            return 0.0
        return max(0.0, cooldown_seconds - (time.monotonic() - last))

    def clear(self) -> None:
        self._last.clear()
