"""QQ 官方机器人 OpenAPI 发送与资料查询。"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from ..config import ConfigStore
from ..logging_setup import emit
from ..util import jdumps
from .auth import OfficialAuth, OfficialAuthError
from .models import explain_error


@dataclass
class SendResult:
    ok: bool
    msg_id: str = ""
    code: int = 0
    message: str = ""
    mode: str = ""  # passive / proactive / fallback / none
    data: dict = field(default_factory=dict)


class OfficialSender:
    def __init__(self, config: ConfigStore, auth: OfficialAuth):
        self.config = config
        self.auth = auth

    # ---- 底层请求 ----
    async def request(
        self,
        method: str,
        path: str,
        json_body: dict | None = None,
        params: dict | None = None,
        timeout: float | None = None,
    ) -> tuple[int, dict, str]:
        """返回 (http_status, body, error_text)。错误信息已翻译成中文。"""
        base = self.config.resolved_official_base()
        official = self.config.section("official")
        req_timeout = float(timeout or official.get("request_timeout", 15) or 15)
        try:
            token = await self.auth.get_token()
        except OfficialAuthError as exc:
            return 0, {}, exc.message
        headers = {"Authorization": f"QQBot {token}", "Content-Type": "application/json"}
        url = f"{base}{path}"
        try:
            async with httpx.AsyncClient(timeout=req_timeout) as client:
                resp = await client.request(method.upper(), url, headers=headers, json=json_body, params=params)
        except Exception as exc:
            return 0, {}, f"官方接口网络错误：{type(exc).__name__}"
        body: Any = {}
        text = resp.text or ""
        if text:
            try:
                body = resp.json()
            except Exception:
                body = {}
        if not isinstance(body, dict):
            body = {}
        code = body.get("code")
        if resp.status_code >= 400 or code not in (None, 0, "0"):
            try:
                code_int = int(code) if code not in (None, "") else resp.status_code
            except (TypeError, ValueError):
                code_int = resp.status_code
            if code_int == 100016:
                self.auth.invalidate()
            msg = str(body.get("message") or body.get("msg") or text[:200] or f"HTTP {resp.status_code}")
            return resp.status_code, body, explain_error(code_int, msg)
        return resp.status_code, body, ""

    # ---- 发送消息 ----
    def _build_payload(
        self,
        *,
        msg_type: int = 0,
        content: str | None = None,
        msg_id: str | None = None,
        msg_seq: int | None = None,
        markdown: dict | None = None,
        keyboard: dict | None = None,
        media: dict | None = None,
        event_id: str | None = None,
        is_wakeup: bool = False,
        extra: dict | None = None,
    ) -> dict:
        payload: dict[str, Any] = {"msg_type": msg_type}
        if content is not None:
            payload["content"] = content
        if markdown:
            payload["markdown"] = markdown
        if keyboard:
            payload["keyboard"] = keyboard
        if media:
            payload["media"] = media
        if msg_id:
            payload["msg_id"] = msg_id
        if msg_seq is not None:
            payload["msg_seq"] = int(msg_seq)
        if event_id:
            payload["event_id"] = event_id
        if is_wakeup:
            payload["is_wakeup"] = "true"
        if extra:
            for k, v in extra.items():
                if v is not None:
                    payload[k] = v
        return payload

    async def send_group(
        self,
        group_openid: str,
        payload: dict,
        mode: str = "proactive",
    ) -> SendResult:
        http_status, body, err = await self.request("POST", f"/v2/groups/{group_openid}/messages", json_body=payload)
        if err:
            code = 0
            try:
                code = int(body.get("code") or http_status or 0)
            except (TypeError, ValueError):
                code = http_status
            return SendResult(False, code=code, message=err, mode=mode)
        msg_id = str(body.get("id") or body.get("msg_id") or "")
        return SendResult(True, msg_id=msg_id, code=0, message="", mode=mode, data=body)

    async def send_c2c(self, user_openid: str, payload: dict, mode: str = "proactive") -> SendResult:
        http_status, body, err = await self.request("POST", f"/v2/users/{user_openid}/messages", json_body=payload)
        if err:
            code = 0
            try:
                code = int(body.get("code") or http_status or 0)
            except (TypeError, ValueError):
                code = http_status
            return SendResult(False, code=code, message=err, mode=mode)
        msg_id = str(body.get("id") or body.get("msg_id") or "")
        return SendResult(True, msg_id=msg_id, code=0, message="", mode=mode, data=body)

    async def send_text(
        self,
        *,
        is_group: bool,
        target_openid: str,
        content: str,
        msg_id: str | None = None,
        msg_seq: int | None = None,
        mode: str = "",
        extra: dict | None = None,
        keyboard: dict | None = None,
        markdown: str | dict | None = None,
    ) -> SendResult:
        """发送文本消息；可选 markdown / keyboard（QQ 官方扩展）。

        - markdown 非空：以 msg_type=2 发送 markdown（字符串会包装成 {"content": "..."}），
          按官方要求不传 content（markdown 与 content/ark 互斥）；keyboard 可同时附带。
        - 否则保持原样：msg_type=0 + content，有 keyboard 时一并附带。
        """
        if markdown:
            md = {"content": markdown} if isinstance(markdown, str) else markdown
            payload = self._build_payload(
                msg_type=2, markdown=md, keyboard=keyboard, msg_id=msg_id, msg_seq=msg_seq, extra=extra
            )
        else:
            payload = self._build_payload(
                msg_type=0, content=content, keyboard=keyboard, msg_id=msg_id, msg_seq=msg_seq, extra=extra
            )
        if is_group:
            return await self.send_group(target_openid, payload, mode=mode or ("passive" if msg_id else "proactive"))
        return await self.send_c2c(target_openid, payload, mode=mode or ("passive" if msg_id else "proactive"))

    # ---- 富媒体（图片 / 视频 / 语音 / 文件）----
    async def upload_media(
        self,
        *,
        is_group: bool,
        target_openid: str,
        file_type: int = 1,
        url: str | None = None,
        file_data: str | None = None,
        file_name: str | None = None,
    ) -> SendResult:
        """上传富媒体（srv_send_msg=false），返回 data 中包含 file_info / ttl / file_uuid。

        is_group=True 使用群聊上传接口 /v2/groups/{openid}/files，False 使用单聊接口 /v2/users/{openid}/files
        （两套上传接口不互通：群聊上传的 file_info 只能发到群）。二进制直传（file_data）官方限制 5MB；
        url 上传由官方服务器下载转存。
        """
        payload: dict[str, Any] = {"file_type": int(file_type), "srv_send_msg": False}
        if url:
            payload["url"] = url
        if file_data:
            payload["file_data"] = file_data
            default_name = "image.png" if int(file_type) == 1 else "media.bin"
            payload["file_name"] = file_name or default_name
        elif url and file_name:
            payload["file_name"] = file_name
        path = f"/v2/groups/{target_openid}/files" if is_group else f"/v2/users/{target_openid}/files"
        timeout = max(30.0, float(self.config.get("official", "request_timeout", default=15) or 15))
        http_status, body, err = await self.request("POST", path, json_body=payload, timeout=timeout)
        if err:
            code = 0
            try:
                code = int(body.get("code") or http_status or 0)
            except (TypeError, ValueError):
                code = http_status
            return SendResult(False, code=code, message=err, mode="upload")
        file_info = str(body.get("file_info") or "")
        if not file_info:
            return SendResult(False, code=0, message="富媒体上传响应缺少 file_info", mode="upload", data=body)
        return SendResult(True, code=0, message="", mode="upload", data=body)

    async def send_media(
        self,
        *,
        is_group: bool,
        target_openid: str,
        file_info: str,
        msg_id: str | None = None,
        msg_seq: int | None = None,
        mode: str = "proactive",
    ) -> SendResult:
        """发送富媒体消息（msg_type=7 + media.file_info），支持被动回复 msg_id/msg_seq。"""
        payload = self._build_payload(msg_type=7, media={"file_info": file_info}, msg_id=msg_id, msg_seq=msg_seq)
        if is_group:
            return await self.send_group(target_openid, payload, mode=mode)
        return await self.send_c2c(target_openid, payload, mode=mode)

    # ---- 资料接口 ----
    async def _get(self, path: str, params: dict | None = None) -> tuple[bool, dict, str]:
        _status, body, err = await self.request("GET", path, params=params)
        if err:
            return False, body, err
        return True, body, ""

    async def get_me(self) -> tuple[bool, dict, str]:
        return await self._get("/users/@me")

    async def get_group_info(self, group_openid: str) -> tuple[bool, dict, str]:
        return await self._get(f"/v2/groups/{group_openid}/info")

    async def get_group_bot_state(self, group_openid: str) -> tuple[bool, dict, str]:
        return await self._get(f"/v2/groups/{group_openid}/bot_state")

    async def get_user_info(self, user_openid: str) -> tuple[bool, dict, str]:
        return await self._get(f"/v2/users/{user_openid}/info")

    async def get_group_announces(self, group_openid: str) -> tuple[bool, dict, str]:
        return await self._get(f"/v2/groups/{group_openid}/announces")

    async def get_group_members(self, group_openid: str, limit: int = 50, start_index: int = 0) -> tuple[bool, dict, str]:
        return await self._get(f"/v2/groups/{group_openid}/members", params={"limit": limit, "start_index": start_index})
