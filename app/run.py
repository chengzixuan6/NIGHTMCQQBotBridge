"""服务启动入口：python -m app.run [--reload]（start.bat / dev.bat / 系统重启都会使用）。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import uvicorn

from app.config import DEFAULT_SERVER_PORT, ConfigStore
from app.paths import CONFIG_FILE


def main() -> None:
    parser = argparse.ArgumentParser(description="NIGHTMCQQBotBridge 服务")
    parser.add_argument("--reload", action="store_true", help="开发模式：代码变更自动重载（仅监听 app 目录）")
    parser.add_argument("--host", default=None, help="覆盖配置中的监听地址")
    parser.add_argument("--port", type=int, default=None, help="覆盖配置中的监听端口")
    args = parser.parse_args()

    cfg = ConfigStore(CONFIG_FILE)
    host = args.host or str(cfg.get("server", "host", default="127.0.0.1") or "127.0.0.1")
    port = args.port or int(cfg.get("server", "port", default=DEFAULT_SERVER_PORT) or DEFAULT_SERVER_PORT)
    print(f"NIGHTMCQQBotBridge 正在启动：http://{host}:{port}")
    if args.reload:
        uvicorn.run(
            "app.main:app",
            host=host,
            port=port,
            log_level="info",
            access_log=False,
            loop="asyncio",
            reload=True,
            reload_dirs=["app"],
        )
    else:
        uvicorn.run("app.main:app", host=host, port=port, log_level="warning", access_log=False, loop="asyncio")


if __name__ == "__main__":
    main()
