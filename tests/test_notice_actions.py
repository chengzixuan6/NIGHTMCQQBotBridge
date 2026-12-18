"""被动回复次数/窗口、掉线提示逻辑、只读动作与代发策略测试。"""
from __future__ import annotations

import pytest

from app.bridge.offline_notice import NoticeTarget, OfflineNoticeManager
from conftest import (
    FakeSender,
    flush_tasks,
    make_bridge,
    official_c2c_event,
    official_group_event,
    onebot_group_event,
)


def _prep(config):
    # 模拟已配置官方机器人（否则按设计会跳过 official_down 的掉线提示）
    config.update({"official": {"app_id": "123456", "app_secret": "test_secret_value", "auto_fetch_group_info": False, "auto_fetch_bot_me": False}})


# ------------------------------------------------------------------ 被动回复
@pytest.mark.asyncio
async def test_passive_reply_limit_group_default_5_then_proactive(config):
    _prep(config)
    bridge, _ = make_bridge(config)
    await bridge._on_official_event(*official_group_event(content="触发消息", msg_id="ROBOT1.0_pass1"), 1)
    bridge.sender.calls.clear()
    target = NoticeTarget(is_group=True, group_openid="G_OPENID_1", msg_id="ROBOT1.0_pass1")
    for i in range(6):
        ok, mode, err, _ = await bridge._send_official_text_ex(target, f"回复 {i}", None, None)
        assert ok, err
    calls = bridge.sender.calls
    assert [c["mode"] for c in calls[:5]] == ["passive"] * 5
    assert [c["msg_seq"] for c in calls[:5]] == [1, 2, 3, 4, 5]
    assert all(c["msg_id"] == "ROBOT1.0_pass1" for c in calls[:5])
    # 第 6 次超出被动次数 → 走主动消息
    assert calls[5]["mode"] == "proactive"
    assert not calls[5].get("msg_id")


@pytest.mark.asyncio
async def test_passive_reply_limit_admin_50(config):
    _prep(config)
    bridge, _ = make_bridge(config)
    bridge.mapping.ensure_group("G_OPENID_1", meta_update={"official": {"bot_is_admin": True}})
    await bridge._on_official_event(*official_group_event(content="触发消息", msg_id="ROBOT1.0_pass_admin"), 1)
    bridge.sender.calls.clear()
    target = NoticeTarget(is_group=True, group_openid="G_OPENID_1")
    for i in range(8):
        ok, mode, err, _ = await bridge._send_official_text_ex(target, f"回复 {i}", None, None)
        assert ok and mode == "passive", err
    assert bridge.sender.calls[-1]["msg_seq"] == 8


@pytest.mark.asyncio
async def test_passive_reply_window_expired_goes_proactive(config):
    _prep(config)
    config.update({"policy": {"passive_window_seconds": 0}})
    bridge, _ = make_bridge(config)
    await bridge._on_official_event(*official_group_event(content="触发消息", msg_id="ROBOT1.0_pass_win"), 1)
    bridge.sender.calls.clear()
    target = NoticeTarget(is_group=True, group_openid="G_OPENID_1")
    ok, mode, err, _ = await bridge._send_official_text_ex(target, "超窗回复", None, None)
    assert ok and mode == "proactive"
    assert not bridge.sender.calls[0].get("msg_id")


@pytest.mark.asyncio
async def test_passive_reply_c2c_limit_4(config):
    _prep(config)
    bridge, _ = make_bridge(config)
    await bridge._on_official_event(*official_c2c_event(content="私聊", msg_id="ROBOT1.0_c2c_pass"), 1)
    bridge.sender.calls.clear()
    target = NoticeTarget(is_group=False, user_openid="U_C2C_1")
    for i in range(5):
        ok, mode, err, _ = await bridge._send_official_text_ex(target, f"回复 {i}", None, None)
        assert ok, err
    calls = bridge.sender.calls
    assert [c["mode"] for c in calls[:4]] == ["passive"] * 4
    assert calls[4]["mode"] == "proactive"


@pytest.mark.asyncio
async def test_passive_reply_disabled_proactive_returns_failure(config):
    _prep(config)
    config.update({"policy": {"allow_proactive": False}})
    bridge, _ = make_bridge(config)
    bridge.sender.calls.clear()
    target = NoticeTarget(is_group=True, group_openid="G_NEW")
    ok, mode, err, _ = await bridge._send_official_text_ex(target, "无上下文", None, None)
    assert ok is False and mode == "none" and err
    assert bridge.sender.calls == []


@pytest.mark.asyncio
async def test_passive_reply_falls_back_to_proactive_when_passive_fails(config):
    _prep(config)
    bridge, _ = make_bridge(config)
    await bridge._on_official_event(*official_group_event(content="触发", msg_id="ROBOT1.0_pfail"), 1)
    bridge.sender.calls.clear()
    fake: FakeSender = bridge.sender
    orig_send = fake.send_text

    async def send_text(**kwargs):
        if kwargs.get("mode") == "passive":
            fake.calls.append(kwargs)
            from app.official.sender import SendResult
            return SendResult(False, code=40054005, message="消息被去重", mode="passive")
        return await orig_send(**kwargs)

    fake.send_text = send_text
    target = NoticeTarget(is_group=True, group_openid="G_OPENID_1")
    ok, mode, err, _ = await bridge._send_official_text_ex(target, "重试", None, None)
    assert ok and mode == "proactive"


# ------------------------------------------------------------------ 掉线提示
@pytest.mark.asyncio
async def test_offline_notice_onebot_down_via_official(config):
    _prep(config)
    bridge, _ = make_bridge(config, official_online=True, onebot_online=False)
    await bridge._on_official_event(*official_group_event(content="在吗", msg_id="ROBOT1.0_off1"), 1)
    await flush_tasks(bridge)
    notice_calls = [c for c in bridge.sender.calls if "OneBot 已掉线" in (c.get("content") or "")]
    assert len(notice_calls) == 1
    assert notice_calls[0]["mode"] == "passive"
    assert notice_calls[0]["msg_id"] == "ROBOT1.0_off1"
    assert notice_calls[0]["is_group"] is True and notice_calls[0]["target_openid"] == "G_OPENID_1"
    # 冷却时间内第二条消息不再提示
    await bridge._on_official_event(*official_group_event(content="再问一次", msg_id="ROBOT1.0_off2"), 2)
    await flush_tasks(bridge)
    notice_calls = [c for c in bridge.sender.calls if "OneBot 已掉线" in (c.get("content") or "")]
    assert len(notice_calls) == 1
    # 事件仍然推给了下游（带虚拟 ID）
    assert len(bridge.downlink.events) == 2


@pytest.mark.asyncio
async def test_offline_notice_template_variables_and_custom_text(config):
    _prep(config)
    config.update({"offline_notice": {"onebot_down": {"text": "{component}挂了，时间 {time}，请稍后再试", "cooldown_seconds": 0}}})
    bridge, _ = make_bridge(config, official_online=True, onebot_online=False)
    await bridge._on_official_event(*official_group_event(content="在吗", msg_id="m_tpl"), 1)
    await flush_tasks(bridge)
    notice_calls = [c for c in bridge.sender.calls if "挂了" in (c.get("content") or "")]
    assert len(notice_calls) == 1
    text = notice_calls[0]["content"]
    assert "OneBot挂了" in text and "时间 20" in text  # {time} 被替换成日期时间


@pytest.mark.asyncio
async def test_offline_notice_disabled_scenario(config):
    _prep(config)
    config.update({"offline_notice": {"onebot_down": {"enabled": False}}})
    bridge, _ = make_bridge(config, official_online=True, onebot_online=False)
    await bridge._on_official_event(*official_group_event(content="在吗", msg_id="m_disabled"), 1)
    await flush_tasks(bridge)
    assert [c for c in bridge.sender.calls if "OneBot 已掉线" in (c.get("content") or "")] == []


@pytest.mark.asyncio
async def test_offline_notice_official_down_via_onebot(config):
    _prep(config)
    bridge, _ = make_bridge(config, official_online=False, onebot_online=True)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")
    sent = []

    async def fake_send_group(group_id, message):
        sent.append((group_id, message))
        return True, {"message_id": 1}, ""

    bridge.uplink.send_group_msg = fake_send_group
    await bridge._on_official_event(*official_group_event(content="在吗", msg_id="m_offdown"), 1)
    await flush_tasks(bridge)
    assert len(sent) == 1
    assert sent[0][0] == 100200300
    assert "官方机器人已掉线" in sent[0][1]
    # 冷却生效
    await bridge._on_official_event(*official_group_event(content="在吗2", msg_id="m_offdown2"), 2)
    await flush_tasks(bridge)
    assert len(sent) == 1


@pytest.mark.asyncio
async def test_offline_notice_official_down_unmapped_group_logs_only(config):
    _prep(config)
    bridge, _ = make_bridge(config, official_online=False, onebot_online=True)
    sent = []

    async def fake_send_group(group_id, message):
        sent.append((group_id, message))
        return True, {}, ""

    bridge.uplink.send_group_msg = fake_send_group
    await bridge._on_official_event(*official_group_event(content="在吗", msg_id="m_offdown_unmapped"), 1)
    await flush_tasks(bridge)
    assert sent == []  # 未绑定真实群号，无法通过野机发送


@pytest.mark.asyncio
async def test_offline_notice_both_down_no_send(config):
    _prep(config)
    bridge, _ = make_bridge(config, official_online=False, onebot_online=False)
    sent = []

    async def fake_send_group(group_id, message):
        sent.append((group_id, message))
        return True, {}, ""

    bridge.uplink.send_group_msg = fake_send_group
    await bridge._on_official_event(*official_group_event(content="在吗", msg_id="m_bothdown"), 1)
    await flush_tasks(bridge)
    assert sent == [] and bridge.sender.calls == []
    # 记录告警
    assert any("掉线" in (a.get("title") or "") for a in bridge._alerts)


@pytest.mark.asyncio
async def test_offline_notice_onebot_inbound_triggers_official_down_notice(config):
    _prep(config)
    bridge, _ = make_bridge(config, official_online=False, onebot_online=True)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")
    await bridge._on_onebot_event(onebot_group_event(text="野机来的消息"), None)
    await flush_tasks(bridge)
    notices = [c for c in bridge.sender.calls if "官方机器人已掉线" in (c.get("content") or "")]
    # official_down 场景默认 channel=onebot（由野机发送），不会调用官方发送
    assert notices == []
    # 事件仍推送下游
    assert len(bridge.downlink.events) == 1


@pytest.mark.asyncio
async def test_offline_notice_test_send_bypasses_cooldown(config):
    _prep(config)
    bridge, _ = make_bridge(config, official_online=True, onebot_online=True)
    target = NoticeTarget(is_group=True, group_openid="G_OPENID_1")
    r1 = await bridge.notice.handle(target, test=True, force_scenario="onebot_down")
    r2 = await bridge.notice.handle(target, test=True, force_scenario="onebot_down")
    assert r1["handled"] and r2["handled"]
    assert r1["sent"] and r2["sent"]
    assert "OneBot 已掉线" in r1["text"]


# ------------------------------------------------------------------ 动作与代发
@pytest.mark.asyncio
async def test_readonly_actions_rejected(config):
    _prep(config)
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")
    for action, params in [
        ("send_group_msg", {"group_id": 100200300, "message": "hi"}),
        ("send_private_msg", {"user_id": 10002, "message": "hi"}),
        ("send_msg", {"message_type": "group", "group_id": 100200300, "message": "hi"}),
        ("send_like", {"user_id": 10002}),
    ]:
        res = await bridge.handle_action(action, params, {})
        assert res["status"] == "failed", action
        assert res["retcode"] == 1403
        assert res["data"] is None
        assert res["wording"] == "本接口为只读，发送已禁用"
    assert bridge.sender.calls == []


@pytest.mark.asyncio
async def test_readonly_wording_configurable(config):
    _prep(config)
    config.update({"downlink": {"readonly_wording": "禁止发送"}})
    bridge, _ = make_bridge(config)
    res = await bridge.handle_action("send_group_msg", {"group_id": 1, "message": "x"}, {})
    assert res["retcode"] == 1403 and res["wording"] == "禁止发送"


@pytest.mark.asyncio
async def test_allow_downstream_send_uses_official(config):
    _prep(config)
    config.update({"downlink": {"readonly": False, "allow_downstream_send": True}})
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")
    res = await bridge.handle_action("send_group_msg", {"group_id": 100200300, "message": "测试文本"}, {})
    assert res["status"] == "ok" and res["retcode"] == 0
    assert isinstance(res["data"]["message_id"], int)
    assert bridge.sender.calls[-1]["content"] == "测试文本"
    assert bridge.sender.calls[-1]["mode"] == "proactive"
    # get_msg 反查
    mid = res["data"]["message_id"]
    gm = await bridge.handle_action("get_msg", {"message_id": mid}, {})
    assert gm["status"] == "ok" and gm["data"]["message_id"] == mid
    assert "测试文本" in gm["data"]["raw_message"]


@pytest.mark.asyncio
async def test_send_unbound_group_returns_failure(config):
    _prep(config)
    config.update({"downlink": {"readonly": False, "allow_downstream_send": True}})
    bridge, _ = make_bridge(config)
    res = await bridge.handle_action("send_group_msg", {"group_id": 2000000000, "message": "x"}, {})
    assert res["status"] == "failed" and res["retcode"] == 1404
    assert "未绑定" in res["wording"]


@pytest.mark.asyncio
async def test_send_fallback_to_onebot(config):
    _prep(config)
    config.update({"downlink": {"readonly": False, "allow_downstream_send": True}, "policy": {"fallback_to_onebot": True}})
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100100100, source="manual")
    from types import SimpleNamespace
    import time as _time
    bridge.uplink._connections.append(SimpleNamespace(
        closed=False, origin="test", role="Universal", self_id=10001,
        connected_at=_time.time(), last_seen=_time.time(), client_role="Universal",
    ))

    async def fake_send_group(group_id, message):
        return True, {"message_id": 123}, ""

    bridge.uplink.send_group_msg = fake_send_group
    # 官方在线但发送失败
    bridge.sender.fail = True
    res = await bridge.handle_action("send_group_msg", {"group_id": 100100100, "message": "回退测试"}, {"source": "test"})
    assert res["status"] == "ok"
    # 检查日志/记录里是 fallback 模式
    from app.db import db_session
    from app.models import MessageRecord
    from sqlalchemy import select
    with db_session() as s:
        row = s.execute(select(MessageRecord).where(MessageRecord.direction == "outbound").order_by(MessageRecord.id.desc())).scalars().first()
        assert row is not None and row.source == "onebot" and (row.extra or {}).get("mode") == "fallback"


@pytest.mark.asyncio
async def test_send_failure_on_health_offline_returns_configured_retcode(config):
    _prep(config)
    config.update({"downlink": {"readonly": False, "allow_downstream_send": True}})
    bridge, _ = make_bridge(config, official_online=False, onebot_online=False)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")
    res = await bridge.handle_action("send_group_msg", {"group_id": 100200300, "message": "离线测试"}, {})
    assert res["status"] == "failed"
    assert res["retcode"] == 1404
    assert "已掉线" in res["wording"] and "官方机器人" in res["wording"]


@pytest.mark.asyncio
async def test_query_actions(config):
    _prep(config)
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual", group_name="测试群")
    bridge.mapping.bind_user("U_MEMBER_1", 10002, source="manual", nickname="张三", card="三哥", role="admin")
    bridge.mapping.ensure_user("U_MEMBER_1", group_openid="G_OPENID_1", role="admin")
    bridge.mapping.learn_from_directory({
        "groups": [{"group_id": 100200300, "group_name": "测试群", "member_count": 1, "owner_id": 10003}],
        "friends": [{"user_id": 10002, "nickname": "张三", "remark": "三哥"}],
        "members": {100200300: [{"user_id": 10002, "nickname": "张三", "card": "三哥", "role": "admin"}]},
    })

    r = await bridge.handle_action("get_login_info", {}, {})
    assert r["status"] == "ok" and r["data"]["user_id"] == 10001 and r["data"]["nickname"]
    r = await bridge.handle_action("get_status", {}, {})
    assert r["status"] == "ok" and r["data"]["online"] is True and r["data"]["good"] is True
    r = await bridge.handle_action("get_version_info", {}, {})
    assert r["status"] == "ok" and r["data"]["protocol_version"] == "v11"
    r = await bridge.handle_action("get_group_list", {}, {})
    assert r["status"] == "ok" and [g["group_id"] for g in r["data"]] == [100200300]
    r = await bridge.handle_action("get_group_info", {"group_id": 100200300}, {})
    assert r["status"] == "ok" and r["data"]["group_name"] == "测试群" and r["data"]["owner_id"] == 10003
    r = await bridge.handle_action("get_group_member_list", {"group_id": 100200300}, {})
    assert r["status"] == "ok" and r["data"][0]["user_id"] == 10002 and r["data"][0]["card"] == "三哥"
    r = await bridge.handle_action("get_group_member_info", {"group_id": 100200300, "user_id": 10002}, {})
    assert r["status"] == "ok" and r["data"]["role"] == "admin"
    r = await bridge.handle_action("get_friend_list", {}, {})
    assert r["status"] == "ok" and r["data"][0]["user_id"] == 10002
    r = await bridge.handle_action("get_stranger_info", {"user_id": 10002}, {})
    assert r["status"] == "ok" and r["data"]["nickname"] == "张三"
    r = await bridge.handle_action("can_send_image", {}, {})
    assert r["status"] == "ok" and r["data"]["yes"] is True
    r = await bridge.handle_action("can_send_record", {}, {})
    assert r["status"] == "ok"
    r = await bridge.handle_action("get_image", {"file": "not-exist"}, {})
    assert r["status"] == "failed" and r["retcode"] == 1404
    r = await bridge.handle_action("no_such_action", {}, {})
    assert r["status"] == "failed" and r["retcode"] == 1404
    r = await bridge.handle_action("get_msg", {"message_id": 1}, {})
    assert r["status"] == "failed"


@pytest.mark.asyncio
async def test_rate_limit_blocks_auto_replies(config):
    _prep(config)
    config.update({"downlink": {"readonly": False, "allow_downstream_send": True}, "policy": {"auto_reply_limit": 2}})
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")
    for i in range(2):
        r = await bridge.handle_action("send_group_msg", {"group_id": 100200300, "message": f"第{i}条"}, {})
        assert r["status"] == "ok"
    r = await bridge.handle_action("send_group_msg", {"group_id": 100200300, "message": "第三条"}, {})
    assert r["status"] == "failed" and "上限" in r["wording"]
