"""OneBot v11 事件构造器。"""
from __future__ import annotations

import time
from typing import Any


def build_lifecycle_event(self_id: int, sub_type: str = "connect") -> dict:
    return {
        "time": int(time.time()),
        "self_id": int(self_id),
        "post_type": "meta_event",
        "meta_event_type": "lifecycle",
        "sub_type": sub_type,
    }


def build_heartbeat_event(self_id: int, interval: int = 30) -> dict:
    return {
        "time": int(time.time()),
        "self_id": int(self_id),
        "post_type": "meta_event",
        "meta_event_type": "heartbeat",
        "status": {"online": True, "good": True},
        "interval": int(interval),
    }


def build_sender(
    user_id: int,
    nickname: str = "",
    card: str = "",
    role: str = "member",
    title: str = "",
    level: str = "",
) -> dict:
    return {
        "user_id": int(user_id),
        "nickname": nickname or "",
        "card": card or "",
        "role": role if role in ("owner", "admin", "member") else "member",
        "title": title or "",
    }


def build_message_event(
    *,
    message_type: str,
    sub_type: str,
    self_id: int,
    message_id: int,
    user_id: int,
    message: list[dict],
    raw_message: str,
    sender: dict,
    time_ts: float | None = None,
    group_id: int | None = None,
    font: int = 0,
    x_bridge: dict | None = None,
) -> dict:
    event: dict[str, Any] = {
        "time": int(time_ts or time.time()),
        "self_id": int(self_id),
        "post_type": "message",
        "message_type": message_type,
        "sub_type": sub_type,
        "message_id": int(message_id),
        "user_id": int(user_id),
        "message": message,
        "raw_message": raw_message,
        "font": int(font),
        "sender": sender,
    }
    if message_type == "group":
        event["group_id"] = int(group_id if group_id is not None else 0)
    if x_bridge:
        event["x_bridge"] = x_bridge
    return event


def build_notice_event(
    *,
    notice_type: str,
    self_id: int,
    sub_type: str = "",
    group_id: int | None = None,
    user_id: int | None = None,
    operator_id: int | None = None,
    message_id: int | None = None,
    x_bridge: dict | None = None,
    extra: dict | None = None,
) -> dict:
    event: dict[str, Any] = {
        "time": int(time.time()),
        "self_id": int(self_id),
        "post_type": "notice",
        "notice_type": notice_type,
    }
    if sub_type:
        event["sub_type"] = sub_type
    if group_id is not None:
        event["group_id"] = int(group_id)
    if user_id is not None:
        event["user_id"] = int(user_id)
    if operator_id is not None:
        event["operator_id"] = int(operator_id)
    if message_id is not None:
        event["message_id"] = int(message_id)
    if x_bridge:
        event["x_bridge"] = x_bridge
    if extra:
        event.update(extra)
    return event


def build_request_event(
    *,
    request_type: str,
    self_id: int,
    sub_type: str = "",
    group_id: int | None = None,
    user_id: int | None = None,
    comment: str = "",
    flag: str = "",
    x_bridge: dict | None = None,
) -> dict:
    event: dict[str, Any] = {
        "time": int(time.time()),
        "self_id": int(self_id),
        "post_type": "request",
        "request_type": request_type,
        "sub_type": sub_type,
        "comment": comment,
        "flag": flag,
    }
    if group_id is not None:
        event["group_id"] = int(group_id)
    if user_id is not None:
        event["user_id"] = int(user_id)
    if x_bridge:
        event["x_bridge"] = x_bridge
    return event
