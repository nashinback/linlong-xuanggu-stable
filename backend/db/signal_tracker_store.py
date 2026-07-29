"""信号追踪器 SQLite 存储。"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

from db.paths import sqlite_db_path

_TRACKER_QUICK_TAGS = (
    "日线周线共振",
    "财报前",
    "大盘走弱",
    "成交量异常",
    "跟随大盘",
    "麟龙标准买入",
)


def _connect() -> sqlite3.Connection:
    path = sqlite_db_path()
    cx = sqlite3.connect(str(path), check_same_thread=False)
    cx.row_factory = sqlite3.Row
    return cx


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def init_signal_tracker_table() -> None:
    with _connect() as cx:
        cx.execute(
            """
            CREATE TABLE IF NOT EXISTS signal_tracker (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                company_name TEXT,
                scan_date TEXT NOT NULL,
                scan_close_price REAL,
                buy_price REAL,
                buy_price_filled INTEGER DEFAULT 0,
                diff_value REAL,
                juece_value REAL,
                sat_value REAL,
                triggered_signals TEXT,
                price_1d REAL,
                price_2d REAL,
                price_1w REAL,
                price_2w REAL,
                price_1m REAL,
                return_1d REAL,
                return_2d REAL,
                return_1w REAL,
                return_2w REAL,
                return_1m REAL,
                comment TEXT,
                quick_tags TEXT,
                followup_note TEXT,
                sell_date TEXT,
                sell_price REAL,
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now'))
            )
            """
        )
        cols = {row[1] for row in cx.execute("PRAGMA table_info(signal_tracker)")}
        if "sell_date" not in cols:
            cx.execute("ALTER TABLE signal_tracker ADD COLUMN sell_date TEXT")
        if "sell_price" not in cols:
            cx.execute("ALTER TABLE signal_tracker ADD COLUMN sell_price REAL")
        if "buy_date" not in cols:
            cx.execute("ALTER TABLE signal_tracker ADD COLUMN buy_date TEXT")
        for col, typ in (
            ("price_3d", "REAL"),
            ("price_4d", "REAL"),
            ("price_5d", "REAL"),
            ("return_3d", "REAL"),
            ("return_4d", "REAL"),
            ("return_5d", "REAL"),
            ("chart_tags_json", "TEXT"),
        ):
            if col not in cols:
                cx.execute(f"ALTER TABLE signal_tracker ADD COLUMN {col} {typ}")
        cx.execute(
            "CREATE INDEX IF NOT EXISTS idx_signal_tracker_symbol ON signal_tracker(symbol)"
        )
        cx.execute(
            "CREATE INDEX IF NOT EXISTS idx_signal_tracker_scan_date ON signal_tracker(scan_date)"
        )
        cx.commit()


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    for key in ("triggered_signals", "quick_tags"):
        raw = d.get(key)
        if isinstance(raw, str) and raw.strip():
            try:
                d[key] = json.loads(raw)
            except json.JSONDecodeError:
                d[key] = []
        elif raw is None:
            d[key] = []
    raw_chart = d.pop("chart_tags_json", None)
    try:
        d["chart_tags"] = json.loads(raw_chart or "[]")
    except json.JSONDecodeError:
        d["chart_tags"] = []
    d["buy_price_filled"] = bool(d.get("buy_price_filled"))
    return d


def tracker_list() -> list[dict[str, Any]]:
    init_signal_tracker_table()
    with _connect() as cx:
        rows = cx.execute(
            """
            SELECT * FROM signal_tracker
            ORDER BY scan_date DESC, id DESC
            """
        ).fetchall()
    return [_row_to_dict(r) for r in rows]


def tracker_get(row_id: int) -> dict[str, Any] | None:
    init_signal_tracker_table()
    with _connect() as cx:
        row = cx.execute("SELECT * FROM signal_tracker WHERE id = ?", (row_id,)).fetchone()
    return _row_to_dict(row) if row else None


def tracker_find_duplicate(
    symbol: str,
    scan_date: str,
    buy_price: float,
    *,
    buy_date: str | None = None,
) -> dict[str, Any] | None:
    """同代码 + 信号日 + 买入日（若有）+ 买入价完全相同则视为重复。"""
    init_signal_tracker_table()
    sym = symbol.strip().upper()
    sd = str(scan_date).strip()[:10]
    bd = str(buy_date).strip()[:10] if buy_date else None
    try:
        bp = round(float(buy_price), 4)
    except (TypeError, ValueError):
        return None
    with _connect() as cx:
        if bd:
            row = cx.execute(
                """
                SELECT id, symbol, scan_date, buy_date, buy_price
                FROM signal_tracker
                WHERE symbol = ? AND scan_date = ? AND buy_date = ? AND ROUND(buy_price, 4) = ?
                LIMIT 1
                """,
                (sym, sd, bd, bp),
            ).fetchone()
        else:
            row = cx.execute(
                """
                SELECT id, symbol, scan_date, buy_date, buy_price
                FROM signal_tracker
                WHERE symbol = ? AND scan_date = ? AND (buy_date IS NULL OR buy_date = '')
                  AND ROUND(buy_price, 4) = ?
                LIMIT 1
                """,
                (sym, sd, bp),
            ).fetchone()
    return dict(row) if row else None


def tracker_find_pending_duplicate(symbol: str, scan_date: str) -> dict[str, Any] | None:
    """同代码 + 信号日，已有一条待填买入价的记录。"""
    init_signal_tracker_table()
    sym = symbol.strip().upper()
    sd = str(scan_date).strip()[:10]
    with _connect() as cx:
        row = cx.execute(
            """
            SELECT id, symbol, scan_date, buy_price, buy_price_filled
            FROM signal_tracker
            WHERE symbol = ? AND scan_date = ?
              AND (buy_price IS NULL OR buy_price_filled = 0 OR buy_price <= 0)
            LIMIT 1
            """,
            (sym, sd),
        ).fetchone()
    return dict(row) if row else None


def tracker_create(data: dict[str, Any]) -> dict[str, Any]:
    init_signal_tracker_table()
    now = _utc_now()
    sym = str(data.get("symbol") or "").strip().upper()
    scan_date = str(data.get("scan_date") or "").strip()[:10]
    if not sym or not scan_date or scan_date.startswith("1970"):
        raise ValueError("请填写有效的股票代码与买入日期（YYYY-MM-DD）")
    buy_price = data.get("buy_price")
    buy_filled = bool(data.get("buy_price_filled"))
    if not buy_filled and buy_price is not None:
        try:
            buy_filled = float(buy_price) > 0
        except (TypeError, ValueError):
            buy_filled = False
    if buy_filled:
        dup = tracker_find_duplicate(
            sym,
            scan_date,
            float(buy_price),
            buy_date=str(data.get("buy_date") or "")[:10] or None,
        )
        if dup:
            raise ValueError(
                f"重复记录：{sym} 在 {scan_date} 买入价 {float(buy_price):.4f} 已存在（id={dup['id']}）"
            )
    else:
        dup = tracker_find_pending_duplicate(sym, scan_date)
        if dup:
            raise ValueError(
                f"重复记录：{sym} 信号日 {scan_date} 已有待填买入价记录（id={dup['id']}）"
            )
    buy_filled_int = 1 if buy_filled else 0
    tags = data.get("quick_tags") or []
    chart_tags = data.get("chart_tags") or []
    signals = data.get("triggered_signals") or []
    with _connect() as cx:
        cur = cx.execute(
            """
            INSERT INTO signal_tracker (
                symbol, company_name, scan_date, buy_date, scan_close_price, buy_price, buy_price_filled,
                diff_value, juece_value, sat_value, triggered_signals,
                price_1d, price_2d, price_3d, price_4d, price_5d, price_1w, price_2w, price_1m,
                return_1d, return_2d, return_3d, return_4d, return_5d, return_1w, return_2w, return_1m,
                comment, quick_tags, chart_tags_json, followup_note, created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                sym,
                data.get("company_name"),
                scan_date,
                data.get("buy_date"),
                data.get("scan_close_price"),
                buy_price,
                buy_filled_int,
                data.get("diff_value"),
                data.get("juece_value"),
                data.get("sat_value"),
                json.dumps(signals, ensure_ascii=False),
                data.get("price_1d"),
                data.get("price_2d"),
                data.get("price_3d"),
                data.get("price_4d"),
                data.get("price_5d"),
                data.get("price_1w"),
                data.get("price_2w"),
                data.get("price_1m"),
                data.get("return_1d"),
                data.get("return_2d"),
                data.get("return_3d"),
                data.get("return_4d"),
                data.get("return_5d"),
                data.get("return_1w"),
                data.get("return_2w"),
                data.get("return_1m"),
                data.get("comment"),
                json.dumps(tags, ensure_ascii=False) if tags else "[]",
                json.dumps(chart_tags, ensure_ascii=False) if chart_tags else "[]",
                data.get("followup_note"),
                now,
                now,
            ),
        )
        cx.commit()
        rid = int(cur.lastrowid)
    out = tracker_get(rid)
    if not out:
        raise RuntimeError("tracker insert failed")
    return out


def tracker_update(row_id: int, patch: dict[str, Any]) -> dict[str, Any]:
    init_signal_tracker_table()
    allowed = {
        "scan_date",
        "buy_price",
        "buy_price_filled",
        "buy_date",
        "comment",
        "quick_tags",
        "followup_note",
        "sell_date",
        "sell_price",
        "scan_close_price",
        "diff_value",
        "juece_value",
        "sat_value",
        "triggered_signals",
        "price_1d",
        "price_2d",
        "price_3d",
        "price_4d",
        "price_5d",
        "price_1w",
        "price_2w",
        "price_1m",
        "return_1d",
        "return_2d",
        "return_3d",
        "return_4d",
        "return_5d",
        "return_1w",
        "return_2w",
        "return_1m",
        "company_name",
    }
    sets: list[str] = []
    vals: list[Any] = []
    for k, v in patch.items():
        if k not in allowed:
            continue
        if k == "quick_tags" or k == "triggered_signals":
            v = json.dumps(v or [], ensure_ascii=False)
        if k == "buy_price":
            if v is not None:
                patch.setdefault("buy_price_filled", 1)
        sets.append(f"{k} = ?")
        vals.append(v)
    if "buy_price_filled" in patch and "buy_price_filled" not in [s.split()[0] for s in sets]:
        sets.append("buy_price_filled = ?")
        vals.append(1 if patch["buy_price_filled"] else 0)
    if not sets:
        row = tracker_get(row_id)
        if not row:
            raise KeyError("not found")
        return row
    sets.append("updated_at = ?")
    vals.append(_utc_now())
    vals.append(row_id)
    with _connect() as cx:
        cur = cx.execute(
            f"UPDATE signal_tracker SET {', '.join(sets)} WHERE id = ?",
            vals,
        )
        cx.commit()
        if cur.rowcount == 0:
            raise KeyError("not found")
    out = tracker_get(row_id)
    if not out:
        raise KeyError("not found")
    return out


def tracker_delete(row_id: int) -> bool:
    init_signal_tracker_table()
    with _connect() as cx:
        cur = cx.execute("DELETE FROM signal_tracker WHERE id = ?", (row_id,))
        cx.commit()
        return cur.rowcount > 0


def default_quick_tags() -> list[str]:
    return list(_TRACKER_QUICK_TAGS)
