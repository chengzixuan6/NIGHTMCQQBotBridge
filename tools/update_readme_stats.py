#!/usr/bin/env python3
"""更新 README.md 里的「统计数据」区块：Release 各资产下载次数 + 仓库访问量/独立访问者/克隆数。

数据来自 GitHub API（releases、traffic/views、traffic/clones）。
在 GitHub Actions 里由 .github/workflows/readme-stats.yml 每天自动运行；
也可本地运行：设置环境变量 GH_TOKEN 后执行 python tools/update_readme_stats.py

注意：GitHub 的 traffic 接口只保留最近 14 天数据，脚本会把每天的数字累加到 stats/traffic.json，
用来计算「累计访问量」。首次运行之前的历史访问量无法补回。
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
STATS_FILE = ROOT / "stats" / "traffic.json"
REPO = os.environ.get("GITHUB_REPOSITORY", "chengzixuan6/NIGHTMCQQBotBridge")
TOKEN = os.environ.get("STATS_TOKEN") or os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
START_MARK = "<!-- STATS:START -->"
END_MARK = "<!-- STATS:END -->"


def api(path: str):
    """GET /repos/{repo}/{path}；失败返回 None（不中断脚本）。"""
    if not TOKEN:
        print("GH_TOKEN / GITHUB_TOKEN 未设置，无法请求 GitHub API", file=sys.stderr)
        return None
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/{path}",
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "readme-stats",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print(f"API {path} -> HTTP {e.code}", file=sys.stderr)
        return None
    except Exception as e:  # noqa: BLE001
        print(f"API {path} -> {type(e).__name__}: {e}", file=sys.stderr)
        return None


def load_history() -> dict:
    if STATS_FILE.exists():
        try:
            d = json.loads(STATS_FILE.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("days"), dict):
                return d
        except Exception:
            pass
    return {"days": {}}


def merge_traffic(history: dict, views, clones) -> None:
    days = history.setdefault("days", {})

    def add(kind: str, payload) -> None:
        if not isinstance(payload, dict):
            return
        for item in payload.get(kind) or []:
            ts = str(item.get("timestamp") or "")[:10]
            if not ts:
                continue
            day = days.setdefault(ts, {})
            try:
                day[kind] = int(item.get("count") or 0)
            except (TypeError, ValueError):
                pass
            try:
                day[kind + "_uniques"] = int(item.get("uniques") or 0)
            except (TypeError, ValueError):
                pass

    add("views", views)
    add("clones", clones)


def fmt_num(v) -> str:
    try:
        return f"{int(v):,}"
    except (TypeError, ValueError):
        return str(v)


def build_block(releases, views, clones, history: dict) -> str:
    now = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    lines: list[str] = []
    lines.append(START_MARK)
    lines.append(f"*自动更新于 {now}，数据来自 GitHub API（Release 资产下载次数、仓库访问流量，流量只保留最近 14 天）。*")
    lines.append("")

    total_downloads = 0
    release_rows: list[str] = []
    asset_rows: list[str] = []
    rels = releases if isinstance(releases, list) else []
    for rel in rels:
        tag = rel.get("tag_name") or ""
        assets = [a for a in (rel.get("assets") or []) if not str(a.get("name", "")).endswith(".sha256")]
        rel_total = 0
        for a in assets:
            try:
                n = int(a.get("download_count") or 0)
            except (TypeError, ValueError):
                n = 0
            rel_total += n
            asset_rows.append(f"| {tag} | `{a.get('name', '')}` | {fmt_num(n)} |")
        total_downloads += rel_total
        release_rows.append(f"| {tag} | {len(assets)} | {fmt_num(rel_total)} |")

    views_count = views.get("count") if isinstance(views, dict) else None
    views_uniques = views.get("uniques") if isinstance(views, dict) else None
    clones_count = clones.get("count") if isinstance(clones, dict) else None
    clones_uniques = clones.get("uniques") if isinstance(clones, dict) else None

    days = history.get("days") or {}
    all_views = sum(int((d or {}).get("views") or 0) for d in days.values())
    since = min(days.keys()) if days else ""

    lines.append("| 指标 | 数值 |")
    lines.append("|---|---:|")
    lines.append(f"| Release 资产下载合计 | {fmt_num(total_downloads)} |")
    lines.append(f"| 最近 14 天仓库访问量 | {fmt_num(views_count) if views_count is not None else '暂不可用'} |")
    lines.append(f"| 最近 14 天独立访问者 | {fmt_num(views_uniques) if views_uniques is not None else '暂不可用'} |")
    lines.append(f"| 最近 14 天克隆次数 | {fmt_num(clones_count) if clones_count is not None else '暂不可用'} |")
    lines.append(f"| 最近 14 天独立克隆者 | {fmt_num(clones_uniques) if clones_uniques is not None else '暂不可用'} |")
    lines.append(f"| 累计访问量（自 {since} 起记录） | {fmt_num(all_views)} |")
    lines.append("")
    if release_rows:
        lines.append("| Release | 资产数 | 下载次数 |")
        lines.append("|---|---:|---:|")
        lines.extend(release_rows)
        lines.append("")
    if asset_rows:
        lines.append("| Release | 资产 | 下载次数 |")
        lines.append("|---|---|---:|")
        lines.extend(asset_rows)
        lines.append("")
    if not rels:
        lines.append("（暂时读不到 Release 数据）")
        lines.append("")
    lines.append(END_MARK)
    return "\n".join(lines)


def main() -> int:
    text = README.read_text(encoding="utf-8")
    history = load_history()
    releases = api("releases?per_page=100")
    views = api("traffic/views")
    clones = api("traffic/clones")
    merge_traffic(history, views, clones)
    history["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    STATS_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATS_FILE.write_text(json.dumps(history, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    block = build_block(releases, views, clones, history)
    if START_MARK in text and END_MARK in text:
        new_text = re.sub(re.escape(START_MARK) + r".*?" + re.escape(END_MARK), lambda _m: block, text, count=1, flags=re.S)
    else:
        print("README 中找不到 STATS 标记，未修改", file=sys.stderr)
        return 1
    if new_text != text:
        README.write_text(new_text, encoding="utf-8")
        print("README stats block updated")
    else:
        print("README stats block unchanged")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
