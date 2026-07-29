"""Lightweight last / extended-hours snapshot via yfinance (sync; use from thread pool)."""

from __future__ import annotations

import logging
import math
import time as time_mod
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from datetime import time as dt_time
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

from core.config import get_yfinance_proxy_url
from data.market_calendar import us_equity_market_phase
from data.ohlcv import _build_yfinance_session, yahoo_equity_ticker

_log = logging.getLogger(__name__)
_ET = ZoneInfo("America/New_York")


def _finite_or_none(x: Any) -> float | None:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _last_close_from_hist(hist: pd.DataFrame) -> float | None:
    if hist is None or hist.empty:
        return None
    row = hist.iloc[-1]
    for col in hist.columns:
        name = col if not isinstance(col, tuple) else col[-1]
        if str(name) == "Close":
            try:
                raw = float(row[col])
                return raw if math.isfinite(raw) else None
            except (TypeError, ValueError):
                return None
    return None


def _bar_close(row: Any) -> float | None:
    for col in ("Close", "close"):
        if col in getattr(row, "index", []):
            return _finite_or_none(row[col])
    try:
        return _finite_or_none(row["Close"])
    except Exception:
        return None


def _bar_volume(row: Any) -> float | None:
    for col in ("Volume", "volume"):
        if col in getattr(row, "index", []):
            return _finite_or_none(row[col])
    return None


def _et_session_date(et: pd.Timestamp) -> date:
    """美东时段归属交易日：4:00 前仍算前一自然日对应的夜盘/盘前。"""
    d = et.date()
    if et.time() < dt_time(4, 0):
        return d - timedelta(days=1)
    return d


def _current_et_session_date(now: datetime | None = None) -> date:
    et_now = now or datetime.now(_ET)
    return _et_session_date(pd.Timestamp(et_now))


def _to_et(ts: Any) -> pd.Timestamp | None:
    try:
        t = pd.Timestamp(ts)
        if t.tzinfo is not None:
            return t.tz_convert(_ET)
        return t.tz_localize("UTC").tz_convert(_ET)
    except Exception:
        return None


def _today_intraday_extended(
    t: yf.Ticker,
) -> tuple[
    float | None,
    float | None,
    pd.Timestamp | None,
    pd.Timestamp | None,
    bool,
    bool,
]:
    """当日美东 1 分钟线最新盘前/盘后成交价（与券商盘前报价更接近）。"""
    try:
        hist = t.history(period="1d", interval="1m", prepost=True, auto_adjust=False)
    except Exception as e:
        _log.debug("intraday 1m %s: %s", getattr(t, "ticker", ""), e)
        return None, None, None, None, False, False
    if hist is None or hist.empty:
        return None, None, None, None, False, False

    session_day = _current_et_session_date()
    pre_last = post_last = None
    pre_ts = post_ts = None
    saw_pre_bar = False
    saw_post_bar = False
    for ts, row in hist.iterrows():
        et = _to_et(ts)
        if et is None:
            continue
        if _et_session_date(et) != session_day:
            continue
        hm = et.time()
        cl = _bar_close(row)
        if cl is None:
            continue
        vol = _bar_volume(row)
        if dt_time(4, 0) <= hm < dt_time(9, 30):
            saw_pre_bar = True
            if vol is not None and vol <= 0:
                continue
            pre_ts, pre_last = et, cl
        elif dt_time(16, 0) <= hm < dt_time(20, 0):
            saw_post_bar = True
            if vol is not None and vol <= 0:
                continue
            post_ts, post_last = et, cl
    return pre_last, post_last, pre_ts, post_ts, saw_pre_bar, saw_post_bar


def _recent_extended_closes(t: yf.Ticker) -> tuple[float | None, float | None, pd.Timestamp | None, pd.Timestamp | None]:
    """最近盘前/盘后成交价及时间戳（非盘中时段显示上一段延长交易收盘价）。"""
    pre_last = post_last = None
    pre_ts = post_ts = None
    try:
        hist = t.history(period="5d", interval="1h", prepost=True, auto_adjust=False)
    except Exception as e:
        _log.debug("extended 1h history %s: %s", getattr(t, "ticker", ""), e)
        return None, None, None, None
    if hist is None or hist.empty:
        return None, None, None, None
    session_day = _current_et_session_date()
    pre_candidates: list[tuple[pd.Timestamp, float]] = []
    post_candidates: list[tuple[pd.Timestamp, float]] = []
    for ts, row in hist.iterrows():
        et = _to_et(ts)
        if et is None:
            continue
        hm = et.time()
        cl = _bar_close(row)
        if cl is None:
            continue
        vol = _bar_volume(row)
        if vol is not None and vol <= 0:
            continue
        if dt_time(4, 0) <= hm < dt_time(9, 30):
            pre_candidates.append((et, cl))
        elif dt_time(16, 0) <= hm < dt_time(20, 0):
            post_candidates.append((et, cl))
    if pre_candidates:
        same_day = [c for c in pre_candidates if _et_session_date(c[0]) == session_day]
        pre_ts, pre_last = (same_day or pre_candidates)[-1]
    if post_candidates:
        same_day = [c for c in post_candidates if _et_session_date(c[0]) == session_day]
        post_ts, post_last = (same_day or post_candidates)[-1]
    return pre_last, post_last, pre_ts, post_ts


def _pick_extended_price(*prices: float | None) -> float | None:
    """延长交易价：优先 v7 quote，其次 fast_info，1 分钟线作补充。"""
    for px in prices:
        if px is not None and px > 0:
            return px
    return None


def resolve_extended_quote_hint(
    *,
    pre_market: float | None,
    post_market: float | None,
    pre_market_last: float | None,
    post_market_last: float | None,
    pre_market_ts: pd.Timestamp | None = None,
    post_market_ts: pd.Timestamp | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """按当前美东交易时段选择应展示的盘前/盘后价与中文标签。"""
    from datetime import datetime as dt

    phase = us_equity_market_phase(now=now or dt.now(_ET))
    hint: str | None = None
    price: float | None = None

    if phase == "pre":
        if pre_market is not None and pre_market > 0:
            hint, price = "盘前", pre_market
        elif pre_market_last is not None and pre_market_last > 0:
            hint, price = "最近盘前", pre_market_last
    elif phase == "post":
        if post_market is not None and post_market > 0:
            hint, price = "盘后", post_market
        elif post_market_last is not None and post_market_last > 0:
            hint, price = "最近盘后", post_market_last
    elif phase == "regular":
        pass
    else:
        candidates: list[tuple[pd.Timestamp, str, float]] = []
        if post_market is not None and post_market > 0:
            ts = post_market_ts or pd.Timestamp.now(tz=_ET)
            candidates.append((ts, "盘后", post_market))
        if pre_market is not None and pre_market > 0:
            ts = pre_market_ts or pd.Timestamp.now(tz=_ET)
            candidates.append((ts, "盘前", pre_market))
        if post_market_last is not None and post_market_last > 0:
            ts = post_market_ts or pd.Timestamp.min.tz_localize(_ET)
            candidates.append((ts, "最近盘后", post_market_last))
        if pre_market_last is not None and pre_market_last > 0:
            ts = pre_market_ts or pd.Timestamp.min.tz_localize(_ET)
            candidates.append((ts, "最近盘前", pre_market_last))
        if candidates:
            _, hint, price = max(candidates, key=lambda x: x[0])

    extended_hint_zh = f"{hint} {price:.2f}" if hint and price is not None else None
    return {
        "marketPhase": phase,
        "extendedHintZh": extended_hint_zh,
        "extendedPrice": price,
    }


def fetch_market_snapshot(symbol: str) -> dict[str, Any]:
    """最近收盘价/现价（不含盘前/盘后）。"""
    sym = symbol.strip().upper()
    if not sym:
        return {
            "symbol": "",
            "last": None,
            "error": "empty symbol",
        }

    session = None
    try:
        proxy = get_yfinance_proxy_url()
        session = _build_yfinance_session(proxy)
        t = yf.Ticker(yahoo_equity_ticker(sym), session=session)
        last: float | None = None
        err: str | None = None

        try:
            fi = t.fast_info
            last = _finite_or_none(
                getattr(fi, "last_price", None)
                or getattr(fi, "regular_market_price", None)
                or getattr(fi, "last", None)
            )
        except Exception:
            pass

        if last is None:
            try:
                hist = t.history(period="5d", interval="1d", auto_adjust=True)
                last = _last_close_from_hist(hist)
            except Exception as e:
                err = str(e)
                _log.debug("quick_quote history %s: %s", sym, e)

        out: dict[str, Any] = {
            "symbol": sym,
            "last": _finite_or_none(last),
        }
        if err and last is None:
            out["error"] = err
        return out
    except Exception as e:
        _log.warning("fetch_market_snapshot failed %s: %s", sym, e)
        return {
            "symbol": sym,
            "last": None,
            "error": str(e),
        }
    finally:
        if session is not None:
            try:
                session.close()
            except Exception:
                pass


def fetch_last_prices_batch(symbols: list[str], *, max_workers: int = 6) -> dict[str, dict[str, Any]]:
    """Deduplicated upper symbols; parallel yfinance snapshots."""
    uniq: list[str] = []
    seen: set[str] = set()
    for s in symbols:
        u = (s or "").strip().upper()
        if u and u not in seen:
            seen.add(u)
            uniq.append(u)
    out: dict[str, dict[str, Any]] = {}
    if not uniq:
        return out
    workers = max(1, min(max_workers, len(uniq)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(fetch_market_snapshot, sym): sym for sym in uniq}
        for fut in as_completed(futs):
            sym = futs[fut]
            try:
                out[sym] = fut.result()
            except Exception as e:
                _log.warning("fetch_last_prices_batch %s: %s", sym, e)
                out[sym] = {
                    "symbol": sym,
                    "last": None,
                    "preMarket": None,
                    "postMarket": None,
                    "preMarketLast": None,
                    "postMarketLast": None,
                    "error": str(e),
                }
    return out


def ohlcv_cache_last_close(symbol: str) -> float | None:
    """预热/扫描 SQLite 日线末收，作 Yahoo 现价失败时的回退。"""
    sym = (symbol or "").strip().upper()
    if not sym:
        return None
    try:
        from core.config import get_ohlcv_cache_ttl_seconds
        from data.ohlcv import normalize_interval_range
        from screener.engine import _load_scan_ohlcv

        interval, period = normalize_interval_range("1d", "5d")
        df, _ = _load_scan_ohlcv(
            sym,
            interval,
            period,
            cache_ttl_seconds=get_ohlcv_cache_ttl_seconds(),
            purpose="scan",
        )
        if df is None or df.empty:
            return None
        return _finite_or_none(float(df["close"].iloc[-1]))
    except Exception as e:
        _log.debug("ohlcv_cache_last_close %s: %s", sym, e)
        return None


def resolve_live_price(symbol: str, fallback: float | None = None) -> float:
    """优先缓存/实时报价，否则回退到日线末收。"""
    from core.config import get_quote_snapshot_max_age_seconds
    from db.prd_cache import quote_snapshots_get_many

    sym = (symbol or "").strip().upper()
    if not sym:
        return float(fallback or 0.0)
    try:
        cached = quote_snapshots_get_many([sym], max_age_seconds=get_quote_snapshot_max_age_seconds())
        c = cached.get(sym)
        if c:
            lp = _finite_or_none(c.get("last"))
            if lp is not None:
                return lp
        live = fetch_last_prices_batch([sym])
        lp = _finite_or_none(live.get(sym, {}).get("last"))
        if lp is not None:
            return lp
    except Exception:
        pass
    if fallback is not None and fallback > 0:
        return float(fallback)
    return 0.0
