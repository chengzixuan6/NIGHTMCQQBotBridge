"""QQ 官方机器人 OpenAPI 接口目录（供「官方 API 工具箱」通用调用）。

覆盖 QQ 群 / 单聊 / 富媒体 / 互动菜单 / 入群申请 / 群黑名单 / 群禁言 / 撤回消息 / 分享链接等 v2 接口。
部分接口需要白名单或机器人是群管理员，调用失败时会把官方错误码翻译成中文返回。
"""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

from ..config import ConfigStore
from .auth import OfficialAuth, OfficialAuthError
from .sender import OfficialSender


def _p(name: str, where: str, typ: str = "string", required: bool = False, desc: str = "") -> dict:
    return {"name": name, "in": where, "type": typ, "required": required, "desc": desc}


ENDPOINTS: list[dict] = [
    # ---- 机器人 / 网关 ----
    {"id": "me", "group": "机器人 / 网关", "name": "获取机器人详情", "method": "GET", "path": "/users/@me", "params": []},
    {"id": "me_guilds", "group": "机器人 / 网关", "name": "获取机器人频道列表", "method": "GET", "path": "/users/@me/guilds", "params": []},
    {"id": "gateway", "group": "机器人 / 网关", "name": "获取通用 WSS 接入点", "method": "GET", "path": "/gateway", "params": []},
    {"id": "generate_url_link", "group": "机器人 / 网关", "name": "生成机器人分享链接", "method": "POST", "path": "/v2/generate_url_link",
     "params": [_p("callback_data", "body", "string", False, "回传给机器人的数据，最长 32 字符")]},
    # ---- 用户 ----
    {"id": "user_info", "group": "用户", "name": "获取用户基本信息", "method": "GET", "path": "/v2/users/{user_openid}/info",
     "params": [_p("user_openid", "path", "string", True, "用户 user_openid")]},
    {"id": "c2c_send", "group": "用户", "name": "发送单聊消息", "method": "POST", "path": "/v2/users/{user_openid}/messages",
     "params": [_p("user_openid", "path", "string", True), _p("body", "body", "json", False, "请求体（msg_type/content/markdown/media/keyboard/msg_id/msg_seq...）")]},
    {"id": "c2c_recall", "group": "用户", "name": "撤回单聊消息", "method": "DELETE", "path": "/v2/users/{user_openid}/messages/{message_id}",
     "params": [_p("user_openid", "path", "string", True), _p("message_id", "path", "string", True, "机器人发出消息的 msg_id（2 分钟内）")]},
    {"id": "c2c_stream", "group": "用户", "name": "流式发送单聊消息", "method": "POST", "path": "/v2/users/{user_openid}/stream_messages",
     "params": [_p("user_openid", "path", "string", True), _p("body", "body", "json", False, "请求体（msg_id/msg_seq/input_state/input_notify/content...）")]},
    {"id": "c2c_files", "group": "用户", "name": "单聊富媒体上传", "method": "POST", "path": "/v2/users/{user_openid}/files",
     "params": [_p("user_openid", "path", "string", True), _p("body", "body", "json", False, "file_type / url / file_data / file_name / srv_send_msg")]},
    {"id": "c2c_upload_prepare", "group": "用户", "name": "单聊富媒体预上传（分片）", "method": "POST", "path": "/v2/users/{user_id}/upload_prepare",
     "params": [_p("user_id", "path", "string", True, "user_openid"), _p("body", "body", "json", False, "file_type / file_name / file_size 等")]},
    {"id": "c2c_upload_part_finish", "group": "用户", "name": "单聊分片上传完成", "method": "POST", "path": "/v2/users/{user_id}/upload_part_finish",
     "params": [_p("user_id", "path", "string", True), _p("body", "body", "json", False, "upload_id / part_index / block_size 等")]},
    # ---- 群信息 ----
    {"id": "group_info", "group": "QQ 群 / 群信息", "name": "获取群基本信息", "method": "GET", "path": "/v2/groups/{group_openid}/info",
     "params": [_p("group_openid", "path", "string", True)]},
    {"id": "group_announces", "group": "QQ 群 / 群信息", "name": "查询群公告列表", "method": "GET", "path": "/v2/groups/{group_openid}/announces",
     "params": [_p("group_openid", "path", "string", True), _p("cursor", "query", "string", False), _p("limit", "query", "int", False, "默认 10，最大 50")]},
    {"id": "group_bot_state", "group": "QQ 群 / 群信息", "name": "获取机器人群内状态", "method": "GET", "path": "/v2/groups/{group_openid}/bot_state",
     "params": [_p("group_openid", "path", "string", True)]},
    {"id": "group_send", "group": "QQ 群 / 消息", "name": "发送群聊消息", "method": "POST", "path": "/v2/groups/{group_openid}/messages",
     "params": [_p("group_openid", "path", "string", True), _p("body", "body", "json", False, "msg_type/content/markdown/keyboard/media/msg_id/msg_seq/message_reference")]},
    {"id": "group_recall", "group": "QQ 群 / 消息", "name": "撤回群聊消息", "method": "DELETE", "path": "/v2/groups/{group_openid}/messages/{message_id}",
     "params": [_p("group_openid", "path", "string", True), _p("message_id", "path", "string", True, "消息 msg_id（2 分钟内）")]},
    {"id": "group_files", "group": "QQ 群 / 消息", "name": "群聊富媒体上传", "method": "POST", "path": "/v2/groups/{group_openid}/files",
     "params": [_p("group_openid", "path", "string", True), _p("body", "body", "json", False, "file_type / url / file_data / file_name / srv_send_msg")]},
    {"id": "group_upload_prepare", "group": "QQ 群 / 消息", "name": "群聊富媒体预上传（分片）", "method": "POST", "path": "/v2/groups/{group_id}/upload_prepare",
     "params": [_p("group_id", "path", "string", True, "group_openid"), _p("body", "body", "json", False)]},
    {"id": "group_upload_part_finish", "group": "QQ 群 / 消息", "name": "群聊分片上传完成", "method": "POST", "path": "/v2/groups/{group_id}/upload_part_finish",
     "params": [_p("group_id", "path", "string", True), _p("body", "body", "json", False)]},
    # ---- 群成员 ----
    {"id": "group_members", "group": "QQ 群 / 群成员", "name": "获取群成员列表", "method": "GET", "path": "/v2/groups/{group_openid}/members",
     "params": [_p("group_openid", "path", "string", True), _p("cursor", "query", "string", False)]},
    {"id": "group_member_info", "group": "QQ 群 / 群成员", "name": "获取群成员信息", "method": "GET", "path": "/v2/groups/{group_openid}/members/{member_openid}",
     "params": [_p("group_openid", "path", "string", True), _p("member_openid", "path", "string", True)]},
    {"id": "group_batch_remove_members", "group": "QQ 群 / 群成员", "name": "群成员批量移除", "method": "POST", "path": "/v2/groups/{group_openid}/batch_remove_members",
     "params": [_p("group_openid", "path", "string", True), _p("member_openids", "body", "array", True, "member_openid 列表，单次最多 20 个")]},
    # ---- 入群申请 ----
    {"id": "join_request_list", "group": "QQ 群 / 入群申请", "name": "入群申请列表拉取", "method": "GET", "path": "/v2/groups/{group_openid}/join_request_list",
     "params": [_p("group_openid", "path", "string", True), _p("cursor", "query", "string", False), _p("limit", "query", "int", False, "默认 20，最大 50")]},
    {"id": "approval_join_request", "group": "QQ 群 / 入群申请", "name": "入群申请审批", "method": "POST", "path": "/v2/groups/{group_openid}/approval_join_request/{member_openid}",
     "params": [_p("group_openid", "path", "string", True), _p("member_openid", "path", "string", True), _p("op", "body", "string", True, "approve 通过 / decline 拒绝"),
                _p("join_request_id", "body", "string", False), _p("reject_reason", "body", "string", False), _p("add_to_member_blacklist", "body", "bool", False)]},
    {"id": "join_strategy_list", "group": "QQ 群 / 入群申请", "name": "查询入群自动审批策略列表", "method": "GET", "path": "/v2/groups/join_approval_strategy", "params": []},
    {"id": "join_strategy_create", "group": "QQ 群 / 入群申请", "name": "创建入群自动审批策略", "method": "POST", "path": "/v2/groups/join_approval_strategy",
     "params": [_p("body", "body", "json", False)]},
    {"id": "join_strategy_patch", "group": "QQ 群 / 入群申请", "name": "修改入群自动审批策略", "method": "PATCH", "path": "/v2/groups/join_approval_strategy/{strategy_id}",
     "params": [_p("strategy_id", "path", "string", True), _p("body", "body", "json", False)]},
    {"id": "join_strategy_delete", "group": "QQ 群 / 入群申请", "name": "删除入群自动审批策略", "method": "DELETE", "path": "/v2/groups/join_approval_strategy/{strategy_id}",
     "params": [_p("strategy_id", "path", "string", True)]},
    {"id": "join_strategy_execute", "group": "QQ 群 / 入群申请", "name": "执行入群自动审批策略", "method": "POST", "path": "/v2/groups/join_approval_strategy/{strategy_id}/execute",
     "params": [_p("strategy_id", "path", "string", True), _p("body", "body", "json", False)]},
    {"id": "join_strategy_whitelist", "group": "QQ 群 / 入群申请", "name": "修改入群自动审批策略白名单", "method": "POST", "path": "/v2/groups/join_approval_strategy/{strategy_id}/whitelist_users",
     "params": [_p("strategy_id", "path", "string", True), _p("body", "body", "json", False)]},
    # ---- 群黑名单 ----
    {"id": "blacklist_get", "group": "QQ 群 / 群黑名单", "name": "群黑名单查询", "method": "GET", "path": "/v2/groups/{group_openid}/member_blacklist",
     "params": [_p("group_openid", "path", "string", True), _p("cursor", "query", "string", False), _p("limit", "query", "int", False)]},
    {"id": "blacklist_op", "group": "QQ 群 / 群黑名单", "name": "群黑名单操作", "method": "POST", "path": "/v2/groups/{group_openid}/member_blacklist",
     "params": [_p("group_openid", "path", "string", True), _p("op", "body", "string", True, "add 加入 / del 移出"), _p("member_openids", "body", "array", True, "member_openid 列表")]},
    # ---- 群禁言 ----
    {"id": "mute_state", "group": "QQ 群 / 群禁言", "name": "查询群禁言状态", "method": "GET", "path": "/v2/groups/{group_openid}/restrict_chat_setting",
     "params": [_p("group_openid", "path", "string", True)]},
    {"id": "mute_set", "group": "QQ 群 / 群禁言", "name": "设置群成员禁言", "method": "POST", "path": "/v2/groups/{group_openid}/restrict_chat_setting",
     "params": [_p("group_openid", "path", "string", True),
                _p("members", "body", "json", True, "数组 JSON，如 [{'op':'add','member_openid':'...','mute_expire_at':'2026-01-01T00:00:00+08:00'}]；op=del 解除禁言"),
                _p("global_rule", "body", "json", False, "群级全员禁言规则（可选）")]},
    # ---- 互动 ----
    {"id": "menu_get", "group": "互动 / 自定义菜单", "name": "查询全局自定义菜单", "method": "GET", "path": "/v2/menu", "params": []},
    {"id": "menu_put", "group": "互动 / 自定义菜单", "name": "修改全局自定义菜单", "method": "PUT", "path": "/v2/menu",
     "params": [_p("body", "body", "json", True, "菜单配置 JSON")]},
]

_ENDPOINT_MAP = {e["id"]: e for e in ENDPOINTS}


def get_catalog() -> list[dict]:
    return [
        {k: v for k, v in e.items() if k != "params"} | {"params": e["params"]}
        for e in ENDPOINTS
    ]


def _parse_value(typ: str, raw: Any) -> Any:
    if raw is None or raw == "":
        return None
    if typ == "int":
        try:
            return int(raw)
        except (TypeError, ValueError):
            raise ValueError(f"参数需要整数：{raw!r}")
    if typ == "bool":
        if isinstance(raw, bool):
            return raw
        return str(raw).strip().lower() in ("1", "true", "yes", "on")
    if typ == "json":
        if isinstance(raw, (dict, list)):
            return raw
        import json
        return json.loads(str(raw))
    if typ == "array":
        if isinstance(raw, list):
            return raw
        s = str(raw).strip()
        if s.startswith("["):
            import json
            return json.loads(s)
        return [x.strip() for x in s.replace("，", ",").split(",") if x.strip()]
    return str(raw)


async def call_endpoint(sender: OfficialSender, endpoint_id: str, values: dict | None = None) -> dict:
    """通用调用官方 OpenAPI 接口。values 里是「参数名 -> 原始值」，按 in（path/query/body）组装。"""
    ep = _ENDPOINT_MAP.get(endpoint_id)
    if not ep:
        return {"ok": False, "http_status": 0, "data": None, "error": f"未知接口：{endpoint_id}", "method": ep and ep.get("method"), "path": ep and ep.get("path")}
    values = values if isinstance(values, dict) else {}
    path = str(ep["path"])
    query: dict[str, Any] = {}
    body: dict[str, Any] = {}
    try:
        for spec in ep.get("params") or []:
            name = spec["name"]
            raw = values.get(name)
            if raw is None or raw == "":
                if name == "body" and spec["type"] == "json":
                    continue
                if spec.get("required"):
                    return {"ok": False, "http_status": 0, "data": None, "error": f"缺少必填参数：{name}", "method": ep["method"], "path": ep["path"]}
                continue
            if name == "body" and spec["type"] == "json":
                parsed = _parse_value("json", raw)
                if isinstance(parsed, dict):
                    body.update(parsed)
                continue
            val = _parse_value(spec["type"], raw)
            if spec["in"] == "path":
                path = path.replace("{" + name + "}", quote(str(val), safe=""))
            elif spec["in"] == "query":
                query[name] = val
            elif spec["in"] == "body":
                body[name] = val
    except Exception as exc:
        return {"ok": False, "http_status": 0, "data": None, "error": f"参数解析失败：{exc}", "method": ep["method"], "path": ep["path"]}
    if "{" in path and "}" in path:
        return {"ok": False, "http_status": 0, "data": None, "error": f"路径参数未填完整：{path}", "method": ep["method"], "path": ep["path"]}
    http_status, resp_body, err = await sender.request(ep["method"], path, json_body=(body if ep["method"] in ("POST", "PUT", "PATCH") and body else None), params=(query or None))
    if err:
        return {"ok": False, "http_status": http_status, "data": resp_body, "error": err, "method": ep["method"], "path": path}
    return {"ok": True, "http_status": http_status, "data": resp_body, "error": "", "method": ep["method"], "path": path}
