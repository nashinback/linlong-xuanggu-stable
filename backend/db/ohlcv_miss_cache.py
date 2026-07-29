"""当日 OHLCV 无数据负缓存：预热/扫描确认过无行情后，当日不再重复请求。"""

from __future__ import annotations

import sqlite3
import time
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from data.market_calendar import et_session_day_key, parse_day_key
from db.paths import sqlite_db_path

_ET = ZoneInfo("America/New_York")

_CREATE_SQL = """
CREATE TABLE IF NOT EXISTS ohlcv_miss_cache (
  symbol TEXT NOT NULL,
  interval TEXT NOT NULL,
  range_key TEXT NOT NULL,
  session_day TEXT NOT NULL,
  reason TEXT,
  expires_at REAL NOT NULL,
  PRIMARY KEY (symbol, interval, range_key, session_day)
);
"""


def _conn() -> sqlite3.Connection:
    path = sqlite_db_path()
    conn = sqlite3.connect(str(path), check_same_thread=False, timeout=30.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=30000;")
    return conn


def init_ohlcv_miss_cache_table() -> None:
    with _conn() as c:
        c.executescript(_CREATE_SQL)


def _session_expires_at(session_day: str) -> float:
    d = parse_day_key(session_day)
    if not d:
        return time.time() + 24 * 3600
    next_midnight = datetime(d.year, d.month, d.day, tzinfo=_ET) + timedelta(days=1)
    return next_midnight.timestamp()


def mark_ohlcv_miss(
    symbol: str,
    interval: str,
    range_key: str,
    reason: str = "no OHLCV",
    *,
    session_day: str | None = None,
) -> None:
    init_ohlcv_miss_cache_table()
    sym = symbol.upper().strip()
    day = session_day or et_session_day_key()
    expires_at = _session_expires_at(day)
    with _conn() as c:
        c.execute(
            """
            INSERT INTO ohlcv_miss_cache(symbol, interval, range_key, session_day, reason, expires_at)
            VALUES(?,?,?,?,?,?)
            ON CONFLICT(symbol, interval, range_key, session_day) DO UPDATE SET
              reason=excluded.reason,
              expires_at=excluded.expires_at
            """,
            (sym, interval, range_key, day, reason[:500], expires_at),
        )


def is_ohlcv_miss(
    symbol: str,
    interval: str,
    range_key: str,
    *,
    session_day: str | None = None,
) -> bool:
    init_ohlcv_miss_cache_table()
    sym = symbol.upper().strip()
    day = session_day or et_session_day_key()
    now = time.time()
    with _conn() as c:
        row = c.execute(
            """
            SELECT expires_at FROM ohlcv_miss_cache
            WHERE symbol=? AND interval=? AND range_key=? AND session_day=?
            """,
            (sym, interval, range_key, day),
        ).fetchone()
        if not row:
            return False
        expires_at = float(row[0])
        if expires_at <= now:
            c.execute(
                """
                DELETE FROM ohlcv_miss_cache
                WHERE symbol=? AND interval=? AND range_key=? AND session_day=?
                """,
                (sym, interval, range_key, day),
            )
            return False
        return True


def clear_ohlcv_miss(symbol: str, interval: str, range_key: str, *, session_day: str | None = None) -> None:
    init_ohlcv_miss_cache_table()
    sym = symbol.upper().strip()
    day = session_day or et_session_day_key()
    with _conn() as c:
        c.execute(
            """
            DELETE FROM ohlcv_miss_cache
            WHERE symbol=? AND interval=? AND range_key=? AND session_day=?
            """,
            (sym, interval, range_key, day),
        )
