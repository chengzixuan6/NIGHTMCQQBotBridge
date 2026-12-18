"""下联 send_* 透传 markdown / keyboard（QQ 官方扩展）测试。"""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from conftest import make_bridge, official_group_event

KEYBOARD = {
    "content": {"rows": [{"buttons": [
        {
            "id": "approve_12",
            "render_data": {"label": "同意", "visited_label": "已同意", "style": 1},
            "action": {"type": 2, "permission": {"type": 2}, "data": "/approve 12 ", "enter": False, "unsupport_tips": "..."},
        },
        {
            "id": "reject_12",
            "render_data": {"label": "拒绝", "visited_label": "已拒绝", "style": 0},
            "action": {"type": 2, "permission": {"type": 2}, "data": "/reject 12 ", "enter": False, "unsupport_tips": "..."},
        },
    ]}]}
}
MARKDOWN = {"content": "# 审核申请\n请处理"}


def _prep(config):
    config.update({
        "official": {"app_id": "123456", "app_secret": "test_secret_value", "auto_fetch_group_info": False, "auto_fetch_bot_me": False},
        "downlink": {"readonly": False, "allow_downstream_send": True},
    })


def _bind_group(bridge):
    bridge.mapping.bind_group("G_OPENID_1", 123456789, source="manual")


@pytest.mark.asyncio
async def test_send_group_markdown_keyboard_passthrough(config):
    _prep(config)
    bridge, _ = make_bridge(config)
    _bind_group(bridge)

    # 与下游插件契约一致：message 为纯文本摘要，markdown/keyboard 为可选透传参数
    res = await bridge.handle_action("send_group_msg", {
        "group_id": 123456789,
        "message": "纯文本内容（作为摘要/兜底）",
        "markdown": MARKDOWN,
        "keyboard": KEYBOARD,
        "echo": "appeal-qq-1",
    }, {})
    assert res["status"] == "ok", res
    assert isinstance(res["data"]["message_id"], int)
    call = bridge.sender.calls[-1]
    assert call["is_group"] is True and call["target_openid"] == "G_OPENID_1"
    assert call["content"] == "纯文本内容（作为摘要/兜底）"
    assert call["markdown"] == MARKDOWN and call["keyboard"] == KEYBOARD

    # send_msg（message_type=group）走同一路径，也支持透传
    res2 = await bridge.handle_action("send_msg", {
        "message_type": "group", "group_id": 123456789, "message": "摘要2",
        "markdown": "# 标题", "keyboard": KEYBOARD,
    }, {})
    assert res2["status"] == "ok"
    call2 = bridge.sender.calls[-1]
    assert call2["markdown"] == "# 标题" and call2["keyboard"] == KEYBOARD


@pytest.mark.asyncio
async def test_send_private_markdown_keyboard_passthrough(config):
    _prep(config)
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_user("U_C2C", 10086, source="manual")
    res = await bridge.handle_action("send_private_msg", {
        "user_id": 10086, "message": "摘要", "markdown": MARKDOWN, "keyboard": KEYBOARD,
    }, {})
    assert res["status"] == "ok", res
    call = bridge.sender.calls[-1]
    assert call["is_group"] is False and call["target_openid"] == "U_C2C"
    assert call["markdown"] == MARKDOWN and call["keyboard"] == KEYBOARD


@pytest.mark.asyncio
async def test_invalid_markdown_or_keyboard_rejected(config):
    _prep(config)
    bridge, _ = make_bridge(config)
    _bind_group(bridge)
    r1 = await bridge.handle_action("send_group_msg", {"group_id": 123456789, "message": "hi", "keyboard": "not-a-dict"}, {})
    assert r1["status"] == "failed" and r1["retcode"] == 1400 and r1["wording"] == "keyboard 必须为 JSON 对象"
    r2 = await bridge.handle_action("send_group_msg", {"group_id": 123456789, "message": "hi", "keyboard": ["x"]}, {})
    assert r2["status"] == "failed" and r2["wording"] == "keyboard 必须为 JSON 对象"
    r3 = await bridge.handle_action("send_group_msg", {"group_id": 123456789, "message": "hi", "markdown": 123}, {})
    assert r3["status"] == "failed" and r3["retcode"] == 1400 and r3["wording"] == "markdown 必须为字符串或对象"
    r4 = await bridge.handle_action("send_group_msg", {"group_id": 123456789, "message": "hi", "markdown": ["x"]}, {})
    assert r4["status"] == "failed" and r4["wording"] == "markdown 必须为字符串或对象"
    assert bridge.sender.calls == []  # 参数不合法时不发送任何东西


@pytest.mark.asyncio
async def test_markdown_keyboard_ride_on_passive_reply_and_proactive_retry(config):
    _prep(config)
    bridge, _ = make_bridge(config)
    _bind_group(bridge)
    bridge.mapping.bind_user("U_MEMBER_1", 10002, source="manual")
    await bridge._on_official_event(*official_group_event(content="<@bot_openid> 触发", msg_id="ROBOT1.0_kb1"), 1)
    bridge.sender.calls.clear()

    # 被动回复成功：带 markdown + keyboard，msg_id/msg_seq 正常
    res = await bridge.handle_action("send_group_msg", {
        "group_id": 123456789, "message": "摘要", "markdown": MARKDOWN, "keyboard": KEYBOARD,
    }, {})
    assert res["status"] == "ok"
    c = bridge.sender.calls[-1]
    assert c["mode"] == "passive" and c["msg_id"] == "ROBOT1.0_kb1" and c["msg_seq"] == 1
    assert c["markdown"] == MARKDOWN and c["keyboard"] == KEYBOARD

    # 被动失败 → 主动消息重试：两次调用都要带 markdown + keyboard
    bridge.sender.calls.clear()
    fake = bridge.sender
    orig_send = fake.send_text

    async def send_text(**kwargs):
        if kwargs.get("mode") == "passive":
            fake.calls.append(kwargs)
            from app.official.sender import SendResult
            return SendResult(False, code=40054005, message="消息被去重", mode="passive")
        return await orig_send(**kwargs)

    fake.send_text = send_text
    res2 = await bridge.handle_action("send_group_msg", {
        "group_id": 123456789, "message": "摘要2", "markdown": MARKDOWN, "keyboard": KEYBOARD,
    }, {})
    assert res2["status"] == "ok", res2
    calls = bridge.sender.calls
    assert [x["mode"] for x in calls] == ["passive", "proactive"]
    for x in calls:
        assert x["markdown"] == MARKDOWN and x["keyboard"] == KEYBOARD
    assert calls[1].get("msg_id") is None and calls[1].get("msg_seq") is None


@pytest.mark.asyncio
async def test_fallback_to_onebot_keeps_plain_text_without_keyboard(config):
    _prep(config)
    config.update({"policy": {"fallback_to_onebot": True, "dedupe_window": 0.2}})
    bridge, _ = make_bridge(config)
    _bind_group(bridge)
    bridge.uplink._connections.append(SimpleNamespace(
        closed=False, origin="test", role="Universal", self_id=10001,
        connected_at=time.time(), last_seen=time.time(), client_role="Universal",
    ))
    captured = {}

    async def fake_send_group(group_id, message):
        captured["group_id"] = group_id
        captured["message"] = message
        return True, {"message_id": 9}, ""

    bridge.uplink.send_group_msg = fake_send_group
    bridge.sender.fail = True  # 官方发送失败 → 回退野机
    res = await bridge.handle_action("send_group_msg", {
        "group_id": 123456789, "message": "纯文本兜底", "markdown": MARKDOWN, "keyboard": KEYBOARD,
    }, {})
    assert res["status"] == "ok" and res["data"]["message_id"]
    assert captured["group_id"] == 123456789
    assert captured["message"] == [{"type": "text", "data": {"text": "纯文本兜底"}}]
    assert "keyboard" not in str(captured["message"]) and "markdown" not in str(captured["message"])


@pytest.mark.asyncio
async def test_markdown_only_with_image_gets_text_part_and_no_text_unchanged(config):
    _prep(config)
    bridge, _ = make_bridge(config)
    _bind_group(bridge)
    # 只发图片 + markdown：补一个文本分段承载 markdown（媒体照常上传/发送）
    res = await bridge.handle_action("send_group_msg", {
        "group_id": 123456789,
        "message": [{"type": "image", "data": {"url": "https://example.com/a.png"}}],
        "markdown": MARKDOWN, "keyboard": KEYBOARD,
    }, {})
    assert res["status"] == "ok", res
    assert len(bridge.sender.media_sends) == 1
    md_calls = [c for c in bridge.sender.calls if c.get("markdown")]
    assert len(md_calls) == 1 and md_calls[0]["keyboard"] == KEYBOARD


@pytest.mark.asyncio
async def test_official_sender_markdown_and_keyboard_payloads(config):
    from app.official.auth import OfficialAuth
    from app.official.sender import OfficialSender

    snd = OfficialSender(config, OfficialAuth(config))
    captured = []

    async def fake_request(method, path, json_body=None, params=None, timeout=None):
        captured.append((method, path, json_body))
        return 200, {"id": "ROBOT1.0_new"}, ""

    snd.request = fake_request

    # markdown(dict) → msg_type=2，带 markdown + keyboard，不带 content
    r = await snd.send_text(is_group=True, target_openid="G1", content="纯文本摘要", markdown=MARKDOWN, keyboard=KEYBOARD, msg_id="m1", msg_seq=2, mode="passive")
    assert r.ok and r.msg_id == "ROBOT1.0_new" and r.mode == "passive"
    assert captured[-1][1] == "/v2/groups/G1/messages"
    body = captured[-1][2]
    assert body["msg_type"] == 2
    assert body["markdown"] == MARKDOWN and body["keyboard"] == KEYBOARD
    assert "content" not in body and "ark" not in body
    assert body["msg_id"] == "m1" and body["msg_seq"] == 2

    # markdown(str) → {"content": "..."}，单聊路径
    r2 = await snd.send_text(is_group=False, target_openid="U1", content="摘要", markdown="# 标题\n内容")
    assert r2.ok
    assert captured[-1][1] == "/v2/users/U1/messages"
    body2 = captured[-1][2]
    assert body2["msg_type"] == 2 and body2["markdown"] == {"content": "# 标题\n内容"}
    assert "keyboard" not in body2 and "content" not in body2

    # 仅 keyboard（无 markdown）→ msg_type=0，content 保留
    r3 = await snd.send_text(is_group=True, target_openid="G1", content="请审核", keyboard=KEYBOARD)
    assert r3.ok
    body3 = captured[-1][2]
    assert body3 == {"msg_type": 0, "content": "请审核", "keyboard": KEYBOARD}

    # 都不带 → 与原来完全一致
    r4 = await snd.send_text(is_group=True, target_openid="G1", content="普通文本")
    assert r4.ok
    assert captured[-1][2] == {"msg_type": 0, "content": "普通文本"}

    # 都不带 + 被动回复 → msg_type=0 + content + msg_id/msg_seq
    r5 = await snd.send_text(is_group=True, target_openid="G1", content="普通回复", msg_id="m9", msg_seq=1, mode="passive")
    assert r5.ok
    assert captured[-1][2] == {"msg_type": 0, "content": "普通回复", "msg_id": "m9", "msg_seq": 1}
