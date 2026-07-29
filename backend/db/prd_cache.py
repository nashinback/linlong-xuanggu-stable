"""SQLite TTL string cache + quote snapshots (scheduler / portfolio enrich)."""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Any

from db.paths import sqlite_db_path


def _conn() -> sqlite3.Connection:
    cx = sqlite3.connect(str(sqlite_db_path()), check_same_thread=False)
    cx.row_factory = sqlite3.Row
    return cx


def init_prd_cache_tables() -> None:
    with _conn() as cx:
        cx.execute(
            """
            CREATE TABLE IF NOT EXISTS string_cache (
                cache_key TEXT PRIMARY KEY,
                payload TEXT NOT NULL,
                expires_at REAL NOT NULL
            )
            """
        )
        cx.execute(
            """
            CREATE TABLE IF NOT EXISTS quote_snapshots (
                symbol TEXT PRIMARY KEY COLLATE NOCASE,
                last REAL,
                pre_market REAL,
                post_market REAL,
                err TEXT,
                updated_at REAL NOT NULL,
                payload_json TEXT
            )
            """
        )
        cols = {str(r[1]) for r in cx.execute("PRAGMA table_info(quote_snapshots)")}
        if "payload_json" not in cols:
            cx.execute("ALTER TABLE quote_snapshots ADD COLUMN payload_json TEXT")
        cx.execute(
            """
            CREATE TABLE IF NOT EXISTS user_prefs (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                prefs_json TEXT NOT NULL DEFAULT '{}'
            )
            """
        )
        cx.execute("INSERT OR IGNORE INTO user_prefs (id, prefs_json) VALUES (1, '{}')")
        cx.commit()


def string_cache_get(cache_key: str) -> str | None:
    now = time.time()
    with _conn() as cx:
        row = cx.execute(
            "SELECT payload, expires_at FROM string_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
    if not row or row["expires_at"] < now:
        return None
    return str(row["payload"])


def string_cache_set(cache_key: str, payload: str, ttl_seconds: int) -> None:
    ttl = max(30, int(ttl_seconds))
    exp = time.time() + ttl
    with _conn() as cx:
        cx.execute(
            """
            INSERT INTO string_cache (cache_key, payload, expires_at) VALUES (?,?,?)
            ON CONFLICT(cache_key) DO UPDATE SET payload = excluded.payload, expires_at = excluded.expires_at
            """,
            (cache_key, payload, exp),
        )
        cx.commit()


def quote_snapshots_upsert(quotes: dict[str, dict[str, Any]]) -> None:
    now = time.time()
    with _conn() as cx:
        for sym, q in quotes.items():
            s = str(sym).strip().upper()
            if not s:
                continue
            payload = json.dumps(q, ensure_ascii=False)
            cx.execute(
                """
                INSERT INTO quote_snapshots (
                    symbol, last, pre_market, post_market, err, updated_at, payload_json
                )
                VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(symbol) DO UPDATE SET
                  last = excluded.last,
                  pre_market = excluded.pre_market,
                  post_market = excluded.post_market,
                  err = excluded.err,
                  updated_at = excluded.updated_at,
                  payload_json = excluded.payload_json
                """,
                (
                    s,
                    q.get("last"),
                    q.get("preMarket"),
                    q.get("postMarket"),
                    q.get("error"),
                    now,
                    payload,
                ),
            )
        cx.commit()


def quote_snapshots_get_many(
    symbols: list[str],
    *,
    max_age_seconds: float,
) -> dict[str, dict[str, Any]]:
    """Return {SYMBOL: {last, preMarket, postMarket, error, age_seconds}} for fresh rows only."""
    if not symbols:
        return {}
    uniq = []
    seen: set[str] = set()
    for x in symbols:
        u = str(x).strip().upper()
        if u and u not in seen:
            seen.add(u)
            uniq.append(u)
    now = time.time()
    out: dict[str, dict[str, Any]] = {}
    with _conn() as cx:
        for sym in uniq:
            row = cx.execute(
                "SELECT last, pre_market, post_market, err, updated_at, payload_json FROM quote_snapshots WHERE symbol = ?",
                (sym,),
            ).fetchone()
            if not row:
                continue
            age = now - float(row["updated_at"])
            if age > max_age_seconds:
                continue
            parsed: dict[str, Any] | None = None
            raw_json = row["payload_json"]
            if raw_json:
                try:
                    parsed = json.loads(str(raw_json))
                except json.JSONDecodeError:
                    parsed = None
            if isinstance(parsed, dict) and parsed.get("symbol"):
                out[sym] = {**parsed, "age_seconds": age}
            else:
                out[sym] = {
                    "last": row["last"],
                    "preMarket": row["pre_market"],
                    "postMarket": row["post_market"],
                    "error": row["err"],
                    "age_seconds": age,
                }
    return out


# --- user prefs (single row id=1) ---


def user_prefs_get() -> dict[str, Any]:
    with _conn() as cx:
        row = cx.execute("SELECT prefs_json FROM user_prefs WHERE id = 1").fetchone()
    if not row:
        return {}
    try:
        return json.loads(row["prefs_json"] or "{}")
    except json.JSONDecodeError:
        return {}


def user_prefs_patch(patch: dict[str, Any]) -> dict[str, Any]:
    cur = user_prefs_get()
    merged = {**cur, **patch}
    with _conn() as cx:
        cx.execute(
            "UPDATE user_prefs SET prefs_json = ? WHERE id = 1",
            (json.dumps(merged, ensure_ascii=False),),
        )
        cx.commit()
    return merged
