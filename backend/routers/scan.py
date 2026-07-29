"""
扫描任务：启动、SSE 流、取消。
按股票池（内置 universe 或 CUSTOM symbols）解析列表，并行拉 OHLCV + 三指标。
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from core.config import get_scan_max_symbols, get_scan_parallel, get_scan_progress_sse_every
from data.market_calendar import expected_latest_us_daily_bar_key
from db.prd_cache import user_prefs_get
from indicators.sell_signals import sell_toggles_from_prefs
from screener.engine import scan_symbol_indicators
from screener.ohlcv_session import scan_pool_cache_stats
from screener.scan_stream_logic import process_scan_symbol_result
from screener.universe import resolve_scan_symbols

router = APIRouter(prefix="/scan", tags=["scan"])

_tasks: dict[str, dict[str, Any]] = {}


class ScanStartRequest(BaseModel):
    universe: str = Field(default="SP500", description="SP500 | NASDAQ100 | RUSSELL2000 | ALL_US | CUSTOM")
    intersect_with_indicators: bool = True
    indicator_params: dict[str, Any] = Field(default_factory=dict)
    preset_id: str | None = None
    symbols: list[str] | None = Field(default=None, description="universe=CUSTOM 时使用")
    max_symbols: int | None = Field(
        default=None,
        ge=1,
        le=200,
        description="本次任务最多扫描几只；不设则用环境变量 SCAN_MAX_SYMBOLS（默认 25）",
    )
    scan_mode: str = Field(
        default="default",
        description="default | green_to_red_sat | mid_green_detach | mid_red_detach",
    )
    interval: str = Field(
        default="1d",
        description="OHLCV 周期：1d（日线扫描）| 1wk（周线扫描）",
    )
    parallel: int | None = Field(
        default=None,
        ge=1,
        le=24,
        description="本任务并发扫描数；不设则用环境变量 SCAN_PARALLEL（默认 12）",
    )


class ScanCancelRequest(BaseModel):
    task_id: str


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _max_symbols_for_task(body: dict[str, Any]) -> int:
    """JSON `max_symbols` 优先于环境变量 SCAN_MAX_SYMBOLS。"""
    for key in ("max_symbols", "scan_max_symbols", "maxSymbols"):
        raw = body.get(key)
        if raw is not None and raw != "":
            try:
                return max(1, min(200, int(float(raw))))
            except (TypeError, ValueError):
                continue
    return get_scan_max_symbols()


def _parallel_for_task(body: dict[str, Any]) -> int:
    for key in ("parallel", "scan_parallel", "scanParallel"):
        raw = body.get(key)
        if raw is not None and raw != "":
            try:
                return max(1, min(24, int(float(raw))))
            except (TypeError, ValueError):
                continue
    return get_scan_parallel()


def _explicit_custom_symbols(custom: Any) -> list[str]:
    """客户端分批扫描传入的 symbols：尊重整批，上限 200（勿用 max_symbols 截断）。"""
    if not isinstance(custom, list):
        return []
    out = [str(s).upper().strip() for s in custom if str(s).strip()]
    return out[:200]


async def _resolve_symbols_for_task(
    body: dict[str, Any], max_n: int
) -> tuple[list[str], str]:
    """
    返回 (代码列表, pool_source)。
    pool_source: custom | universe
    """
    explicit = _explicit_custom_symbols(body.get("symbols"))
    if explicit:
        return explicit, "custom"

    symbols = resolve_scan_symbols(
        str(body.get("universe", "SP500")),
        custom_symbols=body.get("symbols"),
        max_symbols=max_n,
    )
    return symbols, "universe"


def _task_body_from_request(raw: dict[str, Any]) -> dict[str, Any]:
    """合并默认值并保留客户端 JSON 中的 max_symbols（避免旧进程/校验丢字段）。"""
    merged = {**ScanStartRequest().model_dump(), **raw}
    if "max_symbols" in raw:
        merged["max_symbols"] = raw["max_symbols"]
    return merged


@router.post("/start")
async def scan_start(request: Request) -> dict[str, Any]:
    """返回 `task_id` 与本次将扫描的只数；随后用 GET `/api/scan/stream?task_id=`（SSE）消费结果。"""
    raw: dict[str, Any] = {}
    try:
        parsed = await request.json()
        if isinstance(parsed, dict):
            raw = parsed
    except Exception:
        raw = {}

    task_body = _task_body_from_request(raw)
    max_n = _max_symbols_for_task(task_body)
    symbols, pool_source = await _resolve_symbols_for_task(task_body, max_n)

    if not symbols:
        raise HTTPException(
            status_code=400,
            detail="股票池为空（universe=CUSTOM 需传 symbols，或导入 CSV 股票池）",
        )

    task_id = str(uuid.uuid4())
    _tasks[task_id] = {
        "status": "pending",
        "body": task_body,
        "symbols": symbols,
        "max_symbols": max_n,
        "pool_source": pool_source,
        "cancelled": False,
        "_stream_started": False,
    }
    return {
        "task_id": task_id,
        "symbol_count": len(symbols),
        "max_symbols": max_n,
        "env_scan_max_symbols": get_scan_max_symbols(),
        "universe": str(task_body.get("universe", "SP500")),
        "pool_source": pool_source,
        "scan_mode": str(task_body.get("scan_mode") or "default"),
        "first_symbols": symbols[:8],
        "hintZh": (
            f"本次将扫描 {len(symbols)} 只股票（上限 max_symbols={max_n}）。"
            f"若仍只有 3 只，请重启后端 uvicorn 并确认 JSON 含 max_symbols。"
            if len(symbols) < max_n and max_n > 3
            else None
        ),
    }


@router.post("/cancel")
async def scan_cancel(body: ScanCancelRequest) -> dict[str, Any]:
    t = _tasks.get(body.task_id)
    if not t:
        raise HTTPException(status_code=404, detail="未知 task_id")
    t["cancelled"] = True
    return {"ok": True, "task_id": body.task_id}


@router.get("/stream")
async def scan_stream(task_id: str = Query(..., description="POST /api/scan/start 返回的 task_id")):
    if task_id not in _tasks:
        raise HTTPException(status_code=404, detail="未知 task_id")

    t = _tasks[task_id]
    if t.get("_stream_started"):
        raise HTTPException(status_code=409, detail="该 task_id 的 SSE 已开始消费；请重新 POST /start 获取新 task_id")
    t["_stream_started"] = True

    async def event_gen():
        t0 = time.perf_counter()
        hits = 0
        errors = 0
        scanned = 0

        if t.get("cancelled"):
            yield _sse("task_error", {"task_id": task_id, "symbol": None, "message": "任务已取消"})
            yield _sse(
                "done",
                {"task_id": task_id, "summary": {"hits": 0, "errors": 0, "scanned": 0, "duration_ms": 0}},
            )
            t["status"] = "done"
            return

        body = t.get("body") or {}
        max_n = int(t.get("max_symbols") or _max_symbols_for_task(body))
        pool_source: str = str(t.get("pool_source") or "universe")
        symbols: list[str] = list(t.get("symbols") or [])

        if not symbols:
            symbols, pool_source = await _resolve_symbols_for_task(body, max_n)

        if not symbols:
            yield _sse(
                "task_error",
                {
                    "task_id": task_id,
                    "symbol": None,
                    "message": "empty symbol list (CUSTOM 需传 symbols)",
                },
            )
            dur = int((time.perf_counter() - t0) * 1000)
            yield _sse(
                "done",
                {"task_id": task_id, "summary": {"hits": 0, "errors": 1, "scanned": 0, "duration_ms": dur}},
            )
            t["status"] = "done"
            return

        total = len(symbols)
        t["status"] = "running"

        prefs = await asyncio.to_thread(user_prefs_get)
        sell_st = sell_toggles_from_prefs(prefs)

        pool_detail = f"custom:{len(symbols)}" if pool_source == "custom" else f"pool:{str(body.get('universe', 'SP500'))}"
        yield _sse(
            "progress",
            {
                "task_id": task_id,
                "done": 0,
                "total": total,
                "current_symbol": None,
                "phase": "universe",
                "detail": pool_detail,
                "max_symbols": max_n,
                "universe": str(body.get("universe", "SP500")),
            },
        )

        scan_mode_l = str(body.get("scan_mode") or "default").strip().lower()
        cache_stats = await asyncio.to_thread(scan_pool_cache_stats, symbols)
        yield _sse(
            "progress",
            {
                "task_id": task_id,
                "done": 0,
                "total": total,
                "current_symbol": None,
                "phase": "cache_check",
                "cacheStats": cache_stats,
                "max_symbols": max_n,
                "universe": str(body.get("universe", "SP500")),
            },
        )
        grs_diag = {
            "greenToRed": 0,
            "satHot": 0,
            "satAppeared": 0,
            "strictHit": 0,
            "relaxedHit": 0,
        }
        track_grs = scan_mode_l in ("green_to_red_sat", "green_to_red_sat_strict")
        sample_bar_date: str | None = None
        expected_bar_date = str(
            cache_stats.get("expectedBarDate") or expected_latest_us_daily_bar_key()
        ).strip()[:10]
        parallel = _parallel_for_task(body)
        progress_every = get_scan_progress_sse_every()
        scan_mode = str(body.get("scan_mode") or "default")
        scan_interval = str(body.get("interval") or "1d").strip().lower() or "1d"
        intersect = bool(body.get("intersect_with_indicators", True))

        yield _sse(
            "progress",
            {
                "task_id": task_id,
                "done": 0,
                "total": total,
                "current_symbol": None,
                "phase": "indicators",
                "parallel": parallel,
                "detail": f"并行 {parallel} 只",
                "max_symbols": max_n,
                "universe": str(body.get("universe", "SP500")),
            },
        )

        sem = asyncio.Semaphore(parallel)

        async def _scan_one(sym: str) -> tuple[str, dict[str, Any] | None, str | None]:
            if t.get("cancelled"):
                return sym, None, "cancelled"
            async with sem:
                if t.get("cancelled"):
                    return sym, None, "cancelled"
                try:
                    result = await asyncio.to_thread(
                        scan_symbol_indicators,
                        sym,
                        interval=scan_interval,
                        sell_signal_toggles=sell_st,
                        scan_mode=scan_mode,
                        expected_bar_date=expected_bar_date,
                    )
                    return sym, result, None
                except Exception as e:
                    return sym, None, str(e)

        tasks = [asyncio.create_task(_scan_one(sym)) for sym in symbols]
        done_count = 0
        for fut in asyncio.as_completed(tasks):
            if t.get("cancelled") and done_count == 0:
                yield _sse("task_error", {"task_id": task_id, "symbol": None, "message": "任务已取消"})
                break
            sym, result, err = await fut
            done_count += 1
            if done_count > 0 and done_count % 25 == 0:
                yield ": keepalive\n\n"

            event_lines, counted, is_err, bar = process_scan_symbol_result(
                task_id=task_id,
                sym=sym,
                result=result,
                error=err,
                scan_mode=scan_mode,
                scan_mode_l=scan_mode_l,
                intersect=intersect,
                track_grs=track_grs,
                grs_diag=grs_diag,
            )
            if counted:
                scanned += 1
            if is_err:
                errors += 1
            if bar:
                sample_bar_date = bar
            for line in event_lines:
                if line.startswith("event: hit"):
                    hits += 1
                yield line

            if (
                done_count % progress_every == 0
                or done_count == total
                or any(line.startswith("event: hit") for line in event_lines)
            ):
                yield _sse(
                    "progress",
                    {
                        "task_id": task_id,
                        "done": done_count,
                        "total": total,
                        "current_symbol": sym,
                        "phase": "indicators",
                        "parallel": parallel,
                    },
                )
            await asyncio.sleep(0)

        if t.get("cancelled"):
            for task in tasks:
                if not task.done():
                    task.cancel()

        dur = int((time.perf_counter() - t0) * 1000)
        summary: dict[str, Any] = {
            "hits": hits,
            "errors": errors,
            "scanned": scanned,
            "duration_ms": dur,
            "max_symbols": max_n,
            "symbol_count": total,
            "parallel": parallel,
            "expectedBarDate": expected_bar_date,
            "sampleBarDate": sample_bar_date,
            "cacheStats": cache_stats,
        }
        if track_grs:
            summary["greenToRedSatDiag"] = grs_diag
        yield _sse(
            "done",
            {
                "task_id": task_id,
                "summary": summary,
            },
        )
        t["status"] = "done"

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@router.get("/warmup/status")
async def warmup_status() -> dict[str, Any]:
    """OHLCV 预热进度（收盘后自动或手动触发）。"""
    from jobs.ohlcv_warmup import get_warmup_status

    return get_warmup_status()


@router.get("/warmup/config")
async def warmup_config() -> dict[str, Any]:
    from core.config import (
        get_ohlcv_cache_ttl_seconds,
        get_scan_ohlcv_period,
        get_scan_warmup_cron_et,
        get_scan_warmup_parallel,
        get_scan_warmup_universe,
        get_warmup_ohlcv_cache_ttl_seconds,
        scan_warmup_enabled,
    )

    h, m = get_scan_warmup_cron_et()
    return {
        "enabled": scan_warmup_enabled(),
        "universe": get_scan_warmup_universe(),
        "parallel": get_scan_warmup_parallel(),
        "scheduleEtZh": f"周一至周五 {h:02d}:{m:02d}（美东，收盘后）",
        "ohlcvRange": get_scan_ohlcv_period(),
        "ohlcvCacheTtlHours": round(get_ohlcv_cache_ttl_seconds() / 3600, 1),
        "warmupCacheTtlHours": round(get_warmup_ohlcv_cache_ttl_seconds() / 3600, 1),
        "ohlcvCachePersist": True,
        "noteZh": (
            "预热与扫描共用 SQLite 日线缓存，默认长期保留，仅按末根 K 线日期增量补 bar。"
            "盘后扫描直接复用；盘中扫描会刷新。当日确认无行情的代码会标记，当天不再重复请求。"
        ),
    }


async def _warmup_background(universe: str | None, trigger: str) -> None:
    from jobs.ohlcv_warmup import run_ohlcv_warmup_sync

    await asyncio.to_thread(run_ohlcv_warmup_sync, universe=universe, trigger=trigger)


@router.post("/warmup/start")
async def warmup_start(universe: str | None = None) -> dict[str, Any]:
    """后台启动 OHLCV 预热（不阻塞 HTTP）。"""
    from jobs.ohlcv_warmup import get_warmup_status

    st = get_warmup_status()
    if st.get("running"):
        return {**st, "accepted": False, "messageZh": "已有预热任务在进行"}
    u = (universe or "").strip().upper() or None
    asyncio.create_task(_warmup_background(u, "manual"))
    return {
        "accepted": True,
        "universe": u or st.get("universe"),
        "messageZh": "预热已在后台开始，可刷新本页查看进度",
    }


@router.post("/warmup/cancel")
async def warmup_cancel() -> dict[str, Any]:
    from jobs.ohlcv_warmup import get_warmup_status, request_warmup_cancel

    ok = request_warmup_cancel()
    return {
        "ok": ok,
        "status": get_warmup_status(),
        "messageZh": "已请求停止预热" if ok else "当前没有进行中的预热",
    }
