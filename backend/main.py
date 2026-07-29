"""
FastAPI 应用入口：挂载路由、CORS；APScheduler 定时刷新持仓行情快照。
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from core.config import (
    get_cors_origins,
    get_scheduler_portfolio_minutes,
    get_scan_warmup_cron_et,
    get_yfinance_proxy_url,
    scan_warmup_enabled,
    scheduler_enabled,
    symbol_validate_on_create,
)
from db.paths import sqlite_db_path
from db.user_data import init_user_data_schema
from jobs.ohlcv_warmup import run_scheduled_ohlcv_warmup
from jobs.portfolio_refresh import run_portfolio_quote_snapshot
from routers import (
    backtest,
    debug,
    earnings,
    health,
    market_data,
    portfolio,
    scan,
    sell_scan,
    settings,
    signal_tracker,
    stock,
    universe_api,
    watchlist,
    finviz,
    pipeline,
)

_log = logging.getLogger(__name__)
_scheduler: AsyncIOScheduler | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _scheduler
    try:
        init_user_data_schema()
        _log.info("SQLite user tables ready: %s", sqlite_db_path())
    except Exception:
        _log.exception("Failed to init SQLite user tables")
        raise
    if get_yfinance_proxy_url():
        _log.info("OHLCV: yfinance proxy is configured (env or backend/.env)")
    else:
        _log.warning(
            "OHLCV: no proxy configured — Yahoo often fails; copy backend/env.example to backend/.env "
            "or set HTTPS_PROXY in the same shell before uvicorn."
        )
    if symbol_validate_on_create():
        _log.info("Watchlist/portfolio create: Yahoo OHLCV symbol validation is ON (DISABLE_SYMBOL_VALIDATE unset)")
    else:
        _log.warning(
            "Watchlist/portfolio create: Yahoo symbol validation is OFF (DISABLE_SYMBOL_VALIDATE=1) — "
            "invalid tickers may still be saved if format matches."
        )
    _scheduler = None
    if scheduler_enabled():
        _scheduler = AsyncIOScheduler()
        mins = get_scheduler_portfolio_minutes()
        _scheduler.add_job(
            run_portfolio_quote_snapshot,
            "interval",
            minutes=mins,
            id="portfolio_quote_snapshot",
            max_instances=1,
            coalesce=True,
        )
        if scan_warmup_enabled():
            from zoneinfo import ZoneInfo

            wh, wm = get_scan_warmup_cron_et()
            _scheduler.add_job(
                run_scheduled_ohlcv_warmup,
                "cron",
                day_of_week="mon-fri",
                hour=wh,
                minute=wm,
                timezone=ZoneInfo("America/New_York"),
                id="ohlcv_warmup_after_close",
                max_instances=1,
                coalesce=True,
            )
            _log.info(
                "APScheduler: OHLCV warmup Mon-Fri %02d:%02d America/New_York (DISABLE_SCAN_WARMUP=1 to off)",
                wh,
                wm,
            )
        _scheduler.start()
        _log.info("APScheduler: portfolio quote snapshot every %s min (DISABLE_SCHEDULER=1 to off)", mins)
    try:
        yield
    finally:
        if _scheduler is not None:
            _scheduler.shutdown(wait=False)
        _scheduler = None


app = FastAPI(
    title="US Stock Screener API",
    version="0.1.0",
    description="麟龙三指标 + CSV 股票池扫描 + 持仓/卖出信号",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router, prefix="/api")
app.include_router(debug.router, prefix="/api")
app.include_router(scan.router, prefix="/api")
app.include_router(stock.router, prefix="/api")
app.include_router(universe_api.router, prefix="/api")
app.include_router(portfolio.router, prefix="/api")
app.include_router(watchlist.router, prefix="/api")
app.include_router(market_data.router, prefix="/api")
app.include_router(signal_tracker.router, prefix="/api")
app.include_router(backtest.router, prefix="/api")
app.include_router(earnings.router, prefix="/api")
app.include_router(sell_scan.router, prefix="/api")
app.include_router(settings.router, prefix="/api")
app.include_router(finviz.router, prefix="/api")
app.include_router(pipeline.router, prefix="/api")


def _mount_frontend_dist() -> None:
    """若已 `npm run build`，在 :8004 直接提供页面（无需另开 Vite）。"""
    dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    index = dist / "index.html"
    if dist.is_dir() and index.is_file():
        app.mount("/", StaticFiles(directory=str(dist), html=True), name="frontend")
        _log.info("Frontend UI: serving %s at http://127.0.0.1:8004/", dist)
    else:
        _log.warning(
            "Frontend UI not on :8004 (no frontend/dist). Dev: scripts\\start-frontend.ps1 → "
            "http://127.0.0.1:5177 . Or: scripts\\setup-frontend.ps1 -Build then restart uvicorn."
        )


_mount_frontend_dist()
