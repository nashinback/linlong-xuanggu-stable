"""每日买点流水线跑批：Finviz 池 + 粘性跟踪 + 阶段更新。"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any, Callable
from zoneinfo import ZoneInfo

from data.quote_enrich import fetch_quotes_for_symbols
from data.symbol_validate import sanitize_equity_symbols
from db.pipeline_store import (
    pipeline_active_symbols,
    pipeline_add_history,
    pipeline_create_run,
    pipeline_finish_run,
    pipeline_get_active,
    pipeline_last_run_for_date,
    pipeline_remove_active,
    pipeline_update_run_progress,
    pipeline_upsert_active,
)
from db.prd_cache import user_prefs_get, user_prefs_patch
from finviz.scraper import fetch_tickers
from screener.engine import scan_symbol_indicators
from screener.pipeline_stages import eval_pipeline_stage, merge_stage, stage_label

_log = logging.getLogger(__name__)

CN_TZ = ZoneInfo("Asia/Shanghai")
PIPELINE_START_HOUR_CN = 9
QUOTE_FILTER_CHUNK = 40
PIPELINE_SCAN_WORKERS = 4

ProgressFn = Callable[[str, int, int, str], None]

_tasks: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()


def cn_run_date(now: datetime | None = None) -> str:
    dt = now or datetime.now(CN_TZ)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=CN_TZ)
    else:
        dt = dt.astimezone(CN_TZ)
    return dt.strftime("%Y-%m-%d")


def pipeline_settings_from_prefs(prefs: dict[str, Any] | None = None) -> dict[str, Any]:
    p = prefs if prefs is not None else user_prefs_get()
    return {
        "finvizFilters": dict(p.get("pipelineFinvizFilters") or {}),
        "priceMin": p.get("pipelinePriceMin"),
        "priceMax": p.get("pipelinePriceMax"),
        "autoStart": bool(p.get("pipelineAutoStart")),
        "lastRunDate": p.get("pipelineLastRunDate"),
        "lastSettingsHash": p.get("pipelineLastSettingsHash"),
    }


def pipeline_settings_hash(settings: dict[str, Any]) -> str:
    payload = {
        "finvizFilters": settings.get("finvizFilters") or {},
        "priceMin": settings.get("priceMin"),
        "priceMax": settings.get("priceMax"),
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def pipeline_can_start_now(now: datetime | None = None) -> bool:
    dt = now or datetime.now(CN_TZ)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=CN_TZ)
    else:
        dt = dt.astimezone(CN_TZ)
    return dt.hour >= PIPELINE_START_HOUR_CN


def pipeline_status() -> dict[str, Any]:
    settings = pipeline_settings_from_prefs()
    today = cn_run_date()
    last_run = pipeline_last_run_for_date(today)
    sh = pipeline_settings_hash(settings)
    last_hash = settings.get("lastSettingsHash")
    needs_rerun = bool(
        last_run
        and last_run.get("status") == "done"
        and last_hash
        and sh != last_hash
    )
    ran_today = bool(last_run and last_run.get("status") == "done")
    return {
        "runDate": today,
        "canStartNow": pipeline_can_start_now(),
        "startHourCn": PIPELINE_START_HOUR_CN,
        "settings": settings,
        "settingsHash": sh,
        "lastRun": last_run,
        "ranToday": ran_today,
        "needsRerun": needs_rerun,
        "settingsChangedSinceRun": needs_rerun,
    }


def _emit(on_progress: ProgressFn | None, phase: str, cur: int, total: int, detail: str = "") -> None:
    if on_progress:
        on_progress(phase, cur, total, detail)


def _filter_symbols_by_price(
    symbols: list[str],
    price_min: float | None,
    price_max: float | None,
    *,
    on_progress: ProgressFn | None = None,
) -> list[str]:
    if price_min is None and price_max is None:
        return symbols
    out: list[str] = []
    total = len(symbols)
    for start in range(0, total, QUOTE_FILTER_CHUNK):
        chunk = symbols[start : start + QUOTE_FILTER_CHUNK]
        _emit(on_progress, "quotes", min(start + len(chunk), total), total, "价格过滤")
        quotes = fetch_quotes_for_symbols(chunk)
        for sym in chunk:
            q = quotes.get(sym.upper()) or {}
            px = q.get("last") or q.get("regularMarketPrice") or q.get("postMarketPrice")
            try:
                price = float(px) if px is not None else None
            except (TypeError, ValueError):
                price = None
            if price is None:
                out.append(sym)
                continue
            if price_min is not None and price < float(price_min):
                continue
            if price_max is not None and price > float(price_max):
                continue
            out.append(sym)
    return out


def _fetch_finviz_pool(
    settings: dict[str, Any],
    *,
    on_progress: ProgressFn | None = None,
) -> list[str]:
    filters = dict(settings.get("finvizFilters") or {})
    if not filters:
        raise ValueError("请先在 Finviz 页保存流水线股票池筛选条件")

    _emit(on_progress, "finviz", 0, 0, "正在连接 Finviz…")

    def finviz_page_cb(page: int, total_pages: int) -> None:
        _emit(on_progress, "finviz", page, total_pages, f"Finviz 第 {page}/{total_pages} 页")

    result = fetch_tickers(
        filters,
        signal="",
        force_usa=True,
        progress_callback=finviz_page_cb,
    )
    if result.error:
        _log.warning("finviz partial/error: %s", result.error)
    tickers = sanitize_equity_symbols(result.tickers or [])
    if not tickers:
        raise ValueError("Finviz 未返回有效股票代码，请检查筛选条件或网络")

    pmin = settings.get("priceMin")
    pmax = settings.get("priceMax")
    try:
        pmin_f = float(pmin) if pmin is not None and str(pmin).strip() != "" else None
    except (TypeError, ValueError):
        pmin_f = None
    try:
        pmax_f = float(pmax) if pmax is not None and str(pmax).strip() != "" else None
    except (TypeError, ValueError):
        pmax_f = None
    return _filter_symbols_by_price(tickers, pmin_f, pmax_f, on_progress=on_progress)


def _scan_meta(result: dict[str, Any]) -> dict[str, Any]:
    scores = result.get("scores") or {}
    return {
        "barDate": scores.get("barDate"),
        "p": scores.get("p"),
        "triBuyHit": bool(result.get("triBuyHit")),
        "bounceConfirmed": bool(result.get("bounceConfirmed")),
        "midGreenDetachHit": bool(result.get("midGreenDetachHit")),
        "midGreenDetachConsecutiveDays": int(result.get("midGreenDetachConsecutiveDays") or 0),
        "bottomConvergence": bool(result.get("bottomConvergence")),
        "chartTagsZh": result.get("chartTagsZh") or [],
    }


def _apply_scan_result(
    sym: str,
    result: dict[str, Any],
    *,
    sticky_set: set[str],
    summary: dict[str, Any],
    lock: threading.Lock,
) -> None:
    stage = eval_pipeline_stage(result)
    existing = pipeline_get_active(sym)
    prev_stage = int(existing["stage"]) if existing else -1
    stage = merge_stage(prev_stage if prev_stage >= 0 else None, stage)
    if stage < 0:
        return

    meta = _scan_meta(result)
    label = stage_label(stage)

    if stage == 3:
        pipeline_add_history(
            sym,
            meta={
                **meta,
                "stage": 3,
                "stageLabel": label,
            },
        )
        pipeline_remove_active(sym)
        with lock:
            summary["archived"] += 1
            summary["stageCounts"]["3"] = summary["stageCounts"].get("3", 0) + 1
        return

    pipeline_upsert_active(sym, stage, label, meta=meta)
    with lock:
        summary["stageCounts"][str(stage)] = summary["stageCounts"].get(str(stage), 0) + 1
        if sym.upper() not in sticky_set:
            summary["newActive"] += 1


def _scan_one_symbol(
    sym: str,
    *,
    sticky_set: set[str],
    summary: dict[str, Any],
    lock: threading.Lock,
) -> str:
    try:
        result = scan_symbol_indicators(sym, interval="1d", scan_mode="default")
    except Exception as e:
        with lock:
            summary["errors"] += 1
        _log.warning("pipeline scan %s failed: %s", sym, e)
        return sym

    if not result.get("ok"):
        with lock:
            summary["errors"] += 1
        return sym

    _apply_scan_result(sym, result, sticky_set=sticky_set, summary=summary, lock=lock)
    return sym


def run_pipeline_sync(
    *,
    force: bool = False,
    on_progress: ProgressFn | None = None,
) -> dict[str, Any]:
    settings = pipeline_settings_from_prefs()
    today = cn_run_date()
    sh = pipeline_settings_hash(settings)

    if not force and not pipeline_can_start_now():
        raise ValueError(f"流水线在北京时间 {PIPELINE_START_HOUR_CN}:00 后才可运行")

    last_run = pipeline_last_run_for_date(today)
    if not force and last_run and last_run.get("status") == "done":
        if sh == settings.get("lastSettingsHash"):
            raise ValueError("今日流水线已完成，若修改了筛选条件可重新运行")

    run_id = pipeline_create_run(today, sh)
    summary: dict[str, Any] = {
        "stageCounts": {"0": 0, "1": 0, "2": 0, "3": 0},
        "newActive": 0,
        "promoted": 0,
        "archived": 0,
        "errors": 0,
    }

    try:
        pool = _fetch_finviz_pool(settings, on_progress=on_progress)
        sticky = sanitize_equity_symbols(pipeline_active_symbols())
        symbols = sanitize_equity_symbols(pool + sticky)

        total = len(symbols)
        summary["expectedTotal"] = total
        summary["finvizPoolCount"] = len(pool)
        sticky_set = {s.upper() for s in sticky}
        _log.info("pipeline run %s: pool=%d sticky=%d scan=%d", run_id, len(pool), len(sticky), total)
        if total == 0:
            raise ValueError("扫描列表为空")

        scan_lock = threading.Lock()
        completed = 0
        with ThreadPoolExecutor(max_workers=PIPELINE_SCAN_WORKERS) as executor:
            futures = [
                executor.submit(
                    _scan_one_symbol,
                    sym,
                    sticky_set=sticky_set,
                    summary=summary,
                    lock=scan_lock,
                )
                for sym in symbols
            ]
            for fut in as_completed(futures):
                try:
                    sym = fut.result()
                except Exception as e:
                    with scan_lock:
                        summary["errors"] += 1
                    _log.warning("pipeline future failed: %s", e)
                    completed += 1
                    continue
                completed += 1
                _emit(on_progress, "scan", completed, total, sym)
                if completed % 5 == 0 or completed == total:
                    pipeline_update_run_progress(
                        run_id,
                        scanned_count=completed,
                        pool_count=len(pool),
                        last_symbol=sym,
                        summary_patch={
                            "expectedTotal": total,
                            "completedScan": completed,
                            "stageCounts": dict(summary.get("stageCounts") or {}),
                            "errors": summary.get("errors", 0),
                        },
                    )

        summary["completedScan"] = completed

        user_prefs_patch(
            {
                "pipelineLastRunDate": today,
                "pipelineLastSettingsHash": sh,
            }
        )
        pipeline_finish_run(
            run_id,
            status="done",
            pool_count=len(pool),
            scanned_count=total,
            summary=summary,
        )
        return {
            "ok": True,
            "runId": run_id,
            "runDate": today,
            "poolCount": len(pool),
            "scannedCount": total,
            "summary": summary,
        }
    except Exception as e:
        summary["completedScan"] = summary.get("completedScan", 0)
        pipeline_finish_run(
            run_id,
            status="error",
            error=str(e),
            pool_count=summary.get("finvizPoolCount", 0),
            scanned_count=int(summary.get("completedScan") or 0),
            summary=summary,
        )
        raise


def create_pipeline_task(*, force: bool = False) -> str:
    task_id = str(uuid.uuid4())
    with _lock:
        _tasks[task_id] = {
            "taskId": task_id,
            "status": "queued",
            "phase": "queued",
            "progress": 0,
            "total": 0,
            "currentSymbol": "",
            "error": None,
            "result": None,
        }

    def _run() -> None:
        def on_progress(phase: str, cur: int, total: int, detail: str) -> None:
            with _lock:
                row = _tasks.get(task_id)
                if row:
                    row.update(
                        {
                            "status": "running",
                            "phase": phase,
                            "progress": cur,
                            "total": total,
                            "currentSymbol": detail,
                        }
                    )

        with _lock:
            if task_id in _tasks:
                _tasks[task_id].update({"status": "running", "phase": "starting"})
        try:
            result = run_pipeline_sync(force=force, on_progress=on_progress)
            with _lock:
                if task_id in _tasks:
                    _tasks[task_id].update(
                        {
                            "status": "done",
                            "phase": "done",
                            "result": result,
                            "error": None,
                        }
                    )
        except Exception as e:
            _log.exception("pipeline task failed")
            with _lock:
                if task_id in _tasks:
                    _tasks[task_id].update(
                        {"status": "error", "phase": "error", "error": str(e)}
                    )

    threading.Thread(target=_run, daemon=True, name=f"pipeline-{task_id[:8]}").start()
    return task_id


def get_pipeline_task(task_id: str) -> dict[str, Any] | None:
    with _lock:
        row = _tasks.get(task_id)
        return dict(row) if row else None
