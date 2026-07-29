"""持仓卖出扫描：逐股三指标快照 + 15 类基线卖出信号 + 买入侧标签/参考价（`indicators/sell_signals`）。"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from core.config import get_ui_scan_parallel
from data.market_calendar import needs_intraday_ohlcv_refresh
from db.prd_cache import user_prefs_get
from db.user_data import portfolio_list_items, portfolio_scan_recent, portfolio_scan_save
from indicators.sell_signals import catalog_for_api, evaluate_sell_snapshot, sell_toggles_from_prefs
from screener.buy_signal_labels import buy_fields_from_snap
from screener.engine import scan_symbol_indicators

router = APIRouter(tags=["sell_scan"])
_log = logging.getLogger(__name__)


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _sell_toggle_meta(st: dict[str, bool] | None) -> dict[str, Any]:
    """供前端诊断：prefs 里是否把 15 类信号全部显式关掉（会导致紧迫度恒为 0、无信号）。"""
    cat_items = catalog_for_api().get("items") or []
    n_cat = len(cat_items)
    if st is None:
        return {
            "usingPrefsToggles": False,
            "catalogSignalCount": n_cat,
            "allSignalsExplicitlyOff": False,
            "hintZh": None,
        }
    true_ids = [k for k, v in st.items() if v is True]
    false_ids = [k for k, v in st.items() if v is False]
    all_off = bool(n_cat and len(st) >= n_cat and not true_ids and len(false_ids) >= n_cat)
    hint: str | None = None
    if all_off:
        hint = (
            "设置里 15 类卖出信号已全部关闭，卖出扫描会显示紧迫度 0 且无信号。"
            "请到「设置」勾选至少一类信号后点保存，或从 prefs 中删除 sellSignalToggles 字段。"
        )
    return {
        "usingPrefsToggles": True,
        "catalogSignalCount": n_cat,
        "prefsKeyCount": len(st),
        "enabledTrueKeys": len(true_ids),
        "disabledFalseKeys": len(false_ids),
        "allSignalsExplicitlyOff": all_off,
        "hintZh": hint,
    }


class SellScanRequest(BaseModel):
    """可选：仅扫描指定代码（添加持仓后单股刷新，避免全量 sell_scan 阻塞）。"""

    symbols: list[str] | None = Field(default=None, examples=[["AAPL"]])


@router.post("/sell_scan")
async def sell_scan(body: SellScanRequest | None = None):
    items = await asyncio.to_thread(portfolio_list_items)
    if body and body.symbols:
        want = {str(s).strip().upper() for s in body.symbols if str(s).strip()}
        if want:
            items = [
                it
                for it in items
                if str(it.get("symbol", "")).strip().upper() in want
            ]
    prefs = await asyncio.to_thread(user_prefs_get)
    st = sell_toggles_from_prefs(prefs)
    run_id = str(uuid.uuid4())
    run_at = _utc_now()
    results: list[dict] = []
    parallel = get_ui_scan_parallel()
    sem = asyncio.Semaphore(parallel)

    async def _one(it: dict) -> dict:
        sym = str(it.get("symbol", "")).strip().upper()
        pid = it.get("id")
        if not sym:
            row: dict = {
                "symbol": sym,
                "portfolioId": pid,
                "ok": False,
                "error": "empty symbol",
                "signals": [],
                "urgency_score": 0,
            }
            row.update(buy_fields_from_snap({"ok": False}))
            return row
        async with sem:
            intraday = needs_intraday_ohlcv_refresh()
            snap = await asyncio.to_thread(
                scan_symbol_indicators,
                sym,
                sell_signal_toggles=st,
                include_price_zones=True,
                use_live_price=False,
                ohlcv_purpose="chart",
                ohlcv_strict_freshness=intraday,
            )
        row = {
            "symbol": sym,
            "portfolioId": pid,
            "ok": bool(snap.get("ok")),
            "error": snap.get("error"),
        }
        if snap.get("ok"):
            scores = snap.get("scores") or {}
            sell_out = evaluate_sell_snapshot(scores, st)
            row["scores"] = scores
            row["signals"] = sell_out["signals"]
            row["signal_ids"] = [s["id"] for s in sell_out["signals"]]
            row["urgency_score"] = sell_out["urgency_score"]
            row["sellCatalogVersion"] = sell_out.get("catalogVersion")
            row["triSellHit"] = bool(snap.get("triSellHit"))
            row["sellHit"] = bool(snap.get("sellHit"))
            row["clearHit"] = bool(snap.get("clearHit"))
            row["backtestSellHit"] = bool(snap.get("backtestSellHit"))
            row["backtestSellHits"] = list(snap.get("backtestSellHits") or [])
            row["backtestSellHitsZh"] = list(snap.get("backtestSellHitsZh") or [])
            row["jueceCrossLabels"] = list(snap.get("jueceCrossLabels") or [])
            row["midRedDetachUpperHit"] = bool(snap.get("midRedDetachUpperHit"))
            row["midRedDetachConsecutiveDays"] = int(snap.get("midRedDetachConsecutiveDays") or 0)
            row.update(buy_fields_from_snap(snap))
        else:
            row["signals"] = []
            row["urgency_score"] = 0
            row.update(buy_fields_from_snap(snap))
        return row

    results = list(await asyncio.gather(*(_one(it) for it in items)))

    try:
        await asyncio.to_thread(portfolio_scan_save, run_id, run_at, results)
    except Exception as e:
        _log.exception("portfolio_scan_save")
        raise HTTPException(status_code=500, detail=str(e)) from e

    return {
        "run_id": run_id,
        "run_at": run_at,
        "results": results,
        "parallel": parallel,
        "sellSignalToggleMeta": _sell_toggle_meta(st),
        "placeholder": False,
    }


@router.get("/sell_scan/history")
async def sell_scan_history(limit: int = Query(10, ge=1, le=50)):
    items = await asyncio.to_thread(portfolio_scan_recent, limit)
    return {"items": items, "placeholder": False}


@router.get("/sell_scan/catalog")
async def sell_signal_catalog():
    """15 类卖出信号清单（基线版），供设置页开关与文案对齐。"""
    return catalog_for_api()
