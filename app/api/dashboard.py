"""总览、状态、诊断。"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends

from ..runtime import get_runtime
from .deps import require_auth

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/status")
async def get_status(sid: str = Depends(require_auth)):
    rt = get_runtime()
    return rt.bridge.status_snapshot()


@router.get("/dashboard")
async def get_dashboard(sid: str = Depends(require_auth)):
    rt = get_runtime()
    bridge = rt.bridge
    cfg = rt.config.data()
    snapshot = bridge.status_snapshot()
    maps = bridge.mapping.count_maps()
    off = cfg.get("official", {})
    up = cfg.get("uplink", {})
    dl = cfg.get("downlink", {})
    policy = cfg.get("policy", {})
    summary = {
        "app_id": off.get("app_id", ""),
        "app_secret_set": bool(off.get("app_secret")),
        "sandbox": bool(off.get("sandbox")),
        "intents": off.get("intents", 0),
        "uplink_mode": up.get("mode", "forward"),
        "uplink_urls": up.get("urls") or up.get("http_url") or [],
        "downlink_ws": f"ws://{dl.get('ws_host')}:{dl.get('ws_port')}{dl.get('ws_path')}",
        "downlink_token_set": bool(dl.get("access_token")),
        "http_api_enabled": bool(dl.get("http_enabled")),
        "readonly": bool(dl.get("readonly", True)),
        "allow_downstream_send": bool(dl.get("allow_downstream_send", False)),
        "inbound_mode": policy.get("inbound_mode", "merge"),
        "inbound_preference": policy.get("inbound_preference", "first_arrival"),
        "fallback_to_onebot": bool(policy.get("fallback_to_onebot", False)),
        "allow_proactive": bool(policy.get("allow_proactive", True)),
        "self_id": bridge.get_self_id(),
        "bind_command": cfg.get("security", {}).get("bind_command", "/绑定"),
    }
    return {
        "status": snapshot,
        "hourly": bridge.hourly_series(24),
        "recent_errors": bridge.recent_errors(20),
        "mappings": maps,
        "config_summary": summary,
        "alerts": list(bridge._alerts)[-20:],
    }


@router.get("/diagnostics")
async def diagnostics(sid: str = Depends(require_auth)):
    """一键自检：token、网关、野机、映射、群权限、全量消息/主动消息开关。"""
    rt = get_runtime()
    bridge = rt.bridge
    cfg = rt.config.data()
    items: list[dict] = []

    def add(key: str, title: str, status: str, detail: str, advice: str = "") -> None:
        items.append({"key": key, "title": title, "status": status, "detail": detail, "advice": advice})

    off = cfg.get("official", {})
    # 1. 凭证 / token
    has_cred = bool(off.get("app_id") and off.get("app_secret"))
    add("official_credentials", "官方机器人凭证", "ok" if has_cred else "error",
        f"AppID: {off.get('app_id') or '未填写'}" if has_cred else "未填写 AppID / AppSecret",
        "" if has_cred else "请在「官方机器人」页填写 AppID 与 AppSecret 并保存。")
    tok = bridge.official_auth.status()
    if not has_cred:
        add("official_token", "官方 access_token", "warn", "未配置凭证，无法获取 token", "填写凭证后会自动获取。")
    elif tok.get("has_token"):
        add("official_token", "官方 access_token", "ok", f"有效，剩余约 {tok.get('expires_in', 0) // 60} 分钟", "")
    else:
        add("official_token", "官方 access_token", "error", f"未获取到有效 token：{tok.get('error') or '未知错误'}",
            "检查 AppID/AppSecret 是否正确、网络是否能访问官方 API。")
    # 2. 网关
    gw = bridge.gateway.status()
    if bridge.health.official_online:
        add("official_gateway", "官方 WebSocket 网关", "ok", f"在线（intents={off.get('intents')}，机器人：{gw.get('bot', {}).get('username') or '未知'}）", "")
    else:
        add("official_gateway", "官方 WebSocket 网关", "error" if has_cred else "warn",
            f"离线：{bridge.health.official_reason or gw.get('last_error') or '未连接'}",
            "确认机器人已在开放平台开通群聊/单聊能力，且 AppID/AppSecret 正确；保存配置后会自动重连。")
    # 3. 野机上联
    up = cfg.get("uplink", {})
    up_status = bridge.uplink.status()
    if bridge.health.onebot_online:
        add("uplink", "OneBot 上联（野机）", "ok",
            f"在线（{up_status.get('mode')}，self_id={up_status.get('self_id') or '未知'}，昵称={up_status.get('nickname') or '未知'}）", "")
    else:
        add("uplink", "OneBot 上联（野机）", "error",
            f"离线：{bridge.health.onebot_reason or up_status.get('last_error') or '未连接'}",
            "正向 WS：确认 NapCat/Lagrange 的 WebSocket 服务地址与 token；反向 WS：确认野机已配置反向地址。")
    # 4. 映射
    maps = bridge.mapping.count_maps()
    if maps["groups_confirmed"] == 0:
        add("mapping_groups", "群映射", "warn", f"尚无已确认的群映射（虚拟 {maps['groups_virtual']}、候选 {maps['groups_candidate']}）",
            "在官方群 @机器人 发送绑定指令获取身份码，再把码发到野机所在群；或在「映射管理」手动绑定。")
    else:
        add("mapping_groups", "群映射", "ok", f"已确认 {maps['groups_confirmed']} 个群，候选 {maps['groups_candidate']} 个，虚拟 {maps['groups_virtual']} 个", "")
    if maps["users_total"] == 0:
        add("mapping_users", "用户映射", "info", "暂无用户映射（收到消息后会自动建立虚拟 ID）", "收到消息后可在「映射管理」或通过身份码绑定真实 QQ。")
    else:
        add("mapping_users", "用户映射", "ok", f"已确认 {maps['users_confirmed']} 人，候选 {maps['users_candidate']} 人，虚拟 {maps['users_virtual']} 人", "")
    # 5. 群权限
    groups = bridge.mapping.list_all_groups()
    confirmed = [g for g in groups if g.get("status") == "confirmed" and g.get("group_id")]
    if confirmed:
        admin_names = []
        member_names = []
        for g in confirmed:
            offmeta = (g.get("meta") or {}).get("official") or {}
            if offmeta.get("bot_is_admin") is True:
                admin_names.append(str(g.get("group_name") or g.get("group_id")))
            elif offmeta.get("bot_is_admin") is False:
                member_names.append(str(g.get("group_name") or g.get("group_id")))
        if member_names:
            add("group_permission", "官方机器人群内权限", "warn",
                f"以下群中机器人不是管理员：{', '.join(member_names[:5])}。管理员权限下被动回复上限为 50 次，否则仅 5 次。",
                "如需要更多被动回复或 @全体成员，请让群主把机器人设为管理员；可在「测试工具」查询 /bot_state 刷新。")
        else:
            add("group_permission", "官方机器人群内权限", "ok",
                f"已绑定 {len(confirmed)} 个群" + (f"，其中 {len(admin_names)} 个群机器人为管理员" if admin_names else "（尚未获取到 /bot_state，可在测试工具查询刷新）"), "")
    # 6. 全量群消息
    if off.get("forward_group_all_messages", True):
        add("full_group_messages", "群全量消息（GROUP_MESSAGE_CREATE）", "info",
            "已允许转发全量群消息事件。但官方只会把该事件推给已由群主在手机 QQ 中开启「接收全部群消息」的群。",
            "如果下游只收到 @机器人 的消息，请让群主在群机器人设置里开启全量消息；否则可关闭此开关。")
    else:
        add("full_group_messages", "群全量消息（GROUP_MESSAGE_CREATE）", "info",
            "已关闭全量群消息转发，仅转发 @机器人 的消息。", "如需接收普通群消息，请开启本开关并让群主在官方平台开启接收全部群消息。")
    # 7. 主动消息
    policy = cfg.get("policy", {})
    add("proactive", "主动消息", "ok" if policy.get("allow_proactive", True) and policy.get("proactive_group_enabled", True) else "warn",
        "已允许主动消息（被动回复超过窗口/次数时尝试主动消息）。注意：群内主动推送默认关闭，需群主在手机 QQ 机器人设置里打开；未认证机器人有更严格的频控与每日上限。"
        if policy.get("allow_proactive", True) else "已关闭主动消息，被动回复超出窗口/次数后会回退野机或失败。",
        "" if policy.get("allow_proactive", True) else "如需在被动回复用尽后继续发送，请在策略中开启 allow_proactive。")
    # 8. 发送策略
    dl = cfg.get("downlink", {})
    send_allowed = (not dl.get("readonly", True)) and dl.get("allow_downstream_send", False)
    add("send_policy", "下游发送开关", "warn" if send_allowed else "ok",
        "下游可以调用 send_* 由官方机器人代发（已关闭只读模式）。" if send_allowed else "当前为只读模式：下游只能查询，所有 send_* 动作会被拒绝。",
        "若只需要事件推送请保持只读；开启发送前请确认下游程序可信。" if send_allowed else "")
    add("fallback", "官方失败回退野机", "info",
        "已开启：官方发送失败且 fallback_to_onebot=true 时会用野机 send_* 兜底。" if policy.get("fallback_to_onebot") else "未开启：官方发送失败时直接返回失败，不会用野机兜底。", "")
    # 9. 掉线提示
    notices = cfg.get("offline_notice", {})
    off_n = notices.get("official_down", {})
    ob_n = notices.get("onebot_down", {})
    add("offline_notice", "掉线提示", "info",
        f"官方掉线提示：{'开' if off_n.get('enabled') else '关'}（{off_n.get('channel')}）；OneBot 掉线提示：{'开' if ob_n.get('enabled') else '关'}（{ob_n.get('channel')}）。"
        "官方掉线时通过野机发送需要真实群号/QQ 号已绑定；OneBot 掉线时通过官方发送使用被动回复 msg_id。", "")
    # 10. 自动配对候选
    if maps["groups_candidate"] or maps["users_candidate"]:
        add("candidates", "待确认候选", "warn", f"有 {maps['groups_candidate']} 个群候选、{maps['users_candidate']} 个用户候选待确认",
            "前往「映射管理 → 候选待确认」逐个确认或拒绝。")
    # 11. 端口
    add("ports", "监听端口", "info",
        f"面板：{cfg.get('server', {}).get('host')}:{cfg.get('server', {}).get('port')}；下联 WS：{dl.get('ws_host')}:{dl.get('ws_port')}{dl.get('ws_path')}；上联反向端口：{up.get('reverse_port')}",
        "默认仅监听 127.0.0.1，如需暴露公网请自行增加 HTTPS 与访问控制。")
    # 12. 日志脱敏
    add("security", "安全", "ok", "密钥字段在界面掩码显示，日志输出经过脱敏处理；写操作启用 CSRF 校验。", "")

    errors = sum(1 for i in items if i["status"] == "error")
    warns = sum(1 for i in items if i["status"] == "warn")
    return {"items": items, "summary": {"errors": errors, "warnings": warns, "total": len(items)}, "generated_at": time.time()}
