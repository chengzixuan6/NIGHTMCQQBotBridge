"""v1.0.8 新增功能测试：置顶、搜索、撤回、群公告整理、入群申请、禁言、官方群管理优先、一键自动配对、官方 API 工具箱等。"""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from conftest import make_bridge, official_group_event
from app import runtime as rtmod
from app.api import chat as chat_api
from app.api import mappings as maps_api
from app.api import official as off_api
from app.bridge.matcher import AutoMatcher
from app.bridge.mapping import MappingService
from app.config import ConfigStore
from app.db import init_db, close_db
from app.official import endpoints as ep_mod
from app.official.sender import SendResult
from app.runtime import Runtime, init_runtime


@pytest.fixture()
def env(tmp_path):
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


def _uplink(bridge):
    bridge.uplink._connections.append(SimpleNamespace(
        closed=False, origin="test", role="Universal", self_id=10001,
        connected_at=time.time(), last_seen=time.time(), client_role="Universal",
    ))


# ====================================================================== 置顶 / 搜索 / 导出
@pytest.mark.asyncio
async def test_pins_and_conversation_order(env):
    bridge = env["bridge"]
    bridge.mapping.bind_group("G_A", 111111, source="manual", group_name="群A")
    bridge.mapping.bind_group("G_B", 222222, source="manual", group_name="群B")
    await chat_api.chat_send({"chat_type": "group", "target_id": 111111, "text": "在A里"}, sid="s")
    await chat_api.chat_send({"chat_type": "group", "target_id": 222222, "text": "在B里"}, sid="s")

    r = await chat_api.conversations(sid="s")
    assert [c["key"] for c in r["items"]][:2] == ["g:222222", "g:111111"]  # 默认按最近活跃
    assert all(c["avatar_url"].startswith("https://p.qlogo.cn/gh/") for c in r["items"])
    # 置顶 A
    res = await chat_api.set_pin({"key": "g:111111", "pinned": True}, sid="s")
    assert res["ok"] and res["keys"] == ["g:111111"]
    assert (await chat_api.get_pins(sid="s"))["keys"] == ["g:111111"]
    r2 = await chat_api.conversations(sid="s")
    assert r2["items"][0]["key"] == "g:111111" and r2["items"][0]["pinned"] is True
    assert r2["items"][1]["pinned"] is False
    # 取消置顶
    await chat_api.set_pin({"key": "g:111111", "pinned": False}, sid="s")
    r3 = await chat_api.conversations(sid="s")
    assert [c["key"] for c in r3["items"]][:2] == ["g:222222", "g:111111"]
    assert r3["items"][0]["pinned"] is False


@pytest.mark.asyncio
async def test_history_search_and_export(env):
    bridge = env["bridge"]
    hub = env["hub"]
    bridge.mapping.bind_group("G_A", 111111, source="manual")
    await chat_api.chat_send({"chat_type": "group", "target_id": 111111, "text": "今天天气不错"}, sid="s")
    await chat_api.chat_send({"chat_type": "group", "target_id": 111111, "text": "审核通过了 123 号"}, sid="s")
    await chat_api.chat_send({"chat_type": "group", "target_id": 111111, "text": "晚安"}, sid="s")
    h = await chat_api.history(chat_type="group", target_id=111111, limit=50, before_id=0, q="审核", sid="s")
    assert len(h["items"]) == 1 and "审核通过" in h["items"][0]["text"]
    resp = await chat_api.export_chat(chat_type="group", target_id=111111, sid="s")
    body = resp.body.decode("utf-8")
    assert "今天天气不错" in body and "晚安" in body and "审核通过" in body


# ====================================================================== 回复记录 / 撤回
@pytest.mark.asyncio
async def test_reply_label_recorded_and_recall_via_official(env):
    bridge = env["bridge"]
    hub = env["hub"]
    bridge.mapping.bind_group("G_A", 111111, source="manual")
    res = await chat_api.chat_send({
        "chat_type": "group", "target_id": 111111, "text": "收到",
        "reply_msg_id": "ROBOT1.0_origin", "reply_label": "@张三：你好",
    }, sid="s")
    assert res["ok"] is True
    rec_id = res["message_id"]
    h = await chat_api.history(chat_type="group", target_id=111111, limit=10, before_id=0, sid="s")
    item = h["items"][-1]
    assert item["reply_to"] == {"msg_id": "ROBOT1.0_origin", "label": "@张三：你好"}
    # 发送记录自带官方 msg_id（FakeSender 返回 ROBOT1.0_fake_*），直接用 record id 走官方撤回
    from app.db import db_session
    from app.models import MessageRecord
    real_rec = (await chat_api.history(chat_type="group", target_id=111111, limit=10, before_id=0, sid="s"))["items"][-1]["id"]
    with db_session() as s:
        row = s.get(MessageRecord, real_rec)
        official_id = row.official_msg_id
        assert official_id and official_id.startswith("ROBOT1.0_fake_")
    r = await chat_api.chat_recall({"record_id": real_rec, "chat_type": "group", "target_id": 111111}, sid="s")
    assert r["ok"] is True and r["via"] == "official"
    assert any(c.get("recall_group") == ("G_A", official_id) for c in bridge.sender.calls)
    # 记录被标记为已撤回
    h3 = await chat_api.history(chat_type="group", target_id=111111, limit=10, before_id=0, sid="s")
    assert h3["items"][-1]["recalled"] is True and h3["items"][-1]["recalled_via"] == "official"
    assert any(e.get("type") == "chat_recalled" and e["data"]["record_id"] == real_rec for e in hub.events)


@pytest.mark.asyncio
async def test_recall_falls_back_to_onebot_delete_msg(env):
    bridge = env["bridge"]
    bridge.mapping.bind_group("G_A", 111111, source="manual")
    _uplink(bridge)
    deleted = []

    async def fake_call_action_safe(action, params=None, timeout=None):
        deleted.append((action, params))
        if action == "delete_msg":
            return True, None, ""
        return False, None, "nope"

    bridge.uplink.call_action_safe = fake_call_action_safe
    res = await chat_api.chat_send({"chat_type": "group", "target_id": 111111, "text": "会被撤回"}, sid="s")
    mid = res["message_id"]
    # _deliver_outbound 记录的是 alloc 的 mid；找到 MessageRecord 行并把它的 official_msg_id 设为 None、野机 msg id 设为 42
    from app.db import db_session
    from app.models import MessageRecord
    with db_session() as s:
        row = s.query(MessageRecord).filter(MessageRecord.direction == "outbound").order_by(MessageRecord.id.desc()).first()
        rid = row.id
        row.official_msg_id = "ROBOT1.0_expired"
        ex = dict(row.extra or {})
        ex["wild_message_id"] = 42
        row.extra = ex
    bridge.sender.fail_recall = True  # 官方撤回失败（超时）→ 回退野机
    r = await chat_api.chat_recall({"record_id": rid, "chat_type": "group", "target_id": 111111}, sid="s")
    assert r["ok"] is True and r["via"] == "onebot"
    assert deleted and deleted[-1] == ("delete_msg", {"message_id": 42})


@pytest.mark.asyncio
async def test_recall_no_channel_returns_400(env):
    bridge = env["bridge"]
    bridge.mapping.bind_group("G_A", 111111, source="manual")
    await chat_api.chat_send({"chat_type": "group", "target_id": 111111, "text": "没有 msg_id"}, sid="s")
    from app.db import db_session
    from app.models import MessageRecord
    with db_session() as s:
        row = s.query(MessageRecord).filter(MessageRecord.direction == "outbound").order_by(MessageRecord.id.desc()).first()
        rid = row.id
        row.official_msg_id = ""  # 没有官方 msg_id，也没有野机消息 ID
    with pytest.raises(Exception) as ei:
        await chat_api.chat_recall({"record_id": rid, "chat_type": "group", "target_id": 111111}, sid="s")
    assert "撤回失败" in str(ei.value)


# ====================================================================== 公告 / 入群申请 / 禁言
@pytest.mark.asyncio
async def test_group_announces_normalized(env):
    bridge = env["bridge"]
    bridge.mapping.bind_group("G_A", 111111, source="manual")
    r = await chat_api.group_announces(group_id=111111, cursor="", limit=20, sid="s")
    assert r["ok"] is True and r["next_cursor"] == ""
    it = r["items"][0]
    assert it["type"] == "announcement" and it["pinned"] is True and it["publisher_name"] == "群主"
    assert it["read_count"] == 12 and it["images"] == ["https://example.com/a.png"]
    assert "群公告正文" in it["content"]


def test_normalize_announces_formats():
    items, nxt = chat_api._normalize_announces({"announces": [{"content": "x", "type": "instruction"}, "{\"content\": \"y\"}", "纯文本公告"], "next_cursor": "c2"})
    assert nxt == "c2" and [i["content"] for i in items] == ["x", "y", "纯文本公告"]
    assert items[0]["type"] == "instruction"
    items2, _ = chat_api._normalize_announces("[{\"content\": \"list-item\"}]")
    assert items2[0]["content"] == "list-item"
    items3, _ = chat_api._normalize_announces("{\"announces\": [{\"content\": \"json-string\"}]}")
    assert items3[0]["content"] == "json-string"


@pytest.mark.asyncio
async def test_join_requests_list_and_action(env):
    bridge = env["bridge"]
    bridge.mapping.bind_group("G_A", 111111, source="manual")
    r = await chat_api.group_join_requests(group_id=111111, cursor="", limit=20, sid="s")
    assert r["ok"] is True and r["items"][0]["member_openid"] == "MO_NEW"
    rr = await chat_api.group_join_request_action({"group_id": 111111, "member_openid": "MO_NEW", "op": "approve", "join_request_id": "JR_1"}, sid="s")
    assert rr["ok"] is True
    assert any(c.get("join_action") == ("G_A", "MO_NEW", "approve", "JR_1") for c in bridge.sender.calls)
    with pytest.raises(Exception):
        await chat_api.group_join_request_action({"group_id": 111111, "member_openid": "MO_NEW", "op": "bad"}, sid="s")


@pytest.mark.asyncio
async def test_mute_state_official(env):
    bridge = env["bridge"]
    bridge.mapping.bind_group("G_A", 111111, source="manual")
    r = await chat_api.group_mute_state(group_id=111111, sid="s")
    assert r["ok"] is True and r["source"] == "official"
    assert r["global_rule"] == {"mode": "none"} and r["members"][0]["member_openid"] == "MO_1"


# ====================================================================== 成员管理：官方优先
@pytest.mark.asyncio
async def test_member_ban_prefers_official_restrict_chat_setting(env):
    bridge = env["bridge"]
    bridge.mapping.bind_group("G_A", 111111, source="manual")
    bridge.mapping.bind_user("MO_1", 555, source="manual")
    bridge.mapping.ensure_user("MO_1", openid_type="member_openid", group_openid="G_A", role="member")
    bridge.mapping.bind_user("MO_1", 555, source="manual")
    ok = await chat_api.group_member_action({"group_id": 111111, "user_id": 555, "action": "ban", "duration": 600}, sid="s")
    assert ok["ok"] is True and ok["via"] == "official" and "官方接口" in ok["message"]
    call = [c for c in bridge.sender.calls if "mute_set" in c][-1]["mute_set"]
    assert call[0] == "G_A"
    item = call[1][0]
    assert item["op"] == "add" and item["member_openid"] == "MO_1" and item["mute_expire_at"]
    # 解除禁言 → op=del
    await chat_api.group_member_action({"group_id": 111111, "user_id": 555, "action": "ban", "duration": 0}, sid="s")
    call2 = [c for c in bridge.sender.calls if "mute_set" in c][-1]["mute_set"]
    assert call2[1][0]["op"] == "del" and call2[1][0]["mute_expire_at"] == ""


@pytest.mark.asyncio
async def test_member_ban_falls_back_to_onebot_when_no_member_openid(env):
    bridge = env["bridge"]
    bridge.mapping.bind_group("G_A", 111111, source="manual")
    _uplink(bridge)
    calls = []

    async def fake_call_action_safe(action, params=None, timeout=None):
        calls.append((action, params))
        return True, None, ""

    bridge.uplink.call_action_safe = fake_call_action_safe
    # 用户 777 没有 member_openid 映射 → 官方接口不可用 → 回退野机
    ok = await chat_api.group_member_action({"group_id": 111111, "user_id": 777, "action": "ban", "duration": 60}, sid="s")
    assert ok["ok"] is True and ok["via"] == "onebot"
    assert calls[-1] == ("set_group_ban", {"group_id": 111111, "user_id": 777, "duration": 60})


@pytest.mark.asyncio
async def test_member_kick_official_and_set_card_onebot_only(env):
    bridge = env["bridge"]
    bridge.mapping.bind_group("G_A", 111111, source="manual")
    bridge.mapping.bind_user("MO_2", 666, source="manual")
    bridge.mapping.ensure_user("MO_2", openid_type="member_openid", group_openid="G_A")
    r = await chat_api.group_member_action({"group_id": 111111, "user_id": 666, "action": "kick"}, sid="s")
    assert r["ok"] is True and r["via"] == "official"
    assert any(c.get("batch_remove") == ("G_A", ["MO_2"]) for c in bridge.sender.calls)
    # 改名片只能走野机：野机不在线 → 报错
    with pytest.raises(Exception) as ei:
        await chat_api.group_member_action({"group_id": 111111, "user_id": 666, "action": "set_card", "card": "新名片"}, sid="s")
    assert "野机不在线" in str(ei.value)


# ====================================================================== 官方 API 工具��
@pytest.mark.asyncio
async def test_official_endpoints_catalog_and_call(env):
    bridge = env["bridge"]
    cat = await off_api.official_endpoints_list(sid="s")
    ids = [e["id"] for e in cat["items"]]
    assert len(ids) >= 30
    for must in ("group_recall", "c2c_recall", "mute_state", "mute_set", "join_request_list", "approval_join_request",
                 "group_announces", "group_members", "group_member_info", "group_batch_remove_members", "blacklist_get",
                 "blacklist_op", "generate_url_link", "menu_get", "menu_put", "user_info"):
        assert must in ids, must

    captured = []

    async def fake_request(method, path, json_body=None, params=None, timeout=None):
        captured.append((method, path, json_body, params))
        if "restrict_chat_setting" in path:
            return 200, {"global_rule": {"mode": "none"}, "members": []}, ""
        return 200, {"echo": "ok"}, ""

    bridge.sender.request = fake_request
    r = await off_api.official_call({"endpoint_id": "mute_state", "values": {"group_openid": "G_OPENID_1"}}, sid="s")
    assert r["ok"] is True and r["method"] == "GET" and r["path"] == "/v2/groups/G_OPENID_1/restrict_chat_setting"
    assert captured[-1][3] is None and captured[-1][2] is None

    r2 = await off_api.official_call({"endpoint_id": "mute_set", "values": {
        "group_openid": "G_OPENID_1",
        "members": '[{"op": "add", "member_openid": "MO_1", "mute_expire_at": "2099-01-01T00:00:00+08:00"}]',
    }}, sid="s")
    assert r2["ok"] is True and captured[-1][0] == "POST"
    assert captured[-1][2]["members"][0]["member_openid"] == "MO_1"
    assert captured[-1][1] == "/v2/groups/G_OPENID_1/restrict_chat_setting"

    r3 = await off_api.official_call({"endpoint_id": "group_recall", "values": {"group_openid": "G_OPENID_1", "message_id": "MSG_1"}}, sid="s")
    assert r3["ok"] is True and captured[-1][:2] == ("DELETE", "/v2/groups/G_OPENID_1/messages/MSG_1")

    r4 = await off_api.official_call({"endpoint_id": "group_announces", "values": {"group_openid": "G_OPENID_1", "limit": "5"}}, sid="s")
    assert r4["ok"] is True and captured[-1][3] == {"limit": 5}

    r5 = await off_api.official_call({"endpoint_id": "group_recall", "values": {"group_openid": "G_OPENID_1"}}, sid="s")
    assert r5["ok"] is False and "缺少必填参数：message_id" in r5["error"]

    r6 = await off_api.official_call({"endpoint_id": "nope", "values": {}}, sid="s")
    assert r6["ok"] is False and "未知接口" in r6["error"]

    r7 = await off_api.official_call({"endpoint_id": "blacklist_op", "values": {"group_openid": "G_OPENID_1", "op": "add", "member_openids": "MO_1, MO_2"}}, sid="s")
    assert r7["ok"] is True and captured[-1][2] == {"op": "add", "member_openids": ["MO_1", "MO_2"]}


@pytest.mark.asyncio
async def test_share_link_endpoint(env):
    r = await off_api.official_share_link({"callback_data": "abc"}, sid="s")
    assert r["ok"] is True and r["url"] == "https://bot.q.qq.com/s/xxxx"


# ====================================================================== 自动配对：不用备注名 + 一键配对
def test_user_score_ignores_friend_remark(config):
    m = MappingService(config)
    matcher = AutoMatcher(config, m, lambda: 10001)
    um = {"nickname": "张三", "card": "", "role": "member"}
    # 成员昵称/名片与官方完全不同，只有 remark 相同 → 名字分应为 0
    score, detail = matcher.score_user(um, {"nickname": "完全不同的昵称", "card": "毫无关系的名片", "remark": "张三", "role": "member"})
    assert detail["name"] == 0.0
    # 同名昵称 → 名字分 1.0
    score2, detail2 = matcher.score_user(um, {"nickname": "张三", "card": "别的", "remark": "备注无关", "role": "member"})
    assert detail2["name"] == 1.0 and score2 > score


@pytest.mark.asyncio
async def test_auto_match_all_confirms_user_and_group(env):
    config = env["config"]
    bridge = env["bridge"]
    mapping = bridge.mapping
    config.update({"matching": {"group_threshold": 0.8, "user_threshold": 0.8, "auto_confirm_group": True, "auto_confirm_user": False, "enable_avatar_hash": False}})
    mapping.ensure_group("G_OPENID", official_name="审核群", member_count=3, meta_update={"official": {"bot_is_admin": False}})
    mapping.ensure_user("U_MEMBER_1", openid_type="member_openid", nickname="张三", card="三哥", role="member", group_openid="G_OPENID")
    mapping.learn_from_directory({
        "groups": [{"group_id": 123456789, "group_name": "审核群", "member_count": 3, "owner_id": 10000}],
        "friends": [{"user_id": 12345, "nickname": "备注里的名字", "remark": "张三"}],
        "members": {123456789: [{"user_id": 12345, "nickname": "张三", "card": "三哥", "role": "member", "remark": "随便"}]},
    })
    # v1.0.5 的 scan（不覆盖配置）→ 用户只进候选
    matcher = AutoMatcher(config, mapping, lambda: 10001)
    res = await matcher.scan()
    assert res["users_proposed"] == 1
    assert mapping.get_user("U_MEMBER_1")["status"] == "candidate"
    # 一键自动配对所有人：把候选也确认
    out = await maps_api.auto_match_all({"pull": False}, sid="s")
    assert out["ok"] is True and out["users_confirmed"] >= 1
    u = mapping.get_user("U_MEMBER_1")
    assert u["status"] == "confirmed" and u["qq_id"] == 12345
    g = mapping.get_group("G_OPENID")
    assert g["status"] == "confirmed" and g["group_id"] == 123456789


@pytest.mark.asyncio
async def test_auto_match_all_with_scan_confirm(env):
    config = env["config"]
    bridge = env["bridge"]
    mapping = bridge.mapping
    config.update({"matching": {"group_threshold": 0.8, "user_threshold": 0.8, "auto_confirm_group": True, "auto_confirm_user": False, "enable_avatar_hash": False}})
    mapping.ensure_group("G_OPENID", official_name="审核群", member_count=3, meta_update={"official": {"bot_is_admin": False}})
    mapping.ensure_user("U_MEMBER_1", openid_type="member_openid", nickname="张三", card="三哥", role="member", group_openid="G_OPENID")
    mapping.learn_from_directory({
        "groups": [{"group_id": 123456789, "group_name": "审核群", "member_count": 3, "owner_id": 10000}],
        "friends": [],
        "members": {123456789: [{"user_id": 12345, "nickname": "张三", "card": "三哥", "role": "member"}]},
    })
    out = await maps_api.auto_match_all({"pull": False}, sid="s")
    assert out["ok"] is True
    assert out["groups_proposed"] >= 1 and out["users_proposed"] >= 1
    assert mapping.get_user("U_MEMBER_1")["status"] == "confirmed"
    assert mapping.get_group("G_OPENID")["status"] == "confirmed"
    # 已确认映射不会被再次改动
    out2 = await maps_api.auto_match_all({"pull": False}, sid="s")
    assert out2["groups_proposed"] == 0 and out2["users_proposed"] == 0


# ====================================================================== 私聊官方用户信息
@pytest.mark.asyncio
async def test_private_user_info_writes_meta(env):
    bridge = env["bridge"]
    bridge.mapping.bind_user("U_C2C", 10086, source="manual", nickname="小号")

    async def fake_user_info(openid):
        return True, {"username": "官方昵称", "avatar": "https://example.com/avatar.png", "allow_proactive_msg": False, "union_openid": "UNION_1"}, ""

    bridge.sender.get_user_info = fake_user_info
    r = await chat_api.private_user_info({"qq_id": 10086}, sid="s")
    assert r["ok"] is True and r["data"]["allow_proactive_msg"] is False
    d = await chat_api.private_detail(qq_id=10086, sid="s")
    assert d["official_user"]["username"] == "官方昵称" and d["official_user"]["allow_proactive_msg"] is False
    assert d["official_user"]["union_openid"] == "UNION_1"
    assert d["avatar_url"] == "https://example.com/avatar.png"
    assert d["users"][0]["nickname"] == "官方昵称"
