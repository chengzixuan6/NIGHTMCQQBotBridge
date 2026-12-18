"""运行时容器：把配置、鉴权、WebSocket 推送器、桥接核心挂在全局，供 API 使用。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Runtime:
    config: Any
    auth: Any
    ws_hub: Any
    bridge: Any
    started_at: float = 0.0


_runtime: Runtime | None = None


def init_runtime(rt: Runtime) -> Runtime:
    global _runtime
    _runtime = rt
    return rt


def get_runtime() -> Runtime:
    if _runtime is None:
        raise RuntimeError("运行时尚未初始化")
    return _runtime
