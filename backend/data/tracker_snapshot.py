"""信号追踪：指定日三指标快照 + 后续交易日收盘价/涨跌幅。"""

from __future__ import annotations

import logging
import math
from datetime import datetime
from typing import Any

import pandas as pd

from core.config import get_chart_ohlcv_period, get_ohlcv_cache_ttl_seconds
from data.ohlcv import normalize_interval_range
from data.ohlcv_best import load_best_daily_df
from indicators.chart_snapshot import indicator_values_on_date, load_chart_daily_candles
from indicators.mid_direction import candles_to_ohlcv_df
from screener.engine import _load_scan_ohlcv

_log = logging.getLogger(__name__)

_FORWARD_OFFSETS = {
    "price_1d": 1,
    "price_2d": 2,
    "price_3d": 3,
    "price_4d": 4,
    "price_5d": 5,
    "price_1w": 5,
    "price_2w": 10,
    "price_1m": 21,
}


def _f(x: Any) -> float | None:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return v


def _parse_date(s: str) -> pd.Timestamp | None:
    try:
        return pd.Timestamp(str(s).strip()[:10])
    except Exception:
        return None


def _bar_date_key(ts: Any) -> str:
    if hasattr(ts, "strftime"):
        return ts.strftime("%Y-%m-%d")
    return str(ts)[:10]


# 远期涨跌用多窗口回退；三指标快照见 get_chart_ohlcv_period()（默认 6mo，与 K 线页一致）
_CHART_ALIGNED_PERIODS = ("6mo", "1y", "2y", "5y", "max")


def _load_daily_df(symbol: str, *, period: str | None = None) -> pd.DataFrame:
    """远期涨跌等：优先 6mo，不足 60 根再试更长窗口。"""
    sym = symbol.strip().upper()
    if not sym:
        return pd.DataFrame()
    if period:
        candles, _, _ = load_chart_daily_candles(sym, ohlcv_range=period)
        if candles:
            df = candles_to_ohlcv_df(candles)
            if not df.empty and isinstance(df.index, pd.DatetimeIndex):
                return df.sort_index()
    ttl = get_ohlcv_cache_ttl_seconds()
    for p in _CHART_ALIGNED_PERIODS:
        interval_n, period_n = normalize_interval_range("1d", p)
        candles, _ = _load_scan_ohlcv(
            sym,
            interval_n,
            period_n,
            cache_ttl_seconds=ttl,
            purpose="chart",
        )
        if not candles:
            continue
        df = candles_to_ohlcv_df(candles)
        if df.empty:
            continue
        if not isinstance(df.index, pd.DatetimeIndex):
            continue
        df = df.sort_index()
        if len(df) >= 60:
            return df
    return load_best_daily_df(symbol, purpose="chart", min_bars=60)


def indicator_snapshot_on_date(symbol: str, scan_date: str) -> dict[str, Any]:
    """扫描日三指标；与 K 线 /indicators（默认 6mo）同 candles、同 API 序列化。"""
    return indicator_values_on_date(symbol, scan_date, ohlcv_range=get_chart_ohlcv_period())


def _valid_price(px: float) -> bool:
    try:
        v = float(px)
    except (TypeError, ValueError):
        return False
    return math.isfinite(v) and v > 0


def _open_on_date(symbol: str, date: str) -> tuple[str, float] | None:
    """指定交易日（或之后最近交易日）开盘价。"""
    target = _parse_date(date)
    if target is None:
        return None
    df = _load_daily_df(symbol)
    if df.empty or "open" not in df.columns:
        return None
    dates = list(df.index)
    for i, ts in enumerate(dates):
        if pd.Timestamp(ts).normalize() >= target.normalize():
            px = float(df["open"].iloc[i])
            if not _valid_price(px):
                return None
            return _bar_date_key(dates[i]), px
    return None


def fill_pending_buy_entry(row: dict[str, Any]) -> dict[str, Any]:
    """未填买入价时：若本地已有信号日下一交易日（或已填买入日）开盘价则补全。"""
    if row.get("buy_price_filled") and row.get("buy_price") is not None:
        try:
            if _valid_price(float(row["buy_price"])):
                return {}
        except (TypeError, ValueError):
            pass
    try:
        if row.get("buy_price") is not None and _valid_price(float(row["buy_price"])):
            return {}
    except (TypeError, ValueError):
        pass
    sym = str(row.get("symbol") or "").upper()
    scan_date = str(row.get("scan_date") or "")[:10]
    if not sym or not scan_date:
        return {}
    bd = str(row.get("buy_date") or "").strip()[:10] or None
    if bd and bd.startswith("1970"):
        bd = None
    if bd:
        opened = _open_on_date(sym, bd)
        if opened:
            d, px = opened
            return {"buy_date": d, "buy_price": px, "buy_price_filled": 1}
        return {}
    nxt = _next_open_after(sym, scan_date)
    if nxt:
        d, px = nxt
        return {"buy_date": d, "buy_price": px, "buy_price_filled": 1}
    return {}


def resolve_buy_date_and_price(
    symbol: str,
    scan_date: str,
    *,
    buy_date: str | None = None,
    buy_price: float | None = None,
) -> tuple[str | None, float | None]:
    """解析买入日/买入价：均未填时默认信号日下一交易日开盘价。"""
    bd = str(buy_date or "").strip()[:10] or None
    if bd and bd.startswith("1970"):
        bd = None
    bp: float | None
    try:
        bp = float(buy_price) if buy_price is not None and float(buy_price) > 0 else None
    except (TypeError, ValueError):
        bp = None
    signal_day = str(scan_date or "").strip()[:10]
    if bp is None:
        if bd:
            opened = _open_on_date(symbol, bd)
            if opened:
                return opened
        if signal_day:
            nxt = _next_open_after(symbol, signal_day)
            if nxt:
                return nxt
        return bd, None
    if not bd and signal_day:
        nxt = _next_open_after(symbol, signal_day)
        if nxt:
            bd = nxt[0]
    return bd, bp


def _next_open_after(symbol: str, anchor_date: str) -> tuple[str, float] | None:
    """信号日下一交易日开盘价。"""
    target = _parse_date(anchor_date)
    if target is None:
        return None
    df = _load_daily_df(symbol)
    if df.empty or "open" not in df.columns:
        return None
    dates = list(df.index)
    anchor_idx = None
    for i, ts in enumerate(dates):
        if pd.Timestamp(ts).normalize() <= target.normalize():
            anchor_idx = i
        else:
            break
    if anchor_idx is None:
        return None
    j = anchor_idx + 1
    if j >= len(dates):
        return None
    px = float(df["open"].iloc[j])
    if not _valid_price(px):
        return None
    return _bar_date_key(dates[j]), px


def _anchor_index_on_or_before(dates: list, target: pd.Timestamp) -> int | None:
    anchor_idx = None
    for i, ts in enumerate(dates):
        if pd.Timestamp(ts).normalize() <= target.normalize():
            anchor_idx = i
        else:
            break
    return anchor_idx


def _resolve_entry_index(
    dates: list,
    scan_date: str,
    buy_date: str | None = None,
) -> tuple[int | None, int | None]:
    """信号日索引 + 买入日索引（默认信号日下一交易日，对应「次日操作」）。"""
    target = _parse_date(scan_date)
    if target is None:
        return None, None
    signal_idx = _anchor_index_on_or_before(dates, target)
    if signal_idx is None:
        return None, None
    if buy_date:
        bd = _parse_date(buy_date)
        if bd is not None:
            for j in range(signal_idx + 1, len(dates)):
                if pd.Timestamp(dates[j]).normalize() >= bd.normalize():
                    return signal_idx, j
            return signal_idx, None
    entry_idx = signal_idx + 1
    if entry_idx >= len(dates):
        return signal_idx, None
    return signal_idx, entry_idx


def forward_prices_from_scan(
    symbol: str,
    scan_date: str,
    buy_price: float | None,
    *,
    buy_date: str | None = None,
) -> dict[str, Any]:
    """自买入日（默认信号日下一交易日）起第 N 个交易日收盘价及相对 buy_price 的涨跌幅。"""
    target = _parse_date(scan_date)
    if target is None:
        return {}
    df = _load_daily_df(symbol)
    if df.empty:
        return {}
    dates = list(df.index)
    _, entry_idx = _resolve_entry_index(dates, scan_date, buy_date)
    if entry_idx is None:
        return {}
    out: dict[str, Any] = {}
    bp = float(buy_price) if buy_price is not None and buy_price > 0 else None
    for key, off in _FORWARD_OFFSETS.items():
        j = entry_idx + off
        if j < len(dates):
            px = float(df["close"].iloc[j])
            out[key] = px
            ret_key = key.replace("price_", "return_")
            if bp:
                out[ret_key] = round((px - bp) / bp * 100.0, 2)
    if buy_date:
        out["buy_date"] = str(buy_date)[:10]
    elif entry_idx < len(dates):
        out["buy_date"] = _bar_date_key(dates[entry_idx])
    return out


def enrich_tracker_row(row: dict[str, Any]) -> dict[str, Any]:
    """刷新远期价格/收益并写回可序列化字段。"""
    out = dict(row)
    pending = fill_pending_buy_entry(out)
    if pending:
        out.update(pending)
    sym = str(out.get("symbol") or "").upper()
    scan_date = str(out.get("scan_date") or "")[:10]
    buy_date = str(out.get("buy_date") or "")[:10] or None
    buy_price = out.get("buy_price")
    try:
        bp = float(buy_price) if buy_price is not None else None
    except (TypeError, ValueError):
        bp = None
    if not bp or not _valid_price(bp):
        df = _load_daily_df(sym)
        last_bar = _bar_date_key(df.index[-1]) if not df.empty else "?"
        out["forward_note"] = (
            f"买入价未填（本地日线末根 {last_bar}）。"
            "未买入时可先只记信号日；开盘后点「刷新涨跌」或「重算扫描日信号」将尝试取信号日次日开盘价。"
            "若已买入请编辑填写实际买入日/价。"
        )
        return out
    fwd = forward_prices_from_scan(sym, scan_date, bp, buy_date=buy_date)
    out.update(fwd)
    df = _load_daily_df(sym)
    if not any(
        out.get(k) is not None for k in ("return_1d", "return_2d", "return_3d", "return_1w")
    ):
        last_bar = _bar_date_key(df.index[-1]) if not df.empty else "?"
        out["forward_note"] = (
            f"暂无涨跌数据（本地日线末根 {last_bar}）。请确认 backend/.env 代理可用，"
            "或在扫描页预热后再刷新；买入日须为有效交易日。"
            "涨跌自「买入日」（默认信号日下一交易日）起算。"
        )
    return out
