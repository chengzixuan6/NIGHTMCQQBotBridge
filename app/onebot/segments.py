"""OneBot v11 消息段 / CQ 码解析，以及官方 content 与 OneBot 消息段的互转。"""
from __future__ import annotations

import re
from typing import Any, Callable

from ..util import normalize_text

_CQ_RE = re.compile(r"\[CQ:([a-zA-Z0-9_\-]+)((?:,[^,\[\]]+=[^,\[\]]*)*)\]")


def cq_escape(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("[", "&#91;")
        .replace("]", "&#93;")
        .replace(",", "&#44;")
    )


def cq_unescape(text: str) -> str:
    return (
        str(text)
        .replace("&#91;", "[")
        .replace("&#93;", "]")
        .replace("&#44;", ",")
        .replace("&amp;", "&")
    )


def parse_cq_params(param_str: str) -> dict[str, str]:
    out: dict[str, str] = {}
    if not param_str:
        return out
    for part in param_str.split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = cq_unescape(v)
    return out


def parse_cq_string(message: str) -> list[dict]:
    """把 CQ 码字符串解析为 OneBot 消息段数组。"""
    segments: list[dict] = []
    if not message:
        return segments
    pos = 0
    for m in _CQ_RE.finditer(message):
        if m.start() > pos:
            text = cq_unescape(message[pos:m.start()])
            if text:
                segments.append({"type": "text", "data": {"text": text}})
        seg_type = m.group(1)
        data = parse_cq_params(m.group(2))
        segments.append({"type": seg_type, "data": data})
        pos = m.end()
    if pos < len(message):
        text = cq_unescape(message[pos:])
        if text:
            segments.append({"type": "text", "data": {"text": text}})
    return segments


def normalize_segments(message: Any) -> list[dict]:
    """接受 OneBot 数组消息或 CQ 字符串，统一成数组格式。"""
    if message is None:
        return []
    if isinstance(message, str):
        return parse_cq_string(message)
    if isinstance(message, dict):
        if "type" in message:
            return [{"type": str(message.get("type")), "data": dict(message.get("data") or {})}]
        return []
    if isinstance(message, list):
        out: list[dict] = []
        for item in message:
            if isinstance(item, dict) and item.get("type"):
                data = item.get("data")
                out.append({"type": str(item["type"]), "data": dict(data) if isinstance(data, dict) else {}})
            elif isinstance(item, str):
                out.extend(parse_cq_string(item))
        return out
    return []


def segments_to_cq(segments: list[dict]) -> str:
    """数组消息段转 CQ 码字符串（raw_message）。"""
    parts: list[str] = []
    for seg in segments or []:
        t = seg.get("type", "text")
        data = seg.get("data") or {}
        if t == "text":
            parts.append(cq_escape(data.get("text", "")))
        elif t == "at":
            qq = data.get("qq", "")
            if str(qq).lower() in ("all", "everyone"):
                parts.append("[CQ:at,qq=all]")
            else:
                parts.append(f"[CQ:at,qq={cq_escape(str(qq))}]")
        else:
            params = ",".join(f"{k}={cq_escape(v)}" for k, v in data.items() if v is not None)
            parts.append(f"[CQ:{t}" + ("," + params if params else "") + "]")
    return "".join(parts)


_SEGMENT_PLACEHOLDERS = {
    "image": "[图片]",
    "face": "[表情]",
    "record": "[语音]",
    "video": "[视频]",
    "file": "[文件]",
    "share": "[分享]",
    "music": "[音乐]",
    "forward": "[合并转发]",
    "json": "[卡片消息]",
    "xml": "[卡片消息]",
    "poke": "[戳一戳]",
}


def segments_to_text(segments: list[dict], include_at: bool = True) -> str:
    """转为可读纯文本（用于摘要/展示）。"""
    parts: list[str] = []
    for seg in segments or []:
        t = seg.get("type", "text")
        data = seg.get("data") or {}
        if t == "text":
            parts.append(str(data.get("text", "")))
        elif t == "at":
            if include_at:
                qq = data.get("qq", "")
                parts.append("@全体成员" if str(qq).lower() in ("all", "everyone") else f"@{qq}")
        elif t in _SEGMENT_PLACEHOLDERS:
            parts.append(_SEGMENT_PLACEHOLDERS[t])
        elif t == "reply":
            continue
        else:
            parts.append(f"[{t}]")
    return "".join(parts).strip()


def segments_fingerprint_text(segments: list[dict]) -> str:
    """用于去重指纹的文本：仅文本 + 媒体占位符，忽略 at/reply，避免两端 at 格式不同导致不匹配。"""
    parts: list[str] = []
    for seg in segments or []:
        t = seg.get("type", "text")
        data = seg.get("data") or {}
        if t == "text":
            parts.append(str(data.get("text", "")))
        elif t == "at":
            continue
        elif t in _SEGMENT_PLACEHOLDERS:
            parts.append(_SEGMENT_PLACEHOLDERS[t])
    return normalize_text("".join(parts))


def segments_to_official_content(
    segments: list[dict],
    resolve_at: Callable[[str], str] | None = None,
) -> str:
    """把 OneBot 消息段转成官方消息 content 文本。

    resolve_at(qq) 返回要拼进 content 的 openid 或 @昵称；解析不到时退化为 @qq。
    """
    parts: list[str] = []
    for seg in segments or []:
        t = seg.get("type", "text")
        data = seg.get("data") or {}
        if t == "text":
            parts.append(str(data.get("text", "")))
        elif t == "at":
            qq = str(data.get("qq", ""))
            if qq.lower() in ("all", "everyone"):
                parts.append("<qqbot-at-everyone />")
            elif resolve_at:
                resolved = resolve_at(qq)
                parts.append(f"<@{resolved}>" if resolved else f"@{qq}")
            else:
                parts.append(f"@{qq}")
        elif t == "image":
            url = data.get("url") or data.get("file") or ""
            parts.append(f" {url} " if url else "[图片]")
        elif t == "face":
            parts.append("[表情]")
        elif t == "record":
            url = data.get("url") or data.get("file") or ""
            parts.append(f" {url} " if url else "[语音]")
        elif t == "video":
            url = data.get("url") or data.get("file") or ""
            parts.append(f" {url} " if url else "[视频]")
        elif t == "file":
            parts.append(f"[文件:{data.get('name') or data.get('file') or ''}]")
        elif t == "reply":
            continue
        else:
            parts.append(f"[{t}]")
    return "".join(parts).strip()


# ---- 官方 content 解析 ----
_OFFICIAL_AT_RE = re.compile(r"<@!?([^>\s]+)>")


def official_content_to_segments(
    content: str,
    at_resolver: Callable[[str], str],
    attachments: list | None = None,
) -> tuple[list[dict], list[str]]:
    """解析官方 content 为 OneBot 消息段。

    at_resolver(openid) -> OneBot 中 at 段使用的 qq 字符串（真实 QQ 号或虚拟 ID）。
    返回 (segments, warnings)。
    """
    segments: list[dict] = []
    warnings: list[str] = []
    content = content or ""
    pos = 0
    for m in _OFFICIAL_AT_RE.finditer(content):
        if m.start() > pos:
            text = content[pos:m.start()]
            if text:
                segments.append({"type": "text", "data": {"text": text}})
        raw_id = m.group(1)
        if raw_id.lower() in ("all", "everyone"):
            segments.append({"type": "at", "data": {"qq": "all"}})
        else:
            try:
                qq = at_resolver(raw_id)
            except Exception:
                qq = raw_id
            segments.append({"type": "at", "data": {"qq": str(qq)}})
        pos = m.end()
    if pos < len(content):
        tail = content[pos:]
        if tail:
            segments.append({"type": "text", "data": {"text": tail}})

    for att in attachments or []:
        if not isinstance(att, dict):
            continue
        ctype = str(att.get("content_type") or att.get("type") or "").lower()
        url = str(att.get("url") or "")
        filename = str(att.get("filename") or att.get("name") or "")
        file_field = url or filename
        size = att.get("size") or 0
        width = att.get("width") or 0
        height = att.get("height") or 0
        if ctype.startswith("image"):
            segments.append({"type": "image", "data": {"file": filename or file_field, "url": url, "sub_type": 0, "_size": size, "_width": width, "_height": height}})
        elif ctype.startswith("voice") or ctype.startswith("audio") or ctype.startswith("record"):
            segments.append({"type": "record", "data": {"file": filename or file_field, "url": url, "_size": size}})
        elif ctype.startswith("video"):
            segments.append({"type": "video", "data": {"file": filename or file_field, "url": url, "_size": size}})
        elif ctype:
            segments.append({"type": "file", "data": {"file": filename or file_field, "url": url, "name": filename, "_size": size}})
        else:
            warnings.append("附件缺少 content_type，已降级为文本")
    return segments, warnings


def official_plain_text(content: str, attachments: list | None = None) -> str:
    """官方消息的可读纯文本（用于摘要与指令识别）。"""
    text = _OFFICIAL_AT_RE.sub("", content or "")
    placeholders = []
    for att in attachments or []:
        if not isinstance(att, dict):
            continue
        ctype = str(att.get("content_type") or "").lower()
        if ctype.startswith("image"):
            placeholders.append("[图片]")
        elif ctype.startswith(("voice", "audio", "record")):
            placeholders.append("[语音]")
        elif ctype.startswith("video"):
            placeholders.append("[视频]")
        else:
            placeholders.append("[文件]")
    text = text.strip()
    if placeholders:
        text = (text + " " if text else "") + "".join(placeholders)
    return text.strip()


def official_fingerprint_text(content: str, attachments: list | None = None) -> str:
    """官方消息用于去重指纹的文本。"""
    return normalize_text(official_plain_text(content, attachments))


def clean_segment_for_output(seg: dict) -> dict:
    """去掉内部使用的下划线前缀字段。"""
    data = {k: v for k, v in (seg.get("data") or {}).items() if not str(k).startswith("_")}
    return {"type": seg.get("type", "text"), "data": data}
