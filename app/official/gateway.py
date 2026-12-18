"""QQ 官方机器人 WebSocket 网关客户端。

流程：GET /gateway 取 wss 地址 → 连接 → 收 op 10 Hello → 发 op 2 Identify
      → READY → 定时 op 1 心跳（服务端回 op 11）；断线用 op 6 Resume，失败重新 Identify。
"""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Awaitable, Callable

import httpx
import websockets
from websockets.exceptions import ConnectionClosed, InvalidStatusCode

from ..config import ConfigStore
from ..logging_setup import emit
from ..util import jdumps
from .auth import OfficialAuth, OfficialAuthError
from .models import compute_intents, explain_error

EventCallback = Callable[[str, dict, int], Awaitable[None]]
StatusCallback = Callable[[bool, str], None]


def _classify_close(exc: ConnectionClosed) -> str:
    code = exc.code if hasattr(exc, "code") else None
    if code == 4004:
        return "网关鉴权失败（token 无效，code=4004）"
    if code == 4003:
        return "网关鉴权失败 / 缺少权限（code=4003）"
    if code == 4002:
        return "网关参数错误（code=4002）"
    return f"网关连接断开（code={code}）"


class OfficialGateway:
    def __init__(self, config: ConfigStore, auth: OfficialAuth, on_event: EventCallback, on_status: StatusCallback):
        self.config = config
        self.auth = auth
        self.on_event = on_event
        self.on_status = on_status
        self._task: asyncio.Task | None = None
        self._running = False
        self._ws = None
        self.connected = False
        self.session_id: str | None = None
        self.seq: int = 0
        self.heartbeat_interval: float = 30.0
        self.last_ack: float = 0.0
        self.last_connected_at: float = 0.0
        self.last_disconnected_at: float = time.time()
        self.last_error: str = ""
        self.gateway_url: str = ""
        self.bot_info: dict = {}
        self.connect_count: int = 0
        self._last_heartbeat_sent: float = 0.0

    # ---- 生命周期 ----
    @property
    def running(self) -> bool:
        return self._running

    async def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._running = True
        self._task = asyncio.create_task(self._run(), name="official-gateway")

    async def stop(self) -> None:
        self._running = False
        task = self._task
        self._task = None
        if task and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        self._ws = None
        self.connected = False

    async def restart(self) -> None:
        await self.stop()
        self.session_id = None
        self.seq = 0
        await self.start()

    # ---- 状态 ----
    def offline_reason(self) -> str:
        official = self.config.section("official")
        if not official.get("app_id") or not official.get("app_secret"):
            return "未配置 AppID / AppSecret"
        if self.last_error:
            return self.last_error
        return "连接已断开" if not self.connected else ""

    def status(self) -> dict:
        official = self.config.section("official")
        return {
            "running": self._running,
            "connected": self.connected,
            "configured": bool(official.get("app_id") and official.get("app_secret")),
            "session_id": self.session_id or "",
            "seq": self.seq,
            "heartbeat_interval": self.heartbeat_interval,
            "last_ack": self.last_ack,
            "last_connected_at": self.last_connected_at,
            "last_error": self.last_error,
            "gateway_url": self.gateway_url,
            "bot": self.bot_info,
            "connect_count": self.connect_count,
        }

    # ---- 主循环 ----
    async def _run(self) -> None:
        while self._running:
            official = self.config.section("official")
            app_id = str(official.get("app_id") or "").strip()
            app_secret = str(official.get("app_secret") or "").strip()
            if not app_id or not app_secret:
                self.last_error = "未配置 AppID / AppSecret"
                self._set_connected(False, self.last_error)
                await asyncio.sleep(2)
                continue
            try:
                await self._connect_once()
            except asyncio.CancelledError:
                raise
            except OfficialAuthError as exc:
                self.last_error = exc.message
                self._set_connected(False, self.last_error)
                emit("official", f"官方网关未连接：{exc.message}", "ERROR")
            except Exception as exc:
                self.last_error = self._describe_exc(exc)
                self._set_connected(False, self.last_error)
                emit("official", f"官方网关异常：{self.last_error}", "ERROR")
            if self._running:
                interval = float(self.config.get("official", "reconnect_interval", default=5) or 5)
                await asyncio.sleep(interval)

    def _describe_exc(self, exc: Exception) -> str:
        if isinstance(exc, ConnectionClosed):
            return _classify_close(exc)
        if isinstance(exc, InvalidStatusCode):
            return f"网关握手失败（HTTP {getattr(exc, 'status_code', '?')}）"
        if isinstance(exc, asyncio.TimeoutError):
            return "网关连接超时"
        return f"网关错误：{type(exc).__name__}: {exc}"

    async def _fetch_gateway_url(self, token: str) -> str:
        base = self.config.resolved_official_base()
        timeout = float(self.config.get("official", "request_timeout", default=15) or 15)
        headers = {"Authorization": f"QQBot {token}"}
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.get(f"{base}/gateway", headers=headers)
        except Exception as exc:
            raise RuntimeError(f"获取网关地址网络错误：{type(exc).__name__}") from exc
        body: Any = {}
        try:
            body = resp.json()
        except Exception:
            body = {}
        if not isinstance(body, dict):
            body = {}
        code = body.get("code")
        if resp.status_code >= 400 or code not in (None, 0, "0"):
            try:
                code_int = int(code or resp.status_code)
            except (TypeError, ValueError):
                code_int = resp.status_code
            if code_int in (100016,):
                self.auth.invalidate()
            raise RuntimeError(explain_error(code_int, str(body.get("message") or "")))
        url = body.get("url") or body.get("gateway") or ""
        if not url:
            raise RuntimeError("获取网关地址失败：响应中没有 url")
        return str(url)

    async def _connect_once(self) -> None:
        token = await self.auth.get_token()
        url = await self._fetch_gateway_url(token)
        self.gateway_url = url
        timeout = float(self.config.get("official", "connect_timeout", default=20) or 20)
        emit("official", "正在连接官方机器人 WebSocket 网关…", "INFO")
        try:
            ws = await asyncio.wait_for(
                websockets.connect(url, open_timeout=timeout, close_timeout=5, ping_interval=None, max_size=2 ** 24),
                timeout=timeout,
            )
        except Exception as exc:
            if "401" in str(exc) or "403" in str(exc):
                self.auth.invalidate()
            raise
        self._ws = ws
        self.session_id = self.session_id if self.session_id else None
        try:
            # 1) 等待 Hello
            hello_raw = await asyncio.wait_for(ws.recv(), timeout=timeout)
            hello = self._decode(hello_raw)
            if hello.get("op") != 10:
                raise RuntimeError(f"网关握手异常：期望 op 10 Hello，实际 op {hello.get('op')}")
            d = hello.get("d") or {}
            interval_ms = d.get("heartbeat_interval") or 30000
            try:
                self.heartbeat_interval = max(5.0, float(interval_ms) / 1000.0)
            except (TypeError, ValueError):
                self.heartbeat_interval = 30.0
            self.last_ack = time.time()
            self.connect_count += 1
            # 2) Identify 或 Resume
            await self._send_identify_or_resume(ws, token)
            self._set_connected(True, "")
            # 3) 心跳任务
            hb_task = asyncio.create_task(self._heartbeat_loop(ws), name="official-heartbeat")
            reason = ""
            try:
                async for raw in ws:
                    await self._handle_frame(raw)
            except ConnectionClosed as exc:
                reason = _classify_close(exc)
                if getattr(exc, "code", None) in (4001, 4002, 4003, 4004, 4009):
                    # 鉴权/参数类关闭：旧会话不可恢复，下次重新 Identify
                    self.session_id = None
                    self.seq = 0
                if getattr(exc, "code", None) == 4004:
                    self.auth.invalidate()
            finally:
                hb_task.cancel()
                try:
                    await hb_task
                except (asyncio.CancelledError, Exception):
                    pass
            if reason:
                self.last_error = reason
                emit("official", f"官方网关连接断开：{reason}", "WARNING")
        finally:
            self._ws = None
            self._set_connected(False, self.last_error or "连接已断开")
            try:
                await ws.close()
            except Exception:
                pass

    def _decode(self, raw: Any) -> dict:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace")
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    async def _send_json(self, ws, payload: dict) -> None:
        await ws.send(json.dumps(payload, ensure_ascii=False))

    async def _send_identify_or_resume(self, ws, token: str) -> None:
        official = self.config.section("official")
        if self.session_id:
            await self._send_json(ws, {
                "op": 6,
                "d": {"token": f"QQBot {token}", "session_id": self.session_id, "seq": self.seq},
            })
            emit("official", "已发送 Resume（恢复会话）", "INFO")
        else:
            await self._send_json(ws, {
                "op": 2,
                "d": {
                    "token": f"QQBot {token}",
                    "intents": compute_intents(official),
                    "shard": [0, 1],
                    "properties": {},
                },
            })
            emit("official", "已发送 Identify（intents=" + str(compute_intents(official)) + "）", "INFO")

    async def _heartbeat_loop(self, ws) -> None:
        official = self.config.section("official")
        ack_timeout = float(official.get("heartbeat_timeout", 60) or 60)
        while True:
            await asyncio.sleep(self.heartbeat_interval)
            try:
                self._last_heartbeat_sent = time.time()
                await self._send_json(ws, {"op": 1, "d": self.seq if self.seq else None})
            except Exception:
                return
            await asyncio.sleep(min(3.0, self.heartbeat_interval / 2))
            if self.last_ack and time.time() - self.last_ack > max(ack_timeout, self.heartbeat_interval * 2):
                emit("official", "官方网关心跳超时，强制重连", "WARNING")
                self.last_error = "网关心跳超时"
                try:
                    await ws.close()
                except Exception:
                    pass
                return

    async def _handle_frame(self, raw: Any) -> None:
        frame = self._decode(raw)
        op = frame.get("op")
        s = frame.get("s")
        if isinstance(s, int) and s > self.seq:
            self.seq = s
        if op == 11:  # Heartbeat ACK
            self.last_ack = time.time()
            return
        if op == 1:  # 服务端要求立即心跳
            ws = self._ws
            if ws is not None:
                await self._send_json(ws, {"op": 1, "d": self.seq if self.seq else None})
            return
        if op == 7:  # 要求重连
            emit("official", "官方网关要求重连（op 7）", "WARNING")
            ws = self._ws
            if ws is not None:
                await ws.close()
            return
        if op == 9:  # 无效会话
            emit("official", "官方网关会话无效（op 9），将重新 Identify", "WARNING")
            self.session_id = None
            self.seq = 0
            ws = self._ws
            if ws is not None:
                await ws.close()
            return
        if op != 0:
            emit("official", f"收到未知网关操作码 op={op}：{jdumps(frame)[:500]}", "WARNING")
            return
        event_type = str(frame.get("t") or "")
        data = frame.get("d") if isinstance(frame.get("d"), dict) else {}
        if event_type == "READY":
            self.session_id = str(data.get("session_id") or "") or None
            user = data.get("user") if isinstance(data.get("user"), dict) else {}
            self.bot_info = {
                "id": str(user.get("id") or ""),
                "username": str(user.get("username") or ""),
                "bot": bool(user.get("bot", True)),
                "session_id": self.session_id or "",
                "shard": data.get("shard"),
            }
            self.last_error = ""
            emit("official", f"官方机器人已就绪：{self.bot_info.get('username') or self.bot_info.get('id') or '未知'}", "INFO")
            return
        if event_type == "RESUMED":
            emit("official", "官方网关会话已恢复（RESUMED）", "INFO")
            return
        try:
            await self.on_event(event_type, data, int(s or 0))
        except Exception as exc:
            emit("official", f"处理官方事件 {event_type} 时出错：{type(exc).__name__}: {exc}", "ERROR", raw=jdumps(data)[:1000])

    def _set_connected(self, connected: bool, reason: str) -> None:
        if connected and not self.connected:
            self.last_connected_at = time.time()
            self.last_error = ""
        if not connected and self.connected:
            self.last_disconnected_at = time.time()
        self.connected = connected
        try:
            self.on_status(connected, reason)
        except Exception:
            pass
