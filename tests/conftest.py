"""pytest 公共夹具与测试替身。"""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.bridge.router import Bridge  # noqa: E402
from app.config import ConfigStore  # noqa: E402
from app.db import close_db, init_db  # noqa: E402
from app.official.sender import SendResult  # noqa: E402


@pytest.fixture()
def config(tmp_path):
    cfg = ConfigStore(tmp_path / "config.json")
    init_db(tmp_path / "app.db")
    yield cfg
    close_db()


class DummyWsHub:
    def __init__(self):
        self.events = []

    def has_clients(self):
        return False

    def emit_from_thread(self, payload):
        self.events.append(payload)


class DummyDownlink:
    def __init__(self):
        self.events = []

    async def broadcast_event(self, evt):
        self.events.append(evt)

    def status(self):
        return {"running": True, "clients": [], "client_count": 0, "ws_url": "", "http_enabled": False, "http_url": ""}


class FakeSender:
    def __init__(self):
        self.calls = []
        self.media_uploads = []
        self.media_sends = []
        self.fail = False
        self.fail_media_upload = False
        self.fail_message = "主动消息发送超频"
        self.group_info = {"group_name": "官方测试群", "member_count": 4}

    async def send_text(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            return SendResult(False, code=40034100, message=self.fail_message, mode=kwargs.get("mode", ""))
        return SendResult(True, msg_id=f"ROBOT1.0_fake_{len(self.calls)}", mode=kwargs.get("mode", ""))

    async def send_media(self, **kwargs):
        self.calls.append(kwargs)
        self.media_sends.append(kwargs)
        if self.fail:
            return SendResult(False, code=40034100, message=self.fail_message, mode=kwargs.get("mode", ""))
        return SendResult(True, msg_id=f"ROBOT1.0_fake_media_{len(self.calls)}", mode=kwargs.get("mode", ""))

    async def upload_media(self, **kwargs):
        self.media_uploads.append(kwargs)
        if self.fail_media_upload:
            return SendResult(False, code=850019, message="不支持的文件格式", mode="upload")
        n = len(self.media_uploads)
        return SendResult(True, code=0, message="", mode="upload", data={"file_info": f"FILEINFO_{n}", "ttl": 300, "file_uuid": f"uuid_{n}"})

    async def get_group_info(self, gid):
        return True, dict(self.group_info), ""

    async def get_group_bot_state(self, gid):
        return True, {"is_admin": False}, ""

    async def get_user_info(self, oid):
        return True, {}, ""

    async def get_group_announces(self, gid):
        return True, {}, ""

    async def get_me(self):
        return True, {"id": "bot_openid", "username": "测试机器人"}, ""

    # ---- 官方群管理 / 撤回 / 禁言 / 入群申请 / 成员等（测试替身） ----
    async def recall_group_message(self, group_openid, message_id):
        self.calls.append({"recall_group": (group_openid, message_id)})
        if getattr(self, "fail_recall", False):
            return SendResult(False, code=40064004, message="已超出消息撤回时限（code=40064004）", mode="recall")
        return SendResult(True, mode="recall")

    async def recall_c2c_message(self, user_openid, message_id):
        self.calls.append({"recall_c2c": (user_openid, message_id)})
        return SendResult(True, mode="recall")

    async def set_restrict_chat_setting(self, group_openid, members, global_rule=None):
        self.calls.append({"mute_set": (group_openid, members, global_rule)})
        return SendResult(True, mode="group", data={})

    async def batch_remove_members(self, group_openid, member_openids):
        self.calls.append({"batch_remove": (group_openid, list(member_openids))})
        return SendResult(True, mode="group", data={"remove_members_result": "success"})

    async def get_mute_state(self, group_openid):
        self.calls.append({"mute_state": group_openid})
        return True, {"global_rule": {"mode": "none"}, "members": [{"member_openid": "MO_1", "mute_expire_at": "2099-01-01T00:00:00+08:00"}]}, ""

    async def get_join_requests(self, group_openid, cursor="", limit=20):
        return True, {"list": [{"join_request_id": "JR_1", "member_openid": "MO_NEW", "username": "新人"}], "next_cursor": ""}, ""

    async def approve_join_request(self, group_openid, member_openid, op, join_request_id=None, reject_reason=None, add_to_member_blacklist=False):
        self.calls.append({"join_action": (group_openid, member_openid, op, join_request_id)})
        return SendResult(True, mode="group", data={})

    async def get_group_announces(self, group_openid, cursor=None, limit=None):
        return True, {"announces": [{"type": "announcement", "content": "群公告正文\n第二行", "publish_time": "2026-01-01T10:00:00+08:00",
                                    "pinned": True, "publisher_openid": "OP", "publisher_name": "群主", "read_count": 12,
                                    "images": ["https://example.com/a.png"]}], "next_cursor": ""}, ""

    async def generate_url_link(self, callback_data=None):
        return True, {"data": {"url": "https://bot.q.qq.com/s/xxxx"}}, ""


def make_bridge(config, official_online=True, onebot_online=True):
    hub = DummyWsHub()
    bridge = Bridge(config, hub)
    bridge.sender = FakeSender()
    bridge.downlink = DummyDownlink()
    bridge.gateway.connected = official_online
    bridge.gateway.bot_info = {"id": "bot_openid", "username": "测试机器人"}
    bridge.health.official_online = official_online
    bridge.health.onebot_online = onebot_online
    bridge.uplink.self_id = 10001
    bridge.uplink.nickname = "Mock野机"
    return bridge, hub


async def flush_tasks(bridge, timeout: float = 1.0):
    """等待 Bridge 派生的后台任务（掉线提示等）执行完。"""
    deadline = time.time() + timeout
    while True:
        tasks = [t for t in list(bridge._bg_tasks) if not t.done()]
        if not tasks:
            break
        await asyncio.gather(*tasks, return_exceptions=True)
        if time.time() > deadline:
            break
    await asyncio.sleep(0.02)


def official_group_event(
    group_openid="G_OPENID_1",
    member_openid="U_MEMBER_1",
    content="你好",
    msg_id="ROBOT1.0_msg_1",
    username="张三",
    member_nickname="三哥",
    member_role="member",
    event_type="GROUP_AT_MESSAGE_CREATE",
    attachments=None,
):
    return event_type, {
        "id": msg_id,
        "group_openid": group_openid,
        "content": content,
        "timestamp": "2025-01-01T10:00:00+08:00",
        "author": {
            "member_openid": member_openid,
            "username": username,
            "member_nickname": member_nickname,
            "member_role": member_role,
        },
        "attachments": attachments or [],
    }


def official_c2c_event(user_openid="U_C2C_1", content="你好", msg_id="ROBOT1.0_c2c_1", username="小李"):
    return "C2C_MESSAGE_CREATE", {
        "id": msg_id,
        "content": content,
        "timestamp": int(time.time()),
        "author": {"user_openid": user_openid, "username": username},
    }


def onebot_group_event(
    group_id=100200300,
    user_id=10002,
    text="你好",
    nickname="张三",
    card="三哥",
    role="member",
    message=None,
    self_id=10001,
):
    return {
        "time": int(time.time()),
        "self_id": self_id,
        "post_type": "message",
        "message_type": "group",
        "sub_type": "normal",
        "message_id": 123456,
        "group_id": group_id,
        "user_id": user_id,
        "message": message if message is not None else [{"type": "text", "data": {"text": text}}],
        "raw_message": text,
        "font": 0,
        "sender": {"user_id": user_id, "nickname": nickname, "card": card, "role": role},
    }
