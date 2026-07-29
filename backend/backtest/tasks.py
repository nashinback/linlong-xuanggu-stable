"""回测后台任务（避免浏览器长时间等待导致 Failed to fetch）。"""

from __future__ import annotations

import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from backtest.engine import run_backtest
from backtest.statistics import summarize_backtest

_log = logging.getLogger(__name__)

_tasks: dict[str, dict[str, Any]] = {}
_cancelled: set[str] = set()
_lock = threading.Lock()


def _utc_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def create_backtest_task(
    *,
    symbols: list[str],
    start: str,
    end: str,
    buy_conditions: dict[str, bool],
    buy_logic: str,
    sell_conditions: dict[str, bool],
    max_hold_days: int | None,
    max_loss_pct: float | None,
    max_gain_pct: float | None,
) -> str:
    task_id = str(uuid.uuid4())
    with _lock:
        _tasks[task_id] = {
            "taskId": task_id,
            "status": "queued",
            "progress": 0,
            "total": len(symbols),
            "currentSymbol": "",
            "startDate": start,
            "endDate": end,
            "symbolCount": len(symbols),
            "createdAt": _utc_iso(),
            "updatedAt": _utc_iso(),
            "error": None,
            "result": None,
        }
    t = threading.Thread(
        target=_run_task,
        args=(
            task_id,
            symbols,
            start,
            end,
            buy_conditions,
            buy_logic,
            sell_conditions,
            max_hold_days,
            max_loss_pct,
            max_gain_pct,
        ),
        daemon=True,
        name=f"backtest-{task_id[:8]}",
    )
    t.start()
    return task_id


def _patch_task(task_id: str, **fields: Any) -> None:
    with _lock:
        row = _tasks.get(task_id)
        if not row:
            return
        row.update(fields)
        row["updatedAt"] = _utc_iso()


def _run_task(
    task_id: str,
    symbols: list[str],
    start: str,
    end: str,
    buy_conditions: dict[str, bool],
    buy_logic: str,
    sell_conditions: dict[str, bool],
    max_hold_days: int | None,
    max_loss_pct: float | None,
    max_gain_pct: float | None,
) -> None:
    _patch_task(task_id, status="running", progress=0, total=len(symbols))
    trades: list[dict[str, Any]] = []
    diagnostics: dict[str, Any] = {
        "symbolsAttempted": 0,
        "symbolsWithData": 0,
        "symbolsWithoutData": 0,
        "buySignalBars": 0,
    }

    def _progress(done: int, total: int, sym: str) -> None:
        _patch_task(task_id, progress=done, total=total, currentSymbol=sym)

    try:
        # 按单股调用以便更新进度（SP500 全量回测可能数分钟）
        for i, sym in enumerate(symbols, start=1):
            with _lock:
                if task_id in _cancelled:
                    break
            _progress(i, len(symbols), sym)
            chunk_out = run_backtest(
                [sym],
                start,
                end,
                buy_conditions=buy_conditions,
                buy_logic=buy_logic,
                sell_conditions=sell_conditions,
                max_hold_days=max_hold_days,
                max_loss_pct=max_loss_pct,
                max_gain_pct=max_gain_pct,
            )
            chunk = chunk_out.get("trades") or []
            diag = chunk_out.get("diagnostics") or {}
            for k in diagnostics:
                diagnostics[k] += int(diag.get(k) or 0)
            trades.extend(chunk)
            _patch_task(task_id, diagnostics=dict(diagnostics))
        summary = summarize_backtest(
            trades,
            diagnostics=diagnostics,
            buy_conditions=buy_conditions,
            buy_logic=buy_logic,
        )
        with _lock:
            cancelled = task_id in _cancelled
        if cancelled:
            _patch_task(
                task_id,
                status="cancelled",
                error="用户已停止回测",
                result={
                    "startDate": start,
                    "endDate": end,
                    "symbolCount": len(symbols),
                    "trades": trades,
                    "summary": summarize_backtest(
                        trades,
                        diagnostics=diagnostics,
                        buy_conditions=buy_conditions,
                        buy_logic=buy_logic,
                    ),
                    "diagnostics": diagnostics,
                },
            )
        else:
            _patch_task(
                task_id,
                status="done",
                progress=len(symbols),
                currentSymbol="",
                result={
                    "startDate": start,
                    "endDate": end,
                    "symbolCount": len(symbols),
                    "trades": trades,
                    "summary": summary,
                    "diagnostics": diagnostics,
                },
                error=None,
            )
    except Exception as e:
        _log.exception("backtest task %s failed", task_id)
        _patch_task(task_id, status="error", error=str(e))


def cancel_backtest_task(task_id: str) -> bool:
    with _lock:
        row = _tasks.get(task_id)
        if not row:
            return False
        if row.get("status") in ("done", "error", "cancelled"):
            return False
        _cancelled.add(task_id)
        row["status"] = "cancelled"
        row["error"] = "用户已停止回测"
        row["updatedAt"] = _utc_iso()
        return True


def get_backtest_task(task_id: str) -> dict[str, Any] | None:
    with _lock:
        row = _tasks.get(task_id)
        return dict(row) if row else None
