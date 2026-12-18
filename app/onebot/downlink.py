"""下联：对外 OneBot v11 正向 WebSocket 服务、可选 HTTP API、反向 WS 与 HTTP POST 上报。"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
from http import HTTPStatus
from typing import Any, Awaitable, Callable
from urllib.parse import parse_qs, urlparse

import httpx
import uvicorn
import websockets
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from websockets.exceptions import ConnectionClosed
from websockets.legacy.client import connect
from websockets.legacy.server import serve

from ..config import ConfigStore
from ..logging_setup import emit
from ..util import safe_int
from .events import build_heartbeat_event, build_lifecycle_event
from .uplink_client import _headers_dict, build_ws_url

ActionHandler = Callable[[str, dict, dict], Awaitable[dict]]
SelfIdProvider = Callable[[], int]


class DownlinkHub:
    def __init__(self, config: ConfigStore, action_handler: ActionHandler, self_id_provider: SelfIdProvider):
        self.config = config
        self.action_handler = action_handler
        self.self_id_provider = self_id_provider
        self._ws_clients: dict[int, dict] = {}
        self._client_seq = 0
        self._reverse: dict[str, dict] = {}
        self._tasks: list[asyncio.Task] = []
        self._server = None
        self._http_server: uvicorn.Server | None = None
        self._http_task: asyncio.Task | None = None
        self._running = False
        self._http_port_active: int | None = None

    # ---- 生命周期 ----
    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        cfg = self.config.section("downlink")
        await self._start_ws(cfg)
        if cfg.get("http_enabled"):
            await self._start_http(cfg)
        for url in cfg.get("reverse_targets") or []:
            self._tasks.append(asyncio.create_task(self._reverse_loop(str(url)), name=f"downlink-reverse-{url}"))
        self._tasks.append(asyncio.create_task(self._heartbeat_loop(), name="downlink-heartbeat"))
        emit("downlink", f"OneBot 下联已启动，正向 WS 监听 ws://{cfg.get('ws_host')}:{cfg.get('ws_port')}{cfg.get('ws_path')}", "INFO")

    async def stop(self) -> None:
        self._running = False
        for t in self._tasks:
            if not t.done():
                t.cancel()
        for t in self._tasks:
            try:
                await t
            except (asyncio.CancelledError, Exception):
                pass
        self._tasks = []
        for c in list(self._ws_clients.values()):
            try:
                await c["ws"].close()
            except Exception:
                pass
        self._ws_clients.clear()
        for rc in list(self._reverse.values()):
            try:
                await rc["ws"].close()
            except Exception:
                pass
        self._reverse.clear()
        if self._server is not None:
            self._server.close()
            try:
                await self._server.wait_closed()
            except Exception:
                pass
            self._server = None
        if self._http_server is not None:
            self._http_server.should_exit = True
            if self._http_task:
                try:
                    await asyncio.wait_for(self._http_task, timeout=5)
                except Exception:
                    self._http_task.cancel()
            self._http_server = None
            self._http_task = None

    async def restart(self) -> None:
        await self.stop()
        await self.start()

    # ---- 正向 WS ----
    async def _start_ws(self, cfg: dict) -> None:
        host = str(cfg.get("ws_host") or "127.0.0.1")
        port = int(cfg.get("ws_port") or 5702)
        path_cfg = str(cfg.get("ws_path") or "/")
        token = str(cfg.get("access_token") or "")

        def _path_ok(req_path: str) -> bool:
            a = (path_cfg or "/").rstrip("/") or "/"
            b = (req_path or "/").rstrip("/") or "/"
            return a == b or (a == "/" and b == "")

        def process_request(path: str, request_headers: Any):
            parsed = urlparse(path)
            if not _path_ok(parsed.path):
                return (HTTPStatus.NOT_FOUND, [], b"not found")
            if token:
                hdrs = _headers_dict(request_headers)
                auth = hdrs.get("authorization", "")
                q = parse_qs(parsed.query).get("access_token", [""])[0]
                ok = auth in (f"Bearer {token}", f"Token {token}", token) or q == token
                if not ok:
                    return (HTTPStatus.UNAUTHORIZED, [], b"unauthorized")
            return None

        async def handler(ws, path=None):
            headers = _headers_dict(getattr(ws, "request_headers", {}) or {})
            peer = getattr(ws, "remote_address", None)
            addr = f"{peer[0]}:{peer[1]}" if peer else "unknown"
            self._client_seq += 1
            cid = self._client_seq
            client = {
                "id": cid,
                "ws": ws,
                "address": addr,
                "connected_at": time.time(),
                "role": headers.get("x-client-role", "Universal"),
                "self_id": safe_int(headers.get("x-self-id"), 0) or 0,
                "lock": asyncio.Lock(),
                "closed": False,
            }
            self._ws_clients[cid] = client
            emit("downlink", f"下游客户端已连接：{addr}（共 {len(self._ws_clients)} 个）", "INFO")
            try:
                await self._send_text(client, json.dumps(build_lifecycle_event(self.self_id_provider(), "connect"), ensure_ascii=False))
                async for raw in ws:
                    if isinstance(raw, bytes):
                        raw = raw.decode("utf-8", errors="replace")
                    try:
                        req = json.loads(raw)
                    except Exception:
                        continue
                    if not isinstance(req, dict):
                        continue
                    action = str(req.get("action") or "")
                    params = req.get("params") if isinstance(req.get("params"), dict) else {}
                    echo = req.get("echo")
                    resp = await self.action_handler(action, params, {"source": "ws", "address": addr, "id": cid, "role": client["role"]})
                    if echo is not None:
                        resp = dict(resp)
                        resp["echo"] = echo
                    await self._send_text(client, json.dumps(resp, ensure_ascii=False, default=str))
            except ConnectionClosed:
                pass
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                emit("downlink", f"下游客户端 {addr} 处理异常：{type(exc).__name__}: {exc}", "WARNING")
            finally:
                client["closed"] = True
                self._ws_clients.pop(cid, None)
                emit("downlink", f"下游客户端已断开：{addr}（剩余 {len(self._ws_clients)} 个）", "INFO")

        try:
            self._server = await serve(handler, host, port, process_request=process_request, ping_interval=20, ping_timeout=20, max_size=2 ** 26)
        except Exception as exc:
            emit("downlink", f"下联 WS 监听失败 ws://{host}:{port}: {exc}", "ERROR")

    async def _send_text(self, client: dict, text: str) -> None:
        try:
            async with client.get("lock") or _null_lock():
                await client["ws"].send(text)
        except Exception:
            client["closed"] = True

    async def _heartbeat_loop(self) -> None:
        while self._running:
            cfg = self.config.section("downlink")
            interval = max(5, int(cfg.get("heartbeat_interval") or 30))
            await asyncio.sleep(interval)
            if not self._running:
                return
            try:
                evt = json.dumps(build_heartbeat_event(self.self_id_provider(), interval), ensure_ascii=False)
            except Exception:
                continue
            for client in list(self._ws_clients.values()):
                if client.get("closed"):
                    self._ws_clients.pop(client["id"], None)
                    continue
                await self._send_text(client, evt)

    # ---- HTTP API ----
    async def _start_http(self, cfg: dict) -> None:
        host = str(cfg.get("http_host") or "127.0.0.1")
        port = int(cfg.get("http_port") or 5703)
        token = str(cfg.get("access_token") or "")
        app = FastAPI(title="NIGHTMCQQBotBridge OneBot HTTP API", docs_url=None, redoc_url=None, openapi_url=None)

        def _auth(request: Request) -> bool:
            if not token:
                return True
            auth = request.headers.get("authorization", "")
            q = request.query_params.get("access_token", "")
            return auth in (f"Bearer {token}", f"Token {token}", token) or q == token

        @app.api_route("/{action:path}", methods=["POST", "GET"])
        async def any_action(action: str, request: Request):
            if not _auth(request):
                return JSONResponse({"status": "failed", "retcode": 1401, "data": None, "message": "access_token 无效", "wording": "access_token 无效"}, status_code=401)
            params: dict = {}
            if request.method == "POST":
                try:
                    body = await request.json()
                    if isinstance(body, dict):
                        params = body
                except Exception:
                    params = dict(request.query_params)
            else:
                params = dict(request.query_params)
            params.pop("access_token", None)
            resp = await self.action_handler(action, params, {"source": "http", "address": f"{request.client.host if request.client else ''}:{port}", "role": "HTTP"})
            return JSONResponse(resp)

        config = uvicorn.Config(app, host=host, port=port, log_level="warning", access_log=False)
        server = uvicorn.Server(config)
        server.install_signal_handlers = lambda: None  # 由主服务负责信号
        self._http_server = server
        self._http_port_active = port
        self._http_task = asyncio.create_task(server.serve(), name="downlink-http")
        emit("downlink", f"OneBot HTTP API 已启动：http://{host}:{port}/{{action}}", "INFO")

    # ---- 反向 WS 客户端 ----
    async def _reverse_loop(self, url: str) -> None:
        while self._running:
            cfg = self.config.section("downlink")
            token = str(cfg.get("access_token") or "")
            headers = {"X-Client-Role": "Universal", "User-Agent": "NIGHTMCQQBotBridge/1.0"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            ws = None
            try:
                ws = await connect(
                    build_ws_url(url, token),
                    extra_headers=headers,
                    open_timeout=10,
                    ping_interval=None,
                    close_timeout=5,
                    max_size=2 ** 26,
                )
                rec = {"ws": ws, "lock": asyncio.Lock(), "closed": False, "url": url}
                self._reverse[url] = rec
                emit("downlink", f"反向 WS 已连接到 {url}", "INFO")
                await ws.send(json.dumps(build_lifecycle_event(self.self_id_provider(), "connect"), ensure_ascii=False))
                async for raw in ws:
                    if isinstance(raw, bytes):
                        raw = raw.decode("utf-8", errors="replace")
                    try:
                        req = json.loads(raw)
                    except Exception:
                        continue
                    if not isinstance(req, dict) or not req.get("action"):
                        continue
                    resp = await self.action_handler(str(req["action"]), req.get("params") if isinstance(req.get("params"), dict) else {}, {"source": "reverse", "address": url, "role": "Universal"})
                    if req.get("echo") is not None:
                        resp = dict(resp)
                        resp["echo"] = req.get("echo")
                    await ws.send(json.dumps(resp, ensure_ascii=False, default=str))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                emit("downlink", f"反向 WS 连接 {url} 失败：{type(exc).__name__}", "WARNING")
            finally:
                rec = self._reverse.pop(url, None)
                if rec:
                    rec["closed"] = True
                if ws is not None:
                    try:
                        await ws.close()
                    except Exception:
                        pass
            await asyncio.sleep(5)

    # ---- 事件广播 ----
    async def broadcast_event(self, event: dict) -> None:
        text = json.dumps(event, ensure_ascii=False, default=str)
        for client in list(self._ws_clients.values()):
            if client.get("closed"):
                self._ws_clients.pop(client["id"], None)
                continue
            await self._send_text(client, text)
        for rec in list(self._reverse.values()):
            try:
                async with rec["lock"]:
                    await rec["ws"].send(text)
            except Exception:
                rec["closed"] = True
        targets = self.config.get("downlink", "http_post_targets", default=[]) or []
        if targets:
            asyncio.create_task(self._http_post_all(text, event, targets))

    async def _http_post_all(self, text: str, event: dict, targets: list[str]) -> None:
        secret = str(self.config.get("downlink", "http_post_secret", default="") or "")
        self_id = self.self_id_provider()
        sig = "sha1=" + hmac.new(secret.encode("utf-8"), text.encode("utf-8"), hashlib.sha1).hexdigest() if secret else ""
        headers = {"Content-Type": "application/json", "X-Self-ID": str(self_id), "User-Agent": "NIGHTMCQQBotBridge/1.0"}
        if sig:
            headers["X-Signature"] = sig
        async with httpx.AsyncClient(timeout=8) as client:
            for url in targets:
                try:
                    await client.post(str(url), content=text.encode("utf-8"), headers=headers)
                except Exception as exc:
                    emit("downlink", f"HTTP POST 上报到 {url} 失败：{type(exc).__name__}", "WARNING")

    # ---- 状态 ----
    def clients(self) -> list[dict]:
        out = []
        for c in self._ws_clients.values():
            out.append({
                "id": c["id"], "address": c["address"], "connected_at": c["connected_at"], "role": c["role"],
                "self_id": c["self_id"], "kind": "ws",
            })
        for url, rec in self._reverse.items():
            out.append({"id": 0, "address": url, "connected_at": 0, "role": "reverse-target", "self_id": 0, "kind": "reverse"})
        return out

    def status(self) -> dict:
        cfg = self.config.section("downlink")
        return {
            "running": self._running,
            "ws_url": f"ws://{cfg.get('ws_host')}:{cfg.get('ws_port')}{cfg.get('ws_path')}",
            "clients": self.clients(),
            "client_count": len(self._ws_clients) + len(self._reverse),
            "http_enabled": bool(cfg.get("http_enabled")),
            "http_url": f"http://{cfg.get('http_host')}:{cfg.get('http_port')}" if cfg.get("http_enabled") else "",
        }


class _null_lock:
    async def __aenter__(self):
        return None

    async def __aexit__(self, *args):
        return False
