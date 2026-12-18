#!/usr/bin/env python
"""生成在线更新包（zip）与更新清单 latest.json。

用法（项目根目录）：
  python tools/make_update_package.py                     # 版本号取 app/__init__.py 的 __version__
  python tools/make_update_package.py --notes "修复若干问题"
  python tools/make_update_package.py --base-url https://example.com/qqbridge
  python tools/make_update_package.py --out release --url NIGHTMCQQBotBridge-custom.zip

产物：
  release/NIGHTMCQQBotBridge-<version>.zip   更新包（仅包含允许在线更新的内容）
  release/latest.json              更新清单（version / url / sha256 / notes / published_at）
  release/NIGHTMCQQBotBridge-<version>.zip.sha256
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_version(root: Path) -> str:
    text = (root / "app" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r"__version__\s*=\s*[\"']([^\"']+)[\"']", text)
    if not m:
        raise SystemExit("无法从 app/__init__.py 读取 __version__")
    return m.group(1)


def collect_files(root: Path) -> list[tuple[Path, str]]:
    """只收集允许在线更新覆盖的内容（与 app/updater.py 的白名单一致）。"""
    files: list[tuple[Path, str]] = []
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
            files.append((p, p.relative_to(root).as_posix()))
    for name in ("requirements.txt", "README.md", "start.bat", "dev.bat", "build_web.bat", "pytest.ini"):
        p = root / name
        if p.is_file():
            files.append((p, name))
    return files


def build_zip(root: Path, dest: Path) -> int:
    files = collect_files(root)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for src, arc in files:
            z.write(src, arc)
    return len(files)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description="生成 NIGHTMCQQBotBridge 在线更新包与 latest.json")
    parser.add_argument("--notes", default="", help="更新说明（写入 latest.json 的 notes）")
    parser.add_argument("--out", default="release", help="输出目录（默认 release）")
    parser.add_argument("--url", default="", help="清单中的更新包地址（默认使用文件名；可填绝对地址或相对清单的路径）")
    parser.add_argument("--base-url", default="", help="更新包所在目录的 URL 前缀，与文件名拼接后写入清单 url")
    parser.add_argument("--force", action="store_true", help="写入清单 force=true（提示必须更新）")
    parser.add_argument("--version", default="", help="覆盖版本号（默认读取 app/__init__.py）")
    args = parser.parse_args()

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

    version = args.version.strip() or read_version(ROOT)
    out_dir = (ROOT / args.out) if not Path(args.out).is_absolute() else Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_name = f"NIGHTMCQQBotBridge-{version}.zip"
    zip_path = out_dir / zip_name
    count = build_zip(ROOT, zip_path)
    digest = sha256_file(zip_path)

    # 用更新模块自身的校验逻辑验证一遍结构
    try:
        from app import updater
        info = updater.read_package_info(zip_path)
        if info.get("version") != version:
            print(f"[警告] 更新包内 app/__init__.py 的版本为 {info.get('version')!r}，与目标版本 {version!r} 不一致")
    except Exception as exc:
        raise SystemExit(f"生成的更新包未通过结构校验：{exc}")

    if args.url:
        pkg_url = args.url
    elif args.base_url:
        pkg_url = args.base_url.rstrip("/") + "/" + zip_name
    else:
        pkg_url = zip_name
    notes = args.notes.strip() or f"NIGHTMCQQBotBridge v{version} 更新包"
    manifest = {
        "version": version,
        "url": pkg_url,
        "sha256": digest,
        "notes": notes,
        "published_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    if args.force:
        manifest["force"] = True
    manifest_path = out_dir / "latest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / f"{zip_name}.sha256").write_text(f"{digest}  {zip_name}\n", encoding="utf-8")

    size_kb = zip_path.stat().st_size / 1024
    print(f"更新包已生成：{zip_path}（{count} 个文件，{size_kb:.1f} KB）")
    print(f"SHA-256：{digest}")
    print(f"更新清单：{manifest_path}")
    if pkg_url == zip_name:
        print("提示：清单里的 url 是相对路径，上传到服务器后请与 zip 放在同一目录，或用 --base-url / --url 指定绝对地址。")


if __name__ == "__main__":
    main()
