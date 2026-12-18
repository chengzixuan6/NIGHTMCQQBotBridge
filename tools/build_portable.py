"""构建绿色便携版（自带 Python 3.12 embeddable 运行时 + 全部依赖），输出到系统临时目录的 nightmc_build 下。

用法: python tools/build_portable.py
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = Path(tempfile.gettempdir()) / "nightmc_build"
STAGE_PARENT = BUILD / "stage"
STAGE = STAGE_PARENT / "NIGHTMCQQBotBridge"
VER = None
for line in (ROOT / "app" / "__init__.py").read_text(encoding="utf-8").splitlines():
    if line.startswith("__version__"):
        VER = line.split("=", 1)[1].strip().strip('"').strip("'")
assert VER

PY_URL = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip"
EMBED_ZIP = BUILD / "python-3.12.10-embed-amd64.zip"


def download(url: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size > 5_000_000:
        return
    print("downloading", url)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)


def copytree(src: Path, dst: Path, skip_names: tuple[str, ...] = ()) -> None:
    for p in sorted(src.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(src)
        if any(part in ("__pycache__", ".git", ".venv") for part in rel.parts):
            continue
        if p.suffix in (".pyc", ".pyo"):
            continue
        if rel.parts and rel.parts[0] in skip_names:
            continue
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)


def main() -> None:
    if BUILD.exists():
        shutil.rmtree(BUILD)
    BUILD.mkdir(parents=True, exist_ok=True)
    STAGE.mkdir(parents=True, exist_ok=True)

    download(PY_URL, EMBED_ZIP)
    py_dir = STAGE / "runtime" / "python"
    py_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(EMBED_ZIP) as z:
        z.extractall(py_dir)
    print("embeddable extracted:", sorted(p.name for p in py_dir.iterdir())[:12])

    # 依赖：复制本地 .venv 的 site-packages（同为 Windows x64 / CPython 3.12）
    src_site = ROOT / ".venv" / "Lib" / "site-packages"
    dst_site = py_dir / "Lib" / "site-packages"
    assert src_site.is_dir(), src_site
    copytree(src_site, dst_site)
    print("site-packages copied:", sum(1 for _ in dst_site.rglob("*") if _.is_file()), "files")

    # python312._pth：让 embeddable 找到依赖与项目根目录
    pth = py_dir / "python312._pth"
    pth.write_text("python312.zip\n.\nLib\\site-packages\n..\\..\nimport site\n", encoding="utf-8")

    # 项目文件（按要求：便携包不包含 README）
    copytree(ROOT / "app", STAGE / "app")
    copytree(ROOT / "web" / "dist", STAGE / "web" / "dist")
    copytree(ROOT / "tools", STAGE / "tools")
    for name in ("start.bat", "dev.bat", "requirements.txt", "pytest.ini"):
        shutil.copy2(ROOT / name, STAGE / name)
    (STAGE / "data").mkdir(exist_ok=True)
    (STAGE / "logs").mkdir(exist_ok=True)
    (STAGE / "data" / ".gitkeep").write_text("", encoding="utf-8")
    (STAGE / "logs" / ".gitkeep").write_text("", encoding="utf-8")

    out = BUILD / f"NIGHTMCQQBotBridge-v{VER}-portable.zip"
    if out.exists():
        out.unlink()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(STAGE_PARENT.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(STAGE_PARENT).as_posix())
    h = hashlib.sha256(out.read_bytes()).hexdigest()
    (BUILD / f"NIGHTMCQQBotBridge-v{VER}-portable.zip.sha256").write_text(f"{h}  {out.name}\n", encoding="utf-8")
    print("portable built:", out, f"{out.stat().st_size / 1048576:.1f} MB")
    print("sha256:", h)
    print("readme included:", any("README" in n for n in zipfile.ZipFile(out).namelist()))


if __name__ == "__main__":
    main()
