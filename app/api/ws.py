"""WebUI 实时推送（状态 / 日志 / 通知）的 WebSocket 中心。"""
from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..runtime import get_runtime
from ..security import SESSION_COOKIE

router = APIRouter()


class WebSocketHub:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._send_lock = asyncio.Lock()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def has_clients(self) -> bool:
        return bool(self._clients)

    async def _broadcast_text(self, text: str) -> None:
        async with self._send_lock:
            for ws in list(self._clients):
                try:
                    await ws.send_text(text)
                except Exception:
                    self._clients.discard(ws)

    def emit_from_thread(self, payload: dict) -> None:
        """线程安全/协程安全地广播一条 JSON 消息。"""
        if not self._clients:
            return
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            text = json.dumps(payload, ensure_ascii=False, default=str)
        except Exception:
            return
        try:
            loop.call_soon_threadsafe(lambda: asyncio.create_task(self._broadcast_text(text)))
        except Exception:
            pass

    async def broadcast(self, payload: dict) -> None:
        if not self._clients:
            return
        try:
            text = json.dumps(payload, ensure_ascii=False, default=str)
        except Exception:
            return
        await self._broadcast_text(text)

    def add(self, ws: WebSocket) -> None:
        self._clients.add(ws)

    def remove(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    @property
    def count(self) -> int:
        return len(self._clients)


@router.websocket("/api/ws")
async def ui_ws(ws: WebSocket):
    rt = get_runtime()
    sid = rt.auth.verify_cookie(ws.cookies.get(SESSION_COOKIE))
    if not sid:
        await ws.close(code=4401)
        return
    await ws.accept()
    rt.ws_hub.add(ws)
    try:
        await ws.send_text(json.dumps({"type": "status", "data": rt.bridge.status_snapshot()}, ensure_ascii=False, default=str))
        await ws.send_text(json.dumps({"type": "hello", "data": {"version": rt.bridge.status_snapshot().get("version"), "ws_clients": rt.ws_hub.count}}, ensure_ascii=False))
        while True:
            msg = await ws.receive_text()
            if msg == "ping":
                await ws.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        rt.ws_hub.remove(ws)
