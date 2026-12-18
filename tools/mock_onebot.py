#!/usr/bin/env python
"""模拟野生机器人（NapCat / Lagrange 的 OneBot v11 实现），用于无真实环境联调。

用法（在项目根目录）：
  python tools/mock_onebot.py                       # 正向 WS 服务端 :3001 + HTTP API :3002 + 控制口 :3009
  python tools/mock_onebot.py --mode reverse --reverse-url ws://127.0.0.1:5701/onebot/v11/ws
  python tools/mock_onebot.py --mode both

控制口（默认 127.0.0.1:3009）：
  POST /control/inject_group  {"group_id":100200300,"user_id":10002,"text":"你好"}
  POST /control/inject_private {"user_id":10002,"text":"你好"}
  POST /control/heartbeat     {}
  GET  /control/sent          查看野机收到的 send_group_msg / send_private_msg
  GET  /control/clients       查看已连接的 OneBot 客户端数

HTTP OneBot API（默认 127.0.0.1:3002）：POST /get_group_list 等。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import websockets
from websockets.legacy.client import connect
from websockets.legacy.server import serve

STATE: dict = {
    "self_id": 10001,
    "nickname": "Mock野机",
    "loop": None,
    "ws_clients": set(),
    "reverse_conns": set(),
    "sent": [],
    "msg_seq": 0,
    "token": "",
    "groups": [
        {"group_id": 100200300, "group_name": "测试群（Mock）", "member_count": 4, "max_member_count": 500, "owner_id": 10003},
    ],
    "members": {
        100200300: [
            {"group_id": 100200300, "user_id": 10001, "nickname": "Mock野机", "card": "机器人", "role": "member", "title": "", "join_time": 1700000000, "last_sent_time": int(time.time()), "level": "1", "age": 0, "area": "", "sex": "unknown"},
            {"group_id": 100200300, "user_id": 10002, "nickname": "张三", "card": "三哥", "role": "member", "title": "", "join_time": 1700000100, "last_sent_time": int(time.time()), "level": "1", "age": 0, "area": "", "sex": "unknown"},
            {"group_id": 100200300, "user_id": 10003, "nickname": "李四", "card": "群主四", "role": "owner", "title": "", "join_time": 1690000000, "last_sent_time": int(time.time()), "level": "1", "age": 0, "area": "", "sex": "unknown"},
            {"group_id": 100200300, "user_id": 10004, "nickname": "王五", "card": "", "role": "admin", "title": "", "join_time": 1700000200, "last_sent_time": int(time.time()), "level": "1", "age": 0, "area": "", "sex": "unknown"},
        ]
    },
    "friends": [
        {"user_id": 10002, "nickname": "张三", "remark": "三哥"},
        {"user_id": 10003, "nickname": "李四", "remark": ""},
    ],
    "messages": {},
}


def _next_msg_id() -> int:
    STATE["msg_seq"] += 1
    return 800000000 + STATE["msg_seq"]


def _resp(data=None, ok=True, retcode=0, message="") -> dict:
    if ok:
        return {"status": "ok", "retcode": 0, "data": data}
    return {"status": "failed", "retcode": retcode or 1, "data": None, "message": message or "failed", "wording": message or "failed"}


def handle_action(action: str, params: dict) -> dict:
    params = params if isinstance(params, dict) else {}
    action = (action or "").lstrip("/")
    if action == "get_login_info":
        return _resp({"user_id": STATE["self_id"], "nickname": STATE["nickname"]})
    if action in ("get_status", "get_version_info"):
        return _resp({"online": True, "good": True, "app_name": "mock-onebot", "app_version": "1.0", "protocol_version": "v11"})
    if action == "get_group_list":
        return _resp([dict(g) for g in STATE["groups"]])
    if action == "get_group_info":
        gid = int(params.get("group_id") or 0)
        for g in STATE["groups"]:
            if g["group_id"] == gid:
                return _resp(dict(g))
        return _resp(ok=False, retcode=100, message="群不存在")
    if action == "get_group_member_list":
        gid = int(params.get("group_id") or 0)
        return _resp([dict(m) for m in STATE["members"].get(gid, [])])
    if action == "get_group_member_info":
        gid = int(params.get("group_id") or 0)
        uid = int(params.get("user_id") or 0)
        for m in STATE["members"].get(gid, []):
            if m["user_id"] == uid:
                return _resp(dict(m))
        return _resp(ok=False, retcode=100, message="成员不存在")
    if action == "get_friend_list":
        return _resp([dict(f) for f in STATE["friends"]])
    if action == "get_stranger_info":
        uid = int(params.get("user_id") or 0)
        for fs in STATE["friends"]:
            if fs["user_id"] == uid:
                return _resp({"user_id": uid, "nickname": fs["nickname"], "sex": "unknown", "age": 0})
        for ms in STATE["members"].values():
            for m in ms:
                if m["user_id"] == uid:
                    return _resp({"user_id": uid, "nickname": m["nickname"], "sex": "unknown", "age": 0})
        return _resp({"user_id": uid, "nickname": f"用户{uid}", "sex": "unknown", "age": 0})
    if action == "get_msg":
        mid = int(params.get("message_id") or 0)
        msg = STATE["messages"].get(mid)
        if msg:
            return _resp(msg)
        return _resp(ok=False, retcode=100, message="消息不存在")
    if action in ("send_group_msg", "send_private_msg"):
        text = params.get("message")
        if isinstance(text, list):
            _parts = []
            for _s in text:
                if not isinstance(_s, dict):
                    continue
                _t = _s.get("type")
                _d = _s.get("data") or {}
                if _t == "text":
                    _parts.append(str(_d.get("text", "")))
                elif _t == "image":
                    _parts.append("[图片]" if (_d.get("url") or _d.get("file")) else "[图片]")
                elif _t in ("record", "video", "file", "face"):
                    _parts.append(f"[{_t}]")
            text = "".join(_parts)
        record = {"action": action, "params": params, "text": text, "ts": time.time()}
        STATE["sent"].append(record)
        print(f"[mock野机] 收到 {action}：{text!r} {({k: v for k, v in params.items() if k != 'message'})}")
        mid = _next_msg_id()
        return _resp({"message_id": mid})
    if action in ("can_send_image", "can_send_record"):
        return _resp({"yes": True})
    if action == "delete_msg":
        return _resp(None)
    return _resp(ok=False, retcode=1404, message=f"mock 不支持的动作：{action}")


def _build_sender(user_id: int, group_id: int | None) -> dict:
    if group_id is not None:
        for m in STATE["members"].get(group_id, []):
            if m["user_id"] == user_id:
                return dict(m)
    for f in STATE["friends"]:
        if f["user_id"] == user_id:
            return {"user_id": user_id, "nickname": f["nickname"], "card": "", "role": "member", "title": ""}
    return {"user_id": user_id, "nickname": f"用户{user_id}", "card": "", "role": "member", "title": ""}


def make_group_event(group_id: int, user_id: int, text: str = "", message=None, nickname: str | None = None, card: str | None = None, role: str | None = None) -> dict:
    sender = _build_sender(user_id, group_id)
    if nickname is not None:
        sender["nickname"] = nickname
    if card is not None:
        sender["card"] = card
    if role is not None:
        sender["role"] = role
    if message is None:
        message = [{"type": "text", "data": {"text": text}}]
    mid = _next_msg_id()
    evt = {
        "time": int(time.time()),
        "self_id": STATE["self_id"],
        "post_type": "message",
        "message_type": "group",
        "sub_type": "normal",
        "message_id": mid,
        "group_id": int(group_id),
        "user_id": int(user_id),
        "message": message,
        "raw_message": text,
        "font": 0,
        "sender": sender,
    }
    STATE["messages"][mid] = evt
    return evt


def make_private_event(user_id: int, text: str = "", message=None) -> dict:
    sender = _build_sender(user_id, None)
    if message is None:
        message = [{"type": "text", "data": {"text": text}}]
    mid = _next_msg_id()
    evt = {
        "time": int(time.time()),
        "self_id": STATE["self_id"],
        "post_type": "message",
        "message_type": "private",
        "sub_type": "friend",
        "message_id": mid,
        "user_id": int(user_id),
        "message": message,
        "raw_message": text,
        "font": 0,
        "sender": sender,
    }
    STATE["messages"][mid] = evt
    return evt


def _all_conns():
    return [c for c in list(STATE["ws_clients"]) + list(STATE["reverse_conns"]) if getattr(c, "open", True)]


async def _send_json(ws, payload: dict) -> bool:
    try:
        await ws.send(json.dumps(payload, ensure_ascii=False))
        return True
    except Exception:
        return False


async def _broadcast(payload: dict) -> int:
    count = 0
    for ws in _all_conns():
        if await _send_json(ws, payload):
            count += 1
    return count


def broadcast_from_thread(payload: dict) -> int:
    loop = STATE.get("loop")
    if loop is None or loop.is_closed():
        return 0
    fut = asyncio.run_coroutine_threadsafe(_broadcast(payload), loop)
    try:
        return fut.result(timeout=5)
    except Exception:
        return 0


def _auth_ok(headers) -> bool:
    token = STATE.get("token") or ""
    if not token:
        return True
    auth = headers.get("Authorization", "") if headers else ""
    return auth in (f"Bearer {token}", f"Token {token}", token)


# ------------------------------------------------------------------ WebSocket 服务端（正向）
async def ws_handler(ws, path=None):
    if not _auth_ok(getattr(ws, "request_headers", {}) or {}):
        await ws.close(code=1008)
        return
    STATE["ws_clients"].add(ws)
    peer = getattr(ws, "remote_address", None)
    print(f"[mock野机] OneBot 客户端已连接：{peer}（共 {len(STATE['ws_clients'])} 个）")
    try:
        await _send_json(ws, {"time": int(time.time()), "self_id": STATE["self_id"], "post_type": "meta_event", "meta_event_type": "lifecycle", "sub_type": "connect"})
        async for raw in ws:
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8", errors="replace")
            try:
                req = json.loads(raw)
            except Exception:
                continue
            action = str(req.get("action") or "")
            params = req.get("params") if isinstance(req.get("params"), dict) else {}
            resp = handle_action(action, params)
            if req.get("echo") is not None:
                resp = dict(resp)
                resp["echo"] = req.get("echo")
            await _send_json(ws, resp)
    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        STATE["ws_clients"].discard(ws)
        print(f"[mock野机] OneBot 客户端已断开（剩余 {len(STATE['ws_clients'])} 个）")


def ws_process_request(path: str, request_headers):
    token = STATE.get("token") or ""
    if not token:
        return None
    parsed = urlparse(path)
    q = parse_qs(parsed.query).get("access_token", [""])[0]
    hdrs = {str(k).lower(): str(v) for k, v in (request_headers or {}).items()}
    auth = hdrs.get("authorization", "")
    if q == token or auth in (f"Bearer {token}", f"Token {token}", token):
        return None
    from http import HTTPStatus
    return (HTTPStatus.UNAUTHORIZED, [], b"unauthorized")


# ------------------------------------------------------------------ 反向 WS 客户端
async def reverse_loop(url: str, token: str):
    while True:
        ws = None
        try:
            full = url + (("&" if "?" in url else "?") + f"access_token={token}" if token else "")
            headers = {"X-Self-ID": str(STATE["self_id"]), "X-Client-Role": "Universal", "User-Agent": "mock-onebot/1.0"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            ws = await connect(full, extra_headers=headers, open_timeout=10, ping_interval=None, max_size=2 ** 26)
            STATE["reverse_conns"].add(ws)
            print(f"[mock野机] 反向 WS 已连接：{url}")
            async for raw in ws:
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8", errors="replace")
                try:
                    req = json.loads(raw)
                except Exception:
                    continue
                if not isinstance(req, dict):
                    print(f"[mock野机] 收到下游事件：{raw[:160]}")
                    continue
                if req.get("action"):
                    resp = handle_action(str(req["action"]), req.get("params") if isinstance(req.get("params"), dict) else {})
                    if req.get("echo") is not None:
                        resp = dict(resp)
                        resp["echo"] = req["echo"]
                    await ws.send(json.dumps(resp, ensure_ascii=False))
                else:
                    print(f"[mock野机] 收到下游事件：{raw[:160]}")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[mock野机] 反向 WS 连接失败：{type(exc).__name__}: {exc}")
        finally:
            if ws is not None:
                STATE["reverse_conns"].discard(ws)
                try:
                    await ws.close()
                except Exception:
                    pass
        await asyncio.sleep(5)


# ------------------------------------------------------------------ HTTP（动作 API + 控制口）
class HttpHandler(BaseHTTPRequestHandler):
    server_version = "MockOneBot/1.0"

    def log_message(self, fmt, *args):  # 静音访问日志
        return

    def _json(self, code: int, obj) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            data = json.loads(raw.decode("utf-8") or "{}")
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        if path == "/control/sent":
            return self._json(200, {"items": STATE["sent"]})
        if path == "/control/clients":
            return self._json(200, {"ws_clients": len(STATE["ws_clients"]), "reverse_conns": len(STATE["reverse_conns"])})
        if path == "/" or path == "/health":
            return self._json(200, {"ok": True, "service": "mock-onebot", "self_id": STATE["self_id"]})
        action = path.lstrip("/")
        params = {k: (v[0] if len(v) == 1 else v) for k, v in parse_qs(parsed.query).items()}
        return self._json(200, handle_action(action, params))

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        body = self._read_json()
        if path == "/control/inject_group":
            group_id = int(body.get("group_id") or 100200300)
            user_id = int(body.get("user_id") or 10002)
            text = str(body.get("text") or "")
            evt = make_group_event(group_id, user_id, text, body.get("message"), body.get("nickname"), body.get("card"), body.get("role"))
            n = broadcast_from_thread(evt)
            print(f"[mock野机] 注入群消息：群 {group_id} 用户 {user_id}：{text!r}（送达 {n} 个客户端）")
            return self._json(200, {"ok": True, "delivered": n, "event": evt})
        if path == "/control/inject_private":
            user_id = int(body.get("user_id") or 10002)
            text = str(body.get("text") or "")
            evt = make_private_event(user_id, text, body.get("message"))
            n = broadcast_from_thread(evt)
            print(f"[mock野机] 注入私聊消息：用户 {user_id}：{text!r}（送达 {n} 个客户端）")
            return self._json(200, {"ok": True, "delivered": n, "event": evt})
        if path == "/control/heartbeat":
            evt = {"time": int(time.time()), "self_id": STATE["self_id"], "post_type": "meta_event", "meta_event_type": "heartbeat", "status": {"online": True, "good": True}, "interval": 5000}
            n = broadcast_from_thread(evt)
            return self._json(200, {"ok": True, "delivered": n})
        action = path.lstrip("/")
        return self._json(200, handle_action(action, body))


def start_http(host: str, port: int) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer((host, port), HttpHandler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd


async def heartbeat_loop(interval: float):
    while True:
        await asyncio.sleep(interval)
        evt = {"time": int(time.time()), "self_id": STATE["self_id"], "post_type": "meta_event", "meta_event_type": "heartbeat", "status": {"online": True, "good": True}, "interval": int(interval * 1000)}
        await _broadcast(evt)


async def amain(args):
    STATE["loop"] = asyncio.get_running_loop()
    STATE["self_id"] = args.self_id
    STATE["nickname"] = args.nickname
    STATE["token"] = args.token or ""
    servers = []
    if args.mode in ("forward", "both"):
        server = await serve(ws_handler, args.host, args.ws_port, process_request=ws_process_request, ping_interval=None, max_size=2 ** 26)
        servers.append(server)
        print(f"[mock野机] 正向 WebSocket 服务已监听 ws://{args.host}:{args.ws_port}")
    if args.http_port:
        start_http(args.host, args.http_port)
        print(f"[mock野机] HTTP OneBot API 已监听 http://{args.host}:{args.http_port}/<action>")
    if args.control_port:
        start_http(args.host, args.control_port)
        print(f"[mock野机] 控制口已监听 http://{args.host}:{args.control_port}/control/...")
    if args.mode in ("reverse", "both"):
        asyncio.create_task(reverse_loop(args.reverse_url, STATE["token"]))
        print(f"[mock野机] 将以反向 WebSocket 连接：{args.reverse_url}")
    asyncio.create_task(heartbeat_loop(args.heartbeat))
    print(f"[mock野机] 就绪：self_id={STATE['self_id']}，群：{', '.join(str(g['group_id']) + ' ' + g['group_name'] for g in STATE['groups'])}")
    print(f"[mock野机] 测试注入：curl -X POST http://{args.host}:{args.control_port}/control/inject_group -H \"Content-Type: application/json\" -d \"{{\\\"group_id\\\":100200300,\\\"user_id\\\":10002,\\\"text\\\":\\\"你好\\\"}}\"")
    try:
        await asyncio.Event().wait()
    finally:
        for s in servers:
            s.close()


def main():
    parser = argparse.ArgumentParser(description="模拟野机 OneBot v11 实现（Mock）")
    parser.add_argument("--mode", choices=["forward", "reverse", "both"], default="forward")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--ws-port", type=int, default=3001)
    parser.add_argument("--http-port", type=int, default=3002)
    parser.add_argument("--control-port", type=int, default=3009)
    parser.add_argument("--reverse-url", default="ws://127.0.0.1:5701/onebot/v11/ws")
    parser.add_argument("--token", default="")
    parser.add_argument("--self-id", type=int, default=10001)
    parser.add_argument("--nickname", default="Mock野机")
    parser.add_argument("--heartbeat", type=float, default=5.0)
    args = parser.parse_args()
    try:
        asyncio.run(amain(args))
    except KeyboardInterrupt:
        print("\n[mock野机] 已退出")


if __name__ == "__main__":
    main()
