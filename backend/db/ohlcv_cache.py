"""SQLite TTL cache for OHLCV JSON payloads (sync API; call via asyncio.to_thread)."""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Any

from data.market_calendar import candle_last_day_key, et_session_day_key, is_us_equity_post_close
from db.paths import sqlite_db_path

_CREATE_SQL = """
CREATE TABLE IF NOT EXISTS ohlcv_cache (
  symbol TEXT NOT NULL,
  interval TEXT NOT NULL,
  range_key TEXT NOT NULL,
  expires_at REAL NOT NULL,
  payload TEXT NOT NULL,
  PRIMARY KEY (symbol, interval, range_key)
);
"""


def _conn() -> sqlite3.Connection:
    path = sqlite_db_path()
    conn = sqlite3.connect(str(path), check_same_thread=False, timeout=30.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=30000;")
    return conn


def init_ohlcv_cache_table() -> None:
    with _conn() as c:
        c.executescript(_CREATE_SQL)


def _decode_payload_full(payload: str) -> tuple[list[dict[str, Any]], str | None, dict[str, Any]]:
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        return [], None, {}
    if isinstance(data, list):
        return data, None, {}
    if isinstance(data, dict) and isinstance(data.get("candles"), list):
        prov = data.get("provider")
        meta = data.get("meta")
        return data["candles"], prov if isinstance(prov, str) else None, meta if isinstance(meta, dict) else {}
    return [], None, {}


def _decode_payload(payload: str) -> tuple[list[dict[str, Any]], str | None]:
    candles, provider, _meta = _decode_payload_full(payload)
    return candles, provider


def _cache_meta_for_candles(candles: list[dict[str, Any]], *, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "lastBarKey": candle_last_day_key(candles),
        "fetchedAt": time.time(),
        "sessionDay": et_session_day_key(),
        "postClose": is_us_equity_post_close(),
    }
    if extra:
        meta.update(extra)
    return meta


def get_cached_with_meta_full(
    symbol: str,
    interval: str,
    range_key: str,
    *,
    allow_stale: bool = False,
) -> tuple[list[dict[str, Any]] | None, str | None, dict[str, Any], bool]:
    """Returns (candles, provider, meta, is_stale)."""
    init_ohlcv_cache_table()
    now = time.time()
    with _conn() as c:
        row = c.execute(
            "SELECT payload, expires_at FROM ohlcv_cache WHERE symbol=? AND interval=? AND range_key=?",
            (symbol.upper(), interval, range_key),
        ).fetchone()
        if not row:
            return None, None, {}, False
        payload, expires_at = row
        is_stale = expires_at <= now
        if is_stale and not allow_stale:
            return None, None, {}, False
        candles, provider, meta = _decode_payload_full(payload)
        if not candles:
            return None, None, {}, False
        return candles, provider, meta, is_stale


def get_best_cached_ohlcv(
    symbol: str,
    interval: str = "1d",
) -> tuple[list[dict[str, Any]], str | None, str | None]:
    """返回该代码在缓存中最长的一条 OHLCV（含已过期），用于回测/追踪复用扫描预热数据。"""
    init_ohlcv_cache_table()
    sym = symbol.strip().upper()
    if not sym:
        return [], None, None
    best: list[dict[str, Any]] = []
    best_provider: str | None = None
    best_key: str | None = None
    with _conn() as c:
        rows = c.execute(
            "SELECT range_key, payload FROM ohlcv_cache WHERE symbol=? AND interval=?",
            (sym, interval),
        ).fetchall()
    for range_key, payload in rows:
        candles, provider, _meta = _decode_payload_full(payload)
        if candles and len(candles) > len(best):
            best = candles
            best_provider = provider
            best_key = str(range_key)
    return best, best_provider, best_key


def get_cached(symbol: str, interval: str, range_key: str) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Returns (candles, provider) or (None, None) on miss/expired."""
    candles, provider, _stale = get_cached_with_meta(symbol, interval, range_key, allow_stale=False)
    return candles, provider


def symbol_has_any_ohlcv_cache(symbol: str, *, interval: str = "1d") -> bool:
    """True if SQLite has any cached daily bars for symbol (incl. expired)."""
    init_ohlcv_cache_table()
    sym = symbol.strip().upper()
    if not sym:
        return False
    with _conn() as c:
        row = c.execute(
            "SELECT 1 FROM ohlcv_cache WHERE symbol=? AND interval=? LIMIT 1",
            (sym, interval),
        ).fetchone()
        return row is not None


def get_cached_with_meta(
    symbol: str,
    interval: str,
    range_key: str,
    *,
    allow_stale: bool = False,
) -> tuple[list[dict[str, Any]] | None, str | None, bool]:
    """
    Returns (candles, provider, is_stale).
    When allow_stale=True, returns expired rows without deleting (for merge refresh).
    """
    candles, provider, _meta, is_stale = get_cached_with_meta_full(
        symbol, interval, range_key, allow_stale=allow_stale
    )
    return candles, provider, is_stale


def set_cached(
    symbol: str,
    interval: str,
    range_key: str,
    ttl_seconds: int,
    candles: list[dict[str, Any]],
    provider: str,
    *,
    meta_extra: dict[str, Any] | None = None,
) -> None:
    init_ohlcv_cache_table()
    expires_at = time.time() + max(60, ttl_seconds)
    envelope = {
        "provider": provider,
        "candles": candles,
        "meta": _cache_meta_for_candles(candles, extra=meta_extra),
    }
    payload = json.dumps(envelope, ensure_ascii=False)
    with _conn() as c:
        c.execute(
            """
            INSERT INTO ohlcv_cache(symbol, interval, range_key, expires_at, payload)
            VALUES(?,?,?,?,?)
            ON CONFLICT(symbol, interval, range_key) DO UPDATE SET
              expires_at=excluded.expires_at,
              payload=excluded.payload
            """,
            (symbol.upper(), interval, range_key, expires_at, payload),
        )
