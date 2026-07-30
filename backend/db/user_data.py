"""SQLite tables for portfolio + watchlist (stdlib sqlite3; smoke-friendly)."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from db.paths import sqlite_db_path


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _connect() -> sqlite3.Connection:
    path = sqlite_db_path()
    cx = sqlite3.connect(str(path), check_same_thread=False)
    cx.row_factory = sqlite3.Row
    return cx


def init_user_data_schema() -> None:
    from db.ohlcv_cache import init_ohlcv_cache_table

    with _connect() as cx:
        cx.execute(
            """
            CREATE TABLE IF NOT EXISTS portfolio (
                id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL UNIQUE COLLATE NOCASE,
                shares REAL,
                cost_basis REAL,
                note TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        cx.execute(
            """
            CREATE TABLE IF NOT EXISTS watchlist (
                id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL UNIQUE COLLATE NOCASE,
                tags_json TEXT NOT NULL DEFAULT '[]',
                note TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        cx.execute(
            """
            CREATE TABLE IF NOT EXISTS portfolio_scan_results (
                id TEXT PRIMARY KEY,
                run_at TEXT NOT NULL,
                rows_json TEXT NOT NULL
            )
            """
        )
        pcols = {row[1] for row in cx.execute("PRAGMA table_info(portfolio)")}
        if "note" not in pcols:
            cx.execute("ALTER TABLE portfolio ADD COLUMN note TEXT")
        cols = {row[1] for row in cx.execute("PRAGMA table_info(watchlist)")}
        if "chart_tags_json" not in cols:
            cx.execute(
                "ALTER TABLE watchlist ADD COLUMN chart_tags_json TEXT NOT NULL DEFAULT '[]'"
            )
        if "pinned" not in cols:
            cx.execute("ALTER TABLE watchlist ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")
        if "sort_order" not in cols:
            cx.execute("ALTER TABLE watchlist ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0")
            rows = cx.execute(
                "SELECT id, pinned, created_at FROM watchlist ORDER BY pinned DESC, created_at ASC, symbol ASC"
            ).fetchall()
            for i, row in enumerate(rows):
                cx.execute("UPDATE watchlist SET sort_order = ? WHERE id = ?", (i, row["id"]))
        cx.execute(
            """
            CREATE TABLE IF NOT EXISTS watchlist_symbol_notes (
                symbol TEXT PRIMARY KEY COLLATE NOCASE,
                note TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        cx.execute(
            """
            INSERT OR IGNORE INTO watchlist_symbol_notes (symbol, note, updated_at)
            SELECT symbol, note, updated_at FROM watchlist
            WHERE note IS NOT NULL AND TRIM(note) != ''
            """
        )
        cx.commit()
    init_ohlcv_cache_table()
    from db.prd_cache import init_prd_cache_tables

    init_prd_cache_tables()
    from db.signal_tracker_store import init_signal_tracker_table

    init_signal_tracker_table()
    from db.backtest_history_store import init_backtest_history_table

    init_backtest_history_table()


# --- portfolio ---


def portfolio_list_items() -> list[dict[str, Any]]:
    with _connect() as cx:
        rows = cx.execute(
            "SELECT id, symbol, shares, cost_basis, note, created_at, updated_at FROM portfolio ORDER BY created_at DESC, symbol ASC"
        ).fetchall()
    return [dict(r) for r in rows]


def portfolio_create(
    symbol: str,
    shares: float | None,
    cost_basis: float | None,
    *,
    note: str | None = None,
) -> dict[str, Any]:
    sym = symbol.strip().upper()
    if not sym:
        raise ValueError("empty symbol")
    pid = str(uuid.uuid4())
    now = _utc_now()
    with _connect() as cx:
        try:
            cx.execute(
                "INSERT INTO portfolio (id, symbol, shares, cost_basis, note, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                (pid, sym, shares, cost_basis, note, now, now),
            )
            cx.commit()
        except sqlite3.IntegrityError as e:
            raise ValueError(f"symbol already in portfolio: {sym}") from e
    return {
        "id": pid,
        "symbol": sym,
        "shares": shares,
        "cost_basis": cost_basis,
        "note": note,
        "created_at": now,
        "updated_at": now,
    }


def portfolio_update(
    item_id: str,
    shares: float | None,
    cost_basis: float | None,
    *,
    note: str | None = None,
) -> dict[str, Any]:
    now = _utc_now()
    with _connect() as cx:
        cur = cx.execute("SELECT id, note FROM portfolio WHERE id = ?", (item_id,))
        row = cur.fetchone()
        if not row:
            raise KeyError("not found")
        new_note = row["note"] if note is None else note
        cx.execute(
            """
            UPDATE portfolio
            SET shares = COALESCE(?, shares),
                cost_basis = COALESCE(?, cost_basis),
                note = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (shares, cost_basis, new_note, now, item_id),
        )
        cx.commit()
        row2 = cx.execute(
            "SELECT id, symbol, shares, cost_basis, note, created_at, updated_at FROM portfolio WHERE id = ?",
            (item_id,),
        ).fetchone()
    return dict(row2) if row2 else {}


def portfolio_delete(item_id: str) -> bool:
    with _connect() as cx:
        cur = cx.execute("DELETE FROM portfolio WHERE id = ?", (item_id,))
        cx.commit()
        return cur.rowcount > 0


# --- watchlist ---


def _saved_watchlist_symbol_note(symbol: str) -> str | None:
    sym = symbol.strip().upper()
    if not sym:
        return None
    with _connect() as cx:
        row = cx.execute(
            "SELECT note FROM watchlist_symbol_notes WHERE symbol = ? COLLATE NOCASE",
            (sym,),
        ).fetchone()
    if not row:
        return None
    note = str(row["note"] or "").strip()
    return note or None


def _persist_watchlist_symbol_note(symbol: str, note: str | None) -> None:
    sym = symbol.strip().upper()
    if not sym:
        return
    text = (note or "").strip()
    now = _utc_now()
    with _connect() as cx:
        if text:
            cx.execute(
                """
                INSERT INTO watchlist_symbol_notes (symbol, note, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                  note = excluded.note,
                  updated_at = excluded.updated_at
                """,
                (sym, text, now),
            )
        cx.commit()


def _parse_watchlist_row(d: dict[str, Any]) -> dict[str, Any]:
    try:
        d["tags"] = json.loads(d.pop("tags_json") or "[]")
    except json.JSONDecodeError:
        d["tags"] = []
    raw_chart = d.pop("chart_tags_json", None)
    try:
        d["chart_tags"] = json.loads(raw_chart or "[]")
    except json.JSONDecodeError:
        d["chart_tags"] = []
    d["pinned"] = bool(int(d.get("pinned") or 0))
    d["sort_order"] = int(d.get("sort_order") or 0)
    return d


def watchlist_list_items() -> list[dict[str, Any]]:
    with _connect() as cx:
        rows = cx.execute(
            """
            SELECT id, symbol, tags_json, chart_tags_json, note, pinned, sort_order, created_at, updated_at
            FROM watchlist ORDER BY sort_order ASC, symbol ASC
            """
        ).fetchall()
    return [_parse_watchlist_row(dict(r)) for r in rows]


def watchlist_create(
    symbol: str,
    *,
    tags: list[str] | None = None,
    note: str | None = None,
    chart_tags: list[str] | None = None,
) -> dict[str, Any]:
    sym = symbol.strip().upper()
    if not sym:
        raise ValueError("empty symbol")
    wid = str(uuid.uuid4())
    now = _utc_now()
    tags_json = json.dumps(tags or [], ensure_ascii=False)
    chart_tags_json = json.dumps(chart_tags or [], ensure_ascii=False)
    note_text = note if note is not None else _saved_watchlist_symbol_note(sym)
    with _connect() as cx:
        try:
            cx.execute("UPDATE watchlist SET sort_order = sort_order + 1")
            cx.execute(
                """
                INSERT INTO watchlist (id, symbol, tags_json, chart_tags_json, note, sort_order, created_at, updated_at)
                VALUES (?,?,?,?,?,0,?,?)
                """,
                (wid, sym, tags_json, chart_tags_json, note_text, now, now),
            )
            cx.commit()
        except sqlite3.IntegrityError as e:
            raise ValueError(f"symbol already in watchlist: {sym}") from e
    if note_text:
        _persist_watchlist_symbol_note(sym, note_text)
    return {
        "id": wid,
        "symbol": sym,
        "tags": tags or [],
        "chart_tags": chart_tags or [],
        "note": note_text,
        "pinned": False,
        "sort_order": 0,
        "created_at": now,
        "updated_at": now,
    }


def watchlist_update(
    item_id: str,
    tags: list[str] | None,
    note: str | None,
    chart_tags: list[str] | None = None,
    pinned: bool | None = None,
) -> dict[str, Any]:
    now = _utc_now()
    with _connect() as cx:
        cur = cx.execute(
            "SELECT id, tags_json, chart_tags_json, note, pinned FROM watchlist WHERE id = ?",
            (item_id,),
        )
        row = cur.fetchone()
        if not row:
            raise KeyError("not found")
        tags_json = row["tags_json"]
        chart_tags_json = row["chart_tags_json"] if "chart_tags_json" in row.keys() else "[]"
        old_note = row["note"]
        pinned_val = int(row["pinned"] or 0) if "pinned" in row.keys() else 0
        if tags is not None:
            tags_json = json.dumps(tags, ensure_ascii=False)
        if chart_tags is not None:
            chart_tags_json = json.dumps(chart_tags, ensure_ascii=False)
        new_note = old_note if note is None else note
        if pinned is not None:
            pinned_val = 1 if pinned else 0
        cx.execute(
            "UPDATE watchlist SET tags_json = ?, chart_tags_json = ?, note = ?, pinned = ?, updated_at = ? WHERE id = ?",
            (tags_json, chart_tags_json, new_note, pinned_val, now, item_id),
        )
        cx.commit()
        row2 = cx.execute(
            "SELECT id, symbol, tags_json, chart_tags_json, note, pinned, created_at, updated_at FROM watchlist WHERE id = ?",
            (item_id,),
        ).fetchone()
    if note is not None and row2:
        _persist_watchlist_symbol_note(str(row2["symbol"]), new_note)
    return _parse_watchlist_row(dict(row2))


def watchlist_delete(item_id: str) -> bool:
    with _connect() as cx:
        cur = cx.execute("DELETE FROM watchlist WHERE id = ?", (item_id,))
        cx.commit()
        return cur.rowcount > 0


def watchlist_reorder(item_ids: list[str]) -> None:
    if not item_ids:
        return
    now = _utc_now()
    with _connect() as cx:
        for i, item_id in enumerate(item_ids):
            cx.execute(
                "UPDATE watchlist SET sort_order = ?, updated_at = ? WHERE id = ?",
                (i, now, item_id),
            )
        cx.commit()


# --- portfolio sell-scan history ---


def portfolio_scan_save(run_id: str, run_at: str, rows: list[dict[str, Any]]) -> None:
    with _connect() as cx:
        cx.execute(
            "INSERT INTO portfolio_scan_results (id, run_at, rows_json) VALUES (?,?,?)",
            (run_id, run_at, json.dumps(rows, ensure_ascii=False)),
        )
        cx.commit()


def portfolio_scan_recent(limit: int = 20) -> list[dict[str, Any]]:
    lim = max(1, min(100, int(limit)))
    with _connect() as cx:
        rows = cx.execute(
            "SELECT id, run_at, rows_json FROM portfolio_scan_results ORDER BY run_at DESC LIMIT ?",
            (lim,),
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        try:
            d["rows"] = json.loads(d.pop("rows_json") or "[]")
        except json.JSONDecodeError:
            d["rows"] = []
        out.append(d)
    return out
