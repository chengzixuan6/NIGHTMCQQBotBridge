"""SQLite + SQLAlchemy 初始化（WAL）。"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from .models import Base

_engine = None
_SessionLocal: sessionmaker | None = None
_db_path: Path | None = None


def init_db(db_path: Path):
    global _engine, _SessionLocal, _db_path
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    _db_path = db_path
    _engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
        future=True,
    )

    @event.listens_for(_engine, "connect")
    def _set_pragma(dbapi_connection, connection_record):  # pragma: no cover - 驱动回调
        cur = dbapi_connection.cursor()
        try:
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA busy_timeout=30000")
        finally:
            cur.close()

    Base.metadata.create_all(_engine)
    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=False, future=True)
    return _engine


def get_engine():
    if _engine is None:
        raise RuntimeError("数据库尚未初始化")
    return _engine


def new_session() -> Session:
    if _SessionLocal is None:
        raise RuntimeError("数据库尚未初始化")
    return _SessionLocal()


@contextmanager
def db_session() -> Iterator[Session]:
    session = new_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def close_db() -> None:
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None


def db_file() -> Path | None:
    return _db_path


def checkpoint_wal() -> None:
    """备份前把 WAL 合并进主库。"""
    if _engine is None:
        return
    with _engine.connect() as conn:
        conn.execute(text("PRAGMA wal_checkpoint(TRUNCATE)"))
