"""在线更新模块：更新清单检查、更新包（zip）下载/校验、安全解包、备份、覆盖安装、依赖安装与回滚。

更新包约定
----------
zip 内可以直接是项目根目录内容（app/、web/dist/、requirements.txt ...），
也可以所有内容放在单层顶层文件夹下（例如 NIGHTMCQQBotBridge-1.1.0/app/...），自动识别。
只会安装以下内容（其余条目会被跳过，data/、logs/、.venv/、web/src/ 永远不会被更新包覆盖）：
  app/**、web/dist/**、tools/**、tests/**、
  requirements.txt、README.md、start.bat、dev.bat、build_web.bat、pytest.ini
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from .logging_setup import emit

# 允许更新包覆盖的根级文件（相对项目根目录）
ROOT_FILES = {
    "requirements.txt",
    "README.md",
    "start.bat",
    "dev.bat",
    "build_web.bat",
    "pytest.ini",
}
# 按目录整体替换的顶层目录（相对项目根目录）
REPLACE_DIRS = ("app", "web/dist")
# 合并复制的目录（不删除旧文件）
MERGE_DIRS = ("tools", "tests")
# 单个更新包解压后的最大总大小（字节）
MAX_UNCOMPRESSED_BYTES = 512 * 1024 * 1024
MAX_ENTRIES = 20000


class UpdateError(Exception):
    """更新过程中的可预期错误（会以中文提示返回给前端）。"""


# ------------------------------------------------------------------ 版本
def parse_version(v: str) -> tuple:
    """把版本字符串转成可比较的元组（非数字部分按字符串比较）。"""
    parts: list[Any] = []
    for token in re.split(r"[.\-+_]", str(v or "").strip().lstrip("vV")):
        if token == "":
            continue
        if token.isdigit():
            parts.append((0, int(token), ""))
        else:
            m = re.match(r"^(\d+)(.*)$", token)
            if m:
                parts.append((0, int(m.group(1)), ""))
                parts.append((1, 0, m.group(2)))
            else:
                parts.append((1, 0, token))
    return tuple(parts)


def is_newer(candidate: str, current: str) -> bool:
    try:
        return parse_version(candidate) > parse_version(current)
    except Exception:
        return str(candidate) != str(current)


# ------------------------------------------------------------------ zip 校验
def _norm_name(name: str) -> str:
    n = str(name or "").replace("\\", "/")
    while n.startswith("./"):
        n = n[2:]
    return n


def _unsafe_name(name: str) -> bool:
    if not name or name.startswith("/"):
        return True
    if len(name) >= 2 and name[1] == ":":
        return True
    for part in name.split("/"):
        if part == "..":
            return True
    return False


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    try:
        mode = (info.external_attr >> 16) & 0o170000
        return mode == 0o120000
    except Exception:
        return False


def _keep_rel(rel: str) -> bool:
    """判断相对路径（去掉顶层前缀后）是否允许安装。"""
    if not rel or rel.endswith("/"):
        return False
    parts = rel.split("/")
    if any(p in ("__pycache__", ".git", ".venv") for p in parts):
        return False
    if rel.endswith(".pyc") or rel.endswith(".pyo"):
        return False
    # 明确永不覆盖的目录
    if parts[0] in ("data", "logs", ".venv", ".git", "web") and not rel.startswith("web/dist/"):
        return False
    if rel.startswith("app/"):
        return True
    if rel.startswith("web/dist/"):
        return True
    if rel.startswith("tools/") or rel.startswith("tests/"):
        return True
    if rel in ROOT_FILES:
        return True
    return False


def inspect_zip(zf: zipfile.ZipFile) -> dict:
    """校验 zip 并返回可安装条目、顶层前缀与版本号。发现不安全路径直接抛 UpdateError。"""
    infos = zf.infolist()
    if len(infos) > MAX_ENTRIES:
        raise UpdateError(f"更新包文件数量过多（{len(infos)} 个，上限 {MAX_ENTRIES}）")
    files: list[zipfile.ZipInfo] = []
    names: list[str] = []
    for info in infos:
        if info.is_dir() or info.filename.endswith("/"):
            continue
        raw = str(info.filename)
        norm = _norm_name(raw)
        if _unsafe_name(norm):
            raise UpdateError(f"更新包包含不安全的路径（绝对路径或 ..）：{raw}")
        if _is_symlink(info):
            raise UpdateError(f"更新包包含不支持的符号链接：{raw}")
        files.append(info)
        names.append(norm)
    if not files:
        raise UpdateError("更新包是空的")

    # 识别顶层前缀（支持单层文件夹包装）
    prefix = ""
    if "app/main.py" not in names:
        candidates = set()
        for n in names:
            parts = n.split("/")
            if len(parts) >= 3 and parts[1] == "app" and parts[2] == "main.py" and parts[0]:
                candidates.add(parts[0])
        if len(candidates) == 1:
            prefix = next(iter(candidates)) + "/"
        elif len(candidates) > 1:
            raise UpdateError("更新包结构不明确：多个顶层文件夹下都存在 app/main.py")
        else:
            raise UpdateError("更新包无效：缺少 app/main.py（请打包项目根目录内容或单层顶层文件夹）")

    entries: list[dict] = []
    total_size = 0
    skipped = 0
    for info, norm in zip(files, names):
        if prefix:
            if not norm.startswith(prefix):
                skipped += 1
                continue
            rel = norm[len(prefix):]
        else:
            rel = norm
        if not rel:
            continue
        keep = _keep_rel(rel)
        if keep:
            total_size += max(0, int(info.file_size or 0))
            if total_size > MAX_UNCOMPRESSED_BYTES:
                raise UpdateError("更新包解压后体积过大，已拒绝安装")
        else:
            skipped += 1
        entries.append({"name": info.filename, "rel": rel, "keep": keep, "size": int(info.file_size or 0)})

    version = ""
    try:
        init_name = prefix + "app/__init__.py"
        for info, norm in zip(files, names):
            if norm == init_name:
                text = zf.read(info).decode("utf-8", errors="replace")
                m = re.search(r"__version__\s*=\s*[\"']([^\"']+)[\"']", text)
                if m:
                    version = m.group(1)
                break
    except Exception:
        version = ""
    return {"prefix": prefix, "entries": entries, "version": version, "skipped": skipped, "files": len(files)}


def read_package_info(zip_path: Path) -> dict:
    try:
        with zipfile.ZipFile(zip_path) as zf:
            info = inspect_zip(zf)
    except zipfile.BadZipFile:
        raise UpdateError("不是有效的 zip 文件")
    except UpdateError:
        raise
    except Exception as exc:
        raise UpdateError(f"读取更新包失败：{type(exc).__name__}: {exc}")
    info.pop("entries", None)
    return info


# ------------------------------------------------------------------ 哈希
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize_sha256(value: str | None) -> str:
    s = str(value or "").strip().lower()
    if s.startswith("sha256:"):
        s = s[len("sha256:"):].strip()
    if not s:
        return ""
    if not re.fullmatch(r"[0-9a-f]{64}", s):
        raise UpdateError("SHA-256 格式不正确（应为 64 位十六进制字符串）")
    return s


def verify_sha256(path: Path, expected: str | None) -> str:
    exp = normalize_sha256(expected)
    actual = sha256_file(path)
    if exp and exp != actual:
        raise UpdateError(f"SHA-256 校验失败：期望 {exp[:16]}…，实际 {actual[:16]}…（文件可能损坏或被替换）")
    return actual


# ------------------------------------------------------------------ 备份 / 历史 / 列表
def updates_root(updates_dir: Path | None = None, root: Path | None = None) -> Path:
    if updates_dir is not None:
        d = Path(updates_dir)
    elif root is not None:
        d = Path(root) / "data" / "updates"
    else:
        from .paths import DATA_DIR
        d = DATA_DIR / "updates"
    d.mkdir(parents=True, exist_ok=True)
    (d / "backups").mkdir(parents=True, exist_ok=True)
    return d


def _history_path(ud: Path) -> Path:
    return ud / "history.json"


def load_history(ud: Path) -> list[dict]:
    p = _history_path(ud)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_history(ud: Path, history: list[dict]) -> None:
    items = history[-100:]
    tmp = _history_path(ud).with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(_history_path(ud))


def _append_history(ud: Path, entry: dict) -> None:
    history = load_history(ud)
    history.append(entry)
    _save_history(ud, history)


def list_backups(ud: Path) -> list[dict]:
    bdir = ud / "backups"
    out: list[dict] = []
    if not bdir.exists():
        return out
    for p in sorted(bdir.glob("*.zip"), key=lambda x: x.stat().st_mtime, reverse=True):
        st = p.stat()
        out.append({"name": p.name, "size": st.st_size, "created_at": st.st_mtime})
    return out


def list_packages(ud: Path) -> list[dict]:
    out: list[dict] = []
    for p in sorted(ud.glob("*.zip"), key=lambda x: x.stat().st_mtime, reverse=True):
        st = p.stat()
        out.append({"name": p.name, "size": st.st_size, "created_at": st.st_mtime})
    return out


def _prune_backups(ud: Path, keep: int) -> list[str]:
    removed: list[str] = []
    backups = list_backups(ud)
    for item in backups[max(1, int(keep)):]:
        try:
            (ud / "backups" / item["name"]).unlink()
            removed.append(item["name"])
        except Exception:
            pass
    return removed


def create_backup(root: Path, ud: Path, label: str = "pre-update") -> Path:
    """把当前会被更新覆盖的内容打成 zip 备份，返回备份文件路径。"""
    root = Path(root)
    bdir = ud / "backups"
    bdir.mkdir(parents=True, exist_ok=True)
    name = f"{label}-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    dest = bdir / name
    count = 1
    while dest.exists():
        dest = bdir / f"{label}-{time.strftime('%Y%m%d-%H%M%S')}-{count}.zip"
        count += 1
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in ("app", "web/dist", "tools", "tests"):
            base = root / rel
            if not base.exists():
                continue
            for p in sorted(base.rglob("*")):
                if not p.is_file():
                    continue
                if any(part in ("__pycache__", ".git", ".venv") for part in p.parts):
                    continue
                if p.suffix in (".pyc", ".pyo"):
                    continue
                z.write(p, arcname=p.relative_to(root).as_posix())
        for f in sorted(ROOT_FILES):
            p = root / f
            if p.is_file():
                z.write(p, arcname=f)
    return dest


# ------------------------------------------------------------------ 解包与安装
def _extract_to_staging(zf: zipfile.ZipFile, info: dict, staging: Path) -> int:
    count = 0
    staging_resolved = staging.resolve()
    for e in info["entries"]:
        if not e["keep"]:
            continue
        rel = e["rel"]
        target = (staging / rel).resolve()
        # 双保险：再次确认目标位于 staging 内
        try:
            target.relative_to(staging_resolved)
        except Exception:
            raise UpdateError(f"更新包条目路径非法：{e['name']}")
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(e["name"]) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst, length=1024 * 1024)
        count += 1
    return count


def _swap_replace_dir(staging: Path, root: Path, rel: str, token: str) -> None:
    """用 staging 中的目录整体替换 root 下的目录（先改名旧目录再复制，尽量减小中途失败的影响）。"""
    src = staging / rel
    if not src.exists():
        return
    dst = root / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    old = dst.parent / f".{dst.name}.old-{token}"
    if old.exists():
        shutil.rmtree(old, ignore_errors=True)
    moved = False
    if dst.exists():
        try:
            dst.rename(old)
            moved = True
        except Exception:
            shutil.rmtree(dst, ignore_errors=True)
    try:
        shutil.copytree(src, dst)
    except Exception:
        # 复制失败时尝试恢复旧目录
        if moved and old.exists() and not dst.exists():
            try:
                old.rename(dst)
            except Exception:
                pass
        raise
    if moved and old.exists():
        shutil.rmtree(old, ignore_errors=True)


def _install_staging(staging: Path, root: Path, token: str) -> None:
    root = Path(root)
    for rel in REPLACE_DIRS:
        _swap_replace_dir(staging, root, rel, token)
    for rel in MERGE_DIRS:
        src = staging / rel
        if src.exists():
            shutil.copytree(src, root / rel, dirs_exist_ok=True)
    for f in ROOT_FILES:
        src = staging / f
        if src.is_file():
            shutil.copy2(src, root / f)


def _clear_pycache(root: Path) -> None:
    app_dir = Path(root) / "app"
    if not app_dir.exists():
        return
    for p in list(app_dir.rglob("__pycache__")):
        try:
            shutil.rmtree(p, ignore_errors=True)
        except Exception:
            pass


def install_requirements(root: Path, timeout: int = 600) -> tuple[bool, str]:
    """在项目根目录执行依赖安装（优先 pip，没有 pip 时尝试 uv）。返回 (是否成功, 输出尾部)。"""
    root = Path(root)
    req = root / "requirements.txt"
    if not req.exists():
        return True, "更新包未包含 requirements.txt，跳过依赖安装"
    py = sys.executable
    attempts: list[list[str]] = []
    uv = shutil.which("uv")
    try:
        r = subprocess.run([py, "-m", "pip", "--version"], capture_output=True, text=True, timeout=30)
        if r.returncode == 0:
            attempts.append([py, "-m", "pip", "install", "-r", str(req)])
    except Exception:
        pass
    if uv:
        attempts.append([uv, "pip", "install", "--python", py, "-r", str(req)])
    if not attempts:
        return False, "未找到 pip 或 uv，无法自动安装依赖；请手动执行：python -m pip install -r requirements.txt"
    last = ""
    for cmd in attempts:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=str(root))
            out = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
            last = out[-4000:]
            if r.returncode == 0:
                return True, last
        except subprocess.TimeoutExpired:
            last = f"依赖安装超时（{timeout} 秒）"
        except Exception as exc:
            last = f"依赖安装失败：{type(exc).__name__}: {exc}"
    return False, last


def apply_package(
    zip_path: Path,
    root: Path,
    updates_dir: Path | None = None,
    *,
    source: str = "upload",
    backup: bool = True,
    install_requirements_enabled: bool = True,
    from_version: str = "",
    keep_backups: int = 5,
    package_name: str | None = None,
) -> dict:
    """安装一个更新包：校验 → 解包到临时目录 → 备份当前版本 → 覆盖 → 安装依赖 → 记录历史。"""
    zip_path = Path(zip_path)
    root = Path(root)
    ud = updates_root(updates_dir, root)
    token = uuid.uuid4().hex[:8]
    ts = time.time()
    staging = ud / f"staging-{token}"
    result: dict[str, Any] = {
        "ok": False, "from_version": from_version, "to_version": "", "files_installed": 0, "skipped": 0,
        "backup": "", "requirements_changed": False, "requirements_installed": False,
        "requirements_log": "", "message": "", "source": source, "package": package_name or zip_path.name,
    }
    try:
        try:
            zf_ctx = zipfile.ZipFile(zip_path)
        except zipfile.BadZipFile:
            raise UpdateError("不是有效的 zip 文件")
        with zf_ctx as zf:
            info = inspect_zip(zf)
            staging.mkdir(parents=True, exist_ok=True)
            installed = _extract_to_staging(zf, info, staging)
        result["to_version"] = info.get("version") or ""
        result["files_installed"] = installed
        result["skipped"] = info.get("skipped", 0)

        # 判断 requirements.txt 是否变化（在覆盖之前比较）
        new_req = staging / "requirements.txt"
        old_req = root / "requirements.txt"
        req_changed = False
        if new_req.is_file():
            if not old_req.is_file():
                req_changed = True
            else:
                try:
                    req_changed = old_req.read_bytes() != new_req.read_bytes()
                except Exception:
                    req_changed = True
        result["requirements_changed"] = req_changed

        backup_path: Path | None = None
        if backup:
            label = f"pre-update-{(from_version or 'unknown').replace('/', '_')}"
            backup_path = create_backup(root, ud, label)
            result["backup"] = backup_path.name

        _install_staging(staging, root, token)
        _clear_pycache(root)

        if req_changed and install_requirements_enabled:
            ok, tail = install_requirements(root)
            result["requirements_installed"] = ok
            result["requirements_log"] = tail
            if not ok:
                result["message"] = "代码已更新，但依赖安装失败，请手动执行 pip install -r requirements.txt"
        result["ok"] = True

        entry = {
            "ts": ts,
            "action": "update",
            "from_version": from_version,
            "to_version": result["to_version"],
            "source": source,
            "package": result["package"],
            "backup": result["backup"],
            "files": installed,
            "requirements_changed": req_changed,
            "requirements_installed": result["requirements_installed"],
            "message": result["message"],
        }
        _append_history(ud, entry)
        _prune_backups(ud, keep_backups)
        if not result["message"]:
            result["message"] = f"更新已安装：v{from_version or '?'} → v{result['to_version'] or '?'}，共 {installed} 个文件"
        deps_failed = bool(req_changed and install_requirements_enabled and not result["requirements_installed"])
        emit(
            "update",
            f"更新包已安装（来源：{source}，v{from_version or '?'} → v{result['to_version'] or '?'}，{installed} 个文件"
            + (f"，备份：{result['backup']}" if result["backup"] else "")
            + ("，依赖安装失败" if deps_failed else "")
            + "）",
            "WARNING" if deps_failed else "INFO",
        )
        return result
    except UpdateError as exc:
        result["message"] = str(exc)
        emit("update", f"更新失败：{exc}", "ERROR")
        return result
    except Exception as exc:
        result["message"] = f"更新失败：{type(exc).__name__}: {exc}"
        emit("update", f"更新失败：{type(exc).__name__}: {exc}", "ERROR")
        return result
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def rollback_package(
    backup_name: str,
    root: Path,
    updates_dir: Path | None = None,
    *,
    install_requirements_enabled: bool = False,
    from_version: str = "",
    keep_backups: int = 5,
) -> dict:
    """从更新前自动生成的备份 zip 回滚。"""
    root = Path(root)
    ud = updates_root(updates_dir, root)
    safe_name = Path(str(backup_name)).name
    if not safe_name or safe_name != str(backup_name):
        return {"ok": False, "message": "备份文件名非法"}
    backup_path = ud / "backups" / safe_name
    if not backup_path.is_file():
        return {"ok": False, "message": f"备份不存在：{safe_name}"}
    result = apply_package(
        backup_path, root, ud, source="rollback", backup=False,
        install_requirements_enabled=install_requirements_enabled, from_version=from_version,
        keep_backups=keep_backups, package_name=safe_name,
    )
    if result.get("ok"):
        # 回滚记录单独再记一条（apply_package 已记 update 记录，这里补标 action）
        history = load_history(ud)
        if history:
            history[-1]["action"] = "rollback"
            history[-1]["to_version"] = result.get("to_version") or history[-1].get("to_version") or ""
            _save_history(ud, history)
        emit("update", f"已从备份 {safe_name} 回滚", "WARNING")
        result["message"] = f"已从备份 {safe_name} 回滚" + (f" 到 v{result['to_version']}" if result.get("to_version") else "")
    return result


# ------------------------------------------------------------------ 清单检查与下载
async def fetch_manifest(url: str, timeout: float = 30.0) -> dict:
    """获取更新清单 JSON。清单格式：
    {"version": "1.1.0", "url": "qqbridge-1.1.0.zip", "sha256": "…", "notes": "更新说明", "published_at": "…"}
    url 可以是绝对地址，也可以是相对清单地址的相对路径。
    """
    u = str(url or "").strip()
    parsed = urlparse(u)
    if parsed.scheme not in ("http", "https"):
        raise UpdateError("更新清单链接必须以 http:// 或 https:// 开头")
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.get(u, headers={"Cache-Control": "no-cache"})
    except Exception as exc:
        raise UpdateError(f"获取更新清单失败：{type(exc).__name__}: {exc}")
    if resp.status_code != 200:
        raise UpdateError(f"获取更新清单失败：HTTP {resp.status_code}")
    try:
        data = resp.json()
    except Exception:
        raise UpdateError("更新清单不是有效的 JSON")
    if not isinstance(data, dict):
        raise UpdateError("更新清单格式错误：应为 JSON 对象")
    version = str(data.get("version") or "").strip()
    if not version:
        raise UpdateError("更新清单缺少 version 字段")
    pkg_url = str(data.get("url") or data.get("download_url") or "").strip()
    if not pkg_url:
        raise UpdateError("更新清单缺少 url（更新包下载地址）字段")
    pkg_url = urljoin(u, pkg_url)
    return {
        "version": version,
        "url": pkg_url,
        "sha256": str(data.get("sha256") or "").strip().lower(),
        "notes": str(data.get("notes") or data.get("changelog") or ""),
        "published_at": data.get("published_at") or data.get("time") or "",
        "force": bool(data.get("force", False)),
        "raw": data,
    }


async def download_package(url: str, dest: Path, *, max_size_mb: int = 200, timeout: float = 60.0, sha256: str | None = None) -> dict:
    """流式下载更新包到 dest，校验大小 / SHA-256 / zip 结构。返回 {size, sha256}。"""
    u = str(url or "").strip()
    parsed = urlparse(u)
    if parsed.scheme not in ("http", "https"):
        raise UpdateError("更新包链接必须以 http:// 或 https:// 开头")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    max_bytes = int(max_size_mb) * 1024 * 1024
    total = 0
    h = hashlib.sha256()
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=min(30.0, timeout)), follow_redirects=True) as client:
            async with client.stream("GET", u, headers={"Cache-Control": "no-cache"}) as resp:
                if resp.status_code != 200:
                    raise UpdateError(f"下载更新包失败：HTTP {resp.status_code}")
                clen = resp.headers.get("content-length")
                if clen and clen.isdigit() and int(clen) > max_bytes:
                    raise UpdateError(f"更新包过大（{int(clen) / 1048576:.1f} MB，上限 {max_size_mb} MB）")
                with open(dest, "wb") as f:
                    async for chunk in resp.aiter_bytes(1024 * 256):
                        if not chunk:
                            continue
                        total += len(chunk)
                        if total > max_bytes:
                            raise UpdateError(f"更新包过大（超过上限 {max_size_mb} MB）")
                        f.write(chunk)
                        h.update(chunk)
    except UpdateError:
        try:
            dest.unlink(missing_ok=True)
        except Exception:
            pass
        raise
    except Exception as exc:
        try:
            dest.unlink(missing_ok=True)
        except Exception:
            pass
        raise UpdateError(f"下载更新包失败：{type(exc).__name__}: {exc}")
    if total == 0:
        dest.unlink(missing_ok=True)
        raise UpdateError("下载到的更新包为空")
    actual_sha = h.hexdigest()
    exp = normalize_sha256(sha256)
    if exp and exp != actual_sha:
        dest.unlink(missing_ok=True)
        raise UpdateError(f"SHA-256 校验失败：期望 {exp[:16]}…，实际 {actual_sha[:16]}…")
    read_package_info(dest)  # 提前验证 zip 结构与安全性
    return {"size": total, "sha256": actual_sha}
