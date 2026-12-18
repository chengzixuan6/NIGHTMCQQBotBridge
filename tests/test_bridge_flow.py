"""桥接入站流程测试：官方入站、真实/虚拟 ID、去重、回环、绑定码。"""
from __future__ import annotations

import time

import pytest

from conftest import (
    flush_tasks,
    make_bridge,
    official_c2c_event,
    official_group_event,
    onebot_group_event,
)


def _disable_group_info_fetch(config):
    config.update({"official": {"auto_fetch_group_info": False, "auto_fetch_bot_me": False}})


@pytest.mark.asyncio
async def test_official_inbound_virtual_then_real_ids(config):
    _disable_group_info_fetch(config)
    bridge, hub = make_bridge(config)
    et, data = official_group_event(content="<@bot_openid> 你好", msg_id="ROBOT1.0_m1")
    await bridge._on_official_event(et, data, 1)

    assert len(bridge.downlink.events) == 1
    evt = bridge.downlink.events[0]
    assert evt["post_type"] == "message" and evt["message_type"] == "group"
    assert evt["group_id"] >= 2000000000
    assert evt["user_id"] >= 2100000000
    assert evt["self_id"] == 10001  # 默认取野机 self_id
    assert evt["x_bridge"]["source"] == "official"
    assert evt["x_bridge"]["mapped"] is False
    assert evt["x_bridge"]["group_mapped"] is False
    assert evt["x_bridge"]["official_msg_id"] == "ROBOT1.0_m1"
    assert evt["message"][0]["type"] == "at"
    assert evt["message"][-1]["data"]["text"].endswith("你好")
    assert isinstance(evt["message_id"], int) and 0 < evt["message_id"] < 2000000000
    assert evt["sender"]["nickname"] == "张三"
    assert evt["sender"]["card"] == "三哥"
    assert evt["sender"]["role"] == "member"
    assert evt["raw_message"].startswith("[CQ:at,")

    # 绑定真实 ID 后再来一条消息
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")
    bridge.mapping.bind_user("U_MEMBER_1", 10002, source="manual", nickname="张三", card="三哥", role="admin")
    et, data = official_group_event(content="<@U_MEMBER_1> 第二条", msg_id="ROBOT1.0_m2", member_role="admin")
    await bridge._on_official_event(et, data, 2)
    evt2 = bridge.downlink.events[-1]
    assert evt2["group_id"] == 100200300
    assert evt2["user_id"] == 10002
    assert evt2["sender"]["nickname"] == "张三"
    assert evt2["sender"]["card"] == "三哥"
    assert evt2["sender"]["role"] == "admin"
    assert evt2["x_bridge"]["mapped"] is True and evt2["x_bridge"]["group_mapped"] is True
    # at 段使用了真实 QQ 号（成员已绑定）
    assert any(s["type"] == "at" and s["data"]["qq"] == "10002" for s in evt2["message"])


@pytest.mark.asyncio
async def test_virtual_ids_stable_across_messages(config):
    _disable_group_info_fetch(config)
    bridge, _ = make_bridge(config)
    await bridge._on_official_event(*official_group_event(content="第一条", msg_id="m_v1"), 1)
    await bridge._on_official_event(*official_group_event(content="第二条", msg_id="m_v2"), 2)
    evts = bridge.downlink.events
    assert len(evts) == 2
    assert evts[0]["group_id"] == evts[1]["group_id"]
    assert evts[0]["user_id"] == evts[1]["user_id"]
    # 消息 ID 递增且不落在虚拟 ID 号段
    assert evts[1]["message_id"] > evts[0]["message_id"]
    assert evts[0]["message_id"] < 2000000000


@pytest.mark.asyncio
async def test_merge_dedupe_official_then_onebot(config):
    _disable_group_info_fetch(config)
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")
    bridge.mapping.bind_user("U_MEMBER_1", 10002, source="manual", nickname="张三", card="三哥")

    await bridge._on_official_event(*official_group_event(content="<@bot> 大家好 我是张三", msg_id="ROBOT1.0_dup1"), 1)
    assert len(bridge.downlink.events) == 1
    onebot_evt = onebot_group_event(text="大家好 我是张三", message=[{"type": "at", "data": {"qq": "10001"}}, {"type": "text", "data": {"text": " 大家好 我是张三"}}])
    await bridge._on_onebot_event(onebot_evt, None)
    assert len(bridge.downlink.events) == 1  # 同一条群消息两端都收到时只推一次
    s = bridge.today_stats()
    assert s["dedup"] >= 1 and s["pushed"] >= 1


@pytest.mark.asyncio
async def test_onebot_only_group_mode_drops_official(config):
    _disable_group_info_fetch(config)
    bridge, _ = make_bridge(config)
    config.update({"policy": {"per_group_overrides": {"G_OPENID_1": "onebot_only"}}})
    await bridge._on_official_event(*official_group_event(content="被忽略", msg_id="m_drop1"), 1)
    assert len(bridge.downlink.events) == 0


@pytest.mark.asyncio
async def test_official_only_group_mode_drops_onebot(config):
    _disable_group_info_fetch(config)
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")
    config.update({"policy": {"inbound_mode": "official_only"}})
    await bridge._on_onebot_event(onebot_group_event(text="被忽略"), None)
    assert len(bridge.downlink.events) == 0


@pytest.mark.asyncio
async def test_onebot_inbound_uses_real_ids(config):
    _disable_group_info_fetch(config)
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")
    evt = onebot_group_event(text="野机消息", message=[{"type": "at", "data": {"qq": "10001"}}, {"type": "text", "data": {"text": " 野机消息"}}])
    await bridge._on_onebot_event(evt, None)
    assert len(bridge.downlink.events) == 1
    out = bridge.downlink.events[0]
    assert out["group_id"] == 100200300
    assert out["user_id"] == 10002
    assert out["sender"]["nickname"] == "张三"
    assert out["sender"]["card"] == "三哥"
    assert out["x_bridge"]["source"] == "onebot"
    assert out["self_id"] == 10001
    assert isinstance(out["message_id"], int)


@pytest.mark.asyncio
async def test_loop_guards_self_and_ignore_sender(config):
    _disable_group_info_fetch(config)
    bridge, _ = make_bridge(config)
    # 野机自己的消息
    await bridge._on_onebot_event(onebot_group_event(user_id=10001, text="自己"), None)
    assert len(bridge.downlink.events) == 0
    # ignore_sender_ids
    config.update({"uplink": {"ignore_sender_ids": [10003]}})
    await bridge._on_onebot_event(onebot_group_event(user_id=10003, text="忽略"), None)
    assert len(bridge.downlink.events) == 0


@pytest.mark.asyncio
async def test_echo_guard_blocks_outbound_echo(config):
    _disable_group_info_fetch(config)
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")
    config.update({"downlink": {"readonly": False, "allow_downstream_send": True}})
    res = await bridge.handle_action("send_group_msg", {"group_id": 100200300, "message": "我是桥接发的"}, {})
    assert res["status"] == "ok"
    # 野机把这条消息回显成入站事件 → 应被回环防护丢弃
    await bridge._on_onebot_event(onebot_group_event(text="我是桥接发的"), None)
    assert len(bridge.downlink.events) == 0
    # 不同内容仍然正常推送
    await bridge._on_onebot_event(onebot_group_event(text="正常聊天"), None)
    assert len(bridge.downlink.events) == 1


@pytest.mark.asyncio
async def test_bind_command_and_onebot_consume(config):
    _disable_group_info_fetch(config)
    bridge, _ = make_bridge(config)
    # 1) 官方群内 @机器人 发送 /绑定 → 回复群身份码
    await bridge._on_official_event(*official_group_event(content="/绑定", msg_id="ROBOT1.0_bind1"), 1)
    assert len(bridge.sender.calls) == 1
    call = bridge.sender.calls[0]
    assert call["mode"] == "passive" and call["msg_id"] == "ROBOT1.0_bind1" and call["msg_seq"] == 1
    assert call["is_group"] is True and call["target_openid"] == "G_OPENID_1"
    total, codes = bridge.bindcodes.list()
    assert total >= 1
    code = codes[0]["code"]
    assert code in call["content"]
    assert codes[0]["kind"] == "group" and codes[0]["openid"] == "G_OPENID_1"
    # 指令消息不推下游
    assert len(bridge.downlink.events) == 0

    # 2) 在野机所在群发送该码 → 绑定真实群号
    await bridge._on_onebot_event(onebot_group_event(text=f"绑定码 {code}"), None)
    gm = bridge.mapping.get_group("G_OPENID_1")
    assert gm["status"] == "confirmed" and gm["group_id"] == 100200300
    assert gm["source"] == "token"
    # 身份码一次性
    total2, codes2 = bridge.bindcodes.list()
    assert any(c["status"] == "used" for c in codes2)
    # 绑定成功后会在官方群回执（被动回复 msg_seq=2）
    assert any("绑定成功" in c["content"] for c in bridge.sender.calls)
    # 已绑定群再发 /绑定 → 生成个人码
    await bridge._on_official_event(*official_group_event(content="/绑定", msg_id="ROBOT1.0_bind2"), 2)
    personal = next(c for c in bridge.bindcodes.list()[1] if c["kind"] == "user")
    assert personal["openid"] == "U_MEMBER_1"
    await bridge._on_onebot_event(onebot_group_event(text=personal["code"]), None)
    um = bridge.mapping.get_user("U_MEMBER_1")
    assert um["status"] == "confirmed" and um["qq_id"] == 10002


@pytest.mark.asyncio
async def test_bind_code_expired_and_revoked(config):
    _disable_group_info_fetch(config)
    bridge, _ = make_bridge(config)
    bc = bridge.bindcodes.create("group", "G_X")
    assert bridge.bindcodes.find_active(f"code {bc['code']}") is not None
    bridge.bindcodes.revoke(bc["id"])
    assert bridge.bindcodes.find_active(f"code {bc['code']}") is None
    bc2 = bridge.bindcodes.create("group", "G_Y")
    config.update({"security": {"bind_code_ttl": 30}})
    # 直接改写过期时间模拟超时
    from app.db import db_session
    from app.models import BindCode
    with db_session() as s:
        row = s.get(BindCode, bc2["id"])
        row.expires_at = time.time() - 1
    assert bridge.bindcodes.find_active(bc2["code"]) is None


@pytest.mark.asyncio
async def test_c2c_message_event(config):
    _disable_group_info_fetch(config)
    bridge, _ = make_bridge(config)
    await bridge._on_official_event(*official_c2c_event(content="私聊你好", msg_id="ROBOT1.0_c2c_m1"), 1)
    evt = bridge.downlink.events[-1]
    assert evt["message_type"] == "private" and evt["sub_type"] == "friend"
    assert "group_id" not in evt
    assert evt["user_id"] >= 2100000000
    assert evt["x_bridge"]["openid"] == "U_C2C_1"
    assert evt["x_bridge"]["openid_type"] == "user_openid"


@pytest.mark.asyncio
async def test_unknown_official_event_does_not_crash(config):
    _disable_group_info_fetch(config)
    bridge, _ = make_bridge(config)
    await bridge._on_official_event("SOME_UNKNOWN_EVENT", {"foo": "bar", "group_openid": "G_OPENID_1"}, 1)
    assert len(bridge.downlink.events) == 0
    # 未知字段也能正常解析消息
    et, data = official_group_event(content="hello", msg_id="m_unknown")
    data["extra_unknown_field"] = {"x": 1}
    await bridge._on_official_event(et, data, 2)
    assert len(bridge.downlink.events) == 1
