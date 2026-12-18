"""FastAPI 入口：API 路由、WebUI 静态托管、lifespan 启停后台服务。"""
from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__
from .api import auth as api_auth
from .api import bindcodes as api_bindcodes
from .api import chat as api_chat
from .api import config as api_config
from .api import dashboard as api_dashboard
from .api import logs as api_logs
from .api import mappings as api_mappings
from .api import official as api_official
from .api import system as api_system
from .api import test as api_test
from .api import update as api_update
from .api.ws import WebSocketHub, router as ws_router
from .bridge.router import Bridge
from .config import DEFAULT_SERVER_PORT, ConfigStore
from .db import close_db, init_db
from .logging_setup import emit, set_secret_values, setup_logging
from .paths import AUTH_FILE, CONFIG_FILE, DB_FILE, SECRET_FILE, WEB_DIST, ensure_dirs
from .runtime import Runtime, init_runtime
from .security import AuthManager


def create_app() -> FastAPI:
    ensure_dirs()
    config = ConfigStore(CONFIG_FILE)
    setup_logging(str(config.get("logging", "level", default="INFO")))
    set_secret_values(config.secret_values())
    init_db(DB_FILE)
    auth = AuthManager(AUTH_FILE, SECRET_FILE, config)
    ws_hub = WebSocketHub()
    bridge = Bridge(config, ws_hub)
    init_runtime(Runtime(config=config, auth=auth, ws_hub=ws_hub, bridge=bridge, started_at=bridge._started_at))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        ws_hub.bind_loop(asyncio.get_running_loop())
        if getattr(config, "port_migrated_from", None):
            emit("system", f"检测到旧配置仍使用原默认端口 {config.port_migrated_from}，已自动迁移为新默认端口 {DEFAULT_SERVER_PORT}（如需固定端口请修改 data/config.json 的 server.port 后重启）", "WARNING")
        await bridge.start()
        host = str(config.get("server", "host", default="127.0.0.1"))
        port = int(config.get("server", "port", default=DEFAULT_SERVER_PORT))
        emit("system", f"NIGHTMCQQBotBridge {__version__} 已启动，WebUI：http://{host}:{port}", "INFO")
        if not auth.initialized:
            emit("system", "首次启动：请打开 WebUI 设置管理员密码", "INFO")
        try:
            yield
        finally:
            await bridge.stop()
            close_db()

    app = FastAPI(title="NIGHTMCQQBotBridge", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        return JSONResponse(
            {"ok": False, "error": {"code": exc.status_code, "message": str(exc.detail)}},
            status_code=exc.status_code,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(
            {"ok": False, "error": {"code": 422, "message": "参数校验失败", "detail": exc.errors()}},
            status_code=422,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        emit("system", f"未处理的请求异常 {request.method} {request.url.path}：{type(exc).__name__}: {exc}", "ERROR")
        return JSONResponse(
            {"ok": False, "error": {"code": 500, "message": f"服务器内部错误：{type(exc).__name__}"}},
            status_code=500,
        )

    for r in (
        api_auth.router,
        api_config.router,
        api_chat.router,
        api_dashboard.router,
        api_mappings.router,
        api_official.router,
        api_bindcodes.router,
        api_logs.router,
        api_test.router,
        api_update.router,
        api_system.router,
        ws_router,
    ):
        app.include_router(r)

    dist = WEB_DIST
    if (dist / "assets").exists():
        app.mount("/assets", StaticFiles(directory=str(dist / "assets")), name="assets")

    @app.get("/{full_path:path}")
    async def spa_fallback(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="接口不存在")
        if dist.exists():
            try:
                target = (dist / full_path).resolve()
                if full_path and dist.resolve() in target.parents and target.is_file():
                    return FileResponse(target)
            except Exception:
                pass
            index = dist / "index.html"
            if index.exists():
                return FileResponse(index)
        return JSONResponse(
            {"message": "WebUI 尚未构建。请在 web 目录下执行构建（bun run build 或 npm run build），或使用 dev.bat 进行开发模式。"},
            status_code=200,
        )

    return app


app = create_app()
