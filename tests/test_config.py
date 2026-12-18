"""配置与端口迁移测试。"""
from __future__ import annotations

import json

from app.config import DEFAULT_SERVER_PORT, LEGACY_DEFAULT_PORT, ConfigStore


def test_fresh_default_port(tmp_path):
    cfg = ConfigStore(tmp_path / "config.json")
    assert cfg.get("server", "port") == DEFAULT_SERVER_PORT
    assert DEFAULT_SERVER_PORT != 8080
    assert cfg.get("server", "host") == "127.0.0.1"
    saved = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert saved["server"]["port"] == DEFAULT_SERVER_PORT
    assert cfg.port_migrated_from is None
    # 新字段 update 分组存在默认值
    assert saved["update"]["enabled"] is True
    assert saved["update"]["manifest_url"] == ""


def test_legacy_default_port_is_migrated_once(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({
        "server": {"host": "127.0.0.1", "port": LEGACY_DEFAULT_PORT},
        "official": {"app_id": "123456"},
        "policy": {"inbound_mode": "official_only"},
    }, ensure_ascii=False), encoding="utf-8")
    cfg = ConfigStore(p)
    # 迁移到新默认端口，并保留其它配置
    assert cfg.get("server", "port") == DEFAULT_SERVER_PORT
    assert cfg.port_migrated_from == LEGACY_DEFAULT_PORT
    assert cfg.get("official", "app_id") == "123456"
    assert cfg.get("policy", "inbound_mode") == "official_only"
    saved = json.loads(p.read_text(encoding="utf-8"))
    assert saved["server"]["port"] == DEFAULT_SERVER_PORT
    assert saved["server"]["legacy_port_migrated"] is True

    # 再次加载：不会重复迁移
    cfg2 = ConfigStore(p)
    assert cfg2.port_migrated_from is None
    assert cfg2.get("server", "port") == DEFAULT_SERVER_PORT

    # 迁移完成（带标记）后，用户主动改回 8080 应被尊重，不再自动迁移
    cfg2.update({"server": {"port": 8080}})
    cfg3 = ConfigStore(p)
    assert cfg3.get("server", "port") == 8080
    assert cfg3.port_migrated_from is None


def test_custom_port_not_migrated(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"server": {"port": 19001}}), encoding="utf-8")
    cfg = ConfigStore(p)
    assert cfg.get("server", "port") == 19001
    assert cfg.port_migrated_from is None
