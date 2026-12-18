"""SQLAlchemy ORM 模型。时间统一用 epoch 秒（float），便于前端与时区无关显示。"""
from __future__ import annotations

import time
from typing import Any

from sqlalchemy import JSON, BigInteger, Float, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _now() -> float:
    return time.time()


class Base(DeclarativeBase):
    pass


class GroupMap(Base):
    __tablename__ = "group_map"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_openid: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    group_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    group_name: Mapped[str] = mapped_column(String(255), default="")
    member_count: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(32), default="auto")  # manual/token/auto
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(32), default="virtual", index=True)  # confirmed/candidate/virtual
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    virtual_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, unique=True)
    created_at: Mapped[float] = mapped_column(Float, default=_now)
    updated_at: Mapped[float] = mapped_column(Float, default=_now, onupdate=_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "group_openid": self.group_openid,
            "group_id": self.group_id,
            "group_name": self.group_name,
            "member_count": self.member_count,
            "source": self.source,
            "confidence": round(self.confidence or 0.0, 4),
            "status": self.status,
            "meta": self.meta or {},
            "virtual_id": self.virtual_id,
            "effective_id": self.group_id if self.status == "confirmed" and self.group_id else self.virtual_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class UserMap(Base):
    __tablename__ = "user_map"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    openid: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    openid_type: Mapped[str] = mapped_column(String(32), default="unknown")  # user_openid/member_openid/unknown
    qq_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    nickname: Mapped[str] = mapped_column(String(255), default="")
    card: Mapped[str] = mapped_column(String(255), default="")
    role: Mapped[str] = mapped_column(String(32), default="member")
    avatar_url: Mapped[str] = mapped_column(String(512), default="")
    source: Mapped[str] = mapped_column(String(32), default="auto")
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(32), default="virtual", index=True)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    virtual_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, unique=True)
    last_seen_at: Mapped[float] = mapped_column(Float, default=_now)
    created_at: Mapped[float] = mapped_column(Float, default=_now)
    updated_at: Mapped[float] = mapped_column(Float, default=_now, onupdate=_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "openid": self.openid,
            "openid_type": self.openid_type,
            "qq_id": self.qq_id,
            "nickname": self.nickname,
            "card": self.card,
            "role": self.role,
            "avatar_url": self.avatar_url,
            "source": self.source,
            "confidence": round(self.confidence or 0.0, 4),
            "status": self.status,
            "meta": self.meta or {},
            "virtual_id": self.virtual_id,
            "effective_id": self.qq_id if self.status == "confirmed" and self.qq_id else self.virtual_id,
            "last_seen_at": self.last_seen_at,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class VirtualId(Base):
    __tablename__ = "virtual_ids"
    __table_args__ = (UniqueConstraint("kind", "ref_openid", name="uq_virtual_kind_openid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)  # group / user
    ref_openid: Mapped[str] = mapped_column(String(128), index=True)
    virtual_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    created_at: Mapped[float] = mapped_column(Float, default=_now)


class MessageRecord(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    direction: Mapped[str] = mapped_column(String(16), index=True, default="inbound")  # inbound/outbound
    source: Mapped[str] = mapped_column(String(16), default="official")  # official/onebot/downlink
    status: Mapped[str] = mapped_column(String(32), default="pushed", index=True)
    error: Mapped[str] = mapped_column(String(512), default="")
    official_msg_id: Mapped[str] = mapped_column(String(255), default="", index=True)
    onebot_message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    group_openid: Mapped[str] = mapped_column(String(128), default="", index=True)
    group_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    sender_openid: Mapped[str] = mapped_column(String(128), default="")
    user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    text_summary: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[float] = mapped_column(Float, default=_now, index=True)
    extra: Mapped[dict] = mapped_column(JSON, default=dict)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "direction": self.direction,
            "source": self.source,
            "status": self.status,
            "error": self.error,
            "official_msg_id": self.official_msg_id,
            "onebot_message_id": self.onebot_message_id,
            "group_openid": self.group_openid,
            "group_id": self.group_id,
            "sender_openid": self.sender_openid,
            "user_id": self.user_id,
            "text_summary": self.text_summary,
            "created_at": self.created_at,
            "extra": self.extra or {},
        }


class BindCode(Base):
    __tablename__ = "bind_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    kind: Mapped[str] = mapped_column(String(16), default="group")  # group / user
    openid: Mapped[str] = mapped_column(String(128), default="", index=True)
    openid_type: Mapped[str] = mapped_column(String(32), default="unknown")
    group_openid: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[float] = mapped_column(Float, default=_now)
    expires_at: Mapped[float] = mapped_column(Float, default=_now)
    used_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    used_by: Mapped[str] = mapped_column(String(255), default="")
    revoked: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="active")  # active/used/expired/revoked

    def to_dict(self) -> dict:
        now = time.time()
        status = self.status
        if self.revoked:
            status = "revoked"
        elif self.used_at:
            status = "used"
        elif now > self.expires_at:
            status = "expired"
        return {
            "id": self.id,
            "code": self.code,
            "kind": self.kind,
            "openid": self.openid,
            "openid_type": self.openid_type,
            "group_openid": self.group_openid,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "used_at": self.used_at,
            "used_by": self.used_by,
            "revoked": bool(self.revoked),
            "status": status,
        }


class MsgIdMap(Base):
    __tablename__ = "msg_id_map"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    official_msg_id: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True, index=True)
    onebot_message_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    source: Mapped[str] = mapped_column(String(16), default="official")
    group_openid: Mapped[str] = mapped_column(String(128), default="")
    sender_openid: Mapped[str] = mapped_column(String(128), default="")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[float] = mapped_column(Float, default=_now)
    expires_at: Mapped[float] = mapped_column(Float, default=_now)


class OneBotGroup(Base):
    __tablename__ = "onebot_groups"

    group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    group_name: Mapped[str] = mapped_column(String(255), default="")
    member_count: Mapped[int] = mapped_column(Integer, default=0)
    owner_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    members: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[float] = mapped_column(Float, default=_now)

    def to_dict(self) -> dict:
        return {
            "group_id": self.group_id,
            "group_name": self.group_name,
            "member_count": self.member_count,
            "owner_id": self.owner_id,
            "members": self.members or [],
            "updated_at": self.updated_at,
        }


class OneBotFriend(Base):
    __tablename__ = "onebot_friends"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    nickname: Mapped[str] = mapped_column(String(255), default="")
    remark: Mapped[str] = mapped_column(String(255), default="")
    updated_at: Mapped[float] = mapped_column(Float, default=_now)


class OneBotClientRecord(Base):
    __tablename__ = "onebot_clients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    address: Mapped[str] = mapped_column(String(128), default="")
    role: Mapped[str] = mapped_column(String(64), default="Universal")
    self_id: Mapped[int] = mapped_column(BigInteger, default=0)
    connected_at: Mapped[float] = mapped_column(Float, default=_now)
    last_seen_at: Mapped[float] = mapped_column(Float, default=_now)


class MetaKV(Base):
    """内部计数器/元数据（如消息 ID 分配游标）。"""

    __tablename__ = "meta_kv"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON, default=None)
    updated_at: Mapped[float] = mapped_column(Float, default=_now, onupdate=_now)
