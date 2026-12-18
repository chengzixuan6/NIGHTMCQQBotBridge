"""掉线检测后的错误提示（场景一）：文案模板、冷却、渠道分发。"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Awaitable, Callable

from ..config import ConfigStore
from ..logging_setup import emit
from ..util import clamp_text, fmt_time
from .health import HealthMonitor
from .ratelimit import Cooldown

# send_official(target, text, reply_to_msg_id=None, allow_proactive=None) -> (ok, mode, error)
OfficialSendCallback = Callable[["NoticeTarget", str, str | None, bool | None], Awaitable[tuple[bool, str, str]]]


@dataclass
class NoticeTarget:
    is_group: bool
    group_openid: str | None = None
    user_openid: str = ""
    msg_id: str | None = None
    real_group_id: int | None = None
    real_user_id: int | None = None


SCENARIO_COMPONENT = {
    "official_down": "官方机器人",
    "onebot_down": "OneBot",
    "both_down": "官方机器人与 OneBot",
}


class OfflineNoticeManager:
    def __init__(self, config: ConfigStore, health: HealthMonitor, uplink, send_official: OfficialSendCallback):
        self.config = config
        self.health = health
        self.uplink = uplink
        self.send_official = send_official
        self._cooldown = Cooldown()

    def current_scenario(self) -> str | None:
        off = self.health.official_online
        ob = self.health.onebot_online
        if off and ob:
            return None
        if not off and not ob:
            return "both_down"
        return "onebot_down" if off else "official_down"

    def scenario_config(self, scenario: str) -> dict:
        return self.config.get("offline_notice", scenario, default={}) or {}

    def render_text(self, scenario: str, text_override: str | None = None) -> str:
        scn = self.scenario_config(scenario)
        template = text_override if text_override else str(scn.get("text") or "")
        component = SCENARIO_COMPONENT.get(scenario, "")
        return template.replace("{component}", component).replace("{time}", fmt_time())

    def _key(self, scenario: str, target: NoticeTarget) -> str:
        if target.is_group:
            ident = target.group_openid or (str(target.real_group_id) if target.real_group_id else "?")
            return f"{scenario}:group:{ident}"
        ident = target.user_openid or (str(target.real_user_id) if target.real_user_id else "?")
        return f"{scenario}:user:{ident}"

    async def handle(
        self,
        target: NoticeTarget,
        *,
        test: bool = False,
        force_scenario: str | None = None,
        text_override: str | None = None,
    ) -> dict:
        """检查在线状态并发送掉线提示。返回 {handled, scenario, sent, channel, text, detail}。"""
        scenario = force_scenario or self.current_scenario()
        if not scenario:
            return {"handled": False, "scenario": None, "sent": False, "channel": "none", "text": "", "detail": "组件均在线"}
        scn = self.scenario_config(scenario)
        if not scn.get("enabled", True) and not test:
            return {"handled": False, "scenario": scenario, "sent": False, "channel": scn.get("channel", "none"), "text": "", "detail": "该场景提示已关闭"}
        if not test and scenario in ("official_down", "both_down"):
            o = self.config.section("official")
            if not (o.get("app_id") and o.get("app_secret")):
                return {"handled": False, "scenario": scenario, "sent": False, "channel": scn.get("channel", "none"), "text": "", "detail": "官方机器人尚未配置，跳过掉线提示"}
        cooldown_seconds = float(scn.get("cooldown_seconds", 60) or 0)
        key = self._key(scenario, target)
        if not test and not self._cooldown.ready(key, cooldown_seconds):
            remaining = int(self._cooldown.remaining(key, cooldown_seconds))
            return {"handled": False, "scenario": scenario, "sent": False, "channel": scn.get("channel", "none"), "text": "", "detail": f"冷却中（剩余 {remaining} 秒）"}
        text = self.render_text(scenario, text_override)
        channel = str(scn.get("channel") or "none")
        sent = False
        detail = ""
        mode = ""

        if channel == "none":
            detail = "按配置仅记录日志，不发送提示"
            emit("notice", f"掉线提示（{SCENARIO_COMPONENT.get(scenario, scenario)}）：{detail}；文案：{text}", "WARNING")
        elif channel == "onebot":
            if self.uplink is None or (not test and not self.health.onebot_online):
                detail = "配置为通过野机发送，但 OneBot 当前不在线，无法发送"
                emit("notice", f"掉线提示未发送：{detail}", "WARNING")
            else:
                sent, detail = await self._send_via_onebot(target, text)
                if sent:
                    emit("notice", f"已通过野机发送掉线提示（{scenario}）：{clamp_text(text, 80)}", "WARNING")
                else:
                    emit("notice", f"通过野机发送掉线提示失败：{detail}", "ERROR")
        elif channel == "official":
            if not test and not self.health.official_online:
                detail = "配置为通过官方机器人发送，但官方机器人当前不在线，无法发送"
                emit("notice", f"掉线提示未发送：{detail}", "WARNING")
            else:
                ok, mode, err = await self.send_official(target, text, target.msg_id, None)
                sent = ok
                detail = f"官方机器人已发送（{mode}）" if ok else f"官方机器人发送失败：{err}"
                if ok:
                    emit("notice", f"已通过官方机器人发送掉线提示（{scenario}/{mode}）：{clamp_text(text, 80)}", "WARNING")
                else:
                    emit("notice", f"通过官方机器人发送掉线提示失败：{err}", "ERROR")
        else:
            detail = f"未知渠道：{channel}"

        if not test and (sent or channel in ("none", "onebot", "official")):
            self._cooldown.mark(key)
        return {
            "handled": True,
            "scenario": scenario,
            "sent": sent,
            "channel": channel,
            "mode": mode,
            "text": text,
            "detail": detail,
        }

    async def _send_via_onebot(self, target: NoticeTarget, text: str) -> tuple[bool, str]:
        if target.is_group:
            if not target.real_group_id:
                return False, "该群尚未绑定真实群号，无法通过野机发送"
            ok, data, msg = await self.uplink.send_group_msg(int(target.real_group_id), text)
            return (True, f"已发送到群 {target.real_group_id}") if ok else (False, msg or "野机 send_group_msg 失败")
        if not target.real_user_id:
            return False, "该用户尚未绑定真实 QQ 号，无法通过野机发送"
        ok, data, msg = await self.uplink.send_private_msg(int(target.real_user_id), text)
        return (True, f"已发送到 QQ {target.real_user_id}") if ok else (False, msg or "野机 send_private_msg 失败")
