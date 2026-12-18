"""去重指纹、去重引擎（支持消息两端到达判定）与回环防护。"""
from __future__ import annotations

import asyncio
import hashlib
import time
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from ..logging_setup import emit
from ..util import normalize_text


def make_fingerprint(group_key: str, user_key: str, text_norm: str) -> str:
    """统一群号 + 统一发送者 ID + 规范化文本 → 指纹。"""
    raw = f"{group_key}|{user_key}|{text_norm}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def make_text_fingerprint(text_norm: str) -> str:
    return hashlib.sha1(text_norm.encode("utf-8")).hexdigest()


@dataclass
class DedupEntry:
    ts: float
    source: str
    pushed: bool = False
    preferred_seen: bool = False
    dropped: int = 0
    pending_task: asyncio.Task | None = None


class DedupeEngine:
    def __init__(self) -> None:
        self.entries: dict[str, DedupEntry] = {}

    def cleanup(self, max_age: float = 120.0) -> None:
        now = time.monotonic()
        for k in [k for k, v in self.entries.items() if now - v.ts > max_age]:
            self.entries.pop(k, None)

    def clear(self) -> None:
        for ent in self.entries.values():
            if ent.pending_task and not ent.pending_task.done():
                ent.pending_task.cancel()
        self.entries.clear()

    async def submit(
        self,
        key: str,
        source: str,
        window: float,
        preference: str,
        push: Callable[[], Awaitable[None]],
    ) -> str:
        """提交一条待推送事件。返回 pushed / pushed_preferred / held / dedup。"""
        now = time.monotonic()
        if len(self.entries) > 5000:
            self.cleanup()
        ent = self.entries.get(key)
        pref_source = {"prefer_onebot": "onebot", "prefer_official": "official"}.get(preference)

        if ent is not None and now - ent.ts <= window and window > 0:
            ent.dropped += 1
            if pref_source and source == pref_source and not ent.pushed and not ent.preferred_seen:
                ent.preferred_seen = True
                if ent.pending_task and not ent.pending_task.done():
                    ent.pending_task.cancel()
                ent.pushed = True
                await push()
                emit(
                    "dedupe",
                    f"同一消息两端到达，按优先级采用 {source}（丢弃先到的 {ent.source}）",
                    "INFO",
                    fingerprint=key[:10],
                )
                return "pushed_preferred"
            emit(
                "dedupe",
                f"去重命中：窗口 {window}s 内重复消息（本次 {source}，先到 {ent.source}），已丢弃",
                "INFO",
                fingerprint=key[:10],
            )
            return "dedup"

        entry = DedupEntry(ts=now, source=source)
        self.entries[key] = entry
        if not pref_source or source == pref_source:
            entry.pushed = True
            entry.preferred_seen = True
            await push()
            return "pushed"

        # 非优先来源先到：等待窗口，看优先来源是否到达
        async def delayed() -> None:
            try:
                await asyncio.sleep(window)
            except asyncio.CancelledError:
                return
            if entry.pushed:
                return
            entry.pushed = True
            try:
                await push()
            except Exception as exc:
                emit("dedupe", f"延迟推送失败：{type(exc).__name__}: {exc}", "ERROR")

        entry.pending_task = asyncio.create_task(delayed())
        return "held"


class EchoGuard:
    """服务自己发出的消息的短时回环指纹保护。"""

    def __init__(self) -> None:
        self._items: dict[tuple[str, str], float] = {}

    def record(self, scopes: list[str], text: str, window: float = 10.0) -> None:
        if window <= 0:
            return
        norm = normalize_text(text)
        if not norm:
            return
        fp = make_text_fingerprint(norm)
        exp = time.monotonic() + window
        for scope in scopes:
            if scope:
                self._items[(scope, fp)] = exp

    def hit(self, scopes: list[str], text: str) -> bool:
        norm = normalize_text(text)
        if not norm:
            return False
        fp = make_text_fingerprint(norm)
        now = time.monotonic()
        if len(self._items) > 2000:
            self.cleanup()
        hit = False
        for scope in scopes:
            if not scope:
                continue
            exp = self._items.get((scope, fp))
            if exp is not None and exp >= now:
                hit = True
            elif exp is not None:
                self._items.pop((scope, fp), None)
        return hit

    def cleanup(self) -> None:
        now = time.monotonic()
        for k in [k for k, exp in self._items.items() if exp < now]:
            self._items.pop(k, None)
