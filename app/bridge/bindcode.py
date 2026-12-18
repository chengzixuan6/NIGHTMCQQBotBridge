"""一次性身份码（绑定码）：生成、查询、撤销、消费。"""
from __future__ import annotations

import secrets
import time

from sqlalchemy import select

from ..config import ConfigStore
from ..db import db_session
from ..models import BindCode

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def normalize_code(text: str) -> str:
    s = "".join(ch for ch in (text or "").upper() if ch.isalnum())
    return s


def _gen_code() -> str:
    raw = "".join(secrets.choice(_ALPHABET) for _ in range(8))
    return f"{raw[:4]}-{raw[4:]}"


class BindCodeService:
    def __init__(self, config: ConfigStore):
        self.config = config

    def ttl(self) -> int:
        return int(self.config.get("security", "bind_code_ttl", default=900) or 900)

    def create(self, kind: str, openid: str, openid_type: str = "unknown", group_openid: str = "") -> dict:
        ttl = self.ttl()
        now = time.time()
        with db_session() as s:
            code = _gen_code()
            while s.execute(select(BindCode).where(BindCode.code == code)).scalar_one_or_none():
                code = _gen_code()
            bc = BindCode(
                code=code,
                kind=kind,
                openid=openid,
                openid_type=openid_type,
                group_openid=group_openid or (openid if kind == "group" else ""),
                created_at=now,
                expires_at=now + ttl,
                status="active",
            )
            s.add(bc)
            s.flush()
            return bc.to_dict()

    def list(self, page: int = 1, page_size: int = 20, status: str = "") -> tuple[int, list[dict]]:
        now = time.time()
        with db_session() as s:
            rows = s.execute(select(BindCode).order_by(BindCode.id.desc())).scalars().all()
            items = []
            for r in rows:
                d = r.to_dict()
                if status and d["status"] != status:
                    continue
                items.append(d)
            total = len(items)
            start = max(0, (page - 1) * page_size)
            return total, items[start:start + page_size]

    def revoke(self, code_id: int) -> bool:
        with db_session() as s:
            bc = s.get(BindCode, code_id)
            if not bc:
                return False
            bc.revoked = 1
            return True

    def find_active(self, text: str) -> dict | None:
        """在文本中查找有效绑定码；找到返回绑定码字典。"""
        norm_text = normalize_code(text)
        if len(norm_text) < 8:
            return None
        now = time.time()
        with db_session() as s:
            rows = s.execute(select(BindCode).where(BindCode.used_at.is_(None), BindCode.revoked == 0)).scalars().all()
            for r in rows:
                if r.expires_at < now:
                    continue
                if normalize_code(r.code) in norm_text:
                    return r.to_dict()
        return None

    def consume(self, code_id: int, used_by: str) -> bool:
        now = time.time()
        with db_session() as s:
            bc = s.get(BindCode, code_id)
            if not bc or bc.used_at is not None or bc.revoked or bc.expires_at < now:
                return False
            bc.used_at = now
            bc.used_by = used_by
            bc.status = "used"
            return True
