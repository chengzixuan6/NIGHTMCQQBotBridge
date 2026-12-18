"""上联 OneBot v11 客户端：正向 WS / 反向 WS 服务端 / HTTP 查询动作。"""
from __future__ import annotations

import asyncio
import json
import time
from http import HTTPStatus
from typing import Any, Awaitable, Callable
from urllib.parse import parse_qs, urlparse

import httpx
import websockets
from websockets.exceptions import ConnectionClosed
from websockets.legacy.client import connect
from websockets.legacy.server import serve

from ..config import ConfigStore
from ..logging_setup import emit

PayloadCallback = Callable[[dict, "OneBotConnection"], Awaitable[None]]
DirectoryCallback = Callable[[dict], Awaitable[None]]
ChangeCallback = Callable[[], None]


class OneBotNotConnected(Exception):
    pass


def _headers_dict(headers: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        for k, v in (headers or {}).items():
            out[str(k).lower()] = str(v)
    except Exception:
        pass
    return out


def build_ws_url(url: str, token: str) -> str:
    """把 access_token 也放进 query，兼容常见 OneBot 实现。"""
    if not token:
        return url
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}access_token={token}"


class OneBotConnection:
    def __init__(self, ws, origin: str, headers: dict[str, str]):
        self.ws = ws
        self.origin = origin
        self.headers = headers
        self.pending: dict[str, asyncio.Future] = {}
        self._echo_seq = 0
        self.self_id = 0
        try:
            self.self_id = int(headers.get("x-self-id", "0") or 0)
        except (TypeError, ValueError):
            self.self_id = 0
        self.role = headers.get("x-client-role", "Universal")
        self.connected_at = time.time()
        self.last_seen = time.time()
        self.last_heartbeat = 0.0
        self.closed = False
        self.nickname = ""
        self.client_role = self.role

    async def send_action(self, action: str, params: dict | None = None, timeout: float = 10.0) -> dict:
        if self.closed:
            raise OneBotNotConnected("连接已关闭")
        self._echo_seq += 1
        echo = f"qqb-{self._echo_seq}-{int(time.time() * 1000) % 100000}"
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self.pending[echo] = fut
        try:
            await self.ws.send(json.dumps({"action": action, "params": params or {}, "echo": echo}, ensure_ascii=False))
            return await asyncio.wait_for(fut, timeout=timeout)
        finally:
            self.pending.pop(echo, None)

    async def reader(self, on_payload: PayloadCallback) -> None:
        try:
            async for raw in self.ws:
                self.last_seen = time.time()
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8", errors="replace")
                try:
                    payload = json.loads(raw)
                except Exception:
                    continue
                if not isinstance(payload, dict):
                    continue
                echo = payload.get("echo")
                if echo is not None and echo in self.pending:
                    fut = self.pending.get(echo)
                    if fut and not fut.done():
                        fut.set_result(payload)
                    continue
                if payload.get("post_type"):
                    try:
                        await on_payload(payload, self)
                    except Exception as exc:
                        emit("onebot", f"处理 OneBot 上联事件失败：{type(exc).__name__}: {exc}", "ERROR")
        except ConnectionClosed:
            pass
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            emit("onebot", f"OneBot 上联连接读取异常：{type(exc).__name__}: {exc}", "WARNING")
        finally:
            self.closed = True
            for fut in list(self.pending.values()):
                if not fut.done():
                    fut.set_exception(OneBotNotConnected("连接已断开"))
            self.pending.clear()

    async def close(self) -> None:
        self.closed = True
        try:
            await self.ws.close()
        except Exception:
            pass


class UplinkManager:
    def __init__(
        self,
        config: ConfigStore,
        on_event: PayloadCallback,
        on_change: ChangeCallback,
        on_directory: DirectoryCallback | None = None,
    ):
        self.config = config
        self.on_event = on_event
        self.on_change = on_change
        self.on_directory = on_directory
        self._connections: list[OneBotConnection] = []
        self._tasks: list[asyncio.Task] = []
        self._reverse_server = None
        self._running = False
        self._mode = "forward"
        self.self_id: int = 0
        self.nickname: str = ""
        self.last_heartbeat: float = 0.0
        self.last_error: str = ""
        self.connected_since: float = 0.0
        self._http_ok = False
        self._http_last_check = 0.0
        self._pull_task: asyncio.Task | None = None
        self._last_pull_summary: dict = {}
        self._login_info: dict = {}
        self._connected_urls: list[str] = []

    # ---- 生命周期 ----
    @property
    def running(self) -> bool:
        return self._running

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def ws_connected(self) -> bool:
        return any(not c.closed for c in self._connections)

    @property
    def is_connected(self) -> bool:
        if self._mode == "http":
            return self._http_ok
        return self.ws_connected

    async def start(self) -> None:
        if self._running:
            return
        cfg = self.config.section("uplink")
        self._mode = cfg.get("mode", "forward")
        self._running = True
        self.last_error = ""
        self.self_id = int(cfg.get("last_self_id") or 0)
        if self._mode == "forward":
            self._tasks = [asyncio.create_task(self._forward_loop(), name="onebot-forward")]
        elif self._mode == "reverse":
            await self._start_reverse_server(cfg)
        elif self._mode == "http":
            self._tasks = [asyncio.create_task(self._http_loop(), name="onebot-http")]
        else:
            self.last_error = f"未知上联模式：{self._mode}"
        if self._mode in ("forward", "reverse") and int(cfg.get("pull_interval") or 0) > 0:
            self._pull_task = asyncio.create_task(self._periodic_pull(), name="onebot-pull")
        emit("onebot", f"OneBot 上联已启动（模式：{self._mode_label()}）", "INFO")

    def _mode_label(self) -> str:
        return {"forward": "正向 WebSocket", "reverse": "反向 WebSocket", "http": "HTTP 查询"}.get(self._mode, self._mode)

    async def stop(self) -> None:
        self._running = False
        tasks = list(self._tasks)
        if self._pull_task:
            tasks.append(self._pull_task)
        self._tasks = []
        self._pull_task = None
        for t in tasks:
            if t and not t.done():
                t.cancel()
        for t in tasks:
            try:
                await t
            except (asyncio.CancelledError, Exception):
                pass
        for conn in list(self._connections):
            await conn.close()
        self._connections.clear()
        if self._reverse_server is not None:
            self._reverse_server.close()
            try:
                await self._reverse_server.wait_closed()
            except Exception:
                pass
            self._reverse_server = None
        self._http_ok = False
        self._set_changed()

    async def restart(self) -> None:
        await self.stop()
        await self.start()

    def _set_changed(self) -> None:
        try:
            self.on_change()
        except Exception:
            pass

    # ---- 正向 WS ----
    async def _forward_loop(self) -> None:
        idx = 0
        while self._running:
            cfg = self.config.section("uplink")
            urls = cfg.get("urls") or []
            reconnect = float(cfg.get("reconnect_interval", 5) or 5)
            if not urls:
                self.last_error = "未配置野机 WS 地址"
                self._set_changed()
                await asyncio.sleep(min(reconnect, 3))
                continue
            url = str(urls[idx % len(urls)])
            idx += 1
            token = str(cfg.get("access_token") or "")
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            conn = None
            try:
                ws = await connect(
                    build_ws_url(url, token),
                    extra_headers=headers,
                    open_timeout=10,
                    close_timeout=5,
                    ping_interval=None,
                    max_size=2 ** 26,
                )
                conn = OneBotConnection(ws, origin=url, headers={})
                self.last_error = ""
                await self._serve_connection(conn)
            except asyncio.CancelledError:
                if conn:
                    await conn.close()
                raise
            except Exception as exc:
                self.last_error = f"连接 {url} 失败：{type(exc).__name__}"
                self._connected_urls = [u for u in self._connected_urls if u != url]
                self._set_changed()
            if not self._running:
                break
            await asyncio.sleep(reconnect)

    async def _serve_connection(self, conn: OneBotConnection) -> None:
        self._register(conn)
        reader = asyncio.create_task(conn.reader(self._handle_payload))
        try:
            await self._on_connected(conn)
            await reader
        finally:
            if not reader.done():
                reader.cancel()
            await conn.close()
            self._unregister(conn)

    def _register(self, conn: OneBotConnection) -> None:
        self._connections.append(conn)
        if conn.origin not in self._connected_urls:
            self._connected_urls.append(conn.origin)
        self.connected_since = self.connected_since or time.time()
        self.last_heartbeat = time.time()  # 建连即视为存活；随后由心跳刷新
        self._set_changed()

    def _unregister(self, conn: OneBotConnection) -> None:
        if conn in self._connections:
            self._connections.remove(conn)
        self._connected_urls = [u for u in self._connected_urls if u != conn.origin]
        if not self._connections:
            self.connected_since = 0.0
        self._set_changed()
        emit("onebot", f"OneBot 上联连接已断开（{conn.origin}）", "WARNING")

    async def _on_connected(self, conn: OneBotConnection) -> None:
        emit("onebot", f"OneBot 上联已连接：{conn.origin}", "INFO")
        # 连接后立即尝试 get_login_info（带几次重试）
        info: dict = {}
        for attempt in range(3):
            try:
                resp = await conn.send_action("get_login_info", {}, timeout=5)
                if self._resp_ok(resp):
                    info = resp.get("data") if isinstance(resp.get("data"), dict) else {}
                    break
            except Exception:
                pass
            await asyncio.sleep(1.0)
        if info:
            self._apply_login_info(info)
        if self._mode in ("forward", "reverse") and int(self.config.get("uplink", "pull_interval", default=0) or 0) > 0:
            asyncio.create_task(self._safe_pull())
        self._set_changed()

    def _apply_login_info(self, info: dict) -> None:
        self._login_info = dict(info or {})
        try:
            sid = int(info.get("user_id") or 0)
        except (TypeError, ValueError):
            sid = 0
        self.nickname = str(info.get("nickname") or "")
        if sid and sid != self.self_id:
            self.self_id = sid
            self._remember_self_id(sid)
        self._set_changed()

    def _remember_self_id(self, sid: int) -> None:
        cfg = self.config.section("uplink")
        if int(cfg.get("last_self_id") or 0) != sid:
            try:
                self.config.update({"uplink": {"last_self_id": int(sid)}})
            except Exception:
                pass
        if cfg.get("auto_learn_self_id", True):
            ignore = list(cfg.get("ignore_sender_ids") or [])
            if sid and sid not in ignore:
                ignore.append(sid)
                try:
                    self.config.update({"uplink": {"ignore_sender_ids": ignore}})
                except Exception:
                    pass

    # ---- 反向 WS ----
    async def _start_reverse_server(self, cfg: dict) -> None:
        host = str(cfg.get("reverse_host") or "127.0.0.1")
        port = int(cfg.get("reverse_port") or 5701)
        path_cfg = str(cfg.get("reverse_path") or "/onebot/v11/ws")
        token = str(cfg.get("access_token") or "")

        def process_request(path: str, request_headers: Any):
            parsed = urlparse(path)
            req_path = parsed.path or "/"
            if path_cfg.rstrip("/") not in ("", req_path.rstrip("/")) and req_path.rstrip("/") != path_cfg.rstrip("/"):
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
            conn = OneBotConnection(ws, origin=f"reverse:{peer[0] if peer else 'client'}", headers=headers)
            await self._serve_connection(conn)

        try:
            self._reverse_server = await serve(
                handler,
                host,
                port,
                process_request=process_request,
                ping_interval=None,
                max_size=2 ** 26,
            )
            emit("onebot", f"OneBot 反向 WebSocket 服务已监听 ws://{host}:{port}{path_cfg}", "INFO")
        except Exception as exc:
            self.last_error = f"反向 WS 监听失败：{type(exc).__name__}: {exc}"
            emit("onebot", self.last_error, "ERROR")
            self._running = False

    # ---- HTTP 模式 ----
    async def _http_loop(self) -> None:
        while self._running:
            cfg = self.config.section("uplink")
            url = str(cfg.get("http_url") or "").strip()
            if not url:
                self.last_error = "未配置野机 HTTP 地址"
                self._http_ok = False
                self._set_changed()
                await asyncio.sleep(3)
                continue
            try:
                resp = await self._http_action("get_status", {})
                self._http_ok = self._resp_ok(resp)
                self._http_last_check = time.time()
                self.last_heartbeat = self._http_last_check
                if self._http_ok:
                    self.last_error = ""
                    if not self._login_info:
                        try:
                            info = await self._http_action("get_login_info", {})
                            if self._resp_ok(info) and isinstance(info.get("data"), dict):
                                self._apply_login_info(info["data"])
                        except Exception:
                            pass
                else:
                    self.last_error = "HTTP 查询返回失败"
            except Exception as exc:
                self._http_ok = False
                self.last_error = f"HTTP 查询失败：{type(exc).__name__}"
            self._set_changed()
            await asyncio.sleep(10)

    async def _http_action(self, action: str, params: dict) -> dict:
        cfg = self.config.section("uplink")
        url = str(cfg.get("http_url") or "").strip().rstrip("/")
        token = str(cfg.get("access_token") or "")
        timeout = float(cfg.get("action_timeout", 10) or 10)
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(f"{url}/{action}", json=params or {}, headers=headers)
            try:
                return resp.json()
            except Exception:
                return {"status": "failed", "retcode": resp.status_code, "data": None, "message": "响应不是 JSON"}

    # ---- 事件处理 ----
    async def _handle_payload(self, payload: dict, conn: OneBotConnection) -> None:
        self.last_heartbeat = time.time()
        post_type = payload.get("post_type")
        try:
            sid = int(payload.get("self_id") or 0)
        except (TypeError, ValueError):
            sid = 0
        if sid:
            conn.self_id = sid
            if sid != self.self_id:
                self.self_id = sid
                self._remember_self_id(sid)
        if post_type == "meta_event":
            meta_type = payload.get("meta_event_type")
            if meta_type == "lifecycle":
                emit("onebot", f"野机生命周期事件：{payload.get('sub_type')}（self_id={sid}）", "INFO")
            return
        if post_type == "message_sent":
            # 野机自身发出的消息（自己发送回显），不作为入站
            emit("onebot", "忽略 OneBot message_sent 事件（自身发送回显）", "DEBUG")
            return
        await self.on_event(payload, conn)

    # ---- 动作调用 ----
    def _resp_ok(self, resp: Any) -> bool:
        if not isinstance(resp, dict):
            return False
        if resp.get("status") == "failed":
            return False
        rc = resp.get("retcode")
        if rc is not None and rc not in (0, "0"):
            return False
        return True

    def active_connection(self) -> OneBotConnection | None:
        for c in self._connections:
            if not c.closed:
                return c
        return None

    async def call_action(self, action: str, params: dict | None = None, timeout: float | None = None) -> dict:
        cfg = self.config.section("uplink")
        to = float(timeout or cfg.get("action_timeout", 10) or 10)
        conn = self.active_connection()
        if conn is not None:
            return await conn.send_action(action, params or {}, timeout=to)
        if self._mode == "http" and cfg.get("http_url"):
            return await self._http_action(action, params or {})
        raise OneBotNotConnected("OneBot 上联未连接")

    async def call_action_safe(self, action: str, params: dict | None = None, timeout: float | None = None) -> tuple[bool, Any, str]:
        try:
            resp = await self.call_action(action, params, timeout)
        except Exception as exc:
            return False, None, f"OneBot 上联调用失败：{type(exc).__name__}"
        if not self._resp_ok(resp):
            msg = str(resp.get("message") or resp.get("wording") or f"retcode={resp.get('retcode')}")
            return False, resp.get("data"), msg
        return True, resp.get("data"), ""

    async def send_group_msg(self, group_id: int, message: Any) -> tuple[bool, Any, str]:
        return await self.call_action_safe("send_group_msg", {"group_id": int(group_id), "message": message})

    async def send_private_msg(self, user_id: int, message: Any) -> tuple[bool, Any, str]:
        return await self.call_action_safe("send_private_msg", {"user_id": int(user_id), "message": message})

    # ---- 目录采集 ----
    async def _periodic_pull(self) -> None:
        while self._running:
            try:
                interval = int(self.config.get("uplink", "pull_interval", default=300) or 0)
                await asyncio.sleep(max(5, interval))
                if self.ws_connected:
                    await self._safe_pull()
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(5)

    async def _safe_pull(self) -> None:
        try:
            summary = await self.pull_directory()
            self._last_pull_summary = summary
        except Exception as exc:
            emit("onebot", f"拉取野机目录失败：{type(exc).__name__}: {exc}", "WARNING")

    async def pull_directory(self) -> dict:
        """拉取野机的群列表、成员列表、好友列表，交给 on_directory 落库与自动配对。"""
        if not self.is_connected:
            raise OneBotNotConnected("OneBot 上联未连接")
        ok, login, msg = await self.call_action_safe("get_login_info", {})
        if ok and isinstance(login, dict):
            self._apply_login_info(login)
        ok, groups, msg = await self.call_action_safe("get_group_list", {}, timeout=20)
        if not ok or not isinstance(groups, list):
            raise RuntimeError(f"get_group_list 失败：{msg}")
        ok_f, friends, _ = await self.call_action_safe("get_friend_list", {}, timeout=20)
        if not ok_f or not isinstance(friends, list):
            friends = []
        members_by_group: dict[int, list] = {}
        for g in groups:
            if not isinstance(g, dict):
                continue
            gid = g.get("group_id")
            try:
                gid = int(gid)
            except (TypeError, ValueError):
                continue
            ok_m, members, _ = await self.call_action_safe("get_group_member_list", {"group_id": gid}, timeout=25)
            if ok_m and isinstance(members, list):
                members_by_group[gid] = [m for m in members if isinstance(m, dict)]
        summary = {
            "groups": len(groups),
            "friends": len(friends),
            "members": sum(len(v) for v in members_by_group.values()),
            "self_id": self.self_id,
        }
        self._last_pull_summary = summary
        if self.on_directory:
            await self.on_directory({"groups": groups, "friends": friends, "members": members_by_group})
        emit("onebot", f"已从野机拉取目录：{summary['groups']} 个群、{summary['members']} 名群成员、{summary['friends']} 个好友", "INFO")
        return summary

    # ---- 状态 ----
    def status(self) -> dict:
        cfg = self.config.section("uplink")
        connected_urls = list(self._connected_urls)
        return {
            "running": self._running,
            "mode": self._mode if self._running else cfg.get("mode", "forward"),
            "connected": self.is_connected,
            "ws_connected": self.ws_connected,
            "ws_connections": len([c for c in self._connections if not c.closed]),
            "connected_urls": connected_urls,
            "self_id": self.self_id,
            "nickname": self.nickname,
            "last_heartbeat": self.last_heartbeat,
            "last_error": self.last_error,
            "connected_since": self.connected_since,
            "login_info": self._login_info,
            "last_pull": self._last_pull_summary,
            "clients": [
                {
                    "origin": c.origin,
                    "role": c.role,
                    "self_id": c.self_id,
                    "connected_at": c.connected_at,
                    "last_seen": c.last_seen,
                    "client_role": c.client_role,
                }
                for c in self._connections
            ],
        }
