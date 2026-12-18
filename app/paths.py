"""项目路径常量：全部相对项目根目录，统一 UTF-8。"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
LOGS_DIR = ROOT / "logs"
WEB_DIR = ROOT / "web"
WEB_DIST = WEB_DIR / "dist"
CONFIG_FILE = DATA_DIR / "config.json"
AUTH_FILE = DATA_DIR / "auth.json"
SECRET_FILE = DATA_DIR / "secret.key"
DB_FILE = DATA_DIR / "app.db"
LOG_FILE = LOGS_DIR / "app.log"
BACKUP_DIR = DATA_DIR / "backups"


def ensure_dirs() -> None:
    for p in (DATA_DIR, LOGS_DIR, BACKUP_DIR):
        p.mkdir(parents=True, exist_ok=True)
