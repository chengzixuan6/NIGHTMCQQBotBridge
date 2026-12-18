"""在线更新 API：检查更新、从链接安装、上传更新包、回滚、更新记录。"""
from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile

from .. import __version__
from .. import updater
from ..logging_setup import emit
from ..paths import DATA_DIR, ROOT
from ..runtime import get_runtime
from ..updater import UpdateError
from .deps import require_auth

router = APIRouter(prefix="/api/system/update", tags=["update"])

_lock = asyncio.Lock()


def _ud() -> Path:
    return updater.updates_root(DATA_DIR / "updates")


def _cfg(rt) -> dict:
    return rt.config.section("update")


def _ensure_enabled(rt) -> None:
    if not bool(_cfg(rt).get("enabled", True)):
        raise HTTPException(403, "在线更新已关闭，请先在系统页开启「在线更新」并保存配置")


def _schedule_restart(rt, delay: float = 1.2) -> None:
    async def _restart() -> None:
        await asyncio.sleep(delay)
        emit("update", "更新已安装，正在重启服务以应用新版本…", "WARNING")
        try:
            await rt.bridge.stop()
        except Exception:
            pass
        os.chdir(str(ROOT))
        os.execv(sys.executable, [sys.executable, "-m", "app.run"])

    asyncio.create_task(_restart())


def _ts_name(prefix: str) -> str:
    return f"{prefix}-{time.strftime('%Y%m%d-%H%M%S')}-{int(time.time() * 1000) % 100000}.zip"


async def _apply(rt, zip_path: Path, *, source: str, restart: bool, extra: dict | None = None) -> dict:
    cfg = _cfg(rt)
    result = await asyncio.to_thread(
        updater.apply_package,
        zip_path,
        ROOT,
        _ud(),
        source=source,
        backup=bool(cfg.get("backup_before_update", True)),
        install_requirements_enabled=bool(cfg.get("install_requirements", True)),
        from_version=__version__,
        keep_backups=int(cfg.get("keep_backups", 5) or 5),
        package_name=zip_path.name,
    )
    if restart and result.get("ok"):
        _schedule_restart(rt)
        result["restart_scheduled"] = True
    else:
        result["restart_scheduled"] = False
        if result.get("ok"):
            result["message"] = (result.get("message") or "") + "；需要重启服务后生效"
    if extra:
        result.update(extra)
    return result


@router.get("/info")
async def update_info(sid: str = Depends(require_auth)):
    rt = get_runtime()
    ud = _ud()
    cfg = _cfg(rt)
    history = list(reversed(updater.load_history(ud)))
    return {
        "current_version": __version__,
        "enabled": bool(cfg.get("enabled", True)),
        "config": {
            "enabled": bool(cfg.get("enabled", True)),
            "manifest_url": cfg.get("manifest_url", ""),
            "timeout": cfg.get("timeout", 60),
            "max_size_mb": cfg.get("max_size_mb", 200),
            "backup_before_update": bool(cfg.get("backup_before_update", True)),
            "install_requirements": bool(cfg.get("install_requirements", True)),
            "keep_backups": cfg.get("keep_backups", 5),
        },
        "history": history,
        "backups": updater.list_backups(ud),
        "packages": updater.list_packages(ud),
    }


@router.post("/check")
async def update_check(body: dict = Body(default={}), sid: str = Depends(require_auth)):
    rt = get_runtime()
    _ensure_enabled(rt)
    cfg = _cfg(rt)
    url = str((body or {}).get("url") or cfg.get("manifest_url") or "").strip()
    if not url:
        raise HTTPException(400, "请填写更新清单（manifest）链接")
    if url != str(cfg.get("manifest_url") or ""):
        try:
            rt.config.update({"update": {"manifest_url": url}})
        except Exception:
            pass
    try:
        manifest = await updater.fetch_manifest(url, timeout=float(cfg.get("timeout", 60) or 60))
    except UpdateError as exc:
        raise HTTPException(400, str(exc))
    has_update = updater.is_newer(manifest["version"], __version__)
    emit("update", f"检查更新：当前 v{__version__}，清单版本 v{manifest['version']}（{'发现新版本' if has_update else '已是最新'}）", "INFO")
    return {
        "ok": True,
        "current_version": __version__,
        "has_update": has_update,
        "latest_version": manifest["version"],
        "url": manifest["url"],
        "sha256": manifest["sha256"],
        "notes": manifest["notes"],
        "published_at": manifest["published_at"],
        "force": manifest["force"],
    }


@router.post("/install_from_url")
async def update_install_from_url(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    _ensure_enabled(rt)
    if _lock.locked():
        raise HTTPException(409, "已有更新任务正在进行，请稍候")
    url = str((body or {}).get("url") or "").strip()
    if not url:
        raise HTTPException(400, "请填写更新包（zip）下载链接")
    sha = str((body or {}).get("sha256") or "").strip()
    restart = bool(body.get("restart", True))
    cfg = _cfg(rt)
    async with _lock:
        ud = _ud()
        dest = ud / _ts_name("download")
        try:
            dl = await updater.download_package(
                url, dest, max_size_mb=int(cfg.get("max_size_mb", 200) or 200),
                timeout=float(cfg.get("timeout", 60) or 60), sha256=sha,
            )
        except UpdateError as exc:
            emit("update", f"下载更新包失败：{exc}", "ERROR")
            raise HTTPException(400, str(exc))
        emit("update", f"更新包已下载：{dest.name}（{dl['size'] / 1024:.0f} KB，sha256={dl['sha256'][:16]}…），开始安装", "INFO")
        result = await _apply(rt, dest, source="url", restart=restart, extra={"package_url": url, "sha256": dl["sha256"]})
        if not result.get("ok"):
            raise HTTPException(400, result.get("message") or "更新安装失败")
        return result


@router.post("/install_from_manifest")
async def update_install_from_manifest(body: dict = Body(default={}), sid: str = Depends(require_auth)):
    rt = get_runtime()
    _ensure_enabled(rt)
    if _lock.locked():
        raise HTTPException(409, "已有更新任务正在进行，请稍候")
    body = body or {}
    cfg = _cfg(rt)
    url = str(body.get("url") or cfg.get("manifest_url") or "").strip()
    if not url:
        raise HTTPException(400, "请先填写更新清单（manifest）链接")
    restart = bool(body.get("restart", True))
    try:
        manifest = await updater.fetch_manifest(url, timeout=float(cfg.get("timeout", 60) or 60))
    except UpdateError as exc:
        raise HTTPException(400, str(exc))
    sha = str(body.get("sha256") or manifest.get("sha256") or "").strip()
    async with _lock:
        ud = _ud()
        dest = ud / _ts_name("download")
        try:
            dl = await updater.download_package(
                manifest["url"], dest, max_size_mb=int(cfg.get("max_size_mb", 200) or 200),
                timeout=float(cfg.get("timeout", 60) or 60), sha256=sha,
            )
        except UpdateError as exc:
            emit("update", f"下载更新包失败：{exc}", "ERROR")
            raise HTTPException(400, str(exc))
        emit("update", f"从清单下载更新包 v{manifest['version']}：{dest.name}（{dl['size'] / 1024:.0f} KB），开始安装", "INFO")
        result = await _apply(rt, dest, source="manifest", restart=restart, extra={"package_url": manifest["url"], "sha256": dl["sha256"], "latest_version": manifest["version"]})
        if not result.get("ok"):
            raise HTTPException(400, result.get("message") or "更新安装失败")
        return result


@router.post("/upload")
async def update_upload(
    file: UploadFile = File(...),
    sha256: str = Form(""),
    restart: bool = Form(True),
    sid: str = Depends(require_auth),
):
    rt = get_runtime()
    _ensure_enabled(rt)
    if _lock.locked():
        raise HTTPException(409, "已有更新任务正在进行，请稍候")
    cfg = _cfg(rt)
    max_mb = int(cfg.get("max_size_mb", 200) or 200)
    max_bytes = max_mb * 1024 * 1024
    if file is None or not file.filename:
        raise HTTPException(400, "请选择更新包文件（.zip）")
    if not str(file.filename).lower().endswith(".zip"):
        raise HTTPException(400, "更新包必须是 .zip 文件")
    ud = _ud()
    dest = ud / _ts_name("upload")
    size = 0
    try:
        with open(dest, "wb") as f:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(413, f"更新包过大（上限 {max_mb} MB）")
                f.write(chunk)
    except HTTPException:
        try:
            dest.unlink(missing_ok=True)
        except Exception:
            pass
        raise
    finally:
        try:
            await file.close()
        except Exception:
            pass
    if size == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(400, "上传的文件为空")
    async with _lock:
        try:
            actual_sha = updater.verify_sha256(dest, sha256)
            updater.read_package_info(dest)
        except UpdateError as exc:
            try:
                dest.unlink(missing_ok=True)
            except Exception:
                pass
            raise HTTPException(400, str(exc))
        emit("update", f"收到上传的更新包：{file.filename}（{size / 1024:.0f} KB，sha256={actual_sha[:16]}…），开始安装", "INFO")
        result = await _apply(rt, dest, source="upload", restart=restart, extra={"original_filename": file.filename, "sha256": actual_sha})
        if not result.get("ok"):
            raise HTTPException(400, result.get("message") or "更新安装失败")
        return result


@router.post("/rollback")
async def update_rollback(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    _ensure_enabled(rt)
    if _lock.locked():
        raise HTTPException(409, "已有更新任务正在进行，请稍候")
    name = str((body or {}).get("backup") or "").strip()
    if not name:
        raise HTTPException(400, "缺少备份文件名 backup")
    restart = bool(body.get("restart", True))
    cfg = _cfg(rt)
    async with _lock:
        result = await asyncio.to_thread(
            updater.rollback_package,
            name, ROOT, _ud(),
            install_requirements_enabled=False, from_version=__version__,
            keep_backups=int(cfg.get("keep_backups", 5) or 5),
        )
        if not result.get("ok"):
            raise HTTPException(400, result.get("message") or "回滚失败")
        if restart:
            _schedule_restart(rt)
            result["restart_scheduled"] = True
        else:
            result["restart_scheduled"] = False
        return result


@router.post("/delete_package")
async def update_delete_package(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    _ensure_enabled(rt)
    name = Path(str((body or {}).get("name") or "")).name
    if not name:
        raise HTTPException(400, "缺少文件名 name")
    p = _ud() / name
    if not p.is_file() or p.suffix.lower() != ".zip":
        raise HTTPException(404, "更新包缓存不存在")
    try:
        p.unlink()
    except Exception as exc:
        raise HTTPException(400, f"删除失败：{exc}")
    emit("update", f"已删除更新包缓存：{name}", "INFO")
    return {"ok": True}
