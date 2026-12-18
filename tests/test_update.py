"""在线更新模块测试：zip 校验、安全解包、备份、覆盖安装、依赖变化判断、回滚与历史。"""
from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from app import updater
from app.updater import UpdateError


def make_zip(path: Path, files: dict[str, str | bytes]) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in files.items():
            z.writestr(name, content)
    return path


def make_root(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "app").mkdir(parents=True)
    (root / "web" / "dist").mkdir(parents=True)
    (root / "data").mkdir(parents=True)
    (root / "logs").mkdir(parents=True)
    (root / "app" / "__init__.py").write_text('__version__ = "1.0.0"\n', encoding="utf-8")
    (root / "app" / "main.py").write_text("# old main\n", encoding="utf-8")
    (root / "app" / "old_module.py").write_text("OLD = 1\n", encoding="utf-8")
    (root / "web" / "dist" / "index.html").write_text("old index", encoding="utf-8")
    (root / "requirements.txt").write_text("fastapi\n", encoding="utf-8")
    (root / "README.md").write_text("old readme", encoding="utf-8")
    (root / "data" / "config.json").write_text('{"keep": true}', encoding="utf-8")
    (root / "logs" / "app.log").write_text("important log", encoding="utf-8")
    return root


def new_package(tmp_path: Path, prefix: str = "", version: str = "1.1.0") -> Path:
    p = prefix
    files = {
        f"{p}app/__init__.py": f'"""x"""\n__version__ = "{version}"\n',
        f"{p}app/main.py": "# new main\n",
        f"{p}app/new_module.py": "NEW = 1\n",
        f"{p}app/__pycache__/junk.pyc": b"\x00\x01",
        f"{p}web/dist/index.html": "new index",
        f"{p}web/src/ignored.vue": "<template/>",
        f"{p}requirements.txt": "fastapi\nuvicorn\n",
        f"{p}README.md": "new readme",
        f"{p}start.bat": "new bat",
        f"{p}data/config.json": '{"keep": false, "hacked": true}',
        f"{p}logs/app.log": "HACKED",
        f"{p}.venv/pyvenv.cfg": "HACKED",
    }
    return make_zip(tmp_path / "pkg.zip", files)


# ------------------------------------------------------------------ 版本
def test_version_compare():
    assert updater.is_newer("1.1.0", "1.0.0") is True
    assert updater.is_newer("1.0.0", "1.0.0") is False
    assert updater.is_newer("1.0.0", "1.1.0") is False
    assert updater.is_newer("v1.2.0", "1.1.9") is True
    assert updater.is_newer("1.10.0", "1.9.9") is True
    assert updater.is_newer("2.0.0-beta", "1.9.9") is True
    assert updater.is_newer("1.0.1", "1.0") is True


# ------------------------------------------------------------------ 校验
def test_inspect_zip_safe_entries_and_version(tmp_path):
    z = new_package(tmp_path)
    with zipfile.ZipFile(z) as zf:
        info = updater.inspect_zip(zf)
    assert info["prefix"] == ""
    assert info["version"] == "1.1.0"
    rels = {e["rel"] for e in info["entries"] if e["keep"]}
    assert "app/main.py" in rels and "web/dist/index.html" in rels and "requirements.txt" in rels
    assert "web/src/ignored.vue" not in rels
    assert "data/config.json" not in rels
    assert "logs/app.log" not in rels
    assert ".venv/pyvenv.cfg" not in rels
    assert "app/__pycache__/junk.pyc" not in rels
    assert info["skipped"] >= 4


def test_inspect_zip_wrapper_folder(tmp_path):
    z = make_zip(tmp_path / "wrapped.zip", {
        "NIGHTMCQQBotBridge-1.2.0/app/__init__.py": '__version__ = "1.2.0"\n',
        "NIGHTMCQQBotBridge-1.2.0/app/main.py": "# main\n",
        "NIGHTMCQQBotBridge-1.2.0/web/dist/index.html": "hi",
        "NIGHTMCQQBotBridge-1.2.0/README.md": "readme",
    })
    with zipfile.ZipFile(z) as zf:
        info = updater.inspect_zip(zf)
    assert info["prefix"] == "NIGHTMCQQBotBridge-1.2.0/"
    assert info["version"] == "1.2.0"
    rels = {e["rel"] for e in info["entries"] if e["keep"]}
    assert rels == {"app/__init__.py", "app/main.py", "web/dist/index.html", "README.md"}


def test_inspect_zip_rejects_unsafe_paths(tmp_path):
    for bad in ("../evil.txt", "app/../../evil.txt", "/abs/evil.txt", "C:/Windows/evil.txt"):
        z = make_zip(tmp_path / "bad.zip", {"app/main.py": "# ok", bad: "evil"})
        with zipfile.ZipFile(z) as zf:
            with pytest.raises(UpdateError) as ei:
                updater.inspect_zip(zf)
            assert "不安全" in str(ei.value)


def test_inspect_zip_requires_app_main(tmp_path):
    z = make_zip(tmp_path / "nomain.zip", {"README.md": "hello", "web/dist/index.html": "x"})
    with zipfile.ZipFile(z) as zf:
        with pytest.raises(UpdateError) as ei:
            updater.inspect_zip(zf)
        assert "app/main.py" in str(ei.value)
    bad = tmp_path / "notzip.zip"
    bad.write_bytes(b"not a zip")
    with pytest.raises(UpdateError):
        updater.read_package_info(bad)


def test_sha256_helpers(tmp_path):
    f = tmp_path / "a.bin"
    f.write_bytes(b"hello world")
    import hashlib
    exp = hashlib.sha256(b"hello world").hexdigest()
    assert updater.normalize_sha256(exp.upper()) == exp
    assert updater.normalize_sha256("sha256:" + exp) == exp
    assert updater.normalize_sha256("") == ""
    with pytest.raises(UpdateError):
        updater.normalize_sha256("abc")
    assert updater.verify_sha256(f, exp) == exp
    assert updater.verify_sha256(f, "") == exp
    with pytest.raises(UpdateError) as ei:
        updater.verify_sha256(f, "0" * 64)
    assert "校验失败" in str(ei.value)


# ------------------------------------------------------------------ 安装 / 回滚
def test_apply_package_and_rollback(tmp_path):
    root = make_root(tmp_path)
    pkg = new_package(tmp_path)
    ud = root / "data" / "updates"

    result = updater.apply_package(
        pkg, root, ud, source="upload", backup=True, install_requirements_enabled=False,
        from_version="1.0.0", keep_backups=5,
    )
    assert result["ok"] is True, result["message"]
    assert result["to_version"] == "1.1.0"
    assert result["backup"].startswith("pre-update-1.0.0-") and result["backup"].endswith(".zip")
    assert result["requirements_changed"] is True
    assert result["requirements_installed"] is False
    assert result["files_installed"] >= 6

    # 新文件生效，旧 app 被整体替换
    assert "__version__ = \"1.1.0\"" in (root / "app" / "__init__.py").read_text(encoding="utf-8")
    assert (root / "app" / "main.py").read_text(encoding="utf-8") == "# new main\n"
    assert (root / "app" / "new_module.py").exists()
    assert not (root / "app" / "old_module.py").exists()
    assert not (root / "app" / "__pycache__").exists()
    assert (root / "web" / "dist" / "index.html").read_text(encoding="utf-8") == "new index"
    assert (root / "README.md").read_text(encoding="utf-8") == "new readme"
    assert (root / "requirements.txt").read_text(encoding="utf-8") == "fastapi\nuvicorn\n"
    assert (root / "start.bat").read_text(encoding="utf-8") == "new bat"
    # 绝不覆盖数据、日志、未允许的目录
    assert (root / "data" / "config.json").read_text(encoding="utf-8") == '{"keep": true}'
    assert (root / "logs" / "app.log").read_text(encoding="utf-8") == "important log"
    assert not (root / "web" / "src" / "ignored.vue").exists()
    assert not (root / ".venv").exists()

    # 更新前备份包含旧版本文件，且不含 data/logs
    backup_zip = ud / "backups" / result["backup"]
    assert backup_zip.is_file()
    with zipfile.ZipFile(backup_zip) as zf:
        names = set(zf.namelist())
        assert "app/old_module.py" in names
        assert "data/config.json" not in names
        assert "logs/app.log" not in names
        assert "__version__ = \"1.0.0\"" in zf.read("app/__init__.py").decode("utf-8")

    # 历史记录
    history = updater.load_history(ud)
    assert len(history) == 1
    assert history[0]["action"] == "update" and history[0]["from_version"] == "1.0.0" and history[0]["to_version"] == "1.1.0"
    assert history[0]["requirements_changed"] is True
    assert len(updater.list_backups(ud)) == 1
    assert len(updater.list_packages(ud)) == 0  # 包在 data/updates 根下（测试传入的是 tmp pkg 路径）

    # 回滚
    rb = updater.rollback_package(result["backup"], root, ud, from_version="1.1.0")
    assert rb["ok"] is True, rb["message"]
    assert rb["to_version"] == "1.0.0"
    assert "__version__ = \"1.0.0\"" in (root / "app" / "__init__.py").read_text(encoding="utf-8")
    assert (root / "app" / "old_module.py").exists()
    assert not (root / "app" / "new_module.py").exists()
    assert (root / "web" / "dist" / "index.html").read_text(encoding="utf-8") == "old index"
    assert (root / "README.md").read_text(encoding="utf-8") == "old readme"
    # 数据依然原样
    assert (root / "data" / "config.json").read_text(encoding="utf-8") == '{"keep": true}'
    history = updater.load_history(ud)
    assert len(history) == 2 and history[-1]["action"] == "rollback"

    # 不存在的备份 / 非法名字
    assert updater.rollback_package("nope.zip", root, ud)["ok"] is False
    assert updater.rollback_package("../history.json", root, ud)["ok"] is False


def test_apply_invalid_package_keeps_current_files(tmp_path):
    root = make_root(tmp_path)
    bad = make_zip(tmp_path / "bad.zip", {"app/main.py": "# new", "../evil.txt": "x"})
    res = updater.apply_package(bad, root, root / "data" / "updates", from_version="1.0.0", install_requirements_enabled=False)
    assert res["ok"] is False and "不安全" in res["message"]
    assert (root / "app" / "old_module.py").exists()
    assert "__version__ = \"1.0.0\"" in (root / "app" / "__init__.py").read_text(encoding="utf-8")
    assert updater.load_history(root / "data" / "updates") == []
    assert list((root / "data" / "updates").glob("staging-*")) == []


def test_backup_pruning(tmp_path):
    root = make_root(tmp_path)
    ud = root / "data" / "updates"
    for i in range(3):
        (tmp_path / f"p{i}").mkdir()
        pkg = new_package(tmp_path / f"p{i}", version=f"1.{i + 1}.0")
        res = updater.apply_package(pkg, root, ud, backup=True, install_requirements_enabled=False, from_version="1.0.0", keep_backups=2, package_name=f"p{i}.zip")
        assert res["ok"] is True
    assert len(updater.list_backups(ud)) == 2
