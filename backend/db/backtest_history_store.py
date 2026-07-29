"""回测历史 SQLite 存储（重启软件后仍保留）。"""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Any

from db.paths import sqlite_db_path

_MAX_HISTORY = 500


def _connect() -> sqlite3.Connection:
    path = sqlite_db_path()
    cx = sqlite3.connect(str(path), check_same_thread=False)
    cx.row_factory = sqlite3.Row
    return cx


def init_backtest_history_table() -> None:
    with _connect() as cx:
        cx.execute(
            """
            CREATE TABLE IF NOT EXISTS backtest_history (
                id TEXT PRIMARY KEY,
                created_at INTEGER NOT NULL,
                form_json TEXT NOT NULL,
                summary_json TEXT NOT NULL,
                disclaimer TEXT NOT NULL DEFAULT ''
            )
            """
        )
        cx.execute(
            """
            CREATE TABLE IF NOT EXISTS backtest_last_result (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                form_json TEXT NOT NULL DEFAULT '{}',
                summary_json TEXT NOT NULL DEFAULT '{}',
                disclaimer TEXT NOT NULL DEFAULT '',
                saved_at INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        cx.execute(
            "INSERT OR IGNORE INTO backtest_last_result (id, form_json, summary_json, disclaimer, saved_at) "
            "VALUES (1, '{}', '{}', '', 0)"
        )
        cx.execute(
            "CREATE INDEX IF NOT EXISTS idx_backtest_history_created ON backtest_history(created_at DESC)"
        )
        cx.commit()


_MAX_TRADES_PER_SYMBOL = 120


def _trim_summary_for_storage(summary: dict[str, Any]) -> dict[str, Any]:
    """压缩超大 summary，保留汇总统计、组合胜率与有限笔数交易明细。"""
    out = dict(summary)
    by_sym = out.get("bySymbol")
    if isinstance(by_sym, list):
        trimmed_rows = []
        for row in by_sym:
            if not isinstance(row, dict):
                trimmed_rows.append(row)
                continue
            trades = row.get("trades")
            if isinstance(trades, list) and len(trades) > _MAX_TRADES_PER_SYMBOL:
                row = {**row, "trades": trades[:_MAX_TRADES_PER_SYMBOL]}
            trimmed_rows.append(row)
        out["bySymbol"] = trimmed_rows
    curve = out.get("cumulativeCurve")
    if isinstance(curve, list) and len(curve) > 240:
        out["cumulativeCurve"] = curve[-240:]
    return out


def backtest_history_list(*, limit: int = _MAX_HISTORY) -> list[dict[str, Any]]:
    init_backtest_history_table()
    cap = max(1, min(int(limit), _MAX_HISTORY))
    with _connect() as cx:
        rows = cx.execute(
            "SELECT id, created_at, form_json, summary_json, disclaimer FROM backtest_history "
            "ORDER BY created_at DESC LIMIT ?",
            (cap,),
        ).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        try:
            form = json.loads(row["form_json"] or "{}")
            summary = json.loads(row["summary_json"] or "{}")
        except json.JSONDecodeError:
            continue
        out.append(
            {
                "id": row["id"],
                "createdAt": int(row["created_at"]),
                "form": form,
                "summary": summary,
                "disclaimer": row["disclaimer"] or "",
            }
        )
    return out


def backtest_history_save(
    entry_id: str,
    *,
    created_at: int,
    form: dict[str, Any],
    summary: dict[str, Any],
    disclaimer: str = "",
) -> dict[str, Any]:
    init_backtest_history_table()
    trimmed = _trim_summary_for_storage(summary)
    with _connect() as cx:
        cx.execute(
            """
            INSERT INTO backtest_history (id, created_at, form_json, summary_json, disclaimer)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                created_at=excluded.created_at,
                form_json=excluded.form_json,
                summary_json=excluded.summary_json,
                disclaimer=excluded.disclaimer
            """,
            (
                entry_id,
                int(created_at),
                json.dumps(form, ensure_ascii=False),
                json.dumps(trimmed, ensure_ascii=False),
                disclaimer or "",
            ),
        )
        # 超出上限时删除最旧记录
        cx.execute(
            """
            DELETE FROM backtest_history WHERE id NOT IN (
                SELECT id FROM backtest_history ORDER BY created_at DESC LIMIT ?
            )
            """,
            (_MAX_HISTORY,),
        )
        cx.commit()
    return {
        "id": entry_id,
        "createdAt": int(created_at),
        "form": form,
        "summary": trimmed,
        "disclaimer": disclaimer or "",
    }


def backtest_history_delete(entry_id: str) -> bool:
    init_backtest_history_table()
    with _connect() as cx:
        cur = cx.execute("DELETE FROM backtest_history WHERE id = ?", (entry_id,))
        cx.commit()
        return cur.rowcount > 0


def backtest_last_result_get() -> dict[str, Any] | None:
    init_backtest_history_table()
    with _connect() as cx:
        row = cx.execute(
            "SELECT form_json, summary_json, disclaimer, saved_at FROM backtest_last_result WHERE id = 1"
        ).fetchone()
    if not row or not int(row["saved_at"] or 0):
        return None
    try:
        summary = json.loads(row["summary_json"] or "{}")
        form = json.loads(row["form_json"] or "{}")
    except json.JSONDecodeError:
        return None
    if not summary:
        return None
    return {
        "summary": summary,
        "form": form,
        "disclaimer": row["disclaimer"] or "",
        "savedAt": int(row["saved_at"]),
    }


def backtest_last_result_save(
    *,
    form: dict[str, Any],
    summary: dict[str, Any],
    disclaimer: str = "",
) -> None:
    init_backtest_history_table()
    trimmed = _trim_summary_for_storage(summary)
    saved_at = int(time.time() * 1000)
    with _connect() as cx:
        cx.execute(
            """
            UPDATE backtest_last_result SET
                form_json = ?,
                summary_json = ?,
                disclaimer = ?,
                saved_at = ?
            WHERE id = 1
            """,
            (
                json.dumps(form, ensure_ascii=False),
                json.dumps(trimmed, ensure_ascii=False),
                disclaimer or "",
                saved_at,
            ),
        )
        cx.commit()
