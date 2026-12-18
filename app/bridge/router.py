"""桥接核心：事件总线、入站/出站路由、去重、回环防护、绑定指令、掉线提示、统计。"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import re
import sys
from collections import deque
from datetime import datetime
from pathlib import Path
import time
from typing import Any

import httpx
import psutil
from sqlalchemy import delete, func, select

from .. import __version__
from ..config import ConfigStore
from ..db import db_session
from ..logging_setup import add_log_listener, emit, remove_log_listener, set_log_level, set_secret_values
from ..models import MessageRecord
from ..official.auth import OfficialAuth
from ..official.gateway import OfficialGateway
from ..official.models import (
    EVENT_C2C_MSG,
    EVENT_GROUP_AT,
    EVENT_GROUP_MSG,
    EVENT_INTERACTION,
    OfficialMessage,
    parse_official_message,
)
from ..official.sender import OfficialSender
from ..onebot.actions import Actions
from ..onebot.downlink import DownlinkHub
from ..onebot.events import build_message_event, build_notice_event, build_request_event, build_sender
from ..onebot.segments import (
    clean_segment_for_output,
    normalize_segments,
    official_content_to_segments,
    official_fingerprint_text,
    official_plain_text,
    segments_fingerprint_text,
    segments_to_cq,
    segments_to_official_content,
    segments_to_text,
)
from ..onebot.uplink_client import UplinkManager
from ..util import clamp_text, fmt_time, jdumps, safe_int, strip_official_at_tokens
from .bindcode import BindCodeService
from .dedupe import DedupeEngine, EchoGuard, make_fingerprint
from .health import HealthMonitor
from .mapping import MappingService
from .matcher import AutoMatcher, official_avatar_url
from .offline_notice import NoticeTarget, OfflineNoticeManager
from .ratelimit import SlidingWindowLimiter

NO_GROUP_OVERRIDE = ("official_only", "onebot_only", "merge")


def extract_bot_state(st: dict) -> tuple[Any, bool | None, Any]:
    """从官方 /bot_state 响应中容错提取入群时间、是否管理员、管理员权限。"""
    joined = None
    for k in ("joined_at", "join_time", "joined_time", "bot_joined_at", "group_join_time", "join_group_time"):
        if st.get(k) not in (None, ""):
            joined = st.get(k)
            break
    is_admin: bool | None = None
    for k in ("is_admin", "admin", "bot_is_admin", "is_owner", "owner"):
        if k in st and isinstance(st.get(k), bool):
            is_admin = st[k]
            break
    perms = st.get("admin_permissions") or st.get("permissions") or {}
    if is_admin is None:
        if perms:
            is_admin = True
        elif "is_owner" in st:
            is_admin = bool(st.get("is_owner"))
    return joined, is_admin, perms


class Bridge:
    def __init__(self, config: ConfigStore, ws_hub, started_at: float | None = None):
        self.config = config
        self.ws_hub = ws_hub
        self._started_at = started_at or time.time()
        self.mapping = MappingService(config)
        self.dedupe = DedupeEngine()
        self.echo = EchoGuard()
        self.bindcodes = BindCodeService(config)
        self.health = HealthMonitor(config)
        self.rate = SlidingWindowLimiter()
        self.official_auth = OfficialAuth(config)
        self.sender = OfficialSender(config, self.official_auth)
        self.gateway = OfficialGateway(config, self.official_auth, self._on_official_event, self._on_gateway_status)
        self.uplink = UplinkManager(config, self._on_onebot_event, self._on_uplink_change, self._on_directory)
        self.downlink = DownlinkHub(config, self.handle_action, self.get_self_id)
        self.notice = OfflineNoticeManager(config, self.health, self.uplink, self._send_official_text)
        self.matcher = AutoMatcher(config, self.mapping, lambda: self.uplink.self_id)
        self.actions = Actions(self)
        self._running = False
        self._tasks: list[asyncio.Task] = []
        self._bg_tasks: set[asyncio.Task] = set()
        self._log_listener = None
        # 被动回复上下文
        self._passive_ctx: dict[str, dict] = {}
        self._passive_ctx_by_msg: dict[str, dict] = {}
        self._passive_seq: dict[str, int] = {}
        # 其他
        self._alerts: deque[dict] = deque(maxlen=50)
        self._info_fetching: set[str] = set()
        self._scan_lock = asyncio.Lock()
        self._manual_pull = False
        self.image_cache: dict[str, dict] = {}
        self.media_cache: dict[tuple, tuple[str, float]] = {}
        self._tick_count = 0
        self._last_cleanup = time.time()
        try:
            psutil.cpu_percent(interval=None)
        except Exception:
            pass
        set_secret_values(config.secret_values())

    # ================================================================== 生命周期
    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._log_listener = lambda entry: self.ws_hub.emit_from_thread({"type": "log", "data": entry})
        add_log_listener(self._log_listener)
        set_secret_values(self.config.secret_values())
        set_log_level(self.config.get("logging", "level", default="INFO"))
        emit("system", f"NIGHTMCQQBotBridge {__version__} 正在启动后台服务…", "INFO")
        await self.gateway.start()
        await self.uplink.start()
        await self.downlink.start()
        self._tasks = [
            asyncio.create_task(self._tick_loop(), name="bridge-tick"),
            asyncio.create_task(self._status_loop(), name="bridge-status"),
        ]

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
        for t in list(self._bg_tasks):
            if not t.done():
                t.cancel()
        self._bg_tasks.clear()
        await self.downlink.stop()
        await self.uplink.stop()
        await self.gateway.stop()
        self.dedupe.clear()
        if self._log_listener:
            remove_log_listener(self._log_listener)
            self._log_listener = None
        emit("system", "NIGHTMCQQBotBridge 后台服务已停止", "INFO")

    async def apply_config(self, old: dict, new: dict) -> list[str]:
        """配置热更新：按需重启连接组件，返回已执行的动作说明。"""
        actions: list[str] = []
        set_secret_values(self.config.secret_values())
        if old.get("logging", {}).get("level") != new.get("logging", {}).get("level"):
            set_log_level(new.get("logging", {}).get("level", "INFO"))
            actions.append("日志级别已更新")
        if old.get("official") != new.get("official"):
            self._spawn(self.gateway.restart())
            actions.append("官方机器人网关配置已变化，正在重连")
        if old.get("uplink") != new.get("uplink"):
            if new.get("uplink", {}).get("last_self_id") != old.get("uplink", {}).get("last_self_id") and old.get("uplink", {}).get("ignore_sender_ids") == new.get("uplink", {}).get("ignore_sender_ids"):
                pass
            else:
                self._spawn(self.uplink.restart())
                actions.append("OneBot 上联配置已变化，正在重连")
        if old.get("downlink") != new.get("downlink"):
            self._spawn(self.downlink.restart())
            actions.append("OneBot 下联配置已变化，正在重启监听")
        if old.get("policy", {}).get("per_message") != new.get("policy", {}).get("per_message"):
            pass
        emit("system", "配置已更新" + ("：" + "；".join(actions) if actions else "（即时生效）"), "INFO")
        return actions

    def _spawn(self, coro) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self._bg_tasks.add(task)

        def _done(t: asyncio.Task) -> None:
            self._bg_tasks.discard(t)
            try:
                exc = t.exception()
                if exc and not isinstance(exc, asyncio.CancelledError):
                    emit("system", f"后台任务异常：{type(exc).__name__}: {exc}", "ERROR")
            except Exception:
                pass

        task.add_done_callback(_done)
        return task

    # ================================================================== 状态与统计
    def get_self_id(self) -> int:
        sid = safe_int(self.config.get("downlink", "self_id", default=0), 0) or 0
        if sid:
            return sid
        if self.uplink.self_id:
            return int(self.uplink.self_id)
        last = safe_int(self.config.get("uplink", "last_self_id", default=0), 0) or 0
        if last:
            return int(last)
        return 10000

    def bot_nickname(self) -> str:
        return str((self.gateway.bot_info or {}).get("username") or "NIGHTMCQQBotBridge")

    def system_info(self) -> dict:
        try:
            vm = psutil.virtual_memory()
            proc = psutil.Process()
            return {
                "cpu_percent": psutil.cpu_percent(interval=None),
                "memory_percent": vm.percent,
                "memory_used": vm.used,
                "memory_total": vm.total,
                "process_memory_mb": round(proc.memory_info().rss / 1048576, 1),
            }
        except Exception:
            return {"cpu_percent": 0, "memory_percent": 0, "memory_used": 0, "memory_total": 0, "process_memory_mb": 0}

    def _today_start(self) -> float:
        return datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()

    def today_stats(self) -> dict:
        start = self._today_start()
        with db_session() as s:
            def c(*conds) -> int:
                return int(s.execute(select(func.count(MessageRecord.id)).where(*conds)).scalar() or 0)

            return {
                "inbound": c(MessageRecord.direction == "inbound", MessageRecord.created_at >= start),
                "dedup": c(MessageRecord.status == "dedup", MessageRecord.created_at >= start),
                "pushed": c(MessageRecord.status == "pushed", MessageRecord.created_at >= start),
                "failed": c(MessageRecord.status == "failed", MessageRecord.created_at >= start),
                "offline_notices": c(MessageRecord.direction == "notice", MessageRecord.created_at >= start),
                "outbound": c(MessageRecord.direction == "outbound", MessageRecord.created_at >= start),
            }

    def hourly_series(self, hours: int = 24) -> list[dict]:
        now_hour = datetime.now().replace(minute=0, second=0, microsecond=0)
        buckets: list[dict] = []
        starts: list[float] = []
        for i in range(hours - 1, -1, -1):
            ts = now_hour.timestamp() - i * 3600
            starts.append(ts)
            buckets.append({"label": datetime.fromtimestamp(ts).strftime("%H:00"), "ts": ts, "inbound": 0, "pushed": 0, "dedup": 0, "failed": 0})
        start_ts = starts[0]
        with db_session() as s:
            rows = s.execute(
                select(MessageRecord.created_at, MessageRecord.status, MessageRecord.direction).where(MessageRecord.created_at >= start_ts)
            ).all()
        for created_at, status, direction in rows:
            idx = int((float(created_at) - start_ts) // 3600)
            if idx < 0:
                continue
            if idx >= hours:
                idx = hours - 1
            if direction == "inbound":
                buckets[idx]["inbound"] += 1
            if status == "pushed":
                buckets[idx]["pushed"] += 1
            elif status == "dedup":
                buckets[idx]["dedup"] += 1
            elif status == "failed":
                buckets[idx]["failed"] += 1
        return buckets

    def recent_errors(self, limit: int = 20) -> list[dict]:
        with db_session() as s:
            rows = s.execute(
                select(MessageRecord).where((MessageRecord.status == "failed") | (MessageRecord.error != "")).order_by(MessageRecord.id.desc()).limit(limit)
            ).scalars().all()
            return [r.to_dict() for r in rows]

    def status_snapshot(self) -> dict:
        gw = self.gateway.status()
        up = self.uplink.status()
        dl = self.downlink.status()
        h = self.health
        return {
            "official": {
                **gw,
                "online": h.official_online,
                "reason": (h.official_reason or gw.get("last_error") or "") if not h.official_online else "",
                "token_status": self.official_auth.status(),
            },
            "onebot": {
                **up,
                "online": h.onebot_online,
                "reason": (h.onebot_reason or up.get("last_error") or "") if not h.onebot_online else "",
            },
            "downlink": dl,
            "health": {"official_online": h.official_online, "onebot_online": h.onebot_online},
            "self_id": self.get_self_id(),
            "stats": self.today_stats(),
            "system": self.system_info(),
            "uptime": int(time.time() - self._started_at),
            "started_at": self._started_at,
            "alerts": list(self._alerts)[-10:],
            "version": __version__,
        }

    def _add_alert(self, level: str, title: str, message: str) -> None:
        self._alerts.append({"ts": time.time(), "level": level, "title": title, "message": message})

    def _record(self, **kwargs) -> int:
        extra = kwargs.pop("extra", None) or {}
        kwargs.setdefault("extra", extra)
        kwargs.setdefault("text_summary", "")
        chat_evt = None
        with db_session() as s:
            mr = MessageRecord(**kwargs)
            s.add(mr)
            s.flush()
            rid = int(mr.id or 0)
            # 入站已推送 / 出站（成功或失败）/ 掉线提示 的消息实时推给 WebUI「在线对话」
            if mr.direction in ("inbound", "outbound", "notice") and mr.status in ("pushed", "sent", "failed"):
                try:
                    chat_evt = mr.to_dict()
                except Exception:
                    chat_evt = None
        if chat_evt is not None:
            try:
                self.ws_hub.emit_from_thread({"type": "chat_message", "data": chat_evt})
            except Exception:
                pass
        return rid

    # ================================================================== 周期任务
    async def _tick_loop(self) -> None:
        while self._running:
            try:
                self._update_health()
                if time.time() - self._last_cleanup > 60:
                    self._last_cleanup = time.time()
                    await asyncio.to_thread(self._cleanup)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                emit("system", f"健康检查异常：{type(exc).__name__}: {exc}", "ERROR")
            await asyncio.sleep(1)

    async def _status_loop(self) -> None:
        while self._running:
            await asyncio.sleep(2)
            try:
                if self.ws_hub.has_clients():
                    self.ws_hub.emit_from_thread({"type": "status", "data": self.status_snapshot()})
            except Exception:
                pass

    def _cleanup(self) -> None:
        now = time.time()
        try:
            self.mapping.cleanup_expired_msg_ids()
        except Exception:
            pass
        try:
            days = int(self.config.get("policy", "message_retention_days", default=7) or 7)
            cutoff = now - days * 86400
            with db_session() as s:
                s.execute(delete(MessageRecord).where(MessageRecord.created_at < cutoff))
        except Exception:
            pass
        try:
            # 按 log_retention_days 清理过期的轮转日志文件（当前 app.log 始终保留）
            from ..paths import LOGS_DIR
            log_days = int(self.config.get("policy", "log_retention_days", default=7) or 7)
            log_cutoff = now - log_days * 86400
            for f in LOGS_DIR.glob("app.log.*"):
                try:
                    if f.is_file() and f.stat().st_mtime < log_cutoff:
                        f.unlink()
                except Exception:
                    pass
        except Exception:
            pass
        try:
            with db_session() as s:
                from ..models import BindCode
                expired = s.execute(select(BindCode).where(BindCode.expires_at < now - 86400, BindCode.used_at.is_(None))).scalars().all()
                for bc in expired:
                    s.delete(bc)
        except Exception:
            pass
        if len(self._passive_ctx_by_msg) > 600:
            items = sorted(self._passive_ctx_by_msg.items(), key=lambda kv: kv[1].get("ts", 0))
            for k, _ in items[:200]:
                self._passive_ctx_by_msg.pop(k, None)
        self._passive_ctx = {k: v for k, v in self._passive_ctx.items() if now - v.get("ts", 0) < 86400}
        if len(self._passive_seq) > 1000:
            self._passive_seq.clear()
        self.dedupe.cleanup()
        self.echo.cleanup()
        try:
            self.media_cache = {k: v for k, v in self.media_cache.items() if v[1] > now}
        except Exception:
            pass

    def _update_health(self) -> None:
        gw = self.gateway
        up = self.uplink
        token_alive = True
        if gw.connected:
            token_alive = self.official_auth.expires_in > 0
        events = self.health.update(
            official_connected=gw.connected,
            official_reason=gw.offline_reason(),
            official_token_ok=token_alive,
            onebot_connected=up.is_connected,
            onebot_last_heartbeat=up.last_heartbeat,
            onebot_mode=up.mode,
            onebot_reason=up.last_error,
        )
        for ev in events:
            self._on_health_event(ev)

    def _on_health_event(self, ev: dict) -> None:
        comp = ev["component"]
        label = "官方机器人" if comp == "official" else "OneBot 野机"
        online = bool(ev.get("online"))
        reason = ev.get("reason") or ""
        if online:
            msg = f"{label} 已恢复在线"
            emit("health", msg, "INFO")
            self._add_alert("info", msg, msg)
            self.ws_hub.emit_from_thread({"type": "notify", "data": {"level": "success", "title": f"{label}恢复在线", "message": msg}})
            if self.config.get("health", "notify_on_recovery", default=False):
                text = str(self.config.get("health", "recovery_text", default="桥接服务已恢复") or "桥接服务已恢复")
                evt = build_notice_event(
                    notice_type="notify", sub_type="bridge_recovery", self_id=self.get_self_id(),
                    extra={"text": text, "component": comp},
                )
                self._spawn(self.downlink.broadcast_event(evt))
        else:
            msg = f"{label} 已掉线" + (f"：{reason}" if reason else "")
            emit("health", msg, "WARNING")
            self._add_alert("error", f"{label}掉线", msg)
            self.ws_hub.emit_from_thread({"type": "notify", "data": {"level": "error", "title": f"{label}掉线", "message": msg}})
        self.ws_hub.emit_from_thread({"type": "status", "data": self.status_snapshot()})

    def _on_gateway_status(self, connected: bool, reason: str) -> None:
        # 状态变化由健康检查循环统一广播
        pass

    def _on_uplink_change(self) -> None:
        pass

    # ================================================================== 目录与配对
    async def _on_directory(self, data: dict) -> None:
        try:
            self.mapping.learn_from_directory(data)
        except Exception as exc:
            emit("mapping", f"保存野机目录失败：{type(exc).__name__}: {exc}", "ERROR")
            return
        self.ws_hub.emit_from_thread({"type": "mappings_changed"})
        if self._manual_pull:
            return
        try:
            async with self._scan_lock:
                result = await self.matcher.scan()
            self.ws_hub.emit_from_thread({"type": "mappings_changed"})
            self.ws_hub.emit_from_thread({"type": "notify", "data": {"level": "info", "title": "自动配对完成", "message": f"群候选 {result.get('groups_proposed', 0)} 个，用户候选 {result.get('users_proposed', 0)} 个"}})
        except Exception as exc:
            emit("matcher", f"自动配对扫描失败：{type(exc).__name__}: {exc}", "ERROR")

    async def scan_mappings(self, pull: bool = True) -> dict:
        result: dict[str, Any] = {}
        if pull and self.uplink.is_connected:
            self._manual_pull = True
            try:
                result["pull"] = await self.uplink.pull_directory()
                result["pull_error"] = ""
            except Exception as exc:
                result["pull_error"] = f"{type(exc).__name__}: {exc}"
            finally:
                self._manual_pull = False
        elif pull:
            result["pull_error"] = "OneBot 上联未连接，跳过拉取"
        async with self._scan_lock:
            result["match"] = await self.matcher.scan()
        self.ws_hub.emit_from_thread({"type": "mappings_changed"})
        return result

    # ================================================================== 官方事件入口
    async def _on_official_event(self, event_type: str, data: dict, seq: int) -> None:
        try:
            if event_type in (EVENT_GROUP_AT, EVENT_GROUP_MSG, EVENT_C2C_MSG):
                msg = parse_official_message(event_type, data)
                if msg is not None:
                    await self._handle_official_message(msg)
                else:
                    emit("official_event", f"消息事件 {event_type} 解析失败，原始数据：{clamp_text(jdumps(data), 500)}", "WARNING")
            elif event_type == EVENT_INTERACTION:
                emit("official_event", f"收到互动事件 INTERACTION_CREATE：{clamp_text(jdumps(data), 400)}", "INFO")
            else:
                await self._handle_official_notice_event(event_type, data)
        except Exception as exc:
            emit("official_event", f"处理官方事件 {event_type} 异常：{type(exc).__name__}: {exc}", "ERROR", raw=clamp_text(jdumps(data), 800))

    async def _handle_official_notice_event(self, event_type: str, data: dict) -> None:
        data = data if isinstance(data, dict) else {}
        group_openid = str(data.get("group_openid") or "")
        openid = str(data.get("openid") or data.get("user_openid") or data.get("member_openid") or "")
        sender = data.get("author") if isinstance(data.get("author"), dict) else {}
        if not openid and sender:
            openid = str(sender.get("member_openid") or sender.get("id") or sender.get("user_openid") or "")
        hints = {
            "GROUP_MSG_REJECT": "群主/管理员拒收了机器人消息（可能未开启主动推送或关闭了接收）",
            "GROUP_MSG_RECEIVE": "群主/管理员允许接收机器人消息",
            "C2C_MSG_REJECT": "用户拒收了机器人消息（可能在客户端关闭了主动消息）",
            "C2C_MSG_RECEIVE": "用户允许接收机器人消息",
            "GROUP_JOIN_REQUEST": "收到入群申请事件（需要在群管理工具中审批，桥接不做自动依赖）",
            "GROUP_APPLY_JOIN": "收到入群申请事件（需要在群管理工具中审批，桥接不做自动依赖）",
        }
        desc = hints.get(event_type, "官方通知/管理事件")
        emit("official_event", f"{event_type}：{desc}", "INFO", event_type=event_type, raw=clamp_text(jdumps(data), 800))

        try:
            if event_type == "GROUP_ADD_ROBOT":
                if group_openid:
                    self.mapping.ensure_group(group_openid)
                    self._schedule_group_info(group_openid)
                    await self._push_notice("notify", "group_add_robot", group_openid=group_openid, extra={"raw": data})
            elif event_type == "GROUP_DEL_ROBOT":
                if group_openid:
                    await self._push_notice("notify", "group_del_robot", group_openid=group_openid, extra={"raw": data})
            elif event_type == "GROUP_MSG_REJECT":
                await self._push_notice("notify", "group_msg_reject", group_openid=group_openid, extra={"raw": data})
            elif event_type == "GROUP_MSG_RECEIVE":
                await self._push_notice("notify", "group_msg_receive", group_openid=group_openid, extra={"raw": data})
            elif event_type == "C2C_MSG_REJECT":
                await self._push_notice("notify", "c2c_msg_reject", user_openid=openid, extra={"raw": data})
            elif event_type == "C2C_MSG_RECEIVE":
                await self._push_notice("notify", "c2c_msg_receive", user_openid=openid, extra={"raw": data})
            elif event_type == "FRIEND_ADD":
                await self._push_notice("friend_add", user_openid=openid, extra={"raw": data})
            elif event_type == "FRIEND_DEL":
                await self._push_notice("notify", "friend_del", user_openid=openid, extra={"raw": data})
            elif event_type == "GROUP_MEMBER_ROLE_CHANGE":
                openid2 = str(data.get("member_openid") or data.get("openid") or openid)
                role = str(data.get("role") or data.get("member_role") or data.get("new_role") or "")
                if openid2 and role in ("member", "admin", "owner"):
                    um = self.mapping.get_user(openid2) if hasattr(self.mapping, "get_user") else None
                    if um:
                        self.mapping.ensure_user(openid2, role=role, touch=False)
                    emit("mapping", f"群成员角色变化：openid={openid2} → {role}", "INFO")
                await self._push_notice("notify", "group_member_role_change", group_openid=group_openid, user_openid=openid2 or None, extra={"role": role, "raw": data})
            elif event_type in ("GROUP_BOT_PERMISSION_CHANGE",):
                if group_openid:
                    self.mapping.ensure_group(group_openid, meta_update={"official": {"permission_event_raw": data}})
                    self._spawn(self.fetch_official_group_meta(group_openid))
                await self._push_notice("notify", "group_bot_permission_change", group_openid=group_openid, extra={"raw": data})
            elif event_type == "GROUP_BOT_PROACTIVE_MSG_CHANGE":
                if group_openid:
                    self.mapping.ensure_group(group_openid, meta_update={"official": {"proactive_event_raw": data}})
                await self._push_notice("notify", "group_bot_proactive_msg_change", group_openid=group_openid, extra={"raw": data})
            elif event_type == "GROUP_BOT_RECV_SCOPE_CHANGE":
                if group_openid:
                    self.mapping.ensure_group(group_openid, meta_update={"official": {"recv_scope_event_raw": data}})
                await self._push_notice("notify", "group_bot_recv_scope_change", group_openid=group_openid, extra={"raw": data})
            elif event_type in ("GROUP_JOIN_REQUEST", "GROUP_APPLY_JOIN"):
                gid = None
                if group_openid:
                    gm = self.mapping.ensure_group(group_openid)
                    gid = self.mapping.display_group_id(gm)
                uid = None
                if openid:
                    uid = self.mapping.display_user_id(self.mapping.ensure_user(openid, touch=False))
                evt = build_request_event(
                    request_type="group", sub_type="add", self_id=self.get_self_id(), group_id=gid, user_id=uid,
                    comment=clamp_text(jdumps(data), 200), flag=str(data.get("join_request_id") or data.get("flag") or ""),
                    x_bridge={"source": "official", "event_type": event_type},
                )
                await self.downlink.broadcast_event(evt)
            else:
                emit("official_event", f"未处理的官方事件 {event_type}，原始 JSON 已记录", "INFO", raw=clamp_text(jdumps(data), 1500))
        except Exception as exc:
            emit("official_event", f"处理官方通知事件 {event_type} 失败：{type(exc).__name__}: {exc}", "WARNING")

    async def _push_notice(
        self,
        notice_type: str,
        sub_type: str = "",
        *,
        group_openid: str | None = None,
        user_openid: str | None = None,
        real_group_id: int | None = None,
        real_user_id: int | None = None,
        extra: dict | None = None,
    ) -> None:
        gid = real_group_id
        if group_openid:
            gm = self.mapping.get_group(group_openid) or self.mapping.ensure_group(group_openid)
            gid = self.mapping.display_group_id(gm)
        uid = real_user_id
        if user_openid:
            um = self.mapping.ensure_user(user_openid, touch=False)
            uid = self.mapping.display_user_id(um)
        evt = build_notice_event(
            notice_type=notice_type, sub_type=sub_type, self_id=self.get_self_id(), group_id=gid, user_id=uid, extra=extra
        )
        await self.downlink.broadcast_event(evt)

    # ---- 官方群资料 ----
    def _schedule_group_info(self, group_openid: str) -> None:
        if not self.config.get("official", "auto_fetch_group_info", default=True):
            return
        if not self.gateway.connected:
            return
        gm = self.mapping.get_group(group_openid)
        if not gm:
            return
        off = (gm.get("meta") or {}).get("official") or {}
        if off.get("bot_is_admin") is not None and (gm.get("group_name") or off.get("group_name")):
            return
        if group_openid in self._info_fetching:
            return
        self._info_fetching.add(group_openid)

        async def run() -> None:
            try:
                await self.fetch_official_group_meta(group_openid)
            except Exception as exc:
                emit("official", f"自动获取官方群资料失败：{type(exc).__name__}: {exc}", "DEBUG")
            finally:
                self._info_fetching.discard(group_openid)

        self._spawn(run())

    async def fetch_official_group_meta(self, group_openid: str) -> dict:
        """调用官方 /info 与 /bot_state 填充群资料，返回更新后的 meta。"""
        official_update: dict[str, Any] = {}
        ok, info, err = await self.sender.get_group_info(group_openid)
        if ok and isinstance(info, dict):
            name = str(info.get("group_name") or info.get("name") or "")
            count = safe_int(info.get("member_count") or info.get("member_num") or info.get("max_member_count"), 0) or 0
            if name:
                official_update["group_name"] = name
            if count:
                official_update["member_count"] = count
        elif not ok:
            emit("official", f"获取官方群资料 /v2/groups/{group_openid}/info 失败：{err}", "INFO")
        ok2, st, err2 = await self.sender.get_group_bot_state(group_openid)
        if ok2 and isinstance(st, dict):
            joined, is_admin, perms = extract_bot_state(st)
            if joined is not None:
                official_update["joined_at"] = joined
            if is_admin is not None:
                official_update["bot_is_admin"] = bool(is_admin)
            official_update["bot_role"] = "admin" if is_admin else "member"
            official_update["admin_permissions"] = perms
            official_update["bot_state_raw"] = {k: v for k, v in st.items() if isinstance(v, (str, int, float, bool, type(None), list, dict))}
        elif not ok2:
            emit("official", f"获取官方群机器人状态 /bot_state 失败：{err2}", "INFO")
        gm = self.mapping.ensure_group(
            group_openid,
            official_name=official_update.get("group_name"),
            member_count=official_update.get("member_count"),
            meta_update={"official": official_update} if official_update else None,
        )
        return gm

    def _official_avatar(self, openid: str) -> str:
        app_id = str(self.config.get("official", "app_id", default="") or "")
        if app_id and openid:
            return official_avatar_url(app_id, openid)
        return ""

    # ================================================================== 官方消息入站
    def _group_mode(self, group_openid: str | None, real_group_id: int | None = None) -> str:
        policy = self.config.section("policy")
        overrides = policy.get("per_group_overrides") or {}
        default = str(policy.get("inbound_mode") or "merge")
        if default not in NO_GROUP_OVERRIDE:
            default = "merge"
        for key in (group_openid, str(real_group_id) if real_group_id else None):
            if key and key in overrides and overrides[key] in NO_GROUP_OVERRIDE:
                return overrides[key]
        return default

    def _dedupe_plan_official(self, msg: OfficialMessage, gm: dict | None, um: dict | None, text_fp: str, is_group: bool) -> tuple[str, str]:
        """返回 (去重指纹 key, 生效优先级)。

        - 群与用户都已确认映射：强指纹（openid 级），使用配置的 inbound_preference；
        - 群已映射但用户未绑定（下游只能看到虚拟 ID）：弱指纹（忽略用户），固定 prefer_onebot：
          官方消息先到会等待窗口，期间若野机同一消息到达则只推送带真实 QQ 的野机事件，避免同一消息出现真实/虚拟两份；
        - 群未映射：更弱的指纹（忽略群与用户），同样 prefer_onebot（野机事件带真实群号与真实 QQ）。
        """
        cfg_pref = str(self.config.get("policy", "inbound_preference", default="first_arrival") or "first_arrival")
        # 野机在线时才值得为“真实 ID 副本”等待窗口；野机离线时直接按配置优先级推送，避免无谓延迟
        uplink_events_ok = bool(self.uplink.is_connected and getattr(self.uplink, "mode", "") != "http")
        weak_pref = "prefer_onebot" if uplink_events_ok else cfg_pref
        gm_ok = bool(gm and gm.get("status") == "confirmed" and gm.get("group_id"))
        um_ok = bool(um and um.get("status") == "confirmed" and um.get("qq_id"))
        if is_group:
            if gm_ok and um_ok:
                return f"G|{msg.group_openid}|U|{msg.author_openid}|{text_fp}", cfg_pref
            if gm_ok:
                return f"G|{msg.group_openid}|U|?|{text_fp}", weak_pref
            return f"G|?|U|?|{text_fp}", weak_pref
        if um_ok:
            return f"P|{msg.author_openid}|{text_fp}", cfg_pref
        return f"P|?|{text_fp}", weak_pref

    def _dedupe_plan_onebot(self, is_group: bool, group_openid: str | None, um: dict | None, text_fp: str) -> tuple[str, str]:
        """野机侧与 _dedupe_plan_official 使用同一套指纹规则。"""
        cfg_pref = str(self.config.get("policy", "inbound_preference", default="first_arrival") or "first_arrival")
        um_ok = bool(um and um.get("status") == "confirmed" and um.get("qq_id"))
        if is_group:
            if group_openid and um_ok:
                return f"G|{group_openid}|U|{um['openid']}|{text_fp}", cfg_pref
            if group_openid:
                return f"G|{group_openid}|U|?|{text_fp}", "prefer_onebot"
            return f"G|?|U|?|{text_fp}", "prefer_onebot"
        if um_ok and um.get("openid_type") == "user_openid":
            return f"P|{um['openid']}|{text_fp}", cfg_pref
        return f"P|?|{text_fp}", "prefer_onebot"

    async def _handle_official_message(self, msg: OfficialMessage) -> None:
        if not msg.author_openid:
            emit("official_event", f"官方消息缺少 author openid，原始：{clamp_text(jdumps(msg.raw), 400)}", "WARNING")
            return
        bot_id = str((self.gateway.bot_info or {}).get("id") or "")
        if bot_id and msg.author_openid == bot_id:
            emit("official", "忽略官方机器人自己发出的消息", "DEBUG")
            return
        if msg.event_type == EVENT_GROUP_MSG and not self.config.get("official", "forward_group_all_messages", default=True):
            emit("official", "收到 GROUP_MESSAGE_CREATE（全量群消息），但配置 official.forward_group_all_messages=false，已忽略。如需转发请在面板开启。", "INFO")
            return
        if msg.event_type == EVENT_GROUP_MSG:
            emit("official", "收到全量群消息 GROUP_MESSAGE_CREATE（群主已开启接收全部群消息）", "DEBUG")

        is_group = msg.is_group
        gm = None
        um = None
        if is_group and msg.group_openid:
            gm = self.mapping.ensure_group(msg.group_openid)
            if not (gm.get("group_name") or ((gm.get("meta") or {}).get("official") or {}).get("group_name")):
                self._schedule_group_info(msg.group_openid)
            um = self.mapping.ensure_user(
                msg.author_openid,
                openid_type=msg.openid_type,
                nickname=msg.nickname,
                card=msg.card,
                role=msg.role,
                avatar_url=msg.avatar or self._official_avatar(msg.author_openid),
                union_openid=msg.union_openid,
                group_openid=msg.group_openid,
                group_name=(gm or {}).get("group_name") or "",
            )
            if msg.union_group_openid:
                self.mapping.ensure_group(msg.group_openid, meta_update={"union_group_openid": msg.union_group_openid})
        else:
            um = self.mapping.ensure_user(
                msg.author_openid,
                openid_type=msg.openid_type,
                nickname=msg.nickname,
                card=msg.card,
                role=msg.role,
                avatar_url=msg.avatar or self._official_avatar(msg.author_openid),
                union_openid=msg.union_openid,
            )

        self._remember_official_context(msg, gm, um)

        summary = official_plain_text(msg.content, msg.attachments) or "[非文本消息]"
        guard_text = strip_official_at_tokens(msg.content or "")
        # 回环 (d)：与桥接自身发出的消息内容一致
        scopes = []
        if is_group and msg.group_openid:
            scopes.append(msg.group_openid)
            if gm and gm.get("status") == "confirmed" and gm.get("group_id"):
                scopes.append(str(gm["group_id"]))
        else:
            scopes.append(f"user:{msg.author_openid}")
        if self.echo.hit(scopes, guard_text):
            self._record(direction="inbound", source="official", status="dropped", official_msg_id=msg.msg_id,
                         group_openid=msg.group_openid or "", sender_openid=msg.author_openid,
                         text_summary=clamp_text(summary, 200), error="回环防护：与桥接自身发送内容一致",
                         extra={"event_type": msg.event_type, "reason": "echo_guard"})
            emit("dedupe", f"回环防护：官方入站消息与桥接自身发送内容一致，已丢弃（{clamp_text(summary, 60)}）", "INFO")
            return

        # 绑定指令
        command = str(self.config.get("security", "bind_command", default="/绑定") or "/绑定")
        plain_for_cmd = (msg.content or "").strip()
        if command and plain_for_cmd.startswith(command):
            await self._handle_bind_command(msg, plain_for_cmd, command, gm, um)
            return

        # 入站模式
        if is_group:
            mode = self._group_mode(msg.group_openid, gm.get("group_id") if gm else None)
            group_key = msg.group_openid or ""
        else:
            mode = self._group_mode(f"user:{msg.author_openid}", None)
            if mode == "onebot_only":
                mode = "official_only"
            group_key = f"user:{msg.author_openid}"

        target_real_uid = int(um["qq_id"]) if um and um.get("status") == "confirmed" and um.get("qq_id") else None
        target_real_gid = int(gm["group_id"]) if gm and gm.get("status") == "confirmed" and gm.get("group_id") else None

        if mode == "onebot_only" and is_group:
            self._record(direction="inbound", source="official", status="dropped", official_msg_id=msg.msg_id,
                         group_openid=msg.group_openid or "", group_id=target_real_gid, sender_openid=msg.author_openid,
                         user_id=target_real_uid, text_summary=clamp_text(summary, 200),
                         extra={"event_type": msg.event_type, "mode": mode})
            emit("router", f"该群入站模式为 onebot_only，官方消息已忽略（群 openid={msg.group_openid}）", "INFO")
            return

        async def push() -> None:
            evt = await self._push_official_message(msg, gm, um)
            self._record(
                direction="inbound", source="official", status="pushed", official_msg_id=msg.msg_id,
                onebot_message_id=evt["message_id"], group_openid=msg.group_openid or "",
                group_id=evt.get("group_id"), sender_openid=msg.author_openid, user_id=evt["user_id"],
                text_summary=clamp_text(summary, 200),
                extra={"event_type": msg.event_type, "mode": mode, "segments": evt.get("message"),
                       "sender": evt.get("sender"), "message_id": evt.get("message_id")},
            )
            if self.notice.current_scenario():
                self._spawn(self._run_notice_for_official(msg, gm, um))

        window = float(self.config.get("policy", "dedupe_window", default=1.5) or 0)
        if mode == "merge" and window > 0 and msg.msg_id:
            fp_text = official_fingerprint_text(msg.content, msg.attachments)
            fp, preference = self._dedupe_plan_official(msg, gm, um, fp_text, is_group)
            result = await self.dedupe.submit(fp, "official", window, preference, push)
            if result == "dedup":
                self._record(
                    direction="inbound", source="official", status="dedup", official_msg_id=msg.msg_id,
                    group_openid=msg.group_openid or "", group_id=target_real_gid, sender_openid=msg.author_openid,
                    user_id=target_real_uid, text_summary=clamp_text(summary, 200),
                    extra={"event_type": msg.event_type, "mode": mode, "fingerprint": fp[:12]},
                )
        else:
            await push()

    async def _push_official_message(self, msg: OfficialMessage, gm: dict | None, um: dict | None) -> dict:
        is_group = msg.is_group
        disp_gid = self.mapping.display_group_id(gm) if gm else None
        disp_uid = self.mapping.display_user_id(um) if um else self._fallback_user_id(msg.author_openid)
        self_id = self.get_self_id()

        def at_resolver(openid: str) -> str:
            if not openid:
                return self_id and str(self_id) or "0"
            try:
                u = self.mapping.ensure_user(
                    str(openid), openid_type=msg.openid_type if is_group else "user_openid",
                    group_openid=msg.group_openid if is_group else None, touch=False,
                )
                return str(self.mapping.display_user_id(u))
            except Exception:
                return str(openid)

        segments, warnings = official_content_to_segments(msg.content, at_resolver, msg.attachments)
        for w in warnings:
            emit("segment", f"官方消息附件降级处理：{w}", "WARNING")
        # 图片缓存（供 get_image 查询）
        for seg in segments:
            if seg.get("type") == "image":
                d = seg.get("data") or {}
                key = str(d.get("file") or d.get("url") or "")
                if key:
                    if len(self.image_cache) > 500:
                        self.image_cache.pop(next(iter(self.image_cache)))
                    self.image_cache[key] = {"file": str(d.get("file") or key), "url": str(d.get("url") or ""), "size": int(d.get("_size") or 0)}
        out_segments = [clean_segment_for_output(s) for s in segments]
        raw_message = segments_to_cq(out_segments)
        summary = official_plain_text(msg.content, msg.attachments) or "[非文本消息]"

        sender = build_sender(
            user_id=disp_uid,
            nickname=(um or {}).get("nickname") or msg.nickname or "",
            card=(um or {}).get("card") or msg.card or "",
            role=(um or {}).get("role") or msg.role or "member",
        )
        x_bridge = {
            "source": "official",
            "official_msg_id": msg.msg_id,
            "openid": msg.author_openid,
            "openid_type": msg.openid_type,
            "mapped": bool(um and um.get("status") == "confirmed" and um.get("qq_id")),
            "group_openid": msg.group_openid or "",
            "group_mapped": bool(gm and gm.get("status") == "confirmed" and gm.get("group_id")),
            "event_type": msg.event_type,
        }
        evt = build_message_event(
            message_type="group" if is_group else "private",
            sub_type="normal" if is_group else "friend",
            self_id=self_id,
            message_id=0,
            user_id=disp_uid,
            group_id=disp_gid,
            message=out_segments,
            raw_message=raw_message,
            sender=sender,
            time_ts=msg.timestamp,
            x_bridge=x_bridge,
        )
        mid = self.mapping.alloc_message_id(
            official_msg_id=msg.msg_id or None, payload={}, source="official",
            group_openid=msg.group_openid or "", sender_openid=msg.author_openid,
        )
        evt["message_id"] = mid
        self.mapping.set_message_payload(mid, evt)
        await self.downlink.broadcast_event(evt)
        where = f"群 {disp_gid}" if is_group else f"私聊 {disp_uid}"
        emit("message", f"[官方→下游] {where} {sender['nickname'] or sender['card'] or disp_uid}：{clamp_text(summary, 120)}", "INFO", message_id=mid)
        return evt

    def _fallback_user_id(self, openid: str) -> int:
        um = self.mapping.get_user(openid) if hasattr(self.mapping, "get_user") else None
        if um:
            return self.mapping.display_user_id(um)
        um = self.mapping.ensure_user(openid, touch=False)
        return self.mapping.display_user_id(um)

    # ---- 被动回复上下文 ----
    def _remember_official_context(self, msg: OfficialMessage, gm: dict | None, um: dict | None) -> None:
        if not msg.msg_id:
            return
        real_gid = int(gm["group_id"]) if gm and gm.get("status") == "confirmed" and gm.get("group_id") else None
        real_uid = int(um["qq_id"]) if um and um.get("status") == "confirmed" and um.get("qq_id") else None
        ctx = {
            "msg_id": msg.msg_id,
            "ts": time.time(),
            "is_group": msg.is_group,
            "group_openid": msg.group_openid,
            "target_openid": msg.group_openid if msg.is_group else msg.author_openid,
            "sender_openid": msg.author_openid,
            "real_group_id": real_gid,
            "real_user_id": real_uid,
        }
        scope = f"group:{msg.group_openid}" if msg.is_group else f"user:{msg.author_openid}"
        self._passive_ctx[scope] = ctx
        self._passive_ctx_by_msg[msg.msg_id] = ctx
        if len(self._passive_ctx_by_msg) > 600:
            items = sorted(self._passive_ctx_by_msg.items(), key=lambda kv: kv[1].get("ts", 0))
            for k, _ in items[:100]:
                self._passive_ctx_by_msg.pop(k, None)

    def _latest_ctx_for_target(self, target: NoticeTarget, reply_to_msg_id: str | None = None) -> dict | None:
        if reply_to_msg_id:
            ctx = self._passive_ctx_by_msg.get(reply_to_msg_id)
            if ctx:
                return ctx
        if target.is_group:
            if target.group_openid:
                ctx = self._passive_ctx.get(f"group:{target.group_openid}")
                if ctx:
                    return ctx
            return None
        # 单聊：先直接查，再按 openid / 真实 QQ 搜索（群消息上下文也允许用于私聊被动回复）
        if target.user_openid:
            ctx = self._passive_ctx.get(f"user:{target.user_openid}")
            if ctx:
                return ctx
        best = None
        for ctx in self._passive_ctx_by_msg.values():
            if ctx.get("is_group"):
                if target.user_openid and ctx.get("sender_openid") == target.user_openid:
                    if best is None or ctx.get("ts", 0) > best.get("ts", 0):
                        best = ctx
            else:
                if target.user_openid and ctx.get("target_openid") == target.user_openid:
                    if best is None or ctx.get("ts", 0) > best.get("ts", 0):
                        best = ctx
                elif target.real_user_id and ctx.get("real_user_id") == target.real_user_id:
                    if best is None or ctx.get("ts", 0) > best.get("ts", 0):
                        best = ctx
        return best

    def _max_passive_for_ctx(self, ctx: dict, is_group: bool) -> int:
        policy = self.config.section("policy")
        if not is_group:
            return int(policy.get("max_passive_replies_c2c", 4) or 4)
        max_normal = int(policy.get("max_passive_replies", 5) or 5)
        max_admin = int(policy.get("max_passive_replies_admin", 50) or 50)
        gm = self.mapping.get_group(ctx.get("group_openid") or "")
        if not gm:
            return max_normal
        meta = gm.get("meta") or {}
        off = meta.get("official") or {}
        if off.get("bot_is_admin") or off.get("bot_role") in ("admin", "owner"):
            return max_admin
        if gm.get("group_id"):
            dg = self.mapping.directory_group(int(gm["group_id"]))
            sid = self.uplink.self_id
            if dg and sid:
                for m in dg.get("members") or []:
                    if isinstance(m, dict) and str(m.get("user_id")) == str(sid) and m.get("role") in ("admin", "owner"):
                        return max_admin
        return max_normal

    def _scope_aliases(self, target: NoticeTarget) -> list[str]:
        scopes: list[str] = []
        if target.group_openid:
            scopes.append(target.group_openid)
        if target.real_group_id:
            scopes.append(str(target.real_group_id))
        if target.user_openid:
            scopes.append(f"user:{target.user_openid}")
        if target.real_user_id:
            scopes.append(f"user:{target.real_user_id}")
        return scopes

    async def _send_official_text(
        self, target: NoticeTarget, content: str, reply_to_msg_id: str | None = None, allow_proactive: bool | None = None
    ) -> tuple[bool, str, str]:
        ok, mode, err, _msg_id = await self._send_official_text_ex(target, content, reply_to_msg_id, allow_proactive)
        return ok, mode, err

    async def _send_official_text_ex(
        self, target: NoticeTarget, content: str, reply_to_msg_id: str | None = None, allow_proactive: bool | None = None
    ) -> tuple[bool, str, str, str]:
        """发送单条官方文本：优先被动回复（msg_id + 递增 msg_seq），否则主动消息。返回 (ok, mode, error, sent_msg_id)。"""
        ok, mode, err, msg_id, _partial = await self._send_official_parts_ex(
            target, [{"type": "text", "content": content}], reply_to_msg_id, allow_proactive
        )
        return ok, mode, err, msg_id

    async def _send_official_parts_ex(
        self, target: NoticeTarget, parts: list[dict], reply_to_msg_id: str | None = None, allow_proactive: bool | None = None,
        keyboard: dict | None = None, markdown: str | dict | None = None,
        message_reference: dict | None = None,
    ) -> tuple[bool, str, str, str, bool]:
        """发送一组官方消息（文本 / 富媒体段）。返回 (ok, mode, error, last_msg_id, partial)。

        - parts 元素：{"type": "text", "content": "..."} 或
          {"type": "media", "file_type": 1|2|3|4, "url"?: ..., "file_data"?: ..., "file_name"?: ..., "sha1"?: ...}
        - 富媒体会先上传换取 file_info（上传不计入被动回复次数），任何上传失败都在发送前返回；
        - 被动回复优先：同一条被动消息的多个分段（文本 + 图片…）共享 msg_id 且 msg_seq 依次递增；
        - 被动次数不足时按策略切换主动消息；部分分段已发出后失败返回 partial=True，调用方不再整体回退野机以防重复。
        """
        if not self.gateway.connected:
            return False, "none", "官方机器人网关未连接", "", False
        if not parts:
            return False, "none", "消息内容为空", "", False
        policy = self.config.section("policy")
        is_group = target.is_group
        target_openid = (target.group_openid if is_group else target.user_openid) or ""
        ctx = self._latest_ctx_for_target(target, reply_to_msg_id)
        if not target_openid and ctx:
            target_openid = ctx.get("target_openid") if is_group else (ctx.get("sender_openid") or ctx.get("target_openid") or "")
        if not target_openid:
            return False, "none", "缺少目标 openid", "", False

        # 1) 先上传富媒体，拿到 file_info（失败时不发送任何内容）
        resolved_parts: list[dict] = []
        for part in parts:
            if part.get("type") == "media":
                ok_up, file_info, up_err = await self._ensure_media_file_info(target, part)
                if not ok_up:
                    emit("send", f"官方富媒体上传失败：{up_err}", "ERROR")
                    return False, "none", up_err, "", False
                resolved_parts.append({**part, "file_info": file_info})
            else:
                resolved_parts.append(part)

        # 1.5) 可选 markdown / keyboard（QQ 官方扩展，下游通过 send_* 的透传参数）：
        #      附在最后一个文本分段上；sender 在 markdown 非空时以 msg_type=2 发送（不带 content，官方要求互斥），
        #      keyboard 随该文本消息一起发送；被动失败转主动重试时仍是同一个 part，因此两次都会带上。
        if keyboard or markdown or message_reference:
            text_idx = -1
            for i, p in enumerate(resolved_parts):
                if p.get("type") == "text":
                    text_idx = i
            if text_idx >= 0:
                if keyboard:
                    resolved_parts[text_idx] = {**resolved_parts[text_idx], "keyboard": keyboard}
                if markdown:
                    resolved_parts[text_idx] = {**resolved_parts[text_idx], "markdown": markdown}
                if message_reference:
                    resolved_parts[text_idx] = {**resolved_parts[text_idx], "message_reference": message_reference}
            elif markdown:
                # 没有任何文本分段（例如只发图片）但带了 markdown：补一个文本分段承载 markdown / 键盘
                extra_part: dict = {"type": "text", "content": ""}
                if keyboard:
                    extra_part["keyboard"] = keyboard
                extra_part["markdown"] = markdown
                if message_reference:
                    extra_part["message_reference"] = message_reference
                resolved_parts.append(extra_part)
            elif message_reference and text_idx < 0:
                emit("send", "消息没有文本分段，引用回复（message_reference）未附加", "DEBUG")
            else:
                emit("send", "消息没有文本分段，keyboard 未附加（按钮只能随文本消息发送）", "DEBUG")

        # 2) 被动回复上下文与可用次数
        now = time.time()
        passive_msg_id: str | None = None
        max_replies = 0
        used_start = 0
        if ctx and ctx.get("msg_id"):
            window = int(policy.get("passive_window_seconds", 3600) or 0)
            age = now - float(ctx.get("ts") or 0)
            scope_match = True
            if is_group and target.group_openid and ctx.get("group_openid") and ctx["group_openid"] != target.group_openid:
                scope_match = False
            if scope_match and age < window:
                max_replies = self._max_passive_for_ctx(ctx, is_group)
                used_start = int(self._passive_seq.get(ctx["msg_id"], 0))
                if used_start < max_replies:
                    passive_msg_id = ctx["msg_id"]
        remaining_passive = max(0, max_replies - used_start) if passive_msg_id else 0

        if allow_proactive is None:
            allow_proactive = bool(policy.get("allow_proactive", True))
        if is_group and not bool(policy.get("proactive_group_enabled", True)):
            allow_proactive = False

        n_parts = len(resolved_parts)
        if remaining_passive < n_parts and not allow_proactive:
            if passive_msg_id:
                err = f"被动回复次数不足（剩余 {remaining_passive} 次，需要 {n_parts} 次）且主动消息已关闭"
            else:
                err = "没有可用于被动回复的官方消息上下文，且主动消息已关闭"
            return False, "none", err, "", False

        echo_window = float(policy.get("echo_guard_seconds", 10) or 10)
        scopes = self._scope_aliases(target)
        any_ok = False
        any_passive = False
        any_proactive = False
        last_msg_id = ""
        echo_texts: list[str] = []

        async def _do_send(part: dict, mode: str, seq: int | None):
            use_msg_id = passive_msg_id if mode == "passive" else None
            use_seq = seq if mode == "passive" else None
            if part.get("type") == "media":
                return await self.sender.send_media(
                    is_group=is_group, target_openid=target_openid, file_info=str(part.get("file_info") or ""),
                    msg_id=use_msg_id, msg_seq=use_seq, mode=mode,
                )
            ref = part.get("message_reference")
            extra = {"message_reference": ref} if ref else None
            result = await self.sender.send_text(
                is_group=is_group, target_openid=target_openid, content=str(part.get("content") or ""),
                msg_id=use_msg_id, msg_seq=use_seq, mode=mode,
                keyboard=part.get("keyboard"), markdown=part.get("markdown"), extra=extra,
            )
            if not result.ok and extra:
                # 引用回复失败（被引用的消息过期 / 不满足引用条件等）：去掉 message_reference 再发一次，保证消息能送达
                emit("send", f"带引用回复的官方消息发送失败（{result.message or '未知错误'}），去掉引用后重试", "WARNING")
                result = await self.sender.send_text(
                    is_group=is_group, target_openid=target_openid, content=str(part.get("content") or ""),
                    msg_id=use_msg_id, msg_seq=use_seq, mode=mode,
                    keyboard=part.get("keyboard"), markdown=part.get("markdown"), extra=None,
                )
            return result

        for idx, part in enumerate(resolved_parts):
            is_media = part.get("type") == "media"
            desc = "富媒体" if is_media else "文本"
            preview = "[富媒体]" if is_media else clamp_text(str(part.get("content") or ""), 80)
            if not is_media and part.get("markdown"):
                preview += "（Markdown" + ("+按钮" if part.get("keyboard") else "") + "）"
            elif not is_media and part.get("keyboard"):
                preview += "（按钮）"
            if not is_media and part.get("message_reference"):
                preview = "↩ " + preview
            use_passive = idx < remaining_passive
            seq = (used_start + idx + 1) if use_passive else None
            result = await _do_send(part, "passive" if use_passive else "proactive", seq)
            if not result.ok and use_passive:
                first_err = result.message or "被动回复失败"
                emit("send", f"官方被动回复失败（{first_err}），尝试主动消息", "WARNING")
                if allow_proactive:
                    result = await _do_send(part, "proactive", None)
                    use_passive = False
                    seq = None
            if result.ok:
                if use_passive and passive_msg_id and seq:
                    self._passive_seq[passive_msg_id] = max(int(self._passive_seq.get(passive_msg_id, 0)), seq)
                    any_passive = True
                else:
                    any_proactive = True
                any_ok = True
                if result.msg_id:
                    last_msg_id = result.msg_id
                if not is_media:
                    md = part.get("markdown")
                    if md:
                        md_text = md.get("content") if isinstance(md, dict) else md
                        echo_texts.append(str(md_text or ""))
                    else:
                        echo_texts.append(str(part.get("content") or ""))
                seq_note = f"，msg_seq={seq}" if seq else ""
                emit(
                    "send",
                    f"官方消息已发送（{'被动回复' if use_passive else '主动消息'}，{desc}{seq_note}）：{preview}",
                    "INFO", mode="passive" if use_passive else "proactive",
                )
            else:
                err = result.message or f"{desc}发送失败"
                emit(
                    "send", f"官方{desc}发送失败（{'被动回复' if use_passive else '主动消息'}）：{err}", "ERROR",
                    mode="passive" if use_passive else "proactive", code=result.code,
                )
                if echo_texts:
                    self._record_sent_echo(scopes, echo_texts, echo_window)
                if any_ok:
                    return False, ("mixed" if any_passive else "proactive"), f"部分消息已发送，但{desc}发送失败：{err}", last_msg_id, True
                return False, ("passive" if use_passive else "proactive"), err, last_msg_id, False

        if echo_texts:
            self._record_sent_echo(scopes, echo_texts, echo_window)
        if any_passive and any_proactive:
            mode_sum = "mixed"
        elif any_proactive:
            mode_sum = "proactive"
        else:
            mode_sum = "passive"
        return True, mode_sum, "", last_msg_id, False

    def _record_sent_echo(self, scopes: list[str], texts: list[str], window: float) -> None:
        for t in texts:
            if t and t.strip():
                self.echo.record(scopes, strip_official_at_tokens(t), window)

    # ---- 富媒体（图片 / 语音 / 视频 / 文件）----
    def _media_spec_from_segment(self, seg_type: str, data: dict) -> dict:
        """把 OneBot 媒体段解析为上传描述：http(s) url 或 base64 数据（<=5MB）。失败返回 {"error": "..."}。"""
        ft_map = {"image": 1, "video": 2, "record": 3, "file": 4}
        kind_cn = {"image": "图片", "video": "视频", "record": "语音", "file": "文件"}.get(seg_type, "媒体")
        file_type = ft_map.get(seg_type, 1)
        url = str(data.get("url") or "").strip()
        file_val = str(data.get("file") or "").strip()
        name = str(data.get("name") or data.get("filename") or "").strip()
        low = file_val.lower()
        if not url and low.startswith(("http://", "https://")):
            url = file_val
        if url:
            return {"file_type": file_type, "url": url, "file_name": name or url.split("?")[0].rsplit("/", 1)[-1] or seg_type}

        b64: str | None = None
        if low.startswith("base64://"):
            b64 = file_val[len("base64://"):].strip()
        elif low.startswith("base64,"):
            b64 = file_val.split(",", 1)[1].strip()
        elif low.startswith("data:") and "," in file_val:
            b64 = file_val.split(",", 1)[1].strip()
        elif file_val and not low.startswith(("file://", "/", "\\")) and len(file_val) > 256 and re.fullmatch(r"[A-Za-z0-9+/=\s]+", file_val):
            b64 = file_val
        if b64:
            if b64.lower().startswith("data:") and "," in b64:
                b64 = b64.split(",", 1)[1].strip()
            try:
                cleaned = re.sub(r"\s+", "", b64)
                try:
                    raw = base64.b64decode(cleaned, validate=False)
                except Exception:
                    raw = base64.urlsafe_b64decode(cleaned + "=" * (-len(cleaned) % 4))
            except Exception:
                return {"error": f"{kind_cn}的 base64 数据解析失败"}
            if not raw:
                return {"error": f"{kind_cn}的 base64 数据为空"}
            return self._media_spec_from_bytes(seg_type, file_type, raw, name, kind_cn)

        # 本地文件路径（file:// 或绝对/相对路径）
        local_candidates: list[Path] = []
        if low.startswith("file://"):
            try:
                from urllib.parse import unquote, urlparse as _urlparse
                p = Path(unquote(_urlparse(file_val).path))
                if sys.platform.startswith("win") and re.match(r"^/[A-Za-z]:", str(p)):
                    p = Path(str(p)[1:])
                local_candidates.append(p)
            except Exception:
                pass
        elif file_val and not low.startswith("base64"):
            try:
                local_candidates.append(Path(file_val))
            except Exception:
                pass
        for p in local_candidates:
            try:
                if p.is_file():
                    return self._media_spec_from_bytes(seg_type, file_type, p.read_bytes(), name or p.name, kind_cn)
            except Exception:
                pass

        # 入站图片缓存（file 名 -> url）
        cached = self.image_cache.get(file_val) if file_val else None
        if cached and cached.get("url"):
            return {"file_type": file_type, "url": str(cached["url"]), "file_name": name or cached.get("file") or seg_type}
        return {"error": f"{kind_cn}缺少可用的 url 或 file 数据（支持 http(s) 链接、base64:// 或服务器本地文件路径）"}

    def _media_spec_from_bytes(self, seg_type: str, file_type: int, raw: bytes, name: str, kind_cn: str) -> dict:
        if not raw:
            return {"error": f"{kind_cn}数据为空"}
        if len(raw) > 5 * 1024 * 1024:
            return {"error": f"{kind_cn}超过 5MB 直传上限（{len(raw) / 1048576:.1f} MB），请改用 http(s) 链接或压缩后再发送"}
        ext = self._guess_media_ext(raw, seg_type)
        digest = hashlib.sha1(raw).hexdigest()
        fname = name or f"{seg_type}_{digest[:10]}{ext}"
        if "." not in Path(fname).name:
            fname = fname + ext
        return {
            "file_type": file_type,
            "file_data": base64.b64encode(raw).decode("ascii"),
            "file_name": fname,
            "sha1": digest,
            "size": len(raw),
        }

    @staticmethod
    def _guess_media_ext(raw: bytes, seg_type: str) -> str:
        if raw[:8] == b"\x89PNG\r\n\x1a\n":
            return ".png"
        if raw[:3] == b"\xff\xd8\xff":
            return ".jpg"
        if raw[:6] in (b"GIF87a", b"GIF89a"):
            return ".gif"
        if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
            return ".webp"
        if raw[:2] == b"BM":
            return ".bmp"
        if raw[4:8] == b"ftyp":
            return ".mp4"
        return {"image": ".png", "video": ".mp4", "record": ".silk", "file": ".bin"}.get(seg_type, ".bin")

    async def _download_media_bytes(self, url: str, max_bytes: int = 5 * 1024 * 1024) -> tuple[bool, bytes, str, str]:
        """把 http(s) 资源下载到内存（<=5MB），用于官方 URL 上传失败时的二进制直传重试。"""
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=10.0), follow_redirects=True) as client:
                async with client.stream("GET", url) as resp:
                    if resp.status_code != 200:
                        return False, b"", f"HTTP {resp.status_code}", ""
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in resp.aiter_bytes(65536):
                        total += len(chunk)
                        if total > max_bytes:
                            return False, b"", "文件超过 5MB 直传上限", ""
                        chunks.append(chunk)
                    fname = ""
                    cd = resp.headers.get("content-disposition") or ""
                    m = re.search(r'filename="?([^";]+)"?', cd)
                    if m:
                        fname = m.group(1)
                    return True, b"".join(chunks), "", fname
        except Exception as exc:
            return False, b"", f"{type(exc).__name__}: {exc}", ""

    async def _ensure_media_file_info(self, target: NoticeTarget, media: dict) -> tuple[bool, str, str]:
        """上传富媒体并返回 (ok, file_info, error)。按 目标+类型+资源指纹 缓存 file_info 直到过期。"""
        is_group = target.is_group
        target_openid = (target.group_openid if is_group else target.user_openid) or ""
        if not target_openid:
            return False, "", "缺少目标 openid"
        file_type = int(media.get("file_type") or 1)
        now = time.time()
        src_key = str(media.get("sha1") or "")
        if not src_key:
            src_key = hashlib.sha1(str(media.get("url") or media.get("file_name") or "").encode("utf-8")).hexdigest()
        cache_key = ("g" if is_group else "u", target_openid, file_type, src_key)
        cached = self.media_cache.get(cache_key)
        if cached and cached[1] > now:
            return True, cached[0], ""
        res = await self.sender.upload_media(
            is_group=is_group, target_openid=target_openid, file_type=file_type,
            url=media.get("url"), file_data=media.get("file_data"), file_name=media.get("file_name"),
        )
        if not res.ok and media.get("url"):
            # URL 上传失败（常见原因：官方服务器无法访问内网/本地 URL）：下载到本地后改用二进制直传重试一次
            ok_dl, raw, dl_err, dl_name = await self._download_media_bytes(str(media["url"]))
            if ok_dl:
                seg_type = {1: "image", 2: "video", 3: "record", 4: "file"}.get(file_type, "file")
                kind_cn = {"image": "图片", "video": "视频", "record": "语音", "file": "文件"}.get(seg_type, "媒体")
                spec = self._media_spec_from_bytes(seg_type, file_type, raw, str(media.get("file_name") or dl_name or ""), kind_cn)
                if not spec.get("error"):
                    emit("send", f"官方 URL 上传失败（{res.message}），已改为下载后二进制直传重试", "WARNING")
                    res = await self.sender.upload_media(
                        is_group=is_group, target_openid=target_openid, file_type=file_type,
                        url=None, file_data=spec.get("file_data"), file_name=spec.get("file_name"),
                    )
                    if res.ok:
                        media = {**media, "sha1": spec.get("sha1"), "file_name": spec.get("file_name")}
                        src_key = str(spec.get("sha1") or src_key)
                        cache_key = ("g" if is_group else "u", target_openid, file_type, src_key)
        if not res.ok:
            return False, "", f"富媒体上传失败：{res.message or '未知错误'}"
        data = res.data if isinstance(res.data, dict) else {}
        file_info = str(data.get("file_info") or "")
        if not file_info:
            return False, "", "富媒体上传成功但响应缺少 file_info"
        ttl = safe_int(data.get("ttl"), 0) or 0
        expire = now + (max(60, ttl - 60) if ttl > 0 else 1800)
        if len(self.media_cache) > 500:
            for k in [k for k, v in list(self.media_cache.items()) if v[1] <= now]:
                self.media_cache.pop(k, None)
            while len(self.media_cache) > 500:
                self.media_cache.pop(next(iter(self.media_cache)))
        self.media_cache[cache_key] = (file_info, expire)
        return True, file_info, ""

    # ---- 绑定指令 ----
    def _target_from_official(self, msg: OfficialMessage, gm: dict | None, um: dict | None) -> NoticeTarget:
        return NoticeTarget(
            is_group=msg.is_group,
            group_openid=msg.group_openid,
            user_openid=msg.author_openid,
            msg_id=msg.msg_id,
            real_group_id=int(gm["group_id"]) if gm and gm.get("status") == "confirmed" and gm.get("group_id") else None,
            real_user_id=int(um["qq_id"]) if um and um.get("status") == "confirmed" and um.get("qq_id") else None,
        )

    async def _handle_bind_command(self, msg: OfficialMessage, text: str, cmd: str, gm: dict | None, um: dict | None) -> None:
        security = self.config.section("security")
        args = text[len(cmd):].strip().lower()
        is_group = msg.is_group
        if is_group and gm is None:
            gm = self.mapping.ensure_group(msg.group_openid or "")
        if um is None:
            um = self.mapping.ensure_user(msg.author_openid, openid_type=msg.openid_type, touch=False)
        target = self._target_from_official(msg, gm, um)
        if args in ("我", "me", "个人", "user"):
            kind = "user"
        elif args in ("群", "group"):
            kind = "group"
        else:
            kind = "group" if (is_group and (not gm or gm.get("status") != "confirmed")) else "user"

        replied = ""
        if kind == "group" and not is_group:
            replied = f"群绑定码请在官方群内 @机器人 发送 {cmd} 获取。"
            await self._send_official_text_ex(target, replied, msg.msg_id, allow_proactive=False)
        elif kind == "user" and um.get("status") == "confirmed" and um.get("qq_id") and args not in ("我", "me", "个人", "user"):
            replied = f"你已经绑定 QQ {um['qq_id']}，无需重复绑定。"
            await self._send_official_text_ex(target, replied, msg.msg_id, allow_proactive=False)
        else:
            ttl_minutes = max(1, int(security.get("bind_code_ttl", 900) or 900) // 60)
            if kind == "group":
                bc = self.bindcodes.create("group", msg.group_openid or "", "group_openid", group_openid=msg.group_openid or "")
                place = "群"
            else:
                bc = self.bindcodes.create("user", msg.author_openid, msg.openid_type, group_openid=msg.group_openid or "")
                place = "私聊（或群内）"
            template = str(security.get("bind_reply_text") or "请在 OneBot 所在{place}发送以下绑定码：\n{code}\n有效期 {minutes} 分钟，仅可使用一次。")
            replied = template.replace("{code}", bc["code"]).replace("{minutes}", str(ttl_minutes)).replace("{place}", place)
            await self._send_official_text_ex(target, replied, msg.msg_id, allow_proactive=False)
            emit("bindcode", f"已生成{'群' if kind == 'group' else '用户'}绑定码 {bc['code']}（openid={bc['openid']}，{ttl_minutes} 分钟有效）", "INFO")

        self._record(
            direction="inbound", source="official", status="bind_command", official_msg_id=msg.msg_id,
            group_openid=msg.group_openid or "", group_id=target.real_group_id, sender_openid=msg.author_openid,
            user_id=target.real_user_id, text_summary=clamp_text(text, 200),
            extra={"event_type": msg.event_type, "command": cmd, "reply": clamp_text(replied, 200)},
        )
        emit("message", f"[绑定指令] {'群' if is_group else '私聊'} {msg.group_openid or msg.author_openid}：{clamp_text(text, 60)} → 已回复", "INFO")

    async def _run_notice_for_official(self, msg: OfficialMessage, gm: dict | None, um: dict | None) -> None:
        target = NoticeTarget(
            is_group=msg.is_group,
            group_openid=msg.group_openid,
            user_openid=msg.author_openid,
            msg_id=msg.msg_id,
            real_group_id=int(gm["group_id"]) if gm and gm.get("status") == "confirmed" and gm.get("group_id") else None,
            real_user_id=int(um["qq_id"]) if um and um.get("status") == "confirmed" and um.get("qq_id") else None,
        )
        res = await self.notice.handle(target)
        if not res.get("handled"):
            if res.get("detail") and res.get("scenario") and "冷却" not in str(res.get("detail")):
                emit("notice", f"掉线提示未处理：{res.get('detail')}", "DEBUG")
            return
        self._record(
            direction="notice", source=str(res.get("channel") or "none"),
            status="sent" if res.get("sent") else "failed", official_msg_id=msg.msg_id,
            group_openid=msg.group_openid or "", group_id=target.real_group_id,
            sender_openid=msg.author_openid, user_id=target.real_user_id,
            text_summary=clamp_text(res.get("text") or "", 200), error=str(res.get("detail") or "")[:512],
            extra={"scenario": res.get("scenario"), "channel": res.get("channel"), "mode": res.get("mode")},
        )
        if res.get("scenario") == "both_down":
            self._add_alert("error", "官方机器人与 OneBot 均掉线", str(res.get("detail") or ""))
            self.ws_hub.emit_from_thread({"type": "notify", "data": {"level": "error", "title": "组件全部掉线", "message": "官方机器人与 OneBot 均已掉线，无法向外发送掉线提示，请查看诊断页面。"}})

    # ================================================================== OneBot 上联入站
    async def _on_onebot_event(self, payload: dict, conn) -> None:
        post_type = payload.get("post_type")
        if post_type == "message":
            await self._handle_onebot_message(payload)
        elif post_type == "notice":
            await self._handle_onebot_notice(payload)
        elif post_type == "request":
            await self._handle_onebot_request(payload)
        elif post_type == "meta_event":
            return
        else:
            emit("onebot", f"未知 OneBot 上联事件 post_type={post_type}，原始：{clamp_text(jdumps(payload), 500)}", "WARNING")

    async def _handle_onebot_message(self, payload: dict) -> None:
        message_type = str(payload.get("message_type") or "")
        is_group = message_type == "group"
        sender_id = safe_int(payload.get("user_id")) or 0
        group_id = safe_int(payload.get("group_id")) if is_group else None
        if sender_id <= 0:
            return
        # (a) 野机自身消息
        self_id_wild = int(self.uplink.self_id or 0)
        if self_id_wild and sender_id == self_id_wild:
            emit("dedupe", f"回环防护：忽略野机自身消息（sender={sender_id}）", "DEBUG")
            return
        # (b) 忽略名单
        ignore_ids = set()
        for x in self.config.get("uplink", "ignore_sender_ids", default=[]) or []:
            v = safe_int(x)
            if v:
                ignore_ids.add(v)
        if sender_id in ignore_ids:
            emit("dedupe", f"回环防护：发送者 {sender_id} 在 ignore_sender_ids 中，已丢弃", "DEBUG")
            return

        raw_message_raw = payload.get("message")
        if raw_message_raw is None:
            raw_message_raw = payload.get("raw_message")
        segments = normalize_segments(raw_message_raw)
        text_summary = segments_to_text(segments) or "[非文本消息]"
        fp_text = segments_fingerprint_text(segments)

        # 身份码消费
        bc = self.bindcodes.find_active(text_summary)
        if bc:
            handled = await self._consume_bind_code_from_onebot(bc, payload, sender_id, group_id if is_group else None, message_type)
            if handled:
                self._record(
                    direction="inbound", source="onebot", status="bind_command",
                    group_openid="", group_id=group_id if is_group else None, user_id=sender_id,
                    text_summary=clamp_text(text_summary, 200), extra={"bind_code": bc["code"], "kind": bc["kind"]},
                )
                return

        gm = None
        um = None
        if is_group and group_id:
            gm = self.mapping.group_by_real_id(int(group_id))
            if gm:
                um = self.mapping.user_openid_for_qq_in_group(sender_id, gm["group_openid"])
        else:
            um = self.mapping.user_by_qq(sender_id)
            # 仅采用单聊 (user_openid) 映射作为 C2C 去重/关联依据
            if um and um.get("openid_type") != "user_openid":
                # 仍保留映射信息用于 x_bridge，但不强制
                pass

        group_openid = gm["group_openid"] if gm else None
        unified_group_key = group_openid if group_openid else (f"user:{um['openid']}" if (not is_group and um) else f"onebot:{group_id if is_group else sender_id}")
        unified_user_key = um["openid"] if (um and (not is_group or group_openid)) else f"onebot:{sender_id}"

        if is_group:
            mode = self._group_mode(group_openid, int(group_id) if group_id else None)
        else:
            # 单聊：默认走 merge（与官方 C2C 做弱/强指纹去重）；per_group_overrides 可用 user:{openid} / user:{qq} 覆盖
            overrides = self.config.get("policy", "per_group_overrides", default={}) or {}
            override = None
            if um:
                override = overrides.get(f"user:{um['openid']}")
            if override is None:
                override = overrides.get(f"user:{sender_id}")
            if override in NO_GROUP_OVERRIDE:
                mode = override
            else:
                default_mode = str(self.config.get("policy", "inbound_mode", default="merge") or "merge")
                mode = default_mode if default_mode in NO_GROUP_OVERRIDE else "merge"
            if mode == "official_only":
                # 单聊不按 official_only 丢弃野机私聊（无法判断是否与官方 C2C 同一会话），改为 merge 去重
                mode = "merge"

        if is_group and mode == "official_only":
            self._record(direction="inbound", source="onebot", status="dropped", group_id=group_id, user_id=sender_id,
                         text_summary=clamp_text(text_summary, 200), extra={"mode": mode, "reason": "official_only"})
            emit("router", f"该群入站模式为 official_only，野机消息已忽略（群 {group_id}）", "INFO")
            return

        # (d) 回环防护：自身发送内容
        echo_scopes = []
        if is_group and group_id:
            echo_scopes.append(str(group_id))
            if group_openid:
                echo_scopes.append(group_openid)
        else:
            echo_scopes.append(f"user:{sender_id}")
            if um:
                echo_scopes.append(f"user:{um['openid']}")
        echo_text = segments_to_text(segments, include_at=False)
        if self.echo.hit(echo_scopes, echo_text):
            self._record(direction="inbound", source="onebot", status="dropped", group_id=group_id, user_id=sender_id,
                         text_summary=clamp_text(text_summary, 200), error="回环防护：与桥接自身发送内容一致",
                         extra={"reason": "echo_guard"})
            emit("dedupe", f"回环防护：野机消息与桥接自身发送内容一致，已丢弃（{clamp_text(text_summary, 60)}）", "INFO")
            return

        async def push() -> None:
            evt = await self._push_onebot_message(payload, segments, is_group, group_id, sender_id, gm, um)
            self._record(
                direction="inbound", source="onebot", status="pushed", onebot_message_id=evt["message_id"],
                group_openid=group_openid or "", group_id=group_id, sender_openid=um["openid"] if um else "",
                user_id=sender_id, text_summary=clamp_text(text_summary, 200),
                extra={"mode": mode, "segments": evt.get("message"), "sender": evt.get("sender"),
                       "message_id": evt.get("message_id"), "wild_message_id": payload.get("message_id")},
            )
            if self.notice.current_scenario():
                target = NoticeTarget(
                    is_group=is_group, group_openid=group_openid,
                    user_openid=um["openid"] if um else "",
                    real_group_id=int(group_id) if is_group and group_id else None,
                    real_user_id=sender_id,
                )
                self._spawn(self._run_notice_for_onebot(target))

        window = float(self.config.get("policy", "dedupe_window", default=1.5) or 0)
        if mode == "merge" and window > 0:
            fp, preference = self._dedupe_plan_onebot(is_group, group_openid, um, fp_text)
            result = await self.dedupe.submit(fp, "onebot", window, preference, push)
            if result == "dedup":
                self._record(direction="inbound", source="onebot", status="dedup", group_id=group_id, user_id=sender_id,
                             group_openid=group_openid or "", text_summary=clamp_text(text_summary, 200),
                             extra={"mode": mode, "fingerprint": fp[:12]})
        else:
            await push()

    async def _push_onebot_message(
        self, payload: dict, segments: list[dict], is_group: bool, group_id: int | None, sender_id: int,
        gm: dict | None, um: dict | None,
    ) -> dict:
        sender_raw = payload.get("sender") if isinstance(payload.get("sender"), dict) else {}
        nickname = str(sender_raw.get("nickname") or "")
        card = str(sender_raw.get("card") or "")
        role = str(sender_raw.get("role") or "member")
        title = str(sender_raw.get("title") or "")
        if is_group and group_id and (not nickname or not card):
            mi = self.mapping.member_info(int(group_id), sender_id)
            if mi:
                nickname = nickname or str(mi.get("nickname") or "")
                card = card or str(mi.get("card") or "")
                title = title or str(mi.get("title") or "")
                if role not in ("owner", "admin", "member"):
                    role = str(mi.get("role") or "member")
        if um and um.get("status") == "confirmed":
            nickname = nickname or str(um.get("nickname") or "")
            card = card or str(um.get("card") or "")
            if role not in ("owner", "admin", "member"):
                role = str(um.get("role") or "member")
        if role not in ("owner", "admin", "member"):
            role = "member"

        out_segments = [clean_segment_for_output(s) for s in segments]
        raw_message = str(payload.get("raw_message") or segments_to_cq(out_segments))
        x_bridge = {
            "source": "onebot",
            "official_msg_id": "",
            "openid": um["openid"] if um else "",
            "openid_type": um.get("openid_type", "") if um else "",
            "mapped": bool(um and um.get("status") == "confirmed" and um.get("qq_id")),
            "group_openid": gm["group_openid"] if gm else "",
            "group_mapped": bool(gm and gm.get("status") == "confirmed"),
        }
        sender = build_sender(user_id=sender_id, nickname=nickname, card=card, role=role, title=title)
        evt = build_message_event(
            message_type="group" if is_group else "private",
            sub_type=str(payload.get("sub_type") or ("normal" if is_group else "friend")),
            self_id=self.get_self_id(),
            message_id=0,
            user_id=sender_id,
            group_id=int(group_id) if group_id else None,
            message=out_segments,
            raw_message=raw_message,
            sender=sender,
            time_ts=float(payload.get("time") or time.time()),
            font=int(payload.get("font") or 0),
            x_bridge=x_bridge,
        )
        mid = self.mapping.alloc_message_id(
            official_msg_id=None, payload={}, source="onebot",
            group_openid=gm["group_openid"] if gm else "", sender_openid=um["openid"] if um else "",
        )
        evt["message_id"] = mid
        self.mapping.set_message_payload(mid, evt)
        await self.downlink.broadcast_event(evt)
        where = f"群 {group_id}" if is_group else f"私聊 {sender_id}"
        emit("message", f"[野机→下游] {where} {card or nickname or sender_id}：{clamp_text(segments_to_text(out_segments), 120)}", "INFO", message_id=mid)
        return evt

    async def _run_notice_for_onebot(self, target: NoticeTarget) -> None:
        res = await self.notice.handle(target)
        if not res.get("handled"):
            return
        self._record(
            direction="notice", source=str(res.get("channel") or "none"),
            status="sent" if res.get("sent") else "failed", group_openid=target.group_openid or "",
            group_id=target.real_group_id, user_id=target.real_user_id,
            text_summary=clamp_text(res.get("text") or "", 200), error=str(res.get("detail") or "")[:512],
            extra={"scenario": res.get("scenario"), "channel": res.get("channel"), "mode": res.get("mode")},
        )
        if res.get("scenario") == "both_down":
            self._add_alert("error", "官方机器人与 OneBot 均掉线", str(res.get("detail") or ""))

    async def _consume_bind_code_from_onebot(self, bc: dict, payload: dict, sender_id: int, group_id: int | None, message_type: str) -> bool:
        if bc["kind"] == "group":
            if message_type != "group" or not group_id:
                emit("bindcode", "检测到群绑定码，但该消息不是群消息。群绑定码请在野机所在的群内发送。", "WARNING")
                return False
            if not self.bindcodes.consume(bc["id"], f"onebot:group:{group_id}:user:{sender_id}"):
                return False
            try:
                gm = self.mapping.bind_group(bc["openid"], int(group_id), source="token", status="confirmed", confidence=1.0)
            except ValueError as exc:
                emit("bindcode", f"身份码绑定失败：{exc}", "WARNING")
                return True
            emit("bindcode", f"身份码绑定成功：真实群号 {group_id} ↔ 官方群 openid={bc['openid']}", "INFO")
            await self._send_bind_success("group", gm.get("group_name") or str(group_id), int(group_id), bc)
            self.ws_hub.emit_from_thread({"type": "mappings_changed"})
            return True
        # 用户码
        if not self.bindcodes.consume(bc["id"], f"onebot:{message_type}:{group_id or ''}:user:{sender_id}"):
            return False
        sender = payload.get("sender") if isinstance(payload.get("sender"), dict) else {}
        nickname = str(sender.get("nickname") or "")
        card = str(sender.get("card") or "")
        role = str(sender.get("role") or "member")
        try:
            self.mapping.bind_user(
                bc["openid"], int(sender_id), source="token", status="confirmed", confidence=1.0,
                nickname=nickname or None, card=card or None, role=role if role in ("owner", "admin", "member") else None,
            )
        except ValueError as exc:
            emit("bindcode", f"身份码绑定失败：{exc}", "WARNING")
            return True
        emit("bindcode", f"身份码绑定成功：真实 QQ {sender_id} ↔ openid={bc['openid']}", "INFO")
        await self._send_bind_success("user", card or nickname or str(sender_id), int(sender_id), bc)
        self.ws_hub.emit_from_thread({"type": "mappings_changed"})
        return True

    async def _send_bind_success(self, kind: str, name: str, real_id: int, bc: dict) -> None:
        security = self.config.section("security")
        if not security.get("bind_success_reply", True):
            return
        if not self.gateway.connected:
            emit("bindcode", "绑定成功，但官方机器人不在线，无法发送回执", "INFO")
            return
        text = str(security.get("bind_success_text") or "绑定成功：{name}（{real_id}）").replace("{name}", name).replace("{real_id}", str(real_id))
        target: NoticeTarget | None = None
        if kind == "group":
            group_openid = bc["openid"]
            target = NoticeTarget(is_group=True, group_openid=group_openid, real_group_id=real_id)
        else:
            group_openid = bc.get("group_openid") or ""
            gm = self.mapping.get_group(group_openid) if group_openid else None
            if gm and gm.get("status") == "confirmed" and gm.get("group_id"):
                target = NoticeTarget(is_group=True, group_openid=group_openid, real_group_id=int(gm["group_id"]))
            else:
                target = NoticeTarget(is_group=False, user_openid=bc["openid"], real_user_id=real_id)
        ok, mode, err = await self._send_official_text(target, text, None, None)
        if ok:
            emit("bindcode", f"已发送绑定成功回执（{mode}）：{name}（{real_id}）", "INFO")
        else:
            emit("bindcode", f"发送绑定成功回执失败：{err}", "INFO")

    async def _handle_onebot_notice(self, payload: dict) -> None:
        group_id = safe_int(payload.get("group_id"))
        gm = self.mapping.group_by_real_id(int(group_id)) if group_id else None
        mode = self._group_mode(gm["group_openid"] if gm else None, int(group_id) if group_id else None)
        if mode != "onebot_only":
            emit("onebot", f"收到野机 notice 事件（{payload.get('notice_type')}），当前入站模式 {mode}，由官方侧事件负责，已忽略", "DEBUG")
            return
        evt = dict(payload)
        evt["self_id"] = self.get_self_id()
        if "time" not in evt:
            evt["time"] = int(time.time())
        await self.downlink.broadcast_event(evt)

    async def _handle_onebot_request(self, payload: dict) -> None:
        emit("onebot", f"收到野机 request 事件（{payload.get('request_type')}）：{clamp_text(jdumps(payload), 300)}", "INFO")
        group_id = safe_int(payload.get("group_id"))
        gm = self.mapping.group_by_real_id(int(group_id)) if group_id else None
        mode = self._group_mode(gm["group_openid"] if gm else None, int(group_id) if group_id else None)
        if mode != "onebot_only":
            return
        evt = dict(payload)
        evt["self_id"] = self.get_self_id()
        await self.downlink.broadcast_event(evt)

    # ================================================================== 下游动作入口
    async def handle_action(self, action: str, params: dict, client: dict) -> dict:
        return await self.actions.handle(action, params, client)

    # ================================================================== 出站代发
    def _at_resolver_for_group(self, gm: dict):
        def resolver(qq: str) -> str:
            v = safe_int(qq)
            if v is None:
                return ""
            um = self.mapping.user_openid_for_qq_in_group(v, gm["group_openid"])
            if um:
                return um["openid"]
            um2 = self.mapping.resolve_user(v)
            if um2 and um2.get("status") == "confirmed":
                return um2["openid"]
            return ""
        return resolver

    def _health_failure(self) -> tuple[int, str]:
        cfg = self.config.section("offline_notice")
        retcode = int(cfg.get("action_fail_retcode", 1404) or 1404)
        if self.health.official_online and self.health.onebot_online:
            return retcode, ""
        component = "官方机器人" if not self.health.official_online and not self.health.onebot_online else ("官方机器人" if not self.health.official_online else "OneBot")
        template = str(cfg.get("action_fail_wording") or "出现错误，请联系管理员（{component} 已掉线）")
        wording = template.replace("{component}", component).replace("{time}", fmt_time())
        return retcode, wording

    def _prepare_outbound_parts(self, segments: list[dict], at_resolver, auto_escape: bool = False) -> tuple[list[dict], str]:
        """把 OneBot 消息段转成官方发送分段：文本（含 at 转 <@openid>）与富媒体（图片等，稍后上传）。"""
        if auto_escape:
            text = segments_to_text(segments).strip()
            return ([{"type": "text", "content": text}] if text else []), ""
        parts: list[dict] = []
        buf: list[str] = []

        def flush() -> None:
            if buf:
                text = "".join(buf).strip()
                buf.clear()
                if text:
                    parts.append({"type": "text", "content": text})

        for seg in segments or []:
            t = str(seg.get("type") or "text")
            data = seg.get("data") if isinstance(seg.get("data"), dict) else {}
            if t == "text":
                buf.append(str(data.get("text", "")))
            elif t == "reply":
                continue
            elif t == "at":
                qq = str(data.get("qq", ""))
                if qq.lower() in ("all", "everyone"):
                    buf.append("<qqbot-at-everyone />")
                else:
                    resolved = at_resolver(qq) if at_resolver else ""
                    buf.append(f"<@{resolved}>" if resolved else f"@{qq}")
            elif t in ("image", "record", "video", "file"):
                flush()
                spec = self._media_spec_from_segment(t, data)
                if spec.get("error"):
                    return [], str(spec["error"])
                parts.append({"type": "media", **spec})
            elif t == "face":
                buf.append("[表情]")
            elif t in ("json", "xml"):
                buf.append("[卡片消息]")
            else:
                buf.append(f"[{t}]")
        flush()
        return parts, ""

    async def outbound_send_group(
        self, group_id: int, segments: list[dict], auto_escape: bool = False,
        keyboard: dict | None = None, markdown: str | dict | None = None,
        message_reference: dict | None = None, meta: dict | None = None,
    ) -> dict:
        policy = self.config.section("policy")
        gm = self.mapping.resolve_group(group_id)
        if not gm or gm.get("status") != "confirmed" or not gm.get("group_id"):
            return {"ok": False, "retcode": 1404, "message": f"群 {group_id} 未绑定真实群号，无法发送（未绑定）"}
        real_gid = int(gm["group_id"])
        openid = gm["group_openid"]
        whitelist = [int(x) for x in (policy.get("whitelist") or []) if safe_int(x) is not None]
        blacklist = [int(x) for x in (policy.get("blacklist") or []) if safe_int(x) is not None]
        if blacklist and (real_gid in blacklist or int(group_id) in blacklist):
            return {"ok": False, "retcode": 1403, "message": "该群在黑名单中，禁止发送"}
        if whitelist and not (real_gid in whitelist or int(group_id) in whitelist):
            return {"ok": False, "retcode": 1403, "message": "该群不在白名单中，禁止发送"}
        limit = int(policy.get("auto_reply_limit", 30) or 0)
        if not self.rate.allow(f"send:group:{openid}", limit, 60):
            return {"ok": False, "retcode": 1400, "message": f"该群每分钟自动回复数已达上限（{limit}）"}

        parts, prep_err = self._prepare_outbound_parts(segments, self._at_resolver_for_group(gm), auto_escape)
        if prep_err:
            return {"ok": False, "retcode": 1400, "message": prep_err}
        if not parts:
            return {"ok": False, "retcode": 1400, "message": "消息内容为空"}
        if any(s.get("type") == "reply" for s in segments):
            emit("segment", "下游消息包含 reply 段，官方接口不支持引用回复，已丢弃该段", "WARNING")
        summary = segments_to_text(segments) or ("[富媒体消息]" if any(p.get("type") == "media" for p in parts) else "")
        fallback_segments = [clean_segment_for_output(s) for s in segments]
        display_segments = self._display_outbound_segments(segments)
        target = NoticeTarget(is_group=True, group_openid=openid, real_group_id=real_gid)

        async def fallback():
            return await self.uplink.send_group_msg(real_gid, fallback_segments)

        return await self._deliver_outbound(target, parts, fallback, f"群 {real_gid}", summary=summary, keyboard=keyboard, markdown=markdown, display_segments=display_segments, message_reference=message_reference, meta=meta)

    async def outbound_send_private(
        self, user_id: int, segments: list[dict], auto_escape: bool = False,
        keyboard: dict | None = None, markdown: str | dict | None = None,
        message_reference: dict | None = None, meta: dict | None = None,
    ) -> dict:
        um = self.mapping.resolve_user(user_id)
        if not um or um.get("status") != "confirmed" or not um.get("qq_id"):
            return {"ok": False, "retcode": 1404, "message": f"用户 {user_id} 未绑定真实 QQ 号，无法发送（未绑定）"}
        qq = int(um["qq_id"])
        preferred = self.mapping.user_by_qq(qq) or um
        target_openid = preferred["openid"] if preferred.get("openid_type") == "user_openid" else um["openid"]

        def resolver(q: str) -> str:
            v = safe_int(q)
            u = self.mapping.resolve_user(v) if v is not None else None
            return u["openid"] if u and u.get("status") == "confirmed" else ""

        parts, prep_err = self._prepare_outbound_parts(segments, resolver, auto_escape)
        if prep_err:
            return {"ok": False, "retcode": 1400, "message": prep_err}
        if not parts:
            return {"ok": False, "retcode": 1400, "message": "消息内容为空"}
        if any(s.get("type") == "reply" for s in segments):
            emit("segment", "下游消息包含 reply 段，官方接口不支持引用回复，已丢弃该段", "WARNING")
        summary = segments_to_text(segments) or ("[富媒体消息]" if any(p.get("type") == "media" for p in parts) else "")
        fallback_segments = [clean_segment_for_output(s) for s in segments]
        display_segments = self._display_outbound_segments(segments)
        target = NoticeTarget(is_group=False, user_openid=target_openid, real_user_id=qq)

        async def fallback():
            return await self.uplink.send_private_msg(qq, fallback_segments)

        return await self._deliver_outbound(target, parts, fallback, f"QQ {qq}", summary=summary, keyboard=keyboard, markdown=markdown, display_segments=display_segments, message_reference=message_reference, meta=meta)

    async def _deliver_outbound(
        self, target: NoticeTarget, parts: list[dict], fallback_fn, label: str, summary: str = "",
        keyboard: dict | None = None, markdown: str | dict | None = None,
        display_segments: list[dict] | None = None,
        message_reference: dict | None = None, meta: dict | None = None,
    ) -> dict:
        policy = self.config.section("policy")
        errors: list[str] = []
        summary_text = summary or "[消息]"
        if display_segments is None:
            display_segments = self._parts_to_display_segments(parts)
        bot_sender = build_sender(user_id=self.get_self_id(), nickname=self.bot_nickname(), role="member")
        extra_meta = dict(meta or {})
        if self.gateway.connected:
            ok, mode_used, err, off_msg_id, partial = await self._send_official_parts_ex(
                target, parts, None, None, keyboard=keyboard, markdown=markdown, message_reference=message_reference
            )
            if ok:
                mid = self.mapping.alloc_message_id(
                    official_msg_id=None, payload={}, source="official",
                    group_openid=target.group_openid or "", sender_openid=target.user_openid or "",
                )
                self.mapping.set_message_payload(mid, self._outbound_payload(mid, target, summary_text))
                self._record(
                    direction="outbound", source="official", status="sent", official_msg_id=off_msg_id or "",
                    onebot_message_id=mid, group_openid=target.group_openid or "", group_id=target.real_group_id,
                    sender_openid=target.user_openid or "", user_id=target.real_user_id,
                    text_summary=clamp_text(summary_text, 200),
                    extra={**extra_meta, "mode": mode_used, "label": label, "segments": display_segments, "sender": bot_sender},
                )
                emit("send", f"下游代发成功（官方/{mode_used}）→ {label}：{clamp_text(summary_text, 80)}", "INFO", mode=mode_used)
                return {"ok": True, "mode": mode_used, "message_id": mid, "retcode": 0, "message": ""}
            errors.append(err or "官方发送失败")
            emit("send", f"官方代发失败（{label}）：{err}", "WARNING")
            if partial:
                retcode, wording = self._health_failure()
                msg = f"发送失败（部分消息已发出，未回退野机）：{err}"
                if wording:
                    msg = f"{wording}：{msg}"
                self._record(
                    direction="outbound", source="official", status="failed", error=str(err)[:512],
                    group_openid=target.group_openid or "", group_id=target.real_group_id,
                    sender_openid=target.user_openid or "", user_id=target.real_user_id,
                    text_summary=clamp_text(summary_text, 200),
                    extra={**extra_meta, "label": label, "partial": True, "retcode": retcode, "segments": display_segments, "sender": bot_sender, "mode": "none"},
                )
                return {"ok": False, "retcode": retcode or 1404, "message": msg, "mode": "none"}
        else:
            errors.append("官方机器人未连接")

        if bool(policy.get("fallback_to_onebot", False)):
            if self.uplink.is_connected:
                ok_fb, data, msg = await fallback_fn()
                if ok_fb:
                    mid = self.mapping.alloc_message_id(
                        official_msg_id=None, payload={}, source="onebot",
                        group_openid=target.group_openid or "", sender_openid=target.user_openid or "",
                    )
                    self.mapping.set_message_payload(mid, self._outbound_payload(mid, target, summary_text, source="onebot"))
                    self._record(
                        direction="outbound", source="onebot", status="sent", onebot_message_id=mid,
                        group_openid=target.group_openid or "", group_id=target.real_group_id,
                        sender_openid=target.user_openid or "", user_id=target.real_user_id,
                        text_summary=clamp_text(summary_text, 200),
                        extra={**extra_meta, "mode": "fallback", "label": label, "segments": display_segments, "sender": bot_sender,
                               "wild_message_id": (data.get("message_id") if isinstance(data, dict) else None)},
                    )
                    emit("send", f"官方代发失败，已回退野机发送（fallback）→ {label}", "WARNING", mode="fallback")
                    return {"ok": True, "mode": "fallback", "message_id": mid, "retcode": 0, "message": ""}
                errors.append(f"野机回退失败：{msg}")
            else:
                errors.append("野机不在线，无法回退")
        else:
            errors.append("未开启 fallback_to_onebot")

        retcode, wording = self._health_failure()
        detail = "；".join(e for e in errors if e)
        message = wording or "发送失败"
        if detail:
            message = f"{message}：{detail}" if wording else detail
        self._record(
            direction="outbound", source="official", status="failed", error=detail[:512],
            group_openid=target.group_openid or "", group_id=target.real_group_id,
            sender_openid=target.user_openid or "", user_id=target.real_user_id,
            text_summary=clamp_text(summary_text, 200),
            extra={**extra_meta, "label": label, "retcode": retcode, "segments": display_segments, "sender": bot_sender, "mode": "none", "error": detail[:200]},
        )
        return {"ok": False, "retcode": retcode, "message": message, "mode": "none"}

    @staticmethod
    def _display_outbound_segments(segments: list[dict]) -> list[dict]:
        """发出去的 OneBot 消息段 → 在线对话气泡展示用的精简消息段（保留 at / image url，base64 图片占位）。"""
        out: list[dict] = []
        for seg in segments or []:
            t = str(seg.get("type") or "text")
            d = seg.get("data") if isinstance(seg.get("data"), dict) else {}
            if t == "text":
                txt = str(d.get("text", ""))
                if txt:
                    out.append({"type": "text", "data": {"text": txt}})
            elif t == "at":
                qq = str(d.get("qq", "")).strip()
                if qq:
                    out.append({"type": "at", "data": {"qq": qq}})
            elif t == "image":
                f = str(d.get("file") or d.get("url") or "").strip()
                u = str(d.get("url") or "").strip()
                low = f.lower()
                if low.startswith("http://") or low.startswith("https://"):
                    nd: dict[str, Any] = {"file": f, "url": f}
                elif low.startswith("base64://") or low.startswith("data:"):
                    nd = {"file": "base64://…"}
                else:
                    nd = {"file": f}
                    if u.lower().startswith("http"):
                        nd["url"] = u
                out.append({"type": "image", "data": nd})
            elif t == "reply":
                continue
            else:
                out.append({"type": t, "data": {k: v for k, v in d.items() if not str(k).startswith("_")}})
        return out

    @staticmethod
    def _parts_to_display_segments(parts: list[dict]) -> list[dict]:
        """把官方发送分段（text / media）转成 OneBot 风格消息段，仅用于在线对话气泡展示。"""
        segs: list[dict] = []
        for p in parts or []:
            if p.get("type") == "media":
                ft = int(p.get("file_type") or 1)
                t = {1: "image", 2: "video", 3: "record", 4: "file"}.get(ft, "file")
                d: dict[str, Any] = {}
                if p.get("url"):
                    d["url"] = p.get("url")
                    d["file"] = p.get("url")
                elif p.get("file_name"):
                    d["file"] = p.get("file_name")
                    d["name"] = p.get("file_name")
                if p.get("file_data"):
                    d["file"] = "base64://…"
                segs.append({"type": t, "data": d})
            else:
                segs.append({"type": "text", "data": {"text": str(p.get("content") or "")}})
        return segs

    def _outbound_payload(self, message_id: int, target: NoticeTarget, content: str, source: str = "official") -> dict:
        is_group = target.is_group
        return {
            "time": int(time.time()),
            "self_id": self.get_self_id(),
            "post_type": "message",
            "message_type": "group" if is_group else "private",
            "sub_type": "normal" if is_group else "friend",
            "message_id": int(message_id),
            "user_id": int(self.get_self_id()),
            "message": [{"type": "text", "data": {"text": content}}],
            "raw_message": content,
            "font": 0,
            "sender": build_sender(user_id=self.get_self_id(), nickname=self.bot_nickname(), role="member"),
            "x_bridge": {"source": source, "outbound": True},
            **({"group_id": int(target.real_group_id or 0)} if is_group else {}),
        }
