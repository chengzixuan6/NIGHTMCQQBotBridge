"""弱指纹去重（同一消息不再出现真实 ID + 虚拟 ID 两份）与官方富媒体（图片）发送测试。"""
from __future__ import annotations

import asyncio
import base64
import time
from types import SimpleNamespace

import pytest

from conftest import make_bridge, official_group_event, onebot_group_event

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0123456789abcdef" * 4
PNG_B64 = base64.b64encode(PNG_BYTES).decode("ascii")


def _prep(config, **policy):
    config.update({
        "official": {"app_id": "123456", "app_secret": "test_secret_value", "auto_fetch_group_info": False, "auto_fetch_bot_me": False},
    })
    if policy:
        config.update({"policy": policy})


def _uplink_connected(bridge):
    bridge.uplink._connections.append(SimpleNamespace(
        closed=False, origin="test", role="Universal", self_id=10001,
        connected_at=time.time(), last_seen=time.time(), client_role="Universal",
    ))


def _allow_send(config):
    config.update({"downlink": {"readonly": False, "allow_downstream_send": True}})


# ====================================================================== 去重
@pytest.mark.asyncio
async def test_unbound_user_official_then_onebot_pushes_only_real_onebot_event(config):
    _prep(config, dedupe_window=0.2)
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")  # 群已绑定，用户未绑定
    _uplink_connected(bridge)

    # 官方消息先到：用户未绑定（下游只能看到虚拟 ID），先挂起等待野机的真实 ID 副本
    await bridge._on_official_event(*official_group_event(content="<@bot_openid> 玩家列表", msg_id="ROBOT1.0_w1", username="张三", member_nickname="mc_user"), 1)
    await asyncio.sleep(0.04)
    assert len(bridge.downlink.events) == 0

    # 野机同一消息在窗口内到达 → 只推送野机事件（真实 QQ、真实群号）
    await bridge._on_onebot_event(onebot_group_event(user_id=12345678, text="玩家列表", nickname="张三", card="mc_user"), None)
    assert len(bridge.downlink.events) == 1
    evt = bridge.downlink.events[0]
    assert evt["x_bridge"]["source"] == "onebot"
    assert evt["user_id"] == 12345678
    assert evt["group_id"] == 100200300
    assert evt["sender"]["card"] == "mc_user"

    # 窗口结束后不会补发官方那份（延迟任务已取消）
    await asyncio.sleep(0.3)
    assert len(bridge.downlink.events) == 1


@pytest.mark.asyncio
async def test_unbound_official_without_onebot_copy_pushes_official_after_window(config):
    _prep(config, dedupe_window=0.15)
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")
    _uplink_connected(bridge)

    await bridge._on_official_event(*official_group_event(content="<@bot_openid> 只有官方", msg_id="ROBOT1.0_w2"), 1)
    assert len(bridge.downlink.events) == 0  # 等待窗口
    await asyncio.sleep(0.25)
    assert len(bridge.downlink.events) == 1
    evt = bridge.downlink.events[0]
    assert evt["x_bridge"]["source"] == "official"
    assert evt["user_id"] >= 2100000000  # 未绑定 → 虚拟用户 ID
    assert evt["x_bridge"]["mapped"] is False


@pytest.mark.asyncio
async def test_duplicate_official_events_same_message_are_deduped(config):
    # 场景：群主开了「接收全部群消息」时，同一 @ 消息可能同时触发 GROUP_AT_MESSAGE_CREATE 与 GROUP_MESSAGE_CREATE
    _prep(config, dedupe_window=0.15)
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")
    _uplink_connected(bridge)

    await bridge._on_official_event(*official_group_event(content="<@bot_openid> 重复事件", msg_id="ROBOT1.0_dup_at", event_type="GROUP_AT_MESSAGE_CREATE"), 1)
    await bridge._on_official_event(*official_group_event(content="<@bot_openid> 重复事件", msg_id="ROBOT1.0_dup_all", event_type="GROUP_MESSAGE_CREATE"), 2)
    await asyncio.sleep(0.3)
    assert len(bridge.downlink.events) == 1
    assert bridge.today_stats()["dedup"] >= 1


@pytest.mark.asyncio
async def test_unmapped_group_weak_dedupe_prefers_real_group_events(config):
    _prep(config, dedupe_window=0.15)
    bridge, _ = make_bridge(config)
    _uplink_connected(bridge)  # 群、用户都未绑定 → 弱指纹 G|?|U|?|text

    await bridge._on_official_event(*official_group_event(content="<@bot_openid> 未绑定群消息", msg_id="ROBOT1.0_wg1"), 1)
    await asyncio.sleep(0.03)
    assert len(bridge.downlink.events) == 0
    await bridge._on_onebot_event(onebot_group_event(user_id=12345678, text="未绑定群消息"), None)
    assert len(bridge.downlink.events) == 1
    evt = bridge.downlink.events[0]
    assert evt["x_bridge"]["source"] == "onebot"
    assert evt["group_id"] == 100200300 and evt["user_id"] == 12345678
    await asyncio.sleep(0.25)
    assert len(bridge.downlink.events) == 1


@pytest.mark.asyncio
async def test_mapped_user_strong_dedupe_first_arrival_immediate(config):
    _prep(config, dedupe_window=0.2)
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")
    bridge.mapping.bind_user("U_MEMBER_1", 12345678, source="manual", nickname="张三", card="三哥")
    _uplink_connected(bridge)

    # 已映射 → 强指纹，按配置 first_arrival 立即推送
    await bridge._on_official_event(*official_group_event(content="<@bot_openid> 已映射用户", msg_id="ROBOT1.0_strong1"), 1)
    assert len(bridge.downlink.events) == 1
    evt = bridge.downlink.events[0]
    assert evt["x_bridge"]["source"] == "official"
    assert evt["user_id"] == 12345678 and evt["group_id"] == 100200300
    # 野机副本到达 → 去重丢弃
    await bridge._on_onebot_event(onebot_group_event(user_id=12345678, text="已映射用户"), None)
    assert len(bridge.downlink.events) == 1
    await asyncio.sleep(0.25)
    assert len(bridge.downlink.events) == 1


@pytest.mark.asyncio
async def test_unbound_official_immediate_when_uplink_offline(config):
    # 野机不在线时没有“真实 ID 副本”可等，官方消息应立刻推送（不延迟）
    _prep(config, dedupe_window=0.5)
    bridge, _ = make_bridge(config)
    await bridge._on_official_event(*official_group_event(content="<@bot_openid> 野机离线", msg_id="ROBOT1.0_w3"), 1)
    assert len(bridge.downlink.events) == 1


# ====================================================================== 富媒体发送
@pytest.mark.asyncio
async def test_send_group_image_base64_uploads_and_sends_media(config):
    _prep(config)
    _allow_send(config)
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")

    res = await bridge.handle_action("send_group_msg", {
        "group_id": 100200300,
        "message": [{"type": "image", "data": {"file": f"base64://{PNG_B64}"}}],
    }, {})
    assert res["status"] == "ok", res
    assert isinstance(res["data"]["message_id"], int)

    # 1) 先上传到群聊富媒体接口（二进制直传 + 自动识别 .png）
    assert len(bridge.sender.media_uploads) == 1
    up = bridge.sender.media_uploads[0]
    assert up["is_group"] is True and up["target_openid"] == "G_OPENID_1"
    assert up["file_type"] == 1 and up["url"] is None
    assert up["file_data"] == PNG_B64
    assert up["file_name"].startswith("image_") and up["file_name"].endswith(".png")

    # 2) 再以 msg_type=7（media.file_info）发送，不再把 base64 当文本发出去
    assert len(bridge.sender.media_sends) == 1
    sent = bridge.sender.media_sends[0]
    assert sent["file_info"] == "FILEINFO_1"
    assert sent["is_group"] is True and sent["target_openid"] == "G_OPENID_1"
    assert sent["mode"] == "proactive"
    assert sent["msg_id"] is None and sent["msg_seq"] is None
    assert all(not c.get("content") for c in bridge.sender.calls)  # 没有任何文本消息包含 base64

    from app.db import db_session
    from app.models import MessageRecord
    from sqlalchemy import select
    with db_session() as s:
        row = s.execute(select(MessageRecord).where(MessageRecord.direction == "outbound").order_by(MessageRecord.id.desc())).scalars().first()
        assert row is not None and row.status == "sent" and "[图片]" in (row.text_summary or "")

    # 3) 同一张图再发一次：命中 file_info 缓存，不重复上传
    res2 = await bridge.handle_action("send_group_msg", {
        "group_id": 100200300,
        "message": [{"type": "image", "data": {"file": f"base64://{PNG_B64}"}}],
    }, {})
    assert res2["status"] == "ok"
    assert len(bridge.sender.media_uploads) == 1
    assert len(bridge.sender.media_sends) == 2
    assert bridge.sender.media_sends[1]["file_info"] == "FILEINFO_1"


@pytest.mark.asyncio
async def test_send_group_image_by_url(config):
    _prep(config)
    _allow_send(config)
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")

    res = await bridge.handle_action("send_group_msg", {
        "group_id": 100200300,
        "message": [{"type": "image", "data": {"file": "abc.png", "url": "https://example.com/pic.png"}}],
    }, {})
    assert res["status"] == "ok", res
    up = bridge.sender.media_uploads[-1]
    assert up["url"] == "https://example.com/pic.png" and up["file_data"] is None
    assert up["file_type"] == 1
    assert bridge.sender.media_sends[-1]["file_info"] == "FILEINFO_1"


@pytest.mark.asyncio
async def test_send_text_plus_image_uses_incrementing_msg_seq_passively(config):
    _prep(config)
    _allow_send(config)
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")
    bridge.mapping.bind_user("U_MEMBER_1", 10002, source="manual", nickname="张三", card="三哥")

    # 产生一条官方被动回复上下文
    await bridge._on_official_event(*official_group_event(content="<@bot_openid> 触发", msg_id="ROBOT1.0_media_ctx"), 1)
    assert len(bridge.downlink.events) == 1
    bridge.sender.calls.clear()

    res = await bridge.handle_action("send_group_msg", {
        "group_id": 100200300,
        "message": [{"type": "text", "data": {"text": "看这张图"}}, {"type": "image", "data": {"url": "https://example.com/a.png"}}],
    }, {})
    assert res["status"] == "ok", res
    calls = bridge.sender.calls
    assert [c["mode"] for c in calls] == ["passive", "passive"]
    assert [c["msg_seq"] for c in calls] == [1, 2]
    assert all(c["msg_id"] == "ROBOT1.0_media_ctx" for c in calls)
    assert calls[0]["content"] == "看这张图"
    assert calls[1]["file_info"] == "FILEINFO_1"

    # 再发一次文本 + 图片：msg_seq 继续递增（3、4）
    bridge.sender.calls.clear()
    res2 = await bridge.handle_action("send_group_msg", {
        "group_id": 100200300,
        "message": [{"type": "text", "data": {"text": "再看"}}, {"type": "image", "data": {"url": "https://example.com/b.png"}}],
    }, {})
    assert res2["status"] == "ok"
    assert [c["msg_seq"] for c in bridge.sender.calls] == [3, 4]


@pytest.mark.asyncio
async def test_text_plus_image_switches_to_proactive_when_passive_limit_low(config):
    _prep(config, max_passive_replies=1)
    _allow_send(config)
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")
    bridge.mapping.bind_user("U_MEMBER_1", 10002, source="manual")
    await bridge._on_official_event(*official_group_event(content="<@bot_openid> 触发", msg_id="ROBOT1.0_media_lim"), 1)
    bridge.sender.calls.clear()

    res = await bridge.handle_action("send_group_msg", {
        "group_id": 100200300,
        "message": [{"type": "text", "data": {"text": "文字"}}, {"type": "image", "data": {"url": "https://example.com/a.png"}}],
    }, {})
    assert res["status"] == "ok", res
    calls = bridge.sender.calls
    assert [c["mode"] for c in calls] == ["passive", "proactive"]
    assert calls[0]["msg_seq"] == 1 and calls[0]["msg_id"] == "ROBOT1.0_media_lim"
    assert calls[1].get("msg_id") is None and calls[1].get("msg_seq") is None
    assert res["data"]["message_id"]


@pytest.mark.asyncio
async def test_media_upload_failure_returns_error_and_sends_nothing(config):
    _prep(config)
    _allow_send(config)
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")
    bridge.sender.fail_media_upload = True

    res = await bridge.handle_action("send_group_msg", {
        "group_id": 100200300,
        "message": [{"type": "image", "data": {"url": "https://example.com/bad.png"}}],
    }, {})
    assert res["status"] == "failed"
    assert "富媒体上传失败" in res["wording"] and "不支持的文件格式" in res["wording"]
    assert bridge.sender.calls == []  # 上传失败时一条消息都没发


@pytest.mark.asyncio
async def test_media_too_large_or_invalid_returns_error(config):
    _prep(config)
    _allow_send(config)
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")

    err = bridge._media_spec_from_bytes("image", 1, b"0" * (5 * 1024 * 1024 + 1), "", "图片").get("error", "")
    assert "5MB" in err

    res = await bridge.handle_action("send_group_msg", {
        "group_id": 100200300,
        "message": [{"type": "image", "data": {}}],
    }, {})
    assert res["status"] == "failed" and "缺少可用的 url 或 file 数据" in res["wording"]
    assert bridge.sender.media_uploads == [] and bridge.sender.calls == []


@pytest.mark.asyncio
async def test_fallback_to_onebot_keeps_image_segment(config):
    _prep(config, fallback_to_onebot=True, dedupe_window=0.2)
    _allow_send(config)
    bridge, _ = make_bridge(config)
    bridge.mapping.bind_group("G_OPENID_1", 100200300, source="manual")
    _uplink_connected(bridge)
    captured = {}

    async def fake_send_group(group_id, message):
        captured["group_id"] = group_id
        captured["message"] = message
        return True, {"message_id": 9}, ""

    bridge.uplink.send_group_msg = fake_send_group
    bridge.sender.fail = True  # 官方 send_media 失败

    res = await bridge.handle_action("send_group_msg", {
        "group_id": 100200300,
        "message": [{"type": "image", "data": {"url": "https://example.com/x.png"}}],
    }, {})
    assert res["status"] == "ok"
    assert res["data"]["message_id"]
    assert captured["group_id"] == 100200300
    assert captured["message"][0]["type"] == "image"
    assert captured["message"][0]["data"]["url"] == "https://example.com/x.png"
    from app.db import db_session
    from app.models import MessageRecord
    from sqlalchemy import select
    with db_session() as s:
        row = s.execute(select(MessageRecord).where(MessageRecord.direction == "outbound").order_by(MessageRecord.id.desc())).scalars().first()
        assert row is not None and row.source == "onebot" and (row.extra or {}).get("mode") == "fallback"


# ====================================================================== OfficialSender 富媒体接口
@pytest.mark.asyncio
async def test_official_sender_upload_and_send_media_payload(config):
    from app.official.auth import OfficialAuth
    from app.official.sender import OfficialSender

    snd = OfficialSender(config, OfficialAuth(config))
    captured = []

    async def fake_request(method, path, json_body=None, params=None, timeout=None):
        captured.append((method, path, json_body))
        if path.endswith("/files"):
            return 200, {"file_info": "FI123", "ttl": 300, "file_uuid": "u1"}, ""
        return 200, {"id": "ROBOT1.0_newmsg"}, ""

    snd.request = fake_request

    r1 = await snd.upload_media(is_group=True, target_openid="G1", file_type=1, url="https://x/a.png")
    assert r1.ok and r1.data["file_info"] == "FI123"
    assert captured[-1][0] == "POST" and captured[-1][1] == "/v2/groups/G1/files"
    assert captured[-1][2] == {"file_type": 1, "srv_send_msg": False, "url": "https://x/a.png"}

    r2 = await snd.upload_media(is_group=False, target_openid="U1", file_type=1, file_data="QUJD", file_name="a.png")
    assert r2.ok
    assert captured[-1][1] == "/v2/users/U1/files"
    assert captured[-1][2] == {"file_type": 1, "srv_send_msg": False, "file_data": "QUJD", "file_name": "a.png"}

    r3 = await snd.send_media(is_group=True, target_openid="G1", file_info="FI123", msg_id="m1", msg_seq=2, mode="passive")
    assert r3.ok and r3.msg_id == "ROBOT1.0_newmsg" and r3.mode == "passive"
    assert captured[-1][1] == "/v2/groups/G1/messages"
    assert captured[-1][2] == {"msg_type": 7, "media": {"file_info": "FI123"}, "msg_id": "m1", "msg_seq": 2}

    r4 = await snd.send_media(is_group=False, target_openid="U1", file_info="FI123")
    assert r4.ok
    assert captured[-1][1] == "/v2/users/U1/messages"
    assert captured[-1][2] == {"msg_type": 7, "media": {"file_info": "FI123"}}

    # 官方上传错误码翻译（850019 不支持的文件格式）
    async def fake_err(method, path, json_body=None, params=None, timeout=None):
        return 200, {"code": 850019, "message": "bad format"}, "不支持的文件格式（图片支持 png/jpg/gif/webp/bmp）（code=850019: bad format）"

    snd.request = fake_err
    r5 = await snd.upload_media(is_group=True, target_openid="G1", file_type=1, url="https://x/a.txt")
    assert r5.ok is False and r5.code == 850019 and "不支持的文件格式" in r5.message
