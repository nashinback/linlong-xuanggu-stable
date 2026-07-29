"""Local troubleshooting routes (no secrets in response)."""

from __future__ import annotations

import asyncio
import importlib.metadata
import importlib.util
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query

from core.config import (
    get_chart_ohlcv_period,
    get_scan_max_symbols,
    get_scan_ohlcv_period,
    get_scan_parallel,
    get_yfinance_proxy_url,
    ohlcv_stooq_direct_fetch,
    symbol_validate_on_create,
)
from data.ohlcv import normalize_interval_range
from db.paths import sqlite_db_path
from indicators.api_time import api_time_from_ts
from indicators.decision_curve_pine import compute_p_pine_components, pine_submetric_names
from indicators.mid_direction import candles_to_ohlcv_df
from screener.engine import _load_scan_ohlcv

router = APIRouter(prefix="/debug", tags=["debug"])


def _pkg_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


@router.get("/proxy")
def proxy_debug():
    """Open in browser: /api/debug/proxy — checks backend/.env and whether a proxy URL is visible to the app."""
    backend_dir = Path(__file__).resolve().parent.parent
    dotenv_path = backend_dir / ".env"
    proxy = get_yfinance_proxy_url()
    curl_ok = importlib.util.find_spec("curl_cffi") is not None
    return {
        "proxyConfigured": proxy is not None,
        "backendDotEnvExists": dotenv_path.is_file(),
        "backendDir": str(backend_dir),
        "curlCffiInstalled": curl_ok,
        "yfinanceVersion": _pkg_version("yfinance"),
        "ohlcvStooqDirect": ohlcv_stooq_direct_fetch(),
        "hint": (
            "If proxyConfigured is false, create backend/.env from env.example (lines must NOT start with #). "
            "Windows system proxy is NOT picked up by Python — set HTTPS_PROXY=http://127.0.0.1:PORT in .env. "
            "If true but OHLCV still 404, upgrade yfinance+curl_cffi and restart uvicorn."
        ),
        "hintZh": (
            "proxyConfigured 为 false 时：在 backend/.env 中写 HTTPS_PROXY（行首不要有 #，# 表示注释）。"
            "Windows 全局代理不会自动传给 Python/uvicorn。"
            "股票代码请用 AAPL 而非 APPL。"
        ),
    }


@router.get("/scan-env")
def scan_env_debug():
    """当前进程实际使用的扫描上限（确认 .env 是否被加载）；并附带自选股/持仓代码校验开关。"""
    raw = os.getenv("SCAN_MAX_SYMBOLS")
    raw_range = os.getenv("SCAN_OHLCV_RANGE")
    raw_chart_range = os.getenv("CHART_OHLCV_RANGE")
    return {
        "SCAN_MAX_SYMBOLS_raw": raw,
        "get_scan_max_symbols": get_scan_max_symbols(),
        "SCAN_OHLCV_RANGE_raw": raw_range,
        "get_scan_ohlcv_range": get_scan_ohlcv_period(),
        "CHART_OHLCV_RANGE_raw": raw_chart_range,
        "get_chart_ohlcv_range": get_chart_ohlcv_period(),
        "SCAN_PARALLEL_raw": os.getenv("SCAN_PARALLEL"),
        "get_scan_parallel": get_scan_parallel(),
        "backendDotEnvPath": str(Path(__file__).resolve().parent.parent / ".env"),
        "DISABLE_SYMBOL_VALIDATE_raw": os.getenv("DISABLE_SYMBOL_VALIDATE"),
        "symbolValidateOnCreate": symbol_validate_on_create(),
        "hint": "若 raw 为 null 仍是 25，说明未读到环境变量：请把 SCAN_MAX_SYMBOLS=5 写在 backend/.env（不是项目根目录），并彻底重启 uvicorn。",
        "hintSymbolValidateZh": (
            "symbolValidateOnCreate 为 false 时，添加自选/持仓不会拉 Yahoo 校验（虚构代码也可能成功）。"
            "请去掉 .env 中 DISABLE_SYMBOL_VALIDATE=1 后重启。单独诊断也可用 GET /api/debug/symbol-validate（需最新代码）。"
        ),
    }


@router.get("/symbol-validate")
def symbol_validate_debug():
    """POST watchlist/portfolio 是否启用 Yahoo 日线校验（与自选股「乱码代码」相关）。"""
    raw = os.getenv("DISABLE_SYMBOL_VALIDATE")
    on = symbol_validate_on_create()
    return {
        "DISABLE_SYMBOL_VALIDATE_raw": raw,
        "symbolValidateOnCreate": on,
        "hintZh": (
            "若 symbolValidateOnCreate 为 false，则只检查代码格式、不拉 Yahoo，虚构代码也可能被加入。"
            "请删掉 backend/.env 里的 DISABLE_SYMBOL_VALIDATE=1（或改为 0），并重启 uvicorn。"
            "若为 true 仍能通过，说明 Yahoo 能拉到该代码日线（可能真是上市代码）。"
        ),
    }


@router.get("/pine-p/{symbol}")
async def pine_p_debug(
    symbol: str,
    range_alias: str = Query("6mo", alias="range"),
    bars: int = Query(5, ge=1, le=30),
):
    """末根若干日的 P 分项快照，便于与 TradingView 决策曲线对表（见 docs/PINE_ALIGNMENT_TRACKER.md）。"""
    sym = symbol.upper().strip()
    period = get_scan_ohlcv_period()
    interval_n, period_n = normalize_interval_range("1d", range_alias or period)

    def _run() -> dict[str, Any]:
        candles, provider = _load_scan_ohlcv(sym, interval_n, period_n, purpose="chart")
        if not candles:
            return {"symbol": sym, "ok": False, "error": "no OHLCV", "provider": provider}
        df = candles_to_ohlcv_df(candles)
        if df.empty:
            return {"symbol": sym, "ok": False, "error": "empty frame"}
        parts = compute_p_pine_components(df)
        names = pine_submetric_names()
        tail = parts.tail(bars)
        rows: list[dict[str, Any]] = []
        for ts, row in tail.iterrows():
            bar: dict[str, Any] = {
                "time": api_time_from_ts(ts, intraday=False),
                "P_total": int(row["P_total"]) if row.get("P_total") == row.get("P_total") else None,
            }
            for n in names:
                v = row.get(n)
                bar[n] = int(v) if v == v else None
            rows.append(bar)
        return {
            "symbol": sym,
            "ok": True,
            "interval": interval_n,
            "range": period_n,
            "provider": provider,
            "submetricNames": names,
            "bars": rows,
            "noteZh": "与 K 线/扫描同源 OHLCV；完整 CSV 导出见 backend/scripts/dump_p_pine_components.py",
        }

    return await asyncio.to_thread(_run)


@router.get("/data-db")
def data_db_debug():
    """Where portfolio/watchlist + ohlcv_cache SQLite file is (same db)."""
    p = sqlite_db_path().resolve()
    data_dir = os.getenv("DATA_DIR")
    db_url = os.getenv("DATABASE_URL")
    return {
        "sqliteDbPath": str(p),
        "parentDir": str(p.parent),
        "parentExists": p.parent.is_dir(),
        "fileExists": p.is_file(),
        "DATA_DIR": data_dir if data_dir else None,
        "DATABASE_URL_set": bool(db_url),
        "hint": (
            "Windows default is %LOCALAPPDATA%\\us-stock-screener\\data.db (folder created on first successful "
            "uvicorn startup). If DATABASE_URL is set in user/system env, get_data_dir() uses it and path differs. "
            "Run uvicorn under the same Windows account you check in Explorer."
        ),
    }