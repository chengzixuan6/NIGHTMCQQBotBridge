"""组件健康状态：官方机器人 / 野机 OneBot 在线判定（含掉线宽限与心跳超时）。"""
from __future__ import annotations

import time
from dataclasses import dataclass

from ..config import ConfigStore


@dataclass
class HealthSnapshot:
    official_online: bool
    onebot_online: bool
    official_reason: str
    onebot_reason: str


class HealthMonitor:
    def __init__(self, config: ConfigStore):
        self.config = config
        self.official_online = False
        self.onebot_online = False
        self.official_reason = "未连接"
        self.onebot_reason = "未连接"
        self.official_since = time.time()
        self.onebot_since = time.time()
        self._off_since: float | None = None  # 官方断开起点（仅曾经连接过才设置）
        self._ob_off_since: float | None = None
        self._off_ever = False
        self._ob_ever = False
        self._last_raw_offline = False

    def reset(self) -> None:
        self.official_online = False
        self.onebot_online = False
        self.official_reason = "未连接"
        self.onebot_reason = "未连接"
        self._off_since = None
        self._ob_off_since = None
        self._off_ever = False
        self._ob_ever = False

    def update(
        self,
        *,
        official_connected: bool,
        official_reason: str,
        official_token_ok: bool,
        onebot_connected: bool,
        onebot_last_heartbeat: float,
        onebot_mode: str,
        onebot_reason: str,
    ) -> list[dict]:
        """每秒调用一次。返回发生变化的事件列表。"""
        now = time.time()
        health_cfg = self.config.section("health")
        grace_off = float(health_cfg.get("official_offline_after", 5.0) or 0.0)
        grace_ob = float(health_cfg.get("onebot_offline_after", 5.0) or 0.0)
        hb_timeout = float(health_cfg.get("onebot_heartbeat_timeout", 20.0) or 20.0)
        try:
            uplink_hb = float(self.config.get("uplink", "heartbeat_timeout", default=hb_timeout) or hb_timeout)
            hb_timeout = min(hb_timeout, uplink_hb) if uplink_hb > 0 else hb_timeout
        except Exception:
            pass

        events: list[dict] = []

        # ---- 官方机器人 ----
        raw_off = bool(official_connected and official_token_ok)
        if raw_off:
            self._off_ever = True
            self._off_since = None
            new_off = True
            reason = ""
        else:
            if official_connected and not official_token_ok:
                reason = "access_token 无效或已过期"
            else:
                reason = official_reason or "网关未连接"
            if official_connected and not official_token_ok:
                reason = "access_token 无效或已过期"
                new_off = False  # 连接着但 token 无效：立即判定离线
            elif self._off_ever:
                if self._off_since is None:
                    self._off_since = now
                new_off = (now - self._off_since) < grace_off
            else:
                new_off = False
        if new_off != self.official_online:
            self.official_online = new_off
            self.official_since = now
            events.append({"component": "official", "online": new_off, "reason": "" if new_off else reason})
        if not new_off:
            self.official_reason = reason
        else:
            self.official_reason = ""

        # ---- 野机 OneBot ----
        if onebot_connected:
            self._ob_ever = True
            if onebot_mode == "http":
                hb_ok = True
                hb_reason = ""
            else:
                hb_age = now - (onebot_last_heartbeat or 0.0)
                hb_ok = hb_age <= hb_timeout
                hb_reason = f"心跳超时（{int(hb_age)} 秒未收到野机心跳，阈值 {int(hb_timeout)} 秒）"
            if hb_ok:
                self._ob_off_since = None
                new_ob = True
                ob_reason = ""
            else:
                if self._ob_off_since is None:
                    self._ob_off_since = now
                new_ob = (now - self._ob_off_since) < grace_ob
                ob_reason = hb_reason
        else:
            ob_reason = onebot_reason or "上联未连接"
            if self._ob_ever:
                if self._ob_off_since is None:
                    self._ob_off_since = now
                new_ob = (now - self._ob_off_since) < grace_ob
            else:
                new_ob = False
        if new_ob != self.onebot_online:
            self.onebot_online = new_ob
            self.onebot_since = now
            events.append({"component": "onebot", "online": new_ob, "reason": "" if new_ob else ob_reason})
        if not new_ob:
            self.onebot_reason = ob_reason
        else:
            self.onebot_reason = ""

        return events

    def snapshot(self) -> HealthSnapshot:
        return HealthSnapshot(
            official_online=self.official_online,
            onebot_online=self.onebot_online,
            official_reason=self.official_reason,
            onebot_reason=self.onebot_reason,
        )
