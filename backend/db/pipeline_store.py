"""自动化买点流水线 SQLite 存储。"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from db.paths import sqlite_db_path


def _connect() -> sqlite3.Connection:
    path = sqlite_db_path()
    cx = sqlite3.connect(str(path), check_same_thread=False)
    cx.row_factory = sqlite3.Row
    return cx


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _json_loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def init_pipeline_tables() -> None:
    with _connect() as cx:
        cx.execute(
            """
            CREATE TABLE IF NOT EXISTS buy_pipeline_active (
                symbol TEXT PRIMARY KEY COLLATE NOCASE,
                stage INTEGER NOT NULL,
                stage_label TEXT NOT NULL,
                stage_since TEXT NOT NULL,
                first_seen_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                meta_json TEXT NOT NULL DEFAULT '{}'
            )
            """
        )
        cx.execute(
            """
            CREATE TABLE IF NOT EXISTS buy_pipeline_history (
                id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL COLLATE NOCASE,
                triggered_at TEXT NOT NULL,
                stage_since TEXT,
                meta_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            )
            """
        )
        cx.execute(
            """
            CREATE TABLE IF NOT EXISTS buy_pipeline_runs (
                id TEXT PRIMARY KEY,
                run_date TEXT NOT NULL,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                status TEXT NOT NULL,
                settings_hash TEXT,
                pool_count INTEGER DEFAULT 0,
                scanned_count INTEGER DEFAULT 0,
                error TEXT,
                summary_json TEXT NOT NULL DEFAULT '{}'
            )
            """
        )
        cx.commit()


def pipeline_active_list() -> list[dict[str, Any]]:
    with _connect() as cx:
        rows = cx.execute(
            """
            SELECT symbol, stage, stage_label, stage_since, first_seen_at, updated_at, meta_json
            FROM buy_pipeline_active
            ORDER BY stage DESC, updated_at DESC, symbol ASC
            """
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        d["meta"] = _json_loads(d.pop("meta_json"), {})
        out.append(d)
    return out


def pipeline_history_list(*, limit: int = 200) -> list[dict[str, Any]]:
    with _connect() as cx:
        rows = cx.execute(
            """
            SELECT id, symbol, triggered_at, stage_since, meta_json, created_at
            FROM buy_pipeline_history
            ORDER BY triggered_at DESC
            LIMIT ?
            """,
            (max(1, int(limit)),),
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        d["meta"] = _json_loads(d.pop("meta_json"), {})
        out.append(d)
    return out


def pipeline_get_active(symbol: str) -> dict[str, Any] | None:
    sym = symbol.strip().upper()
    with _connect() as cx:
        row = cx.execute(
            "SELECT symbol, stage, stage_label, stage_since, first_seen_at, updated_at, meta_json FROM buy_pipeline_active WHERE symbol = ?",
            (sym,),
        ).fetchone()
    if not row:
        return None
    d = dict(row)
    d["meta"] = _json_loads(d.pop("meta_json"), {})
    return d


def pipeline_active_symbols() -> list[str]:
    with _connect() as cx:
        rows = cx.execute("SELECT symbol FROM buy_pipeline_active").fetchall()
    return [str(r["symbol"]).upper() for r in rows]


def pipeline_upsert_active(
    symbol: str,
    stage: int,
    stage_label: str,
    *,
    stage_since: str | None = None,
    meta: dict[str, Any] | None = None,
) -> None:
    sym = symbol.strip().upper()
    now = _utc_now()
    meta_json = json.dumps(meta or {}, ensure_ascii=False)
    with _connect() as cx:
        row = cx.execute(
            "SELECT stage, stage_since, first_seen_at FROM buy_pipeline_active WHERE symbol = ?",
            (sym,),
        ).fetchone()
        if row is None:
            since = stage_since or now
            cx.execute(
                """
                INSERT INTO buy_pipeline_active
                (symbol, stage, stage_label, stage_since, first_seen_at, updated_at, meta_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (sym, stage, stage_label, since, now, now, meta_json),
            )
        else:
            old_stage = int(row["stage"])
            since = row["stage_since"]
            first_seen = row["first_seen_at"]
            if stage > old_stage:
                since = stage_since or now
            cx.execute(
                """
                UPDATE buy_pipeline_active
                SET stage = ?, stage_label = ?, stage_since = ?, updated_at = ?, meta_json = ?
                WHERE symbol = ?
                """,
                (stage, stage_label, since, now, meta_json, sym),
            )
        cx.commit()


def pipeline_remove_active(symbol: str) -> None:
    sym = symbol.strip().upper()
    with _connect() as cx:
        cx.execute("DELETE FROM buy_pipeline_active WHERE symbol = ?", (sym,))
        cx.commit()


def pipeline_add_history(
    symbol: str,
    *,
    triggered_at: str | None = None,
    stage_since: str | None = None,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    sym = symbol.strip().upper()
    now = _utc_now()
    hid = str(uuid.uuid4())
    trig = triggered_at or now
    meta_json = json.dumps(meta or {}, ensure_ascii=False)
    with _connect() as cx:
        cx.execute(
            """
            INSERT INTO buy_pipeline_history (id, symbol, triggered_at, stage_since, meta_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (hid, sym, trig, stage_since, meta_json, now),
        )
        cx.commit()
    return {
        "id": hid,
        "symbol": sym,
        "triggered_at": trig,
        "stage_since": stage_since,
        "meta": meta or {},
        "created_at": now,
    }


def pipeline_create_run(run_date: str, settings_hash: str) -> str:
    rid = str(uuid.uuid4())
    now = _utc_now()
    with _connect() as cx:
        cx.execute(
            """
            INSERT INTO buy_pipeline_runs
            (id, run_date, started_at, status, settings_hash, summary_json)
            VALUES (?, ?, ?, 'running', ?, '{}')
            """,
            (rid, run_date, now, settings_hash),
        )
        cx.commit()
    return rid


def pipeline_update_run_progress(
    run_id: str,
    *,
    scanned_count: int,
    pool_count: int = 0,
    last_symbol: str = "",
    summary_patch: dict[str, Any] | None = None,
) -> None:
    with _connect() as cx:
        row = cx.execute(
            "SELECT summary_json FROM buy_pipeline_runs WHERE id = ?",
            (run_id,),
        ).fetchone()
        summary = _json_loads(row["summary_json"] if row else None, {})
        if summary_patch:
            summary.update(summary_patch)
        summary["lastSymbol"] = last_symbol
        summary["completedScan"] = scanned_count
        cx.execute(
            """
            UPDATE buy_pipeline_runs
            SET scanned_count = ?, pool_count = COALESCE(NULLIF(?, 0), pool_count), summary_json = ?
            WHERE id = ?
            """,
            (
                scanned_count,
                pool_count,
                json.dumps(summary, ensure_ascii=False),
                run_id,
            ),
        )
        cx.commit()


def pipeline_finish_run(
    run_id: str,
    *,
    status: str,
    pool_count: int = 0,
    scanned_count: int = 0,
    error: str | None = None,
    summary: dict[str, Any] | None = None,
) -> None:
    now = _utc_now()
    with _connect() as cx:
        cx.execute(
            """
            UPDATE buy_pipeline_runs
            SET finished_at = ?, status = ?, pool_count = ?, scanned_count = ?,
                error = ?, summary_json = ?
            WHERE id = ?
            """,
            (
                now,
                status,
                pool_count,
                scanned_count,
                error,
                json.dumps(summary or {}, ensure_ascii=False),
                run_id,
            ),
        )
        cx.commit()


def pipeline_last_run_for_date(run_date: str) -> dict[str, Any] | None:
    with _connect() as cx:
        row = cx.execute(
            """
            SELECT id, run_date, started_at, finished_at, status, settings_hash,
                   pool_count, scanned_count, error, summary_json
            FROM buy_pipeline_runs
            WHERE run_date = ?
            ORDER BY started_at DESC
            LIMIT 1
            """,
            (run_date,),
        ).fetchone()
    if not row:
        return None
    d = dict(row)
    d["summary"] = _json_loads(d.pop("summary_json"), {})
    return d


def pipeline_last_successful_run() -> dict[str, Any] | None:
    with _connect() as cx:
        row = cx.execute(
            """
            SELECT id, run_date, started_at, finished_at, status, settings_hash,
                   pool_count, scanned_count, error, summary_json
            FROM buy_pipeline_runs
            WHERE status = 'done'
            ORDER BY finished_at DESC
            LIMIT 1
            """
        ).fetchone()
    if not row:
        return None
    d = dict(row)
    d["summary"] = _json_loads(d.pop("summary_json"), {})
    return d
