"""系统 API：信息、备份/恢复、日志下载、重启服务。"""
from __future__ import annotations

import asyncio
import os
import platform
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from .. import __version__
from ..db import checkpoint_wal, db_file
from ..logging_setup import emit
from ..paths import BACKUP_DIR, DATA_DIR, DB_FILE, LOG_FILE, LOGS_DIR, ROOT
from ..config import DEFAULT_SERVER_PORT
from ..runtime import get_runtime
from .deps import require_auth

router = APIRouter(prefix="/api/system", tags=["system"])


def _dir_size(path: Path) -> int:
    total = 0
    try:
        for p in path.rglob("*"):
            if p.is_file():
                total += p.stat().st_size
    except Exception:
        pass
    return total


def _list_backups() -> list[dict]:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    out = []
    for p in sorted(BACKUP_DIR.glob("*.db"), key=lambda x: x.stat().st_mtime, reverse=True):
        st = p.stat()
        out.append({"name": p.name, "size": st.st_size, "created_at": st.st_mtime})
    return out


@router.get("/info")
async def system_info(sid: str = Depends(require_auth)):
    rt = get_runtime()
    db = db_file() or DB_FILE
    return {
        "version": __version__,
        "python": sys.version.split(" ")[0],
        "platform": platform.platform(),
        "root": str(ROOT),
        "data_dir": str(DATA_DIR),
        "logs_dir": str(LOGS_DIR),
        "db_file": str(db),
        "db_size": db.stat().st_size if db.exists() else 0,
        "data_size": _dir_size(DATA_DIR),
        "log_size": _dir_size(LOGS_DIR),
        "config_file": str(rt.config.path),
        "uptime": int(time.time() - rt.started_at),
        "backups": _list_backups(),
        "host": rt.config.get("server", "host", default="127.0.0.1"),
        "port": rt.config.get("server", "port", default=DEFAULT_SERVER_PORT),
    }


@router.post("/backup")
async def create_backup(sid: str = Depends(require_auth)):
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    name = f"app-{time.strftime('%Y%m%d-%H%M%S')}.db"
    dest = BACKUP_DIR / name
    db = db_file() or DB_FILE
    try:
        checkpoint_wal()
        src = sqlite3.connect(str(db))
        dst = sqlite3.connect(str(dest))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        # 同时备份配置
        try:
            cfg_src = DATA_DIR / "config.json"
            if cfg_src.exists():
                shutil.copy2(cfg_src, dest.with_suffix(".config.json"))
        except Exception:
            pass
    except Exception as exc:
        raise HTTPException(500, f"备份失败：{type(exc).__name__}: {exc}")
    emit("system", f"数据库已备份：{name}", "INFO")
    return {"ok": True, "name": name, "download_url": f"/api/system/backup/download?name={name}"}


@router.get("/backups")
async def backups(sid: str = Depends(require_auth)):
    return {"items": _list_backups()}


@router.get("/backup/download")
async def download_backup(name: str, sid: str = Depends(require_auth)):
    safe = Path(name).name
    p = BACKUP_DIR / safe
    if not p.exists() or safe != name:
        raise HTTPException(404, "备份文件不存在")
    return FileResponse(p, filename=safe, media_type="application/octet-stream")


@router.post("/restore")
async def restore_backup(request: Request, file: UploadFile | None = File(default=None), sid: str = Depends(require_auth)):
    """从上传的 .db 文件或已有备份名恢复数据库（覆盖当前数据，建议之后重启服务）。"""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    if file is not None:
        content = await file.read()
        if not content.startswith(b"SQLite format 3\x00"):
            raise HTTPException(400, "不是有效的 SQLite 数据库文件")
        fd, tmp_name = tempfile.mkstemp(suffix=".db", dir=str(BACKUP_DIR))
        os.close(fd)
        tmp_path = Path(tmp_name)
        tmp_path.write_bytes(content)
    else:
        try:
            body = await request.json()
        except Exception:
            body = {}
        name = str((body or {}).get("name") or "")
        p = BACKUP_DIR / Path(name).name
        if not name or not p.exists():
            raise HTTPException(404, "备份文件不存在")
        tmp_path = p
    db = db_file() or DB_FILE
    try:
        # 恢复前先自动备份当前库
        pre = BACKUP_DIR / f"pre-restore-{time.strftime('%Y%m%d-%H%M%S')}.db"
        try:
            checkpoint_wal()
            s0 = sqlite3.connect(str(db)); d0 = sqlite3.connect(str(pre))
            try:
                s0.backup(d0)
            finally:
                d0.close(); s0.close()
        except Exception:
            pass
        src = sqlite3.connect(str(tmp_path))
        dst = sqlite3.connect(str(db))
        try:
            src.backup(dst)
        finally:
            dst.close(); src.close()
    except Exception as exc:
        raise HTTPException(500, f"恢复失败：{type(exc).__name__}: {exc}")
    finally:
        if file is not None and tmp_path and tmp_path.exists():
            try:
                tmp_path.unlink()
            except Exception:
                pass
    emit("system", "数据库已从备份恢复，建议重启服务使所有缓存与映射生效", "WARNING")
    return {"ok": True, "message": "恢复完成。请重启服务（系统 → 重启服务）使所有缓存生效。"}


@router.get("/logs/download")
async def download_logs(sid: str = Depends(require_auth)):
    if not LOG_FILE.exists():
        raise HTTPException(404, "日志文件不存在")
    return FileResponse(LOG_FILE, filename=f"qqbridge-{time.strftime('%Y%m%d-%H%M%S')}.log", media_type="text/plain")


@router.post("/restart")
async def restart_service(sid: str = Depends(require_auth)):
    rt = get_runtime()
    emit("system", "收到重启服务请求，1 秒后重启进程…", "WARNING")

    async def _restart() -> None:
        await asyncio.sleep(1.0)
        try:
            await rt.bridge.stop()
        except Exception:
            pass
        os.chdir(str(ROOT))
        os.execv(sys.executable, [sys.executable, "-m", "app.run"])

    asyncio.create_task(_restart())
    return {"ok": True, "message": "服务正在重启，请稍候刷新页面"}
