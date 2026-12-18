"""通用小工具。"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime
from typing import Any


def now() -> float:
    return time.time()


def fmt_time(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts if ts is not None else time.time()).strftime("%Y-%m-%d %H:%M:%S")


def jdumps(obj: Any) -> str:
    try:
        return json.dumps(obj, ensure_ascii=False, default=str)
    except Exception:
        return str(obj)


def normalize_text(text: str) -> str:
    """用于去重/回环指纹的文本规范化：去空白折叠、去不可见字符。"""
    if not text:
        return ""
    text = text.replace("\u200b", "").replace("\ufeff", "")
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text


_AT_ALL_RE = re.compile(r"<@!?(all|everyone)>", re.I)
_AT_RE = re.compile(r"<@!?([^>\s]+)>")


def parse_official_at_tokens(content: str) -> list[str]:
    """返回 content 中 <@xxx> 的 id 列表（按出现顺序）。"""
    return [m.group(1) for m in _AT_RE.finditer(content or "")]


def strip_official_at_tokens(content: str) -> str:
    content = _AT_ALL_RE.sub("", content or "")
    return _AT_RE.sub("", content)


def clamp_text(text: str, limit: int = 200) -> str:
    text = text or ""
    return text if len(text) <= limit else text[:limit] + "…"


def safe_int(value: Any, default: int | None = None) -> int | None:
    try:
        if value is None or value == "":
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


def dedupe_list(items: list[Any]) -> list[Any]:
    seen = set()
    out = []
    for it in items:
        key = json.dumps(it, sort_keys=True, ensure_ascii=False, default=str) if isinstance(it, (dict, list)) else it
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out
