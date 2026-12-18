"""映射管理 API：群映射 / 用户映射 / 候选确认 / CSV 导入导出 / 扫描。"""
from __future__ import annotations

import csv
import io
import time
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import Response

from ..logging_setup import emit
from ..runtime import get_runtime
from ..util import clamp_text, safe_int
from .deps import require_auth

router = APIRouter(prefix="/api", tags=["mappings"])


# ------------------------------------------------------------------ 群映射
@router.get("/groups")
async def list_groups(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=500),
    q: str = "",
    status: str = "",
    sort: str = "updated_at",
    order: str = "desc",
    sid: str = Depends(require_auth),
):
    rt = get_runtime()
    total, items = rt.bridge.mapping.list_groups(page, page_size, q, status, sort, order)
    return {"total": total, "items": items, "page": page, "page_size": page_size}


@router.post("/groups/bind")
async def bind_group(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    openid = str(body.get("group_openid") or "").strip()
    gid = safe_int(body.get("group_id"))
    if not openid:
        raise HTTPException(400, "缺少 group_openid")
    if gid is None or gid <= 0:
        raise HTTPException(400, "真实群号必须为正整数")
    # 真实群号最多 10 位（≤ 9999999999）；虚拟号段为 11 位（20000000000+），不再用 2000000000 做限制
    if gid > 9999999999:
        raise HTTPException(400, "群号超出有效范围（最多 10 位数字）")
    try:
        res = rt.bridge.mapping.bind_group(
            openid, gid, source="manual", status="confirmed", confidence=1.0,
            group_name=(str(body.get("group_name")).strip() or None) if body.get("group_name") else None,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    rt.ws_hub.emit_from_thread({"type": "mappings_changed"})
    return {"ok": True, "item": res}


@router.post("/groups/unbind")
async def unbind_group(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    openid = str(body.get("group_openid") or "").strip()
    if not openid:
        raise HTTPException(400, "缺少 group_openid")
    res = rt.bridge.mapping.unbind_group(openid)
    if not res:
        raise HTTPException(404, "未找到该群映射")
    rt.ws_hub.emit_from_thread({"type": "mappings_changed"})
    return {"ok": True, "item": res}


# ------------------------------------------------------------------ 用户映射
@router.get("/users")
async def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=500),
    q: str = "",
    status: str = "",
    sort: str = "last_seen_at",
    order: str = "desc",
    sid: str = Depends(require_auth),
):
    rt = get_runtime()
    total, items = rt.bridge.mapping.list_users(page, page_size, q, status, sort, order)
    return {"total": total, "items": items, "page": page, "page_size": page_size}


@router.post("/users/bind")
async def bind_user(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    openid = str(body.get("openid") or "").strip()
    qq = safe_int(body.get("qq_id"))
    if not openid:
        raise HTTPException(400, "缺少 openid")
    if qq is None or qq <= 0:
        raise HTTPException(400, "真实 QQ 号必须为正整数")
    # 真实 QQ 号最多 10 位（例如 2345678901 这类 10 位号 > 2^31 是正常的，不能按旧虚拟号段 2000000000 拦截）
    if qq > 9999999999:
        raise HTTPException(400, "QQ 号超出有效范围（最多 10 位数字）")
    try:
        res = rt.bridge.mapping.bind_user(
            openid, qq, source="manual", status="confirmed", confidence=1.0,
            nickname=(str(body.get("nickname")).strip() or None) if body.get("nickname") else None,
            card=(str(body.get("card")).strip() or None) if body.get("card") else None,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    rt.ws_hub.emit_from_thread({"type": "mappings_changed"})
    return {"ok": True, "item": res}


@router.post("/users/unbind")
async def unbind_user(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    openid = str(body.get("openid") or "").strip()
    if not openid:
        raise HTTPException(400, "缺少 openid")
    res = rt.bridge.mapping.unbind_user(openid)
    if not res:
        raise HTTPException(404, "未找到该用户映射")
    rt.ws_hub.emit_from_thread({"type": "mappings_changed"})
    return {"ok": True, "item": res}


# ------------------------------------------------------------------ 候选
@router.get("/candidates")
async def list_candidates(kind: str = Query("group"), sid: str = Depends(require_auth)):
    rt = get_runtime()
    if kind not in ("group", "user"):
        raise HTTPException(400, "kind 必须为 group 或 user")
    return {"items": rt.bridge.mapping.list_candidates(kind)}


@router.post("/candidates/confirm")
async def confirm_candidate(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    kind = str(body.get("kind") or "group")
    row_id = safe_int(body.get("id"))
    if kind not in ("group", "user") or row_id is None:
        raise HTTPException(400, "参数错误：需要 kind 与 id")
    try:
        res = rt.bridge.mapping.confirm_candidate(kind, row_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if not res:
        raise HTTPException(404, "候选不存在或状态已变化")
    rt.ws_hub.emit_from_thread({"type": "mappings_changed"})
    return {"ok": True, "item": res}


@router.post("/candidates/reject")
async def reject_candidate(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    kind = str(body.get("kind") or "group")
    row_id = safe_int(body.get("id"))
    if kind not in ("group", "user") or row_id is None:
        raise HTTPException(400, "参数错误：需要 kind 与 id")
    res = rt.bridge.mapping.reject_candidate(kind, row_id)
    if not res:
        raise HTTPException(404, "候选不存在或状态已变化")
    rt.ws_hub.emit_from_thread({"type": "mappings_changed"})
    return {"ok": True, "item": res}


# ------------------------------------------------------------------ 批量操作
@router.post("/mappings/batch")
async def batch_action(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    kind = str(body.get("kind") or "group")
    action = str(body.get("action") or "")
    ids = body.get("ids") or []
    if kind not in ("group", "user") or action not in ("unbind", "confirm", "reject"):
        raise HTTPException(400, "参数错误")
    if not isinstance(ids, list) or not ids:
        raise HTTPException(400, "未选择任何项")
    mapping = rt.bridge.mapping
    done = 0
    failed = 0
    for raw_id in ids:
        row_id = safe_int(raw_id)
        if row_id is None:
            failed += 1
            continue
        try:
            if action == "unbind":
                if kind == "group":
                    gm = mapping.get_group_by_row(row_id)
                    res = mapping.unbind_group(gm["group_openid"]) if gm else None
                else:
                    um = mapping.get_user_by_row(row_id)
                    res = mapping.unbind_user(um["openid"]) if um else None
            else:
                res = mapping.confirm_candidate(kind, row_id) if action == "confirm" else mapping.reject_candidate(kind, row_id)
            if res:
                done += 1
            else:
                failed += 1
        except Exception:
            failed += 1
    rt.ws_hub.emit_from_thread({"type": "mappings_changed"})
    return {"ok": True, "done": done, "failed": failed}


# ------------------------------------------------------------------ CSV
@router.get("/mappings/export")
async def export_mappings(kind: str = Query("group"), status: str = "", sid: str = Depends(require_auth)):
    rt = get_runtime()
    mapping = rt.bridge.mapping
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["openid", "real_id", "type", "status", "source", "name", "confidence", "virtual_id", "updated_at"])
    if kind == "group":
        _, rows = mapping.list_groups(page=1, page_size=100000, status=status)
        for g in rows:
            writer.writerow([
                g["group_openid"], g.get("group_id") or "", "group", g.get("status", ""), g.get("source", ""),
                g.get("group_name", ""), g.get("confidence", 0), g.get("virtual_id") or "", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(g.get("updated_at") or 0)),
            ])
    else:
        _, rows = mapping.list_users(page=1, page_size=100000, status=status)
        for u in rows:
            writer.writerow([
                u["openid"], u.get("qq_id") or "", u.get("openid_type", "unknown"), u.get("status", ""), u.get("source", ""),
                u.get("card") or u.get("nickname") or "", u.get("confidence", 0), u.get("virtual_id") or "",
                time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(u.get("last_seen_at") or 0)),
            ])
    data = "\ufeff" + buf.getvalue()
    filename = f"qqbridge_{kind}_mappings.csv"
    return Response(content=data.encode("utf-8"), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.post("/mappings/import")
async def import_mappings(body: dict = Body(...), sid: str = Depends(require_auth)):
    rt = get_runtime()
    mapping = rt.bridge.mapping
    kind = str(body.get("kind") or "group")
    csv_text = str(body.get("csv") or "")
    if kind not in ("group", "user"):
        raise HTTPException(400, "kind 必须为 group 或 user")
    if not csv_text.strip():
        raise HTTPException(400, "CSV 内容为空")
    try:
        rows = list(csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff"))))
    except Exception as exc:
        raise HTTPException(400, f"CSV 解析失败：{exc}")
    total = 0
    success = 0
    errors: list[str] = []
    for idx, row in enumerate(rows, start=2):
        norm = {str(k).strip().lower(): (v or "").strip() for k, v in row.items() if k}
        openid = norm.get("openid") or norm.get("group_openid") or ""
        if not openid:
            continue
        total += 1
        real_id = safe_int(norm.get("real_id") or norm.get("group_id") or norm.get("qq_id"))
        status = (norm.get("status") or "confirmed").lower()
        source = (norm.get("source") or "manual").lower()
        name = norm.get("name") or norm.get("group_name") or norm.get("nickname") or ""
        if real_id is None or real_id <= 0:
            errors.append(f"第 {idx} 行：缺少有效 real_id")
            continue
        if real_id > 9999999999:
            errors.append(f"第 {idx} 行：real_id 超出有效范围（最多 10 位数字）")
            continue
        try:
            if kind == "group":
                mapping.bind_group(openid, real_id, source=source or "manual", status="confirmed" if status == "confirmed" else status, confidence=1.0 if status == "confirmed" else 0.5, group_name=name or None)
            else:
                mapping.bind_user(openid, real_id, source=source or "manual", status="confirmed" if status == "confirmed" else status, confidence=1.0 if status == "confirmed" else 0.5, nickname=name or None)
            success += 1
        except Exception as exc:
            errors.append(f"第 {idx} 行：{exc}")
    emit("mapping", f"CSV 导入（{kind}）：共 {total} 行，成功 {success}，失败 {len(errors)}", "INFO")
    rt.ws_hub.emit_from_thread({"type": "mappings_changed"})
    return {"ok": True, "total": total, "success": success, "errors": errors[:50]}


# ------------------------------------------------------------------ 扫描
@router.post("/mappings/scan")
async def scan_mappings(body: dict = Body(default={}), sid: str = Depends(require_auth)):
    rt = get_runtime()
    pull = bool((body or {}).get("pull", True))
    try:
        res = await rt.bridge.scan_mappings(pull=pull)
    except Exception as exc:
        raise HTTPException(500, f"扫描失败：{type(exc).__name__}: {exc}")
    match = res.get("match") or {}
    return {
        "ok": True,
        "pull": res.get("pull") or None,
        "pull_error": res.get("pull_error") or "",
        "groups_proposed": match.get("groups_proposed", 0),
        "users_proposed": match.get("users_proposed", 0),
        "groups": match.get("groups", []),
        "users": match.get("users", []),
    }


# ------------------------------------------------------------------ 一键自动配对所有人
@router.post("/mappings/auto_match")
async def auto_match_all(body: dict = Body(default={}), sid: str = Depends(require_auth)):
    """一键自动配对：拉取野机目录 → 按阈值自动配对（群 + 用户都自动确认）→ 把仍处于候选状态的也一并确认。

    注意：阈值由 matching.group_threshold / user_threshold 决定；低于阈值 0.7 倍的不会被提议。
    对好友不使用备注名（remark）参与评分。
    """
    rt = get_runtime()
    bridge = rt.bridge
    mapping = bridge.mapping
    pull = bool((body or {}).get("pull", True))
    pull_summary = None
    pull_error = ""
    if pull:
        if bridge.uplink.is_connected:
            try:
                pull_summary = await bridge.uplink.pull_directory()
            except Exception as exc:
                pull_error = f"{type(exc).__name__}: {exc}"
        else:
            pull_error = "OneBot 上联未连接，跳过拉取（仅使用本地已有的野机目录）"
    async with bridge._scan_lock:
        scan_res = await bridge.matcher.scan(auto_confirm_group=True, auto_confirm_user=True)
    confirmed_g = 0
    confirmed_u = 0
    failed = 0
    for c in mapping.list_candidates("group"):
        try:
            if mapping.confirm_candidate("group", c["id"]):
                confirmed_g += 1
            else:
                failed += 1
        except Exception:
            failed += 1
    for c in mapping.list_candidates("user"):
        try:
            if mapping.confirm_candidate("user", c["id"]):
                confirmed_u += 1
            else:
                failed += 1
        except Exception:
            failed += 1
    try:
        rt.ws_hub.emit_from_thread({"type": "mappings_changed"})
    except Exception:
        pass
    emit(
        "mapping",
        f"一键自动配对完成：自动确认群 {scan_res.get('groups_proposed', 0) + confirmed_g} 个、用户 {scan_res.get('users_proposed', 0) + confirmed_u} 个"
        + (f"（{failed} 个冲突/失败）" if failed else ""),
        "INFO",
    )
    return {
        "ok": True,
        "pull": pull_summary,
        "pull_error": pull_error,
        "groups_proposed": scan_res.get("groups_proposed", 0),
        "users_proposed": scan_res.get("users_proposed", 0),
        "groups_confirmed": confirmed_g,
        "users_confirmed": confirmed_u,
        "failed": failed,
    }
