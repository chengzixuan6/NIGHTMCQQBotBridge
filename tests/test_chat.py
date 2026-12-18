"""WebUI 在线对话 API 测试：会话列表、历史、发送（官方 / 经野机）、实时推送、群详情 / 成员 / 群管理、私聊资料。"""
from __future__ import annotations

import base64
import time
from types import SimpleNamespace

import pytest

from conftest import make_bridge, official_group_event
from app import runtime as rtmod
from app.api import chat as chat_api
from app.config import ConfigStore
from app.db import init_db, close_db

PNG_B64 = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 32).decode("ascii")


@pytest.fixture()
def chat_env(tmp_path):
    """独立的一套 config/db/bridge + 注入 runtime，返回 (ctx dict)。"""
    from app.runtime import Runtime, init_runtime

    cfg = ConfigStore(tmp_path / "config.json")
    init_db(tmp_path / "app.db")
    cfg.update({
        "official": {"app_id": "123456", "app_secret": "test_secret_value", "auto_fetch_group_info": False, "auto_fetch_bot_me": False},
        "downlink": {"readonly": False, "allow_downstream_send": True},
        "policy": {"dedupe_window": 0.05},
    })
    bridge, hub = make_bridge(cfg)
    init_runtime(Runtime(config=cfg, auth=None, ws_hub=hub, bridge=bridge, started_at=time.time()))
    yield {"config": cfg, "bridge": bridge, "hub": hub}
    close_db()


def _chat_events(hub, kind=None):
    evts = [e for e in hub.events if e.get("type") == "chat_message"]
    return [e["data"] for e in evts]


# ====================================================================== 发送 / 历史 / 实时
@pytest.mark.asyncio
async def test_chat_send_official_records_segments_and_history(chat_env):
    bridge = chat_env["bridge"]
    hub = chat_env["hub"]
    bridge.mapping.bind_group("G_OPENID_1", 123456789, source="manual", group_name="审核群")
    bridge.mapping.bind_user("U_1", 12345678, source="manual", nickname="张三", card="三哥")

    res = await chat_api.chat_send({
        "chat_type": "group", "target_id": 123456789,
        "segments": [
            {"type": "at", "data": {"qq": "12345678"}},
            {"type": "text", "data": {"text": "请通过一下"}},
        ],
    }, sid="s")
    assert res["ok"] is True and res["mode"] == "proactive", res
    assert isinstance(res["message_id"], int)

    # WebSocket 实时推送给在线对话
    evts = _chat_events(hub)
    assert len(evts) == 1
    d = evts[0]
    assert d["direction"] == "outbound" and d["status"] == "sent"
    assert d["group_id"] == 123456789
    assert d["extra"]["mode"] == "proactive"
    assert d["extra"]["segments"][0] == {"type": "at", "data": {"qq": "12345678"}}
    assert d["extra"]["segments"][1]["data"]["text"] == "请通过一下"
    assert d["extra"]["sender"]["user_id"] == 10001

    # 历史消息反映刚才的出站记录
    h = await chat_api.history(chat_type="group", target_id=123456789, limit=50, before_id=0, sid="s")
    assert len(h["items"]) == 1
    item = h["items"][0]
    assert item["direction"] == "outbound" and item["status"] == "sent"
    assert item["segments"][1]["data"]["text"] == "请通过一下"
    assert item["mode"] == "proactive"


@pytest.mark.asyncio
async def test_chat_inbound_history_and_realtime(chat_env):
    bridge = chat_env["bridge"]
    hub = chat_env["hub"]
    bridge.mapping.bind_group("G_OPENID_1", 123456789, source="manual")
    bridge.mapping.bind_user("U_MEMBER_1", 12345678, source="manual", nickname="张三", card="三哥")

    await bridge._on_official_event(*official_group_event(
        group_openid="G_OPENID_1", member_openid="U_MEMBER_1", username="张三", member_nickname="三哥",
        content="<@bot_openid> 玩家列表", msg_id="ROBOT1.0_ch1",
    ), 1)
    assert len(bridge.downlink.events) == 1

    evts = _chat_events(hub)
    assert len(evts) == 1
    d = evts[0]
    assert d["direction"] == "inbound" and d["group_id"] == 123456789 and d["user_id"] == 12345678
    assert d["extra"]["sender"]["card"] == "三哥"
    assert d["extra"]["segments"][-1]["data"]["text"].strip() == "玩家列表"

    h = await chat_api.history(chat_type="group", target_id=123456789, limit=50, before_id=0, sid="s")
    assert len(h["items"]) == 1
    assert h["items"][0]["direction"] == "inbound"
    assert h["items"][0]["sender"]["user_id"] == 12345678
    # 历史记录带官方 msg_id（供「回复」引用回复使用）与发送者 openid
    assert h["items"][0]["official_msg_id"] == "ROBOT1.0_ch1"
    assert h["items"][0]["sender_openid"] == "U_MEMBER_1"


@pytest.mark.asyncio
async def test_chat_send_onebot_via(chat_env):
    bridge = chat_env["bridge"]
    hub = chat_env["hub"]
    bridge.mapping.bind_group("G_OPENID_1", 123456789, source="manual")
    bridge.uplink._connections.append(SimpleNamespace(
        closed=False, origin="test", role="Universal", self_id=10001,
        connected_at=time.time(), last_seen=time.time(), client_role="Universal",
    ))
    captured = {}

    async def fake_send_group(group_id, message):
        captured["group_id"] = group_id
        captured["message"] = message
        return True, {"message_id": 77}, ""

    bridge.uplink.send_group_msg = fake_send_group
    res = await chat_api.chat_send({
        "chat_type": "group", "target_id": 123456789, "text": "经野机发送", "images": [f"data:image/png;base64,{PNG_B64}"], "via": "onebot",
    }, sid="s")
    assert res["ok"] is True and res["mode"] == "manual_onebot"
    assert captured["group_id"] == 123456789
    assert captured["message"][0] == {"type": "text", "data": {"text": "经野机发送"}}
    assert captured["message"][1]["type"] == "image"
    assert captured["message"][1]["data"]["file"] == "base64://" + PNG_B64

    evts = _chat_events(hub)
    assert len(evts) == 1 and evts[0]["source"] == "onebot" and evts[0]["extra"]["mode"] == "manual_onebot"
    assert evts[0]["extra"]["segments"][1]["type"] == "image"
    h = await chat_api.history(chat_type="group", target_id=123456789, limit=50, before_id=0, sid="s")
    assert h["items"][-1]["mode"] == "manual_onebot"


@pytest.mark.asyncio
async def test_chat_send_private_and_history_isolation(chat_env):
    bridge = chat_env["bridge"]
    bridge.mapping.bind_group("G_OPENID_1", 123456789, source="manual")
    bridge.mapping.bind_user("U_C2C", 10086, source="manual", nickname="小号")
    bridge.mapping.ensure_user("U_C2C", openid_type="user_openid", nickname="小号")
    bridge.mapping.bind_user("U_C2C", 10086, source="manual", nickname="小号")
    bridge.mapping.bind_user("U_MEMBER_1", 12345678, source="manual", nickname="张三")

    res = await chat_api.chat_send({"chat_type": "private", "target_id": 10086, "text": "私聊测试"}, sid="s")
    assert res["ok"] is True, res
    call = bridge.sender.calls[-1]
    assert call["is_group"] is False and call["target_openid"] == "U_C2C" and call["content"] == "私聊测试"

    hp = await chat_api.history(chat_type="private", target_id=10086, limit=50, before_id=0, sid="s")
    assert len(hp["items"]) == 1 and hp["items"][0]["direction"] == "outbound"
    # 私聊历史不应该混进群里的记录
    await chat_api.chat_send({"chat_type": "group", "target_id": 123456789, "text": "群消息"}, sid="s")
    hp2 = await chat_api.history(chat_type="private", target_id=10086, limit=50, before_id=0, sid="s")
    assert len(hp2["items"]) == 1
    hg = await chat_api.history(chat_type="group", target_id=123456789, limit=50, before_id=0, sid="s")
    assert len(hg["items"]) == 1 and hg["items"][0]["group_id"] == 123456789


@pytest.mark.asyncio
async def test_chat_send_rejects_empty_and_bad_keyboard(chat_env):
    bridge = chat_env["bridge"]
    bridge.mapping.bind_group("G_OPENID_1", 123456789, source="manual")
    with pytest.raises(Exception) as ei:
        await chat_api.chat_send({"chat_type": "group", "target_id": 123456789, "text": "  "}, sid="s")
    assert "消息内容为空" in str(ei.value)
    with pytest.raises(Exception) as ei2:
        await chat_api.chat_send({"chat_type": "group", "target_id": 123456789, "text": "hi", "keyboard": "x"}, sid="s")
    assert "keyboard" in str(ei2.value)
    with pytest.raises(Exception) as ei3:
        await chat_api.chat_send({"chat_type": "group", "target_id": 123456789, "text": "hi", "markdown": 123}, sid="s")
    assert "markdown" in str(ei3.value)


@pytest.mark.asyncio
async def test_chat_send_with_markdown_and_keyboard(chat_env):
    bridge = chat_env["bridge"]
    bridge.mapping.bind_group("G_OPENID_1", 123456789, source="manual")
    kb = {"content": {"rows": [{"buttons": [{"id": "ok", "render_data": {"label": "同意"}, "action": {"type": 2, "data": "/approve 1 "}}]}]}}
    res = await chat_api.chat_send({
        "chat_type": "group", "target_id": 123456789, "text": "# 标题\n内容", "markdown": "# 标题\n内容", "keyboard": kb,
    }, sid="s")
    assert res["ok"] is True, res
    call = bridge.sender.calls[-1]
    assert call["markdown"] == "# 标题\n内容" and call["keyboard"] == kb


# ====================================================================== 会话列表 / 详情 / 群管理
@pytest.mark.asyncio
async def test_conversations_list_groups_and_private(chat_env):
    bridge = chat_env["bridge"]
    bridge.mapping.bind_group("G_OPENID_1", 123456789, source="manual", group_name="审核群")
    bridge.mapping.bind_user("U_MEMBER_1", 12345678, source="manual", nickname="张三", card="三哥")
    bridge.mapping.ensure_user("U_MEMBER_1", openid_type="member_openid", nickname="张三", group_openid="G_OPENID_1")
    bridge.mapping.ensure_user("U_C2C", openid_type="user_openid", nickname="小号")
    bridge.mapping.bind_user("U_C2C", 10086, source="manual", nickname="小号")

    await chat_api.chat_send({"chat_type": "group", "target_id": 123456789, "text": "最新一条群消息"}, sid="s")
    r = await chat_api.conversations(q="", chat_type="", sid="s")
    keys = [c["key"] for c in r["items"]]
    assert "g:123456789" in keys and "p:12345678" in keys and "p:10086" in keys
    g = next(c for c in r["items"] if c["key"] == "g:123456789")
    assert g["type"] == "group" and g["title"] == "审核群" and g["group_openid"] == "G_OPENID_1"
    assert g["last_text"] == "最新一条群消息" and g["last_ts"] > 0
    p = next(c for c in r["items"] if c["key"] == "p:10086")
    assert p["type"] == "private" and p["has_user_openid"] is True
    # 搜索过滤 / 类型过滤
    r2 = await chat_api.conversations(q="审核", chat_type="group", sid="s")
    assert [c["key"] for c in r2["items"]] == ["g:123456789"]
    r3 = await chat_api.conversations(q="", chat_type="private", sid="s")
    assert all(c["type"] == "private" for c in r3["items"]) and len(r3["items"]) == 2
    # 最近有消息的会话排在前面
    assert r["items"][0]["key"] == "g:123456789"


@pytest.mark.asyncio
async def test_group_detail_members_and_private_detail(chat_env):
    bridge = chat_env["bridge"]
    bridge.mapping.bind_group("G_OPENID_1", 123456789, source="manual", group_name="审核群")
    bridge.mapping.bind_user("U_MEMBER_1", 12345678, source="manual", nickname="张三", card="三哥")
    bridge.mapping.ensure_user("U_MEMBER_1", openid_type="member_openid", group_openid="G_OPENID_1")
    bridge.mapping.bind_user("U_MEMBER_1", 12345678, source="manual", nickname="张三", card="三哥")
    bridge.mapping.learn_from_directory({
        "groups": [{"group_id": 123456789, "group_name": "审核群（野机）", "member_count": 2, "owner_id": 10000}],
        "friends": [{"user_id": 12345678, "nickname": "张三", "remark": "小程"}],
        "members": {123456789: [
            {"user_id": 10000, "nickname": "群主", "card": "群主卡", "role": "owner"},
            {"user_id": 12345678, "nickname": "张三", "card": "三哥", "role": "admin"},
            {"user_id": 55555, "nickname": "路人", "card": "", "role": "member"},
        ]},
    })
    d = await chat_api.group_detail(group_id=123456789, sid="s")
    assert d["group"]["group_id"] == 123456789 and d["wild"]["group_name"] == "审核群（野机）"
    roles = [m["role"] for m in d["members"]]
    assert roles == ["owner", "admin", "member"]  # 群主 → 管理员 → 成员 排序
    admin = next(m for m in d["members"] if m["user_id"] == 12345678)
    assert admin["bound"] is True and admin["openid"] == "U_MEMBER_1"
    stranger = next(m for m in d["members"] if m["user_id"] == 55555)
    assert stranger["bound"] is False

    pd = await chat_api.private_detail(qq_id=12345678, sid="s")
    assert pd["qq_id"] == 12345678 and pd["friend"]["remark"] == "小程"
    assert any(g["group_openid"] == "G_OPENID_1" and g["bound"] for g in pd["groups"])


@pytest.mark.asyncio
async def test_group_refresh_and_member_action_via_uplink(chat_env):
    bridge = chat_env["bridge"]
    bridge.mapping.bind_group("G_OPENID_1", 123456789, source="manual", group_name="审核群")
    bridge.uplink._connections.append(SimpleNamespace(
        closed=False, origin="test", role="Universal", self_id=10001,
        connected_at=time.time(), last_seen=time.time(), client_role="Universal",
    ))
    calls = []

    async def fake_call_action_safe(action, params=None, timeout=None):
        calls.append((action, params))
        if action == "get_group_member_list":
            return True, [{"user_id": 12345678, "nickname": "张三", "card": "三哥", "role": "admin"}], ""
        if action == "get_group_info":
            return True, {"group_name": "审核群", "member_count": 1, "owner_id": 10000}, ""
        if action in ("set_group_ban", "set_group_kick", "set_group_card"):
            return True, None, ""
        return True, None, ""

    bridge.uplink.call_action_safe = fake_call_action_safe

    r = await chat_api.group_refresh({"group_id": 123456789, "official": False, "members": True}, sid="s")
    assert r["ok"] is True and any("刷新 1 名群成员" in n for n in r["notes"])
    assert [m["user_id"] for m in r["members"]] == [12345678]
    assert any(a == "get_group_member_list" and p == {"group_id": 123456789} for a, p in calls)
    # 刷新后落了库
    assert bridge.mapping.directory_group(123456789)["group_name"] == "审核群"

    # 禁言
    calls.clear()
    r1 = await chat_api.group_member_action({"group_id": 123456789, "user_id": 12345678, "action": "ban", "duration": 600}, sid="s")
    assert r1["ok"] is True and calls[-1] == ("set_group_ban", {"group_id": 123456789, "user_id": 12345678, "duration": 600})
    # 解除禁言
    await chat_api.group_member_action({"group_id": 123456789, "user_id": 12345678, "action": "ban", "duration": 0}, sid="s")
    assert calls[-1] == ("set_group_ban", {"group_id": 123456789, "user_id": 12345678, "duration": 0})
    # 改名片
    await chat_api.group_member_action({"group_id": 123456789, "user_id": 12345678, "action": "set_card", "card": "新名片"}, sid="s")
    assert calls[-1] == ("set_group_card", {"group_id": 123456789, "user_id": 12345678, "card": "新名片"})
    assert bridge.mapping.directory_group(123456789)["members"][0]["card"] == "新名片"
    # 踢人
    await chat_api.group_member_action({"group_id": 123456789, "user_id": 12345678, "action": "kick"}, sid="s")
    assert calls[-1][0] == "set_group_kick" and calls[-1][1]["reject_add_request"] is False
    # 不支持的动作
    with pytest.raises(Exception):
        await chat_api.group_member_action({"group_id": 123456789, "user_id": 12345678, "action": "nope"}, sid="s")

    # 野机离线 → 明确报错
    bridge.uplink._connections.clear()
    with pytest.raises(Exception) as ei:
        await chat_api.group_member_action({"group_id": 123456789, "user_id": 12345678, "action": "ban", "duration": 60}, sid="s")
    assert "野机不在线" in str(ei.value)


# ====================================================================== 工具函数
def test_chat_segment_helpers():
    segs = chat_api._normalize_incoming_segments({"text": "你好", "at": ["12345678", "all"], "images": [f"data:image/png;base64,{PNG_B64}", "https://example.com/a.png"]})
    types = [s["type"] for s in segs]
    assert types == ["at", "at", "text", "image", "image"]
    assert segs[0]["data"]["qq"] == "12345678" and segs[1]["data"]["qq"] == "all"
    assert segs[2]["data"]["text"] == "你好"
    assert segs[3]["data"]["file"] == "base64://" + PNG_B64
    assert segs[4]["data"]["url"] == "https://example.com/a.png"

    onebot = chat_api._segments_for_onebot(segs)
    assert onebot[3]["data"]["file"] == "base64://" + PNG_B64
    assert onebot[4]["data"]["file"] == "https://example.com/a.png" and onebot[4]["data"]["url"] == "https://example.com/a.png"

    disp = chat_api._display_segments(segs)
    assert disp[3]["data"]["file"] == "base64://…"
    assert disp[4]["data"]["url"] == "https://example.com/a.png"


# ====================================================================== 回复（引用官方消息）/ 系统提示
@pytest.mark.asyncio
async def test_chat_send_reply_msg_id_sets_message_reference(chat_env):
    bridge = chat_env["bridge"]
    bridge.mapping.bind_group("G_OPENID_1", 123456789, source="manual")
    res = await chat_api.chat_send({
        "chat_type": "group", "target_id": 123456789, "text": "收到，已处理",
        "reply_msg_id": "ROBOT1.0_original_msg",
    }, sid="s")
    assert res["ok"] is True, res
    call = bridge.sender.calls[-1]
    assert call["extra"] == {"message_reference": {"message_id": "ROBOT1.0_original_msg"}}
    # 不传 reply_msg_id → 不带 extra（与原来完全一致）
    await chat_api.chat_send({"chat_type": "group", "target_id": 123456789, "text": "普通消息"}, sid="s")
    assert bridge.sender.calls[-1].get("extra") is None


@pytest.mark.asyncio
async def test_reply_reference_failure_retries_without_reference(chat_env):
    bridge = chat_env["bridge"]
    bridge.mapping.bind_group("G_OPENID_1", 123456789, source="manual")
    calls = []

    async def send_text(**kwargs):
        calls.append(kwargs)
        from app.official.sender import SendResult
        if kwargs.get("extra"):
            return SendResult(False, code=304023, message="引用消息不存在或已过期", mode=kwargs.get("mode", ""))
        return SendResult(True, msg_id="ROBOT1.0_retry_ok", mode=kwargs.get("mode", ""))

    bridge.sender.send_text = send_text
    res = await chat_api.chat_send({
        "chat_type": "group", "target_id": 123456789, "text": "回复内容", "reply_msg_id": "ROBOT1.0_old",
    }, sid="s")
    assert res["ok"] is True, res
    assert len(calls) == 2
    assert calls[0]["extra"] == {"message_reference": {"message_id": "ROBOT1.0_old"}}
    assert calls[1].get("extra") is None
    assert calls[0]["msg_id"] is None  # 都是主动消息（无被动上下文）
    assert calls[1]["content"] == "回复内容"


@pytest.mark.asyncio
async def test_chat_history_shows_notice_records_as_system_lines(chat_env):
    bridge = chat_env["bridge"]
    hub = chat_env["hub"]
    bridge.mapping.bind_group("G_OPENID_1", 123456789, source="manual")
    bridge._record(
        direction="notice", source="onebot", status="sent", group_id=123456789, text_summary="出现错误，请联系管理员（官方机器人已掉线）",
        extra={"scenario": "official_down", "channel": "onebot", "mode": ""},
    )
    h = await chat_api.history(chat_type="group", target_id=123456789, limit=50, before_id=0, sid="s")
    assert len(h["items"]) == 1
    it = h["items"][0]
    assert it["direction"] == "notice" and "官方机器人已掉线" in it["text"] and it["scenario"] == "official_down"
    # 掉线提示也通过 WebSocket 推送到在线对话
    evts = _chat_events(hub)
    assert len(evts) == 1 and evts[0]["direction"] == "notice"
    # 会话列表的最后一条也更新为该提示
    r = await chat_api.conversations(q="", chat_type="group", sid="s")
    g = next(c for c in r["items"] if c["key"] == "g:123456789")
    assert "官方机器人已掉线" in g["last_text"]
