"""Finviz 后台抓取任务（避免 HTTP 长时间阻塞导致 Failed to fetch）。"""

from __future__ import annotations

import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from finviz.scraper import FetchResult, fetch_tickers, tickers_to_csv

_log = logging.getLogger(__name__)

_tasks: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()


def _utc_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def create_finviz_task(
    *,
    selected_filters: dict[str, str],
    signal: str,
    force_usa: bool,
) -> str:
    task_id = str(uuid.uuid4())
    with _lock:
        _tasks[task_id] = {
            "taskId": task_id,
            "status": "queued",
            "progress": 0,
            "total": 0,
            "pagesDone": 0,
            "pagesTotal": 0,
            "createdAt": _utc_iso(),
            "updatedAt": _utc_iso(),
            "error": None,
            "tickers": [],
            "csv": "",
            "count": 0,
            "complete": False,
        }
    t = threading.Thread(
        target=_run_task,
        args=(task_id, selected_filters, signal, force_usa),
        daemon=True,
        name=f"finviz-{task_id[:8]}",
    )
    t.start()
    return task_id


def _patch(task_id: str, **fields: Any) -> None:
    with _lock:
        row = _tasks.get(task_id)
        if not row:
            return
        row.update(fields)
        row["updatedAt"] = _utc_iso()


def _run_task(
    task_id: str,
    selected_filters: dict[str, str],
    signal: str,
    force_usa: bool,
) -> None:
    _patch(task_id, status="running")

    def on_progress(current: int, total: int) -> None:
        _patch(
            task_id,
            progress=current,
            total=total,
            pagesDone=current,
            pagesTotal=total,
        )

    try:
        result: FetchResult = fetch_tickers(
            selected_filters,
            signal=signal or "",
            force_usa=force_usa,
            progress_callback=on_progress,
        )
        csv_text = tickers_to_csv(result.tickers)
        _patch(
            task_id,
            status="done" if result.complete else "partial",
            tickers=list(result.tickers),
            csv=csv_text,
            count=len(result.tickers),
            complete=result.complete,
            pagesDone=result.pages_done,
            pagesTotal=result.pages_total,
            error=result.error,
            progress=result.pages_done,
            total=max(result.pages_total, 1),
        )
    except Exception as e:
        _log.exception("finviz task %s failed", task_id)
        _patch(task_id, status="error", error=str(e))


def get_finviz_task(task_id: str) -> dict[str, Any] | None:
    with _lock:
        row = _tasks.get(task_id)
        return dict(row) if row else None
