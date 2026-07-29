"""个股行情与指标 API；OHLCV：Yahoo（yfinance）+ 可选 Stooq 美股日线备用 + SQLite TTL 缓存。"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from core.config import (
    decision_juece_a_span,
    get_ohlcv_cache_ttl_seconds,
    get_scan_ohlcv_period,
    get_yfinance_proxy_url,
    ohlcv_stooq_fallback_enabled,
)
from data.ohlcv import normalize_interval_range
from data.symbol_validate import strip_symbol_junk
from db.ohlcv_miss_cache import clear_ohlcv_miss
from screener.engine import _load_scan_ohlcv
from db.prd_cache import user_prefs_get
from indicators.api_time import is_intraday_interval
from indicators.decision_curve import DecisionCurveParams, decision_curve_meta, decision_curve_rows_for_api
from indicators.mid_direction import candles_to_ohlcv_df, mid_direction_meta, mid_direction_rows_for_api
from data.fundamentals_fetch import fundamentals_snapshot
from data.dividends_fetch import fetch_dividend_dates
from indicators.price_zones import compute_price_zones_snapshot, flatten_price_zones_snapshot
from indicators.saturation import saturation_meta, saturation_rows_for_api
from indicators.sell_signals import evaluate_sell_snapshot, sell_toggles_from_prefs

router = APIRouter(prefix="/stock", tags=["stock"])
_log = logging.getLogger(__name__)


def _ohlcv_not_found_detail() -> dict[str, Any]:
    return {
        "message": "no OHLCV rows: Yahoo empty and Stooq failed",
        "proxyConfigured": get_yfinance_proxy_url() is not None,
        "hint": (
            "Yahoo often returns HTML (JSON error 'Expecting value') even when proxy is set: "
            "install yfinance 0.2.x and curl_cffi (do not run bare 'pip install -U yfinance' — it pulls 1.x "
            "which breaks this app). Example: pip install -U \"yfinance>=0.2.65,<1\" \"curl_cffi>=0.7\". "
            "Try VPN TUN/global mode if HTTP-only proxy fails, or set OHLCV_STOOQ_DIRECT=1 for Stooq-only "
            "direct fetch. Restart uvicorn after pip. See /api/debug/proxy."
        ),
        "hintZh": (
            "类股代码（如 **BRK.B**）后端会按 Yahoo 规则自动转为 **BRK-B** 再请求 yfinance（与导出脚本同源）。"
            "若仍无数据，多为代理/网络或依赖版本问题。代理已配置但 Yahoo 仍可能返回非 JSON（控制台 JSON 解析错误）：请在本机执行 "
            "`python -m pip install -U \"yfinance>=0.2.65,<1\" \"curl_cffi>=0.7\"` 后重启 uvicorn（勿单独 "
            "`pip install -U yfinance`，会装上 1.x 且与本项目用法不兼容）；若仅 HTTP 代理无法访问 Yahoo，"
            "可改用 VPN 全局(TUN)模式；若 Stooq 走代理失败、直连可通，可在 backend/.env 设 OHLCV_STOOQ_DIRECT=1。"
        ),
        "pipUpgrade": 'python -m pip install -U "yfinance>=0.2.65,<1" "curl_cffi>=0.7"',
    }


async def _load_ohlcv_rows(
    sym: str,
    interval: str,
    period: str,
    *,
    refresh: bool = False,
) -> tuple[list[dict[str, Any]], str, bool]:
    """
    Load OHLCV candles (cache-first). Returns (candles, provider, from_cache).
    On empty market data raises 404; on transport errors raises 502.
    """
    ttl = get_ohlcv_cache_ttl_seconds()
    if refresh:
        await asyncio.to_thread(clear_ohlcv_miss, sym, interval, period)
    try:
        safe, provider = await asyncio.to_thread(
            _load_scan_ohlcv,
            sym,
            interval,
            period,
            cache_ttl_seconds=ttl,
            purpose="chart",
            strict_freshness=refresh,
        )
    except HTTPException:
        raise
    except Exception as e:
        _log.exception("OHLCV fetch failed for %s", sym)
        raise HTTPException(status_code=502, detail=f"market data error: {e!s}") from e

    if not safe:
        raise HTTPException(status_code=404, detail=_ohlcv_not_found_detail())

    from_cache = provider in ("cache", "merge") or str(provider).endswith("merge")
    return safe, provider, from_cache


@router.get("/{symbol}/data")
async def stock_data(
    symbol: str,
    interval: str = "1d",
    range_alias: str = Query("1y", alias="range", description="如 1y、6mo、max"),
    refresh: bool = Query(False, description="跳过新鲜度判断，强制合并拉取最新 K 线"),
):
    sym = strip_symbol_junk(symbol)
    if not sym:
        raise HTTPException(status_code=400, detail="empty symbol")
    interval, period = normalize_interval_range(interval, range_alias)

    candles, provider, from_cache = await _load_ohlcv_rows(sym, interval, period, refresh=refresh)

    return {
        "symbol": sym,
        "interval": interval,
        "range": period,
        "candles": candles,
        "cached": from_cache,
        "placeholder": False,
        "provider": provider,
    }


@router.get("/{symbol}/dividends")
async def stock_dividends(
    symbol: str,
    refresh: bool = Query(False, description="跳过缓存重新拉取 Yahoo"),
):
    sym = strip_symbol_junk(symbol)
    if not sym:
        raise HTTPException(status_code=400, detail="empty symbol")
    payload = await asyncio.to_thread(fetch_dividend_dates, sym, force_refresh=refresh)
    return payload


def _compute_indicators_payload(
    candles: list[dict[str, Any]],
    *,
    interval: str = "1d",
    symbol: str = "",
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    df = candles_to_ohlcv_df(candles)
    dp = DecisionCurveParams(juece_a_span=decision_juece_a_span())
    intraday = is_intraday_interval(interval)
    if df.empty:
        empty_mid = {"meta": mid_direction_meta(), "series": []}
        empty_sat = {"meta": saturation_meta(), "series": []}
        empty_dec = {"meta": decision_curve_meta(dp), "series": []}
        empty_pz = {"meta": {"algorithm": "none"}, "daily": None}
        return empty_mid, empty_sat, empty_dec, empty_pz
    mid_payload = {
        "meta": mid_direction_meta(),
        "series": mid_direction_rows_for_api(df, intraday=intraday),
    }
    sat_payload = {
        "meta": saturation_meta(),
        "series": saturation_rows_for_api(df, intraday=intraday),
    }
    dec_payload = {
        "meta": decision_curve_meta(dp),
        "series": decision_curve_rows_for_api(df, params=dp, intraday=intraday),
    }
    sym_u = symbol.strip().upper()
    bar_close = float(df["close"].iloc[-1]) if len(df) else None
    current = bar_close
    pz = compute_price_zones_snapshot(df, current_price=current)
    if sym_u:
        cur = float((pz.get("daily") or {}).get("currentPrice") or bar_close or 0)
        flat = flatten_price_zones_snapshot(pz, cur)
        try:
            fund = fundamentals_snapshot(
                sym_u,
                current_price=cur if cur > 0 else None,
                allow_network=False,
            )
            # 仅用缓存中的数值字段；文案由 /fundamentals 异步刷新，避免过期 PE 锁定
            if fund.get("pe") is not None:
                flat["pe"] = fund["pe"]
            if fund.get("pb") is not None:
                flat["pb"] = fund["pb"]
        except Exception:
            pass
        if isinstance(pz, dict):
            pz = {**pz, "flat": flat}
    return mid_payload, sat_payload, dec_payload, pz


def _snapshot_scores_for_sell(
    candles: list[dict[str, Any]],
    mid_payload: dict[str, Any],
    sat_payload: dict[str, Any],
    dec_payload: dict[str, Any],
) -> dict[str, Any]:
    """末根 K + 三指标序列末根，对齐 `screener.engine` 的 scores 形状。"""
    ms = mid_payload.get("series") or []
    ss = sat_payload.get("series") or []
    ds = dec_payload.get("series") or []
    if not ms or not ss or not ds or not candles:
        return {}
    last_c = candles[-1]
    cr = last_c.get("close")
    if cr is None:
        cr = last_c.get("Close")
    close_v: float | None = None
    if cr is not None:
        try:
            close_v = float(cr)
        except (TypeError, ValueError):
            close_v = None
    ml, sl, dl = ms[-1], ss[-1], ds[-1]
    p_raw = dl.get("p")
    p_int: int | None
    if p_raw is None:
        p_int = None
    else:
        try:
            p_int = int(float(p_raw))
        except (TypeError, ValueError):
            p_int = None
    return {
        "trend": str(ml.get("trend") or "flat"),
        "sat": sl.get("sat"),
        "satSignal": str(sl.get("satSignal") or "no_volume"),
        "p": p_int,
        "juece": dl.get("juece"),
        "jueceA": dl.get("jueceA"),
        "close": close_v,
        "diff": ml.get("diff"),
        "mb": ml.get("mb"),
        "upper": ml.get("upper"),
        "lower": ml.get("lower"),
    }


@router.get("/{symbol}/indicators")
async def stock_indicators(
    symbol: str,
    interval: str = "1d",
    range_alias: str = Query("1y", alias="range", description="与 /data 一致；指标当前按日线序列计算"),
    refresh: bool = Query(False, description="跳过新鲜度判断，强制合并拉取最新 K 线"),
):
    sym = strip_symbol_junk(symbol)
    if not sym:
        raise HTTPException(status_code=400, detail="empty symbol")
    interval, period = normalize_interval_range(interval, range_alias)

    candles, provider, from_cache = await _load_ohlcv_rows(sym, interval, period, refresh=refresh)

    try:
        mid_payload, sat_payload, dec_payload, price_zones = await asyncio.to_thread(
            _compute_indicators_payload, candles, interval=interval, symbol=sym
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        _log.exception("indicators failed for %s", sym)
        raise HTTPException(status_code=500, detail=f"indicator error: {e!s}") from e

    mid_payload["provider"] = provider

    snap = _snapshot_scores_for_sell(candles, mid_payload, sat_payload, dec_payload)
    prefs = await asyncio.to_thread(user_prefs_get)
    st = sell_toggles_from_prefs(prefs)
    sell_out = evaluate_sell_snapshot(snap, st) if snap else {"signals": [], "urgency_score": 0, "catalogVersion": None}

    return {
        "symbol": sym,
        "interval": interval,
        "range": period,
        "provider": provider,
        "midDirection": mid_payload,
        "saturation": sat_payload,
        "decisionCurve": dec_payload,
        "priceZones": price_zones,
        "sellSignals": {
            "signals": sell_out["signals"],
            "urgencyScore": sell_out["urgency_score"],
            "catalogVersion": sell_out.get("catalogVersion"),
        },
        "placeholder": False,
        "ohlcvCached": from_cache,
    }


@router.get("/{symbol}/fundamentals")
async def stock_fundamentals(symbol: str, refresh: bool = False):
    """PE/PB 与 5 年中位数（优先缓存，未命中再拉 Yahoo）。不阻塞 /indicators 主路径。"""
    sym = strip_symbol_junk(symbol)
    if not sym:
        raise HTTPException(status_code=400, detail="empty symbol")
    try:
        interval, period = normalize_interval_range("1d", "5d")
        candles, _, _ = await _load_ohlcv_rows(sym, interval, period)
        bar_close = float(candles[-1].get("close") or 0) if candles else 0.0
    except Exception:
        bar_close = 0.0
    fund = await asyncio.to_thread(
        fundamentals_snapshot,
        sym,
        current_price=bar_close if bar_close > 0 else None,
        allow_network=True,
        force_refresh=refresh,
    )
    if not fund:
        fund = {"symbol": sym, "valueNoteZh": "价值参考：PE/PB 暂不可用"}
    elif fund.get("pe") is not None and fund.get("peMedian5y") is None and not fund.get("ignorePe"):
        note = str(fund.get("valueNoteZh") or "")
        if "历史中位数" not in note and "暂不可用" not in note:
            fund["valueNoteZh"] = (note + "\n" if note else "") + "PE 历史中位数暂不可用（Yahoo 季报/财报日历未返回足够样本）"
    return fund


class BatchPriceZonesRequest(BaseModel):
    """批量拉 OHLCV 并计算 `price_zones` 快照（买入区 / 卖出区），供扫描推荐与持仓页展示。"""

    symbols: list[str] = Field(default_factory=list)
    ohlcv_range: str = Field(
        "",
        description="与 /stock/{sym}/indicators 的 range 一致；空字符串则用环境变量 SCAN_OHLCV_RANGE（与扫描默认一致）",
    )


@router.post("/batch_price_zones")
async def batch_price_zones(body: BatchPriceZonesRequest):
    """
    并发受限（信号量 4）逐股拉日线 OHLCV，返回 `compute_price_zones_snapshot` 结果。
    算法见 `indicators/price_zones.py`（支撑/阻力技术位，8% 仅为宽度上限检查），非下单建议。
    """
    period = (body.ohlcv_range or "").strip() or get_scan_ohlcv_period()
    interval_n, period_n = normalize_interval_range("1d", period)

    uniq: list[str] = []
    seen: set[str] = set()
    for s in body.symbols or []:
        u = str(s).upper().strip()
        if not u or u in seen:
            continue
        seen.add(u)
        uniq.append(u)
        if len(uniq) >= 25:
            break

    if not uniq:
        raise HTTPException(status_code=400, detail="symbols must contain at least one non-empty ticker")

    sem = asyncio.Semaphore(4)

    async def one(sym: str) -> dict[str, Any]:
        async with sem:
            try:
                candles, provider, from_cache = await _load_ohlcv_rows(sym, interval_n, period_n)
                _mid, _sat, _dec, pz = await asyncio.to_thread(
                    _compute_indicators_payload, candles, interval=interval_n, symbol=sym
                )
                daily = (pz or {}).get("daily") if isinstance(pz, dict) else None
                last_close = None
                if isinstance(daily, dict):
                    lc = daily.get("lastClose")
                    if lc is not None:
                        try:
                            last_close = float(lc)
                        except (TypeError, ValueError):
                            last_close = None
                return {
                    "symbol": sym,
                    "ok": True,
                    "priceZones": pz,
                    "provider": provider,
                    "ohlcvCached": from_cache,
                    "lastClose": last_close,
                }
            except HTTPException as e:
                det = e.detail
                if isinstance(det, str):
                    msg = det
                elif isinstance(det, dict):
                    msg = str(det.get("hintZh") or det.get("message") or det)
                else:
                    msg = str(det)
                return {"symbol": sym, "ok": False, "error": msg}
            except Exception as e:
                _log.warning("batch_price_zones failed for %s: %s", sym, e)
                return {"symbol": sym, "ok": False, "error": str(e)}

    results = list(await asyncio.gather(*(one(s) for s in uniq)))
    return {
        "interval": interval_n,
        "range": period_n,
        "results": results,
        "placeholder": False,
    }
