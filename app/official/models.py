"""QQ 官方机器人 API v2 的易变字段/事件/错误码集中封装处。

所有字段读取都做了容错：未知事件、未知字段只记录原始 JSON，不会导致崩溃。
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

# 官方 OpenAPI 常见业务错误码（HTTP 可能仍是 200，必须看响应体 code）
OFFICIAL_ERRORS: dict[int, str] = {
    100001: "请求频率超限（频控）",
    100016: "凭证无效或已过期（AppID / AppSecret 错误）",
    11253: "无接口权限（请确认机器人已开通该能力）",
    11244: "机器人未在群内 / 接口不可用",
    40034100: "主动消息发送超频",
    40034028: "主动消息被关闭或超出每日上限",
    22009: "消息发送过于频繁",
    40054005: "消息被去重",
    304003: "参数错误",
    304023: "消息被安全策略拦截",
    40093008: "机器人已被禁言",
    850018: "群被禁言或机器人被禁言",
    850019: "不支持的文件格式（图片支持 png/jpg/gif/webp/bmp）",
    850026: "官方下载原始文件失败（URL 不可访问或已过期）",
    850027: "发送数据超时",
    850031: "上传文件超过大小限制",
    40093001: "文件上传失败，请重试",
    40093002: "超过今天发送文件容量上限",
    40061001: "请求参数无效",
    40061002: "请求参数 msgid 无效",
    40062003: "无操作权限（需要机器人是群管理员）",
    40064004: "已超出消息撤回时限（发送超过 2 分钟的消息不可撤回）",
    306009: "用户 openid 无效",
    40184001: "无好友关系（用户与机器人无好友关系，无法查询）",
    11255: "接口需要白名单权限",
    11298: "接口需要机器人是群管理员",
}


# 官方消息事件类型
EVENT_GROUP_AT = "GROUP_AT_MESSAGE_CREATE"
EVENT_GROUP_MSG = "GROUP_MESSAGE_CREATE"
EVENT_C2C_MSG = "C2C_MESSAGE_CREATE"
EVENT_INTERACTION = "INTERACTION_CREATE"

# 其他通知/管理类事件（用于日志与 OneBot notice 映射）
OTHER_EVENTS = {
    "GROUP_ADD_ROBOT",
    "GROUP_DEL_ROBOT",
    "GROUP_MSG_REJECT",
    "GROUP_MSG_RECEIVE",
    "C2C_MSG_REJECT",
    "C2C_MSG_RECEIVE",
    "FRIEND_ADD",
    "FRIEND_DEL",
    "GROUP_JOIN_REQUEST",
    "GROUP_APPLY_JOIN",
    "GROUP_BOT_PROACTIVE_MSG_CHANGE",
    "GROUP_BOT_RECV_SCOPE_CHANGE",
    "GROUP_MEMBER_ROLE_CHANGE",
    "GROUP_BOT_PERMISSION_CHANGE",
    "GROUP_OPENID_TO_GROUP_OPENID",  # 占位未知
}


def explain_error(code: int | str | None, message: str = "") -> str:
    """把官方错误码翻译成中文解释。"""
    try:
        c = int(code) if code is not None else 0
    except (TypeError, ValueError):
        c = 0
    base = OFFICIAL_ERRORS.get(c)
    if base:
        return f"{base}（code={c}）" if not message else f"{base}（code={c}: {message}）"
    if c:
        return f"官方接口错误（code={c}{': ' + message if message else ''}）"
    return message or "官方接口调用失败"


def compute_intents(ocfg: dict) -> int:
    """根据配置计算 intents 位掩码。"""
    intents = int(ocfg.get("intents") or 0)
    if ocfg.get("intents_guilds"):
        intents |= 1 << 0
    if ocfg.get("intents_direct_message"):
        intents |= 1 << 12
    if ocfg.get("intents_public_guild_messages"):
        intents |= 1 << 30
    return intents


@dataclass
class OfficialMessage:
    event_type: str
    msg_id: str
    is_group: bool
    group_openid: str | None
    author_openid: str
    openid_type: str  # member_openid / user_openid
    content: str
    timestamp: float
    author: dict = field(default_factory=dict)
    attachments: list = field(default_factory=list)
    mentions: list = field(default_factory=list)
    union_openid: str | None = None
    union_group_openid: str | None = None
    raw: dict = field(default_factory=dict)

    @property
    def nickname(self) -> str:
        a = self.author or {}
        return str(a.get("username") or a.get("member_nickname") or a.get("nickname") or "")

    @property
    def card(self) -> str:
        a = self.author or {}
        return str(a.get("member_nickname") or "")

    @property
    def role(self) -> str:
        a = self.author or {}
        return str(a.get("member_role") or "member")

    @property
    def avatar(self) -> str:
        a = self.author or {}
        return str(a.get("avatar") or "")

    @property
    def target_openid(self) -> str:
        return self.group_openid if self.is_group else self.author_openid


def _parse_event_ts(value: Any) -> float:
    if value is None:
        return time.time()
    if isinstance(value, (int, float)):
        v = float(value)
        if v > 1e12:  # 毫秒
            v /= 1000.0
        return v
    s = str(value).strip()
    try:
        return float(s)
    except ValueError:
        pass
    try:
        s2 = s.replace("Z", "+00:00")
        return datetime.fromisoformat(s2).timestamp()
    except Exception:
        return time.time()


def parse_official_message(event_type: str, data: dict) -> OfficialMessage | None:
    """把官方消息事件解析为 OfficialMessage；非消息事件返回 None。"""
    if not isinstance(data, dict):
        return None
    if event_type in (EVENT_GROUP_AT, EVENT_GROUP_MSG):
        is_group = True
    elif event_type == EVENT_C2C_MSG:
        is_group = False
    else:
        return None

    author = data.get("author") if isinstance(data.get("author"), dict) else {}
    if is_group:
        openid = str(author.get("member_openid") or author.get("id") or author.get("user_openid") or "")
        openid_type = "member_openid"
        group_openid = str(data.get("group_openid") or "")
    else:
        openid = str(author.get("user_openid") or author.get("id") or author.get("member_openid") or "")
        openid_type = "user_openid"
        group_openid = None

    msg_id = str(data.get("id") or data.get("msg_id") or "")
    content = data.get("content")
    if content is None:
        content = ""
    content = str(content)

    attachments = data.get("attachments") if isinstance(data.get("attachments"), list) else []
    mentions = data.get("mentions") if isinstance(data.get("mentions"), list) else []

    return OfficialMessage(
        event_type=event_type,
        msg_id=msg_id,
        is_group=is_group,
        group_openid=group_openid,
        author_openid=openid,
        openid_type=openid_type,
        content=content,
        timestamp=_parse_event_ts(data.get("timestamp")),
        author=author,
        attachments=attachments,
        mentions=mentions,
        union_openid=(str(data.get("union_openid")) if data.get("union_openid") else None),
        union_group_openid=(str(data.get("union_group_openid")) if data.get("union_group_openid") else None),
        raw=data,
    )


_HTML_TAG_RE = re.compile(r"<[^>]+>")


def message_type_label(event_type: str) -> str:
    return {
        EVENT_GROUP_AT: "群@消息",
        EVENT_GROUP_MSG: "群全量消息",
        EVENT_C2C_MSG: "单聊消息",
        EVENT_INTERACTION: "互动事件",
    }.get(event_type, event_type)
