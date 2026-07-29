"""信号追踪器 API。"""

from __future__ import annotations

import asyncio
import logging
import math
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from data.tracker_snapshot import (
    enrich_tracker_row,
    fill_pending_buy_entry,
    forward_prices_from_scan,
    indicator_snapshot_on_date,
    resolve_buy_date_and_price,
)
from data.tracker_stats import compute_tracker_summary
from db.signal_tracker_store import (
    default_quick_tags,
    tracker_create,
    tracker_delete,
    tracker_find_duplicate,
    tracker_find_pending_duplicate,
    tracker_get,
    tracker_list,
    tracker_update,
)

_log = logging.getLogger(__name__)
router = APIRouter(prefix="/tracker", tags=["tracker"])


class TrackerCreateBody(BaseModel):
    symbol: str
    scan_date: str | None = None
    buy_date: str | None = None
    buy_price: float | None = None
    use_next_open: bool = False
    comment: str | None = None
    quick_tags: list[str] = Field(default_factory=list)
    followup_note: str | None = None
    scan_close_price: float | None = None
    diff_value: float | None = None
    juece_value: float | None = None
    sat_value: float | None = None
    triggered_signals: list[str] = Field(default_factory=list)
    chart_tags: list[str] = Field(default_factory=list)
    auto_snapshot: bool = True


class TrackerManualBody(BaseModel):
    symbol: str
    scan_date: str
    buy_date: str | None = None
    buy_price: float | None = Field(default=None, gt=0)
    comment: str | None = None
    quick_tags: list[str] = Field(default_factory=list)


class TrackerPatchBody(BaseModel):
    scan_date: str | None = None
    buy_price: float | None = None
    buy_date: str | None = None
    comment: str | None = None
    quick_tags: list[str] | None = None
    followup_note: str | None = None
    sell_date: str | None = None
    sell_price: float | None = None


def _apply_forward_prices(data: dict[str, Any]) -> dict[str, Any]:
    fwd = forward_prices_from_scan(
        str(data["symbol"]),
        str(data["scan_date"]),
        data.get("buy_price"),
        buy_date=str(data.get("buy_date") or "")[:10] or None,
    )
    data.update(fwd)
    return data


@router.get("/symbols")
async def tracker_symbols_route() -> dict[str, Any]:
    rows = await asyncio.to_thread(tracker_list)
    syms = sorted({str(r.get("symbol") or "").upper() for r in rows if r.get("symbol")})
    return {"symbols": syms}


@router.get("/")
async def tracker_list_route(period: str = "1w", enrich: bool = False) -> dict[str, Any]:
    rows = await asyncio.to_thread(tracker_list)
    enriched: list[dict[str, Any]] = []
    if enrich:
        for r in rows:
            try:
                e = await asyncio.to_thread(enrich_tracker_row, r)
                patch = _enrich_patch_from_row(e)
                if patch:
                    await asyncio.to_thread(tracker_update, int(r["id"]), patch)
                enriched.append(e)
            except Exception:
                enriched.append(r)
    else:
        enriched = list(rows)
    summary = compute_tracker_summary(enriched, period=period)
    return {
        "items": enriched,
        "summary": summary,
        "quickTags": default_quick_tags(),
    }


def _apply_user_buy_fields(
    data: dict[str, Any],
    sym: str,
    signal_day: str,
    *,
    buy_date: str | None,
    buy_price: float | None,
) -> None:
    """仅当用户显式提供买入日/价时解析；否则保持待填（周末研究上一交易日信号等）。"""
    has_price = buy_price is not None
    has_date = bool(buy_date)
    if not has_price and not has_date:
        data["buy_price"] = None
        data["buy_price_filled"] = 0
        return
    resolved_buy_date, resolved_buy_price = resolve_buy_date_and_price(
        sym,
        signal_day,
        buy_date=buy_date,
        buy_price=buy_price,
    )
    if (
        resolved_buy_price is not None
        and math.isfinite(float(resolved_buy_price))
        and float(resolved_buy_price) > 0
    ):
        data["buy_price"] = float(resolved_buy_price)
        data["buy_price_filled"] = 1
        if resolved_buy_date:
            data["buy_date"] = resolved_buy_date
    elif has_price:
        raise HTTPException(
            status_code=400,
            detail="无法解析所填买入价，请检查是否为有效正数",
        )
    elif has_date:
        data["buy_date"] = buy_date
        data["buy_price"] = None
        data["buy_price_filled"] = 0
    else:
        data["buy_price"] = None
        data["buy_price_filled"] = 0


def _enrich_patch_from_row(enriched: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "buy_date",
        "buy_price",
        "buy_price_filled",
        "forward_note",
    )
    patch = {k: enriched[k] for k in keys if k in enriched}
    patch.update({k: enriched[k] for k in enriched if k.startswith(("price_", "return_"))})
    return patch


@router.post("/")
async def tracker_create_route(body: TrackerCreateBody) -> dict[str, Any]:
    sym = body.symbol.strip().upper()
    scan_date = (body.scan_date or "").strip()[:10]
    if scan_date.startswith("1970"):
        scan_date = ""
    buy_date = (body.buy_date or "").strip()[:10] or None
    if buy_date and buy_date.startswith("1970"):
        buy_date = None
    buy_price = body.buy_price
    data: dict[str, Any] = {
        "symbol": sym,
        "comment": body.comment,
        "quick_tags": body.quick_tags,
        "chart_tags": body.chart_tags,
        "followup_note": body.followup_note,
        "triggered_signals": body.triggered_signals,
    }
    if body.auto_snapshot or not scan_date:
        snap = await asyncio.to_thread(indicator_snapshot_on_date, sym, scan_date or "")
        if not snap.get("ok"):
            raise HTTPException(status_code=400, detail=snap.get("error") or "snapshot failed")
        data.update(
            {
                "scan_date": snap["scan_date"],
                "scan_close_price": body.scan_close_price or snap.get("scan_close_price"),
                "diff_value": body.diff_value if body.diff_value is not None else snap.get("diff_value"),
                "juece_value": body.juece_value if body.juece_value is not None else snap.get("juece_value"),
                "sat_value": body.sat_value if body.sat_value is not None else snap.get("sat_value"),
                "triggered_signals": snap.get("triggered_signals") or [],
            }
        )
    else:
        data["scan_date"] = scan_date
        data["scan_close_price"] = body.scan_close_price
        data["diff_value"] = body.diff_value
        data["juece_value"] = body.juece_value
        data["sat_value"] = body.sat_value
    signal_day = str(data.get("scan_date") or "")[:10]
    _apply_user_buy_fields(
        data,
        sym,
        signal_day,
        buy_date=buy_date,
        buy_price=buy_price,
    )
    dup = await asyncio.to_thread(tracker_find_pending_duplicate, sym, signal_day)
    if dup and not data.get("buy_price_filled"):
        raise HTTPException(
            status_code=409,
            detail=f"重复添加：{sym} 信号日 {signal_day} 已有待填买入价的记录（id={dup['id']}）",
        )
    try:
        row = await asyncio.to_thread(tracker_create, data)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    asyncio.create_task(_enrich_tracker_row_bg(int(row["id"]), row))
    return row


@router.post("/manual")
async def tracker_manual_route(body: TrackerManualBody) -> dict[str, Any]:
    sym = body.symbol.strip().upper()
    signal_day = body.scan_date.strip()[:10]
    if not signal_day or len(signal_day) < 10 or signal_day.startswith("1970"):
        raise HTTPException(status_code=400, detail="请填写有效的信号日（YYYY-MM-DD）")
    buy_day = (body.buy_date or "").strip()[:10] or None
    if buy_day and buy_day.startswith("1970"):
        buy_day = None
    dup = await asyncio.to_thread(tracker_find_pending_duplicate, sym, signal_day)
    if dup and body.buy_price is None:
        raise HTTPException(
            status_code=409,
            detail=f"重复添加：{sym} 信号日 {signal_day} 已有待填买入价的记录（id={dup['id']}）",
        )
    if body.buy_price is not None:
        dup2 = await asyncio.to_thread(
            tracker_find_duplicate,
            sym,
            signal_day,
            float(body.buy_price),
            buy_date=buy_day,
        )
        if dup2:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"重复添加：{sym} 信号日 {signal_day}"
                    f"{f'、买入日 {buy_day}' if buy_day else ''}"
                    f"、买入价 {float(body.buy_price):.4f} 已在列表中（id={dup2['id']}）"
                ),
            )
    try:
        snap = await asyncio.to_thread(indicator_snapshot_on_date, sym, signal_day)
    except Exception as e:
        _log.warning("tracker manual snapshot %s %s: %s", sym, signal_day, e)
        snap = {"ok": False, "error": str(e)}
    data: dict[str, Any] = {
        "symbol": sym,
        "scan_date": signal_day,
        "comment": body.comment,
        "quick_tags": body.quick_tags,
    }
    _apply_user_buy_fields(
        data,
        sym,
        signal_day,
        buy_date=buy_day,
        buy_price=body.buy_price,
    )
    if snap.get("ok"):
        data.update(
            {
                "scan_close_price": snap.get("scan_close_price"),
                "diff_value": snap.get("diff_value"),
                "juece_value": snap.get("juece_value"),
                "sat_value": snap.get("sat_value"),
                "triggered_signals": snap.get("triggered_signals") or [],
            }
        )
    else:
        data["triggered_signals"] = []
        if body.comment:
            data["comment"] = body.comment
        else:
            data["comment"] = f"手动添加（三指标快照：{snap.get('error') or '暂无数据'}）"
    try:
        row = await asyncio.to_thread(tracker_create, data)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    asyncio.create_task(_enrich_tracker_row_bg(int(row["id"]), row))
    return row


def _refresh_row_signals(row: dict[str, Any]) -> dict[str, Any] | None:
    sym = str(row.get("symbol") or "").upper()
    scan_date = str(row.get("scan_date") or "")[:10]
    if not sym or not scan_date:
        return None
    snap = indicator_snapshot_on_date(sym, scan_date)
    if not snap.get("ok"):
        return None
    patch: dict[str, Any] = {
        "scan_close_price": snap.get("scan_close_price"),
        "diff_value": snap.get("diff_value"),
        "juece_value": snap.get("juece_value"),
        "sat_value": snap.get("sat_value"),
        "triggered_signals": snap.get("triggered_signals") or [],
    }
    merged = {**row, **patch}
    pending = fill_pending_buy_entry(merged)
    if pending:
        patch.update(pending)
    return patch


@router.post("/snapshot")
async def tracker_snapshot_route(symbol: str, scan_date: str | None = None) -> dict[str, Any]:
    snap = await asyncio.to_thread(indicator_snapshot_on_date, symbol, scan_date or "")
    if not snap.get("ok"):
        raise HTTPException(status_code=400, detail=snap.get("error") or "snapshot failed")
    return snap


@router.post("/refresh-signals")
async def tracker_refresh_signals_route() -> dict[str, Any]:
    """按各条记录的扫描日，从本地 OHLCV 重算 Juece 穿越与三指标快照。"""
    rows = await asyncio.to_thread(tracker_list)
    updated = 0
    skipped = 0
    for r in rows:
        row_id = int(r["id"])
        patch = await asyncio.to_thread(_refresh_row_signals, r)
        if not patch:
            skipped += 1
            continue
        await asyncio.to_thread(tracker_update, row_id, patch)
        updated += 1
    return {"ok": True, "total": len(rows), "updated": updated, "skipped": skipped}


async def _enrich_tracker_row_bg(row_id: int, row: dict[str, Any]) -> None:
    """后台刷新涨跌字段，避免 PATCH/POST 阻塞前端。"""
    try:
        enriched = await asyncio.to_thread(enrich_tracker_row, row)
        patch = _enrich_patch_from_row(enriched)
        if patch:
            await asyncio.to_thread(tracker_update, row_id, patch)
    except Exception:
        _log.warning("tracker enrich background failed id=%s", row_id, exc_info=True)


@router.patch("/{row_id}")
async def tracker_patch_route(row_id: int, body: TrackerPatchBody) -> dict[str, Any]:
    patch = body.model_dump(exclude_unset=True)
    if body.buy_price is not None:
        patch["buy_price_filled"] = 1
    elif body.buy_price is None and "buy_price" in patch:
        patch["buy_price_filled"] = 0
    try:
        row = await asyncio.to_thread(tracker_update, row_id, patch)
    except KeyError as e:
        raise HTTPException(status_code=404, detail="not found") from e
    if body.buy_price is not None or body.buy_date is not None or body.scan_date is not None:
        asyncio.create_task(_enrich_tracker_row_bg(row_id, row))
    return row


@router.post("/{row_id}/refresh-signals")
async def tracker_refresh_one_signals_route(row_id: int) -> dict[str, Any]:
    try:
        row = await asyncio.to_thread(tracker_get, row_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail="not found") from e
    patch = await asyncio.to_thread(_refresh_row_signals, row)
    if not patch:
        raise HTTPException(status_code=400, detail="无法根据扫描日重算信号（缺 OHLCV 或日期无效）")
    return await asyncio.to_thread(tracker_update, row_id, patch)


@router.delete("/{row_id}")
async def tracker_delete_route(row_id: int) -> dict[str, Any]:
    ok = await asyncio.to_thread(tracker_delete, row_id)
    if not ok:
        raise HTTPException(status_code=404, detail="not found")
    return {"ok": True}
