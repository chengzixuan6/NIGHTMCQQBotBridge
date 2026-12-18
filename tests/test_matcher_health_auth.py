"""自动配对打分、健康判定阈值、认证与 CSRF 测试。"""
from __future__ import annotations

import asyncio
import time

import pytest

from app.bridge.health import HealthMonitor
from app.bridge.mapping import MappingService
from app.bridge.matcher import AutoMatcher, dhash_bytes, dhash_similarity, name_similarity
from app.security import AuthManager


# ------------------------------------------------------------------ 自动配对
@pytest.mark.asyncio
async def test_matcher_group_and_user_candidates(config):
    config.update({
        "matching": {"group_threshold": 0.8, "user_threshold": 0.8, "auto_confirm_group": True, "auto_confirm_user": False, "enable_avatar_hash": False},
    })
    m = MappingService(config)
    gm = m.ensure_group("G_OPENID", official_name="测试群", member_count=4, meta_update={"official": {"bot_is_admin": False}})
    # 官方用户（在该群出现过）
    um = m.ensure_user("U_MEMBER_1", openid_type="member_openid", nickname="张三", card="三哥", role="member", group_openid="G_OPENID")
    m.learn_from_directory({
        "groups": [{"group_id": 100200300, "group_name": "测试群", "member_count": 4, "owner_id": 10003}],
        "friends": [],
        "members": {100200300: [
            {"user_id": 10001, "nickname": "Mock野机", "card": "机器人", "role": "member"},
            {"user_id": 10002, "nickname": "张三", "card": "三哥", "role": "member"},
            {"user_id": 10003, "nickname": "李四", "card": "群主四", "role": "owner"},
        ]},
    })
    matcher = AutoMatcher(config, m, lambda: 10001)
    result = await matcher.scan()
    assert result["groups_proposed"] == 1
    g_after = m.get_group("G_OPENID")
    # 达到阈值且 auto_confirm_group=true → 自动确认
    assert g_after["status"] == "confirmed"
    assert g_after["group_id"] == 100200300
    assert g_after["confidence"] >= 0.8
    assert g_after["virtual_id"] == gm["virtual_id"]  # 虚拟 ID 保留

    # 用户：只进候选，不自动确认
    u_after = m.get_user("U_MEMBER_1")
    assert u_after["status"] == "candidate"
    assert u_after["qq_id"] == 10002
    assert u_after["confidence"] >= 0.8
    cands = m.list_candidates("user")
    assert any(c["openid"] == "U_MEMBER_1" for c in cands)

    # 再次扫描：已 confirmed 的不会被覆盖；候选也不会重复提议
    result2 = await matcher.scan()
    assert result2["groups_proposed"] == 0
    assert m.get_group("G_OPENID")["group_id"] == 100200300


@pytest.mark.asyncio
async def test_matcher_never_overwrites_confirmed(config):
    config.update({"matching": {"enable_avatar_hash": False, "auto_confirm_group": True}})
    m = MappingService(config)
    m.ensure_group("G_OPENID", official_name="测试群", member_count=4)
    m.bind_group("G_OPENID", 555555, source="manual")
    m.learn_from_directory({"groups": [{"group_id": 100200300, "group_name": "测试群", "member_count": 4}], "friends": [], "members": {}})
    matcher = AutoMatcher(config, m, lambda: 10001)
    await matcher.scan()
    assert m.get_group("G_OPENID")["group_id"] == 555555
    assert m.get_group("G_OPENID")["source"] == "manual"


def test_name_similarity_and_dhash():
    assert name_similarity("测试群", "测试群") == 1.0
    assert name_similarity("", "abc") == 0.0
    assert 0.4 < name_similarity("测试群（Mock）", "测试群") <= 0.9
    # 生成两张简单灰度图比较 dhash
    from PIL import Image
    import io

    def png(rows):
        img = Image.new("L", (9, 8))
        px = img.load()
        for y in range(8):
            for x in range(9):
                px[x, y] = rows[y][x]
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    a = [[255 if x < 4 else 0 for x in range(9)] for _ in range(8)]
    b = [[255 if x < 5 else 0 for x in range(9)] for _ in range(8)]
    c = [[0 if x < 4 else 255 for x in range(9)] for _ in range(8)]
    ha, hb, hc = dhash_bytes(png(a)), dhash_bytes(png(b)), dhash_bytes(png(c))
    assert ha and hb and hc
    assert dhash_similarity(ha, hb) >= 0.7
    assert dhash_similarity(ha, ha) == 1.0
    inv = format(int(ha, 16) ^ ((1 << 64) - 1), "016x")
    assert dhash_similarity(ha, inv) == 0.0
    assert dhash_similarity(ha, None) is None
    assert dhash_bytes(b"not an image") is None


# ------------------------------------------------------------------ 健康判定
def test_health_official_grace_and_heartbeat(config):
    config.update({"health": {"official_offline_after": 0.05, "onebot_heartbeat_timeout": 3.0, "onebot_offline_after": 0.0}})
    h = HealthMonitor(config)
    # 初始：从未连接 → 离线
    ev = h.update(official_connected=False, official_reason="未连接", official_token_ok=True,
                  onebot_connected=False, onebot_last_heartbeat=0, onebot_mode="forward", onebot_reason="未连接")
    assert h.official_online is False and h.onebot_online is False
    assert ev == []

    # 官方连接 → 在线
    ev = h.update(official_connected=True, official_reason="", official_token_ok=True,
                  onebot_connected=True, onebot_last_heartbeat=time.time(), onebot_mode="forward", onebot_reason="")
    assert h.official_online is True and h.onebot_online is True
    assert {e["component"] for e in ev} == {"official", "onebot"}

    # 官方刚断开：宽限期内仍在线
    ev = h.update(official_connected=False, official_reason="网关断开", official_token_ok=True,
                  onebot_connected=True, onebot_last_heartbeat=time.time(), onebot_mode="forward", onebot_reason="")
    assert h.official_online is True
    assert ev == []

    # 超过宽限期 → 离线
    time.sleep(0.08)
    ev = h.update(official_connected=False, official_reason="网关断开", official_token_ok=True,
                  onebot_connected=True, onebot_last_heartbeat=time.time(), onebot_mode="forward", onebot_reason="")
    assert h.official_online is False
    assert len(ev) == 1 and ev[0]["component"] == "official" and ev[0]["online"] is False
    assert "网关断开" in ev[0]["reason"]

    # 野机心跳超时 → 离线
    ev = h.update(official_connected=True, official_reason="", official_token_ok=True,
                  onebot_connected=True, onebot_last_heartbeat=time.time() - 10, onebot_mode="forward", onebot_reason="")
    assert h.onebot_online is False
    assert any(e["component"] == "onebot" and e["online"] is False and "心跳超时" in e["reason"] for e in ev)

    # 心跳恢复 → 在线
    ev = h.update(official_connected=True, official_reason="", official_token_ok=True,
                  onebot_connected=True, onebot_last_heartbeat=time.time(), onebot_mode="forward", onebot_reason="")
    assert h.onebot_online is True
    assert any(e["component"] == "onebot" and e["online"] is True for e in ev)

    # token 无效即使 WS 连接也判定离线
    ev = h.update(official_connected=True, official_reason="", official_token_ok=False,
                  onebot_connected=True, onebot_last_heartbeat=time.time(), onebot_mode="forward", onebot_reason="")
    assert h.official_online is False
    assert "token" in h.official_reason

    # HTTP 模式不做心跳超时判定
    h2 = HealthMonitor(config)
    h2.update(official_connected=False, official_reason="", official_token_ok=True,
              onebot_connected=True, onebot_last_heartbeat=time.time() - 999, onebot_mode="http", onebot_reason="")
    assert h2.onebot_online is True


# ------------------------------------------------------------------ 认证
def test_auth_password_session_csrf_and_rate_limit(config, tmp_path):
    auth = AuthManager(tmp_path / "auth.json", tmp_path / "secret.key", config)
    assert auth.initialized is False
    with pytest.raises(ValueError):
        auth.set_password("123")
    auth.set_password("admin123")
    assert auth.initialized is True
    assert auth.verify_password("admin123") is True
    assert auth.verify_password("wrong") is False

    sid, cookie, csrf = auth.create_session()
    assert auth.verify_cookie(cookie) == sid
    assert auth.verify_cookie(cookie + "x") is None
    assert auth.verify_cookie("garbage") is None
    assert auth.verify_csrf(sid, csrf) is True
    assert auth.verify_csrf(sid, "bad") is False

    # 密码持久化（新实例可验证）
    auth2 = AuthManager(tmp_path / "auth.json", tmp_path / "secret.key", config)
    assert auth2.verify_password("admin123") is True

    # 登录限速：5 次/分钟
    ip = "127.0.0.1"
    for _ in range(5):
        ok, _ = auth.login_rate_ok(ip)
        assert ok is True
        auth.record_login_failure(ip)
    ok, retry = auth.login_rate_ok(ip)
    assert ok is False and retry >= 1
    auth.clear_login_failures(ip)
    ok, _ = auth.login_rate_ok(ip)
    assert ok is True

    # 修改密码使旧会话失效
    auth.set_password("newpass456")
    assert auth.verify_cookie(cookie) is None
    assert auth.verify_password("newpass456") is True
