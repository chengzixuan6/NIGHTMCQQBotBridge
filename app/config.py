"""配置模型与持久化（data/config.json）。

所有可配置项都集中在这里；敏感字段在 API 输出时掩码显示，日志中永不出现。
"""
from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MASK = "••••••••"

# 面板默认监听端口（原默认 8080 在不少机器上被占用，改为不常用的随机端口）
DEFAULT_SERVER_PORT = 18765
LEGACY_DEFAULT_PORT = 8080


def _deep_merge(base: dict, patch: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


class ServerConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    host: str = "127.0.0.1"
    port: int = Field(default=DEFAULT_SERVER_PORT, ge=1, le=65535)
    # 标记：已把旧版默认端口 8080 自动迁移为新默认端口（之后用户手动改回 8080 不再被迁移）
    legacy_port_migrated: bool = False


class OfficialConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    app_id: str = ""
    app_secret: str = ""
    sandbox: bool = False
    api_base: str = "https://api.bot.qq.com"
    sandbox_api_base: str = "https://sandbox.api.sgroup.qq.com"
    intents: int = 100663296  # 群聊+单聊 (1<<25) | 互动 (1<<26)
    intents_guilds: bool = False  # 1<<0
    intents_direct_message: bool = False  # 1<<12
    intents_public_guild_messages: bool = False  # 1<<30
    token_refresh_ahead: int = Field(default=60, ge=5, le=3600)
    connect_timeout: int = Field(default=20, ge=3, le=120)
    reconnect_interval: int = Field(default=5, ge=1, le=300)
    heartbeat_timeout: int = Field(default=60, ge=10, le=600)
    request_timeout: int = Field(default=15, ge=3, le=120)
    forward_group_all_messages: bool = True
    auto_fetch_group_info: bool = True
    auto_fetch_bot_me: bool = True


class UplinkConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    mode: Literal["forward", "reverse", "http"] = "forward"
    urls: list[str] = Field(default_factory=list)
    http_url: str = ""
    reverse_host: str = "127.0.0.1"
    reverse_port: int = Field(default=5701, ge=1, le=65535)
    reverse_path: str = "/onebot/v11/ws"
    access_token: str = ""
    reconnect_interval: int = Field(default=5, ge=1, le=300)
    heartbeat_timeout: int = Field(default=20, ge=5, le=600)
    action_timeout: int = Field(default=10, ge=1, le=120)
    pull_interval: int = Field(default=300, ge=0, le=86400)
    ignore_sender_ids: list[int] = Field(default_factory=list)
    auto_learn_self_id: bool = True
    last_self_id: int = 0


class DownlinkConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    ws_host: str = "127.0.0.1"
    ws_port: int = Field(default=5702, ge=1, le=65535)
    ws_path: str = "/"
    access_token: str = ""
    http_enabled: bool = False
    http_host: str = "127.0.0.1"
    http_port: int = Field(default=5703, ge=1, le=65535)
    reverse_targets: list[str] = Field(default_factory=list)
    http_post_targets: list[str] = Field(default_factory=list)
    http_post_secret: str = ""
    self_id: int = 0
    readonly: bool = True
    allow_downstream_send: bool = False
    readonly_wording: str = "本接口为只读，发送已禁用"
    heartbeat_interval: int = Field(default=30, ge=5, le=300)


class PolicyConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    inbound_mode: Literal["merge", "official_only", "onebot_only"] = "merge"
    inbound_preference: Literal["first_arrival", "prefer_onebot", "prefer_official"] = "first_arrival"
    dedupe_window: float = Field(default=1.5, ge=0.0, le=30.0)
    echo_guard_seconds: float = Field(default=10.0, ge=0.0, le=300.0)
    passive_window_seconds: int = Field(default=3600, ge=0, le=86400)
    max_passive_replies: int = Field(default=5, ge=1, le=100)
    max_passive_replies_admin: int = Field(default=50, ge=1, le=200)
    max_passive_replies_c2c: int = Field(default=4, ge=1, le=100)
    allow_proactive: bool = True
    proactive_group_enabled: bool = True
    fallback_to_onebot: bool = False
    per_group_overrides: dict[str, str] = Field(default_factory=dict)
    whitelist: list[int] = Field(default_factory=list)
    blacklist: list[int] = Field(default_factory=list)
    auto_reply_limit: int = Field(default=30, ge=0, le=10000)
    message_retention_days: int = Field(default=7, ge=1, le=365)
    log_retention_days: int = Field(default=7, ge=1, le=365)
    msg_id_retention_hours: int = Field(default=72, ge=24, le=24 * 90)


class ScenarioNotice(BaseModel):
    model_config = ConfigDict(extra="ignore")
    enabled: bool = True
    text: str = ""
    channel: Literal["official", "onebot", "none"] = "official"
    cooldown_seconds: int = Field(default=60, ge=0, le=86400)


class OfflineNoticeConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    official_down: ScenarioNotice = Field(
        default_factory=lambda: ScenarioNotice(
            enabled=True,
            text="出现错误，请联系管理员（官方机器人已掉线）",
            channel="onebot",
            cooldown_seconds=60,
        )
    )
    onebot_down: ScenarioNotice = Field(
        default_factory=lambda: ScenarioNotice(
            enabled=True,
            text="出现错误，请联系管理员（OneBot 已掉线）",
            channel="official",
            cooldown_seconds=60,
        )
    )
    both_down: ScenarioNotice = Field(
        default_factory=lambda: ScenarioNotice(
            enabled=True,
            text="出现错误，请联系管理员（官方机器人与 OneBot 均已掉线）",
            channel="none",
            cooldown_seconds=60,
        )
    )
    action_fail_retcode: int = Field(default=1404, ge=1, le=99999)
    action_fail_wording: str = "出现错误，请联系管理员（{component} 已掉线）"


class HealthConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    official_offline_after: float = Field(default=5.0, ge=0.0, le=300.0)
    onebot_heartbeat_timeout: float = Field(default=20.0, ge=3.0, le=3600.0)
    onebot_offline_after: float = Field(default=5.0, ge=0.0, le=300.0)
    notify_on_recovery: bool = False
    recovery_text: str = "桥接服务已恢复"


class SecurityConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    bind_command: str = "/绑定"
    bind_code_ttl: int = Field(default=900, ge=30, le=86400)
    bind_reply_text: str = "请在 OneBot 所在{place}发送以下绑定码：\n{code}\n有效期 {minutes} 分钟，仅可使用一次。"
    bind_success_reply: bool = True
    bind_success_text: str = "绑定成功：{name}（{real_id}）"
    login_max_failures: int = Field(default=5, ge=1, le=100)
    login_window_seconds: int = Field(default=60, ge=10, le=3600)
    session_ttl_hours: int = Field(default=72, ge=1, le=24 * 30)


class MatchingConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    group_threshold: float = Field(default=0.8, ge=0.0, le=1.0)
    user_threshold: float = Field(default=0.8, ge=0.0, le=1.0)
    auto_confirm_group: bool = True
    auto_confirm_user: bool = False
    enable_avatar_hash: bool = True


class LoggingConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"


class DevConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    enable_fake_event_injection: bool = False


class UpdateConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    enabled: bool = True
    manifest_url: str = ""
    timeout: int = Field(default=60, ge=5, le=600)
    max_size_mb: int = Field(default=200, ge=1, le=4096)
    backup_before_update: bool = True
    install_requirements: bool = True
    keep_backups: int = Field(default=5, ge=1, le=50)


class AppConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    server: ServerConfig = Field(default_factory=ServerConfig)
    official: OfficialConfig = Field(default_factory=OfficialConfig)
    uplink: UplinkConfig = Field(default_factory=UplinkConfig)
    downlink: DownlinkConfig = Field(default_factory=DownlinkConfig)
    policy: PolicyConfig = Field(default_factory=PolicyConfig)
    offline_notice: OfflineNoticeConfig = Field(default_factory=OfflineNoticeConfig)
    health: HealthConfig = Field(default_factory=HealthConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    matching: MatchingConfig = Field(default_factory=MatchingConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    dev: DevConfig = Field(default_factory=DevConfig)
    update: UpdateConfig = Field(default_factory=UpdateConfig)

    @field_validator("uplink")
    @classmethod
    def _clean_urls(cls, v: UplinkConfig) -> UplinkConfig:
        v.urls = [u.strip() for u in v.urls if u and u.strip()]
        v.ignore_sender_ids = [int(x) for x in v.ignore_sender_ids if str(x).strip() not in ("", "0")]
        return v

    @field_validator("downlink")
    @classmethod
    def _clean_downlink(cls, v: DownlinkConfig) -> DownlinkConfig:
        v.reverse_targets = [u.strip() for u in v.reverse_targets if u and u.strip()]
        v.http_post_targets = [u.strip() for u in v.http_post_targets if u and u.strip()]
        if not v.ws_path.startswith("/"):
            v.ws_path = "/" + v.ws_path
        return v


SECRET_PATHS: list[tuple[str, ...]] = [
    ("official", "app_secret"),
    ("uplink", "access_token"),
    ("downlink", "access_token"),
    ("downlink", "http_post_secret"),
]


class ConfigStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._data: dict = AppConfig().model_dump()
        self.port_migrated_from: int | None = None
        self.load()

    def load(self) -> None:
        with self._lock:
            if self.path.exists():
                try:
                    raw = json.loads(self.path.read_text(encoding="utf-8"))
                    raw = raw if isinstance(raw, dict) else {}
                    merged = _deep_merge(AppConfig().model_dump(), raw)
                    self._data = AppConfig.model_validate(merged).model_dump()
                    # 旧版默认端口 8080 → 新默认端口（仅当旧配置显式写了 8080 且尚未迁移过）
                    try:
                        raw_server = raw.get("server") if isinstance(raw.get("server"), dict) else {}
                        raw_port = int(raw_server.get("port")) if raw_server.get("port") is not None else None
                    except (TypeError, ValueError):
                        raw_port = None
                    already = bool((raw.get("server") or {}).get("legacy_port_migrated")) if isinstance(raw.get("server"), dict) else False
                    if raw_port == LEGACY_DEFAULT_PORT and not already and int(self._data["server"]["port"]) == LEGACY_DEFAULT_PORT:
                        self._data["server"]["port"] = DEFAULT_SERVER_PORT
                        self._data["server"]["legacy_port_migrated"] = True
                        self.port_migrated_from = LEGACY_DEFAULT_PORT
                except Exception:
                    # 损坏的配置文件保留备份，回退默认值
                    try:
                        self.path.with_suffix(".broken.json").write_text(self.path.read_text(encoding="utf-8"), encoding="utf-8")
                    except Exception:
                        pass
                    self._data = AppConfig().model_dump()
            self._write()

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    # ---- 读取 ----
    def data(self) -> dict:
        """返回深拷贝，避免调用方意外修改。"""
        with self._lock:
            return copy.deepcopy(self._data)

    def section(self, name: str) -> dict:
        with self._lock:
            return copy.deepcopy(self._data.get(name, {}))

    def get(self, *keys: str, default: Any = None) -> Any:
        with self._lock:
            cur: Any = self._data
            for k in keys:
                if not isinstance(cur, dict) or k not in cur:
                    return default
                cur = cur[k]
            return copy.deepcopy(cur)

    def masked(self) -> dict:
        data = self.data()
        for path in SECRET_PATHS:
            cur = data
            for k in path[:-1]:
                cur = cur.get(k, {})
            val = cur.get(path[-1], "")
            cur[path[-1]] = MASK if val else ""
        return data

    def secret_values(self) -> list[str]:
        vals: list[str] = []
        with self._lock:
            for path in SECRET_PATHS:
                cur: Any = self._data
                for k in path:
                    cur = cur.get(k, "") if isinstance(cur, dict) else ""
                if isinstance(cur, str) and cur:
                    vals.append(cur)
        return vals

    # ---- 写入 ----
    def update(self, patch: dict) -> dict:
        """深合并补丁；掩码值视为“保持不变”；校验失败抛 ValueError。"""
        if not isinstance(patch, dict):
            raise ValueError("配置必须为对象")
        patch = copy.deepcopy(patch)
        for path in SECRET_PATHS:
            cur = patch
            for k in path[:-1]:
                if not isinstance(cur, dict):
                    cur = None
                    break
                cur = cur.get(k) if k in cur else None
            if isinstance(cur, dict) and cur.get(path[-1]) == MASK:
                cur.pop(path[-1], None)
        with self._lock:
            merged = _deep_merge(self._data, patch)
            try:
                validated = AppConfig.model_validate(merged)
            except Exception as exc:
                raise ValueError(str(exc)) from exc
            self._data = validated.model_dump()
            self._write()
            return copy.deepcopy(self._data)

    def replace(self, data: dict) -> dict:
        with self._lock:
            try:
                validated = AppConfig.model_validate(_deep_merge(AppConfig().model_dump(), data))
            except Exception as exc:
                raise ValueError(str(exc)) from exc
            self._data = validated.model_dump()
            self._write()
            return copy.deepcopy(self._data)

    def resolved_official_base(self) -> str:
        with self._lock:
            o = self._data["official"]
            base = o.get("sandbox_api_base") if o.get("sandbox") else o.get("api_base")
            return (base or "https://api.bot.qq.com").rstrip("/")
