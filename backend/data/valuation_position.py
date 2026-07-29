"""PE/PB 相对 5 年历史中枢的仓位建议（价值参考，不决定买卖时机）。"""

from __future__ import annotations

import logging
import statistics
import threading
import time
from typing import Any

import pandas as pd
import yfinance as yf

from core.config import get_yfinance_proxy_url
from data.ohlcv import _build_yfinance_session, yahoo_equity_ticker
from data.yahoo_quote_summary import resolve_pe_pb_metrics, resolve_sector_industry

_log = logging.getLogger(__name__)

_fundamentals_sem = threading.Semaphore(2)
_fundamentals_lock = threading.Lock()
_fundamentals_last_at = 0.0

IGNORE_PB_SECTORS = frozenset({"Technology", "Communication Services", "Healthcare"})
IGNORE_PB_INDUSTRY_KEYWORDS = frozenset({
    "auto manufacturers",
    "automobiles",
    "electric vehicles",
    "internet content",
    "semiconductors",
})
IGNORE_PE_INDUSTRY_KEYWORDS = frozenset({"biotechnology", "biotech"})

TIER_COLORS = {
    "deep_green": "#1b5e20",
    "green": "#2e7d32",
    "white": "#eeeeee",
    "light_orange": "#ffb74d",
    "orange": "#f57c00",
    "red": "#c62828",
    "gray": "#9e9e9e",
}


def _f(x: Any) -> float | None:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if v != v:
        return None
    return v


def _median(vals: list[float]) -> float | None:
    clean = [v for v in vals if v is not None and v > 0 and v == v]
    if not clean:
        return None
    return float(statistics.median(clean))


def _date_label_score(labels: Any) -> int:
    score = 0
    for x in list(labels)[: min(24, len(labels))]:
        try:
            pd.Timestamp(x)
            score += 1
        except Exception:
            pass
    return score


def _normalize_financial_df(df: pd.DataFrame | None) -> pd.DataFrame | None:
    """yfinance 财报：指标在 index、日期在 columns。勿按行列数量盲目转置。"""
    if df is None or df.empty:
        return None
    idx_score = _date_label_score(df.index)
    col_score = _date_label_score(df.columns)
    if col_score > idx_score:
        return df
    if idx_score > col_score:
        try:
            out = df.T
            return out if not out.empty else df
        except Exception:
            return df
    return df


def _quotes_from_fast_info(
    t: yf.Ticker, *, current_price: float | None = None
) -> tuple[float | None, float | None, float | None]:
    """fast_info 回退；PE 仅用 price/TTM EPS，不用 trailing_pe 字段。"""
    pe = pb = eps = None
    try:
        fi = t.fast_info
        pb = _f(getattr(fi, "price_to_book", None))
        eps = _f(getattr(fi, "trailing_eps", None) or getattr(fi, "eps", None))
        bv = _f(getattr(fi, "book_value", None))
        last = current_price
        if last is None:
            try:
                last = _f(
                    getattr(fi, "last_price", None)
                    or getattr(fi, "regular_market_price", None)
                    or getattr(fi, "last", None)
                )
            except Exception:
                last = None
        if last and eps and eps > 0:
            pe = last / eps
        if pb is None and last and bv and bv > 0:
            pb = last / bv
    except Exception as e:
        _log.debug("fast_info quotes: %s", e)
    return pe, pb, eps


def _find_stmt_row(df: pd.DataFrame, names: tuple[str, ...]):
    if df is None or df.empty:
        return None
    for name in names:
        if name in df.index:
            return df.loc[name]
    low_names = [n.lower() for n in names]
    for idx in df.index:
        s = str(idx).lower()
        for ln in low_names:
            if ln in s:
                return df.loc[idx]
    return None


def _stmt_periods(df: pd.DataFrame) -> list[tuple[pd.Timestamp, Any]]:
    col_out: list[tuple[pd.Timestamp, Any]] = []
    idx_out: list[tuple[pd.Timestamp, Any]] = []
    if df is None or df.empty:
        return []
    for col in df.columns:
        try:
            col_out.append((pd.Timestamp(col), col))
        except Exception:
            continue
    for idx in df.index:
        try:
            idx_out.append((pd.Timestamp(idx), idx))
        except Exception:
            continue
    out = col_out if len(col_out) >= len(idx_out) else idx_out
    out.sort(key=lambda x: x[0])
    return out


def _resolve_shares(t: yf.Ticker, info: dict[str, Any]) -> float | None:
    for key in ("sharesOutstanding", "impliedSharesOutstanding", "floatShares"):
        v = _f(info.get(key))
        if v and v > 0:
            return v
    try:
        fi = t.fast_info
        for attr in ("shares", "shares_outstanding", "implied_shares"):
            v = _f(getattr(fi, attr, None))
            if v and v > 0:
                return v
    except Exception:
        pass
    try:
        bal_raw = t.quarterly_balance_sheet
        bal = _normalize_financial_df(bal_raw)
        row = _find_stmt_row(
            bal,
            ("Ordinary Shares Number", "Share Issued", "Common Stock Shares Outstanding"),
        )
        if row is not None:
            for _, col in reversed(_stmt_periods(bal)):
                v = _f(row[col])
                if v and v > 0:
                    return v
    except Exception:
        pass
    return None


def _shares_for_column(bal: pd.DataFrame | None, col: Any, fallback: float | None) -> float | None:
    if bal is not None and not bal.empty:
        sh_row = _find_stmt_row(
            bal,
            (
                "Ordinary Shares Number",
                "Share Issued",
                "Common Stock Shares Outstanding",
                "Diluted Average Shares",
                "Basic Average Shares",
            ),
        )
        if sh_row is not None:
            v = _f(sh_row[col])
            if v and v > 0:
                return v
    return fallback


def _ttm_sum(vals: list[float | None], *, min_quarters: int = 3) -> float | None:
    clean = [v for v in vals if v is not None]
    if len(clean) < min_quarters:
        return None
    total = float(sum(clean))
    if total <= 0:
        return None
    if len(clean) < 4:
        total *= 4.0 / len(clean)
    return total


def _pe_pb_samples_from_income(
    inc: pd.DataFrame,
    hist: pd.DataFrame,
    shares: float | None,
) -> list[float]:
    """用滚动四季 EPS（TTM）与季末收盘价估算历史 PE。"""
    pes: list[float] = []
    seen: set[str] = set()
    if inc is None or inc.empty:
        return pes
    periods = _stmt_periods(inc)
    if len(periods) < 4:
        return pes
    hist_cutoff = None
    if hist is not None and not hist.empty:
        try:
            hist_cutoff = pd.Timestamp(hist.index.max()) - pd.Timedelta(days=5 * 365 + 45)
        except Exception:
            hist_cutoff = None

    eps_row = _find_stmt_row(
        inc,
        (
            "Diluted EPS",
            "Basic EPS",
            "Diluted Normalized EPS",
            "Normalized Diluted EPS",
        ),
    )
    if eps_row is not None:
        for j, (ts, _col) in enumerate(periods):
            if j < 3:
                continue
            if hist_cutoff is not None and ts < hist_cutoff:
                continue
            window = periods[j - 3 : j + 1]
            ttm = _ttm_sum([_f(eps_row[c]) for _, c in window])
            if ttm is None:
                continue
            key = str(ts.date())
            if key in seen:
                continue
            px = _price_on_or_before(hist, ts)
            if px is not None:
                pes.append(px / ttm)
                seen.add(key)
        return pes

    net_row = _find_stmt_row(
        inc,
        (
            "Net Income Common Stockholders",
            "Net Income",
            "Net Income Continuous Operations",
        ),
    )
    sh_row = _find_stmt_row(inc, ("Diluted Average Shares", "Basic Average Shares", "Share Issued"))
    if net_row is not None and sh_row is not None:
        for j, (ts, col) in enumerate(periods):
            if j < 3:
                continue
            if hist_cutoff is not None and ts < hist_cutoff:
                continue
            window = periods[j - 3 : j + 1]
            nets = [_f(net_row[c]) for _, c in window]
            ttm_net = _ttm_sum(nets)
            if ttm_net is None:
                continue
            sh = _f(sh_row[col]) or shares
            if sh is None or sh <= 0:
                continue
            eps = ttm_net / sh
            if eps <= 0:
                continue
            key = str(ts.date())
            if key in seen:
                continue
            px = _price_on_or_before(hist, ts)
            if px is not None:
                pes.append(px / eps)
                seen.add(key)
    return pes


def _pe_samples_from_annual_income(
    inc: pd.DataFrame,
    hist: pd.DataFrame,
    shares: float | None,
) -> list[float]:
    """年报 Diluted EPS / 年末价估算历史 PE（季报不足时的补充）。"""
    pes: list[float] = []
    seen: set[str] = set()
    if inc is None or inc.empty:
        return pes
    periods = _stmt_periods(inc)
    if len(periods) < 2:
        return pes
    hist_cutoff = None
    if hist is not None and not hist.empty:
        try:
            hist_cutoff = pd.Timestamp(hist.index.max()) - pd.Timedelta(days=5 * 365 + 45)
        except Exception:
            hist_cutoff = None

    eps_row = _find_stmt_row(
        inc,
        (
            "Diluted EPS",
            "Basic EPS",
            "Diluted Normalized EPS",
            "Normalized Diluted EPS",
        ),
    )
    if eps_row is not None:
        for ts, col in periods:
            if hist_cutoff is not None and ts < hist_cutoff:
                continue
            eps = _f(eps_row[col])
            if eps is None or eps <= 0:
                continue
            key = str(ts.date())
            if key in seen:
                continue
            px = _price_on_or_before(hist, ts)
            if px is not None:
                pes.append(px / eps)
                seen.add(key)
        return pes

    net_row = _find_stmt_row(
        inc,
        (
            "Net Income Common Stockholders",
            "Net Income",
            "Net Income Continuous Operations",
        ),
    )
    sh_row = _find_stmt_row(inc, ("Diluted Average Shares", "Basic Average Shares", "Share Issued"))
    if net_row is not None and sh_row is not None:
        for ts, col in periods:
            if hist_cutoff is not None and ts < hist_cutoff:
                continue
            net = _f(net_row[col])
            if net is None or net <= 0:
                continue
            sh = _f(sh_row[col]) or shares
            if sh is None or sh <= 0:
                continue
            eps = net / sh
            if eps <= 0:
                continue
            key = str(ts.date())
            if key in seen:
                continue
            px = _price_on_or_before(hist, ts)
            if px is not None:
                pes.append(px / eps)
                seen.add(key)
    return pes


def _pb_samples_from_balance(bal: pd.DataFrame, hist: pd.DataFrame, shares: float | None) -> list[float]:
    pbs: list[float] = []
    if bal is None or bal.empty:
        return pbs
    eq_row = _find_stmt_row(
        bal,
        (
            "Stockholders Equity",
            "Total Stockholder Equity",
            "Common Stock Equity",
            "Total Equity Gross Minority Interest",
        ),
    )
    if eq_row is None:
        return pbs
    seen: set[str] = set()
    for ts, col in _stmt_periods(bal):
        key = str(ts.date())
        if key in seen:
            continue
        eq = _f(eq_row[col])
        if eq is None or eq <= 0:
            continue
        sh = _shares_for_column(bal, col, shares)
        if sh is None or sh <= 0:
            continue
        bvps = eq / sh
        if bvps <= 0:
            continue
        px = _price_on_or_before(hist, ts)
        if px is not None:
            pbs.append(px / bvps)
            seen.add(key)
    return pbs


def _price_on_or_before(hist: pd.DataFrame, ts: pd.Timestamp) -> float | None:
    if hist is None or hist.empty:
        return None
    idx = hist.index
    if not isinstance(idx, pd.DatetimeIndex):
        try:
            idx = pd.to_datetime(idx)
        except Exception:
            return None
    try:
        ts_cmp = pd.Timestamp(ts)
        if idx.tz is not None and ts_cmp.tzinfo is None:
            ts_cmp = ts_cmp.tz_localize(idx.tz)
        elif idx.tz is None and ts_cmp.tzinfo is not None:
            ts_cmp = ts_cmp.tz_convert("UTC").tz_localize(None)
        mask = idx <= ts_cmp
    except Exception:
        return None
    if not mask.any():
        return None
    row = hist.loc[mask].iloc[-1]
    for col in ("Close", "close"):
        if col in hist.columns:
            return _f(row[col])
    return _f(row.iloc[-1])


def _last_close_from_hist_df(hist: pd.DataFrame) -> float | None:
    if hist is None or hist.empty:
        return None
    row = hist.iloc[-1]
    for col in hist.columns:
        name = col if not isinstance(col, tuple) else col[-1]
        if str(name) == "Close":
            return _f(row[col])
    return _f(row.iloc[-1])


def _price_on_or_before_resilient(
    t: yf.Ticker,
    hist: pd.DataFrame,
    ts: pd.Timestamp,
) -> float | None:
    px = _price_on_or_before(hist, ts)
    if px is not None:
        return px
    try:
        ts0 = pd.Timestamp(ts)
        start = (ts0 - pd.Timedelta(days=14)).strftime("%Y-%m-%d")
        end = (ts0 + pd.Timedelta(days=7)).strftime("%Y-%m-%d")
        h = t.history(start=start, end=end, interval="1d", auto_adjust=True)
        return _last_close_from_hist_df(h)
    except Exception as e:
        _log.debug("spot history %s @%s: %s", getattr(t, "ticker", ""), ts, e)
    return None


def _candles_to_hist_df(candles: list[dict[str, Any]]) -> pd.DataFrame:
    closes: list[tuple[pd.Timestamp, float]] = []
    for c in candles:
        tstr = str(c.get("time") or c.get("date") or "").strip()
        if not tstr:
            continue
        try:
            ts = pd.Timestamp(tstr)
        except Exception:
            continue
        cl = _f(c.get("close") or c.get("Close"))
        if cl is None:
            continue
        closes.append((ts, cl))
    if not closes:
        return pd.DataFrame()
    closes.sort(key=lambda x: x[0])
    idx = pd.DatetimeIndex([x[0] for x in closes])
    return pd.DataFrame({"Close": [x[1] for x in closes]}, index=idx)


def _eps_from_earnings_series(row: pd.Series) -> float | None:
    for col in row.index:
        key = str(col).strip().lower()
        if "reported eps" in key or key in ("eps actual", "actual"):
            v = _f(row[col])
            if v is not None:
                return v
    for col in row.index:
        key = str(col).strip().lower()
        if "eps estimate" in key or key in ("eps estimate", "estimate"):
            v = _f(row[col])
            if v is not None and v > 0:
                return v
    return None


def _pe_samples_from_earnings_events(
    events: list[dict[str, Any]], hist: pd.DataFrame, t: yf.Ticker | None = None
) -> list[float]:
    """财报日历缓存（与 K 线 earnings API 同源）+ 收盘价估算历史 PE。"""
    pes: list[float] = []
    for e in events or []:
        d = str(e.get("date") or "").strip()[:10]
        if not d:
            continue
        try:
            ts = pd.Timestamp(d)
        except Exception:
            continue
        px = (
            _price_on_or_before_resilient(t, hist, ts)
            if t is not None
            else _price_on_or_before(hist, ts)
        )
        if px is None:
            continue
        rep = _f(e.get("reportedEps"))
        est = _f(e.get("epsEstimate"))
        eps = rep if rep is not None and rep > 0 else est
        if eps is None or eps <= 0:
            continue
        # Yahoo 财报 EPS 为单季，换算为 TTM 年化后再算 PE。
        pes.append(px / (eps * 4.0))
    return pes


def _pe_samples_from_quarterly_earnings(t: yf.Ticker, hist: pd.DataFrame) -> list[float]:
    """yfinance quarterly_earnings 表（行=指标，列=季度）估算历史 PE。"""
    pes: list[float] = []
    try:
        qe = getattr(t, "quarterly_earnings", None)
    except Exception:
        return pes
    if qe is None or getattr(qe, "empty", True):
        return pes
    df = qe
    if not isinstance(df, pd.DataFrame):
        return pes
    eps_row = None
    for idx in df.index:
        key = str(idx).strip().lower()
        if key in ("eps", "diluted eps", "basic eps"):
            eps_row = df.loc[idx]
            break
    if eps_row is None:
        return pes
    for col in df.columns:
        try:
            ts = pd.Timestamp(col)
        except Exception:
            continue
        eps = _f(eps_row[col])
        if eps is None or eps <= 0:
            continue
        px = _price_on_or_before_resilient(t, hist, ts)
        if px is None:
            px = _price_on_or_before(hist, ts)
        if px is None:
            continue
        pes.append(px / (eps * 4.0))
    return pes


def _pe_samples_from_earnings_dates(t: yf.Ticker, hist: pd.DataFrame) -> list[float]:
    """Yahoo 财报日历 + 日线收盘价估算历史 PE（季报缺失时的 fallback）。"""
    pes: list[float] = []
    try:
        ed = t.get_earnings_dates(limit=80)
    except Exception as e:
        _log.debug("earnings_dates %s: %s", getattr(t, "ticker", ""), e)
        return pes
    if ed is None or getattr(ed, "empty", True):
        return pes
    for idx, row in ed.iterrows():
        try:
            ts = pd.Timestamp(idx)
            if ts.tzinfo is not None:
                ts = ts.tz_convert("UTC").tz_localize(None)
        except Exception:
            continue
        px = (
            _price_on_or_before_resilient(t, hist, ts)
            if t is not None
            else _price_on_or_before(hist, ts)
        )
        if px is None:
            continue
        eps = _eps_from_earnings_series(row)
        if eps is None or eps <= 0:
            continue
        pes.append(px / (eps * 4.0))
    return pes


def _price_history_df(t: yf.Ticker | None, symbol: str) -> pd.DataFrame:
    """5 年日线收盘价；优先 SQLite OHLCV 缓存（与 K 线同源），再网络拉取。"""
    sym = symbol.strip().upper()
    from data.ohlcv import candles_ohlcv_finite_rows, normalize_interval_range

    interval, period = normalize_interval_range("1d", "5y")
    try:
        from db.ohlcv_cache import get_cached_with_meta_full

        cached, _prov, _meta, _ = get_cached_with_meta_full(
            sym, interval, period, allow_stale=True
        )
        if cached:
            safe = candles_ohlcv_finite_rows(list(cached))
            if safe:
                df = _candles_to_hist_df(safe)
                if not df.empty:
                    return df
    except Exception as e:
        _log.debug("ohlcv cache hist %s: %s", sym, e)
    try:
        from screener.engine import _load_scan_ohlcv

        candles, _ = _load_scan_ohlcv(sym, interval, period, purpose="chart")
        if candles:
            df = _candles_to_hist_df(candles)
            if not df.empty:
                return df
    except Exception as e:
        _log.debug("load_scan_ohlcv hist %s: %s", sym, e)
    try:
        from core.config import ohlcv_stooq_fallback_enabled
        from data.ohlcv import fetch_ohlcv_with_fallback

        candles, _ = fetch_ohlcv_with_fallback(
            sym,
            interval,
            period,
            stooq_fallback=ohlcv_stooq_fallback_enabled(),
        )
        if candles:
            df = _candles_to_hist_df(candles)
            if not df.empty:
                return df
    except Exception as e:
        _log.debug("fetch_ohlcv hist %s: %s", sym, e)
    try:
        if t is not None:
            hist = t.history(period="5y", interval="1d", auto_adjust=True)
            if hist is not None and not hist.empty:
                return hist
    except Exception as e:
        _log.debug("t.history %s: %s", sym, e)
    return pd.DataFrame()


def _filter_pe_samples(
    pes: list[float],
    hist: pd.DataFrame,
    *,
    current_pe: float | None = None,
) -> list[float]:
    """保留合理区间的 PE 样本，去掉明显异常点。"""
    if not pes:
        return pes
    lo_pe, hi_pe = 3.0, 150.0
    if current_pe is not None and current_pe > hi_pe:
        hi_pe = max(current_pe * 1.25, 300.0)
    clean = [v for v in pes if lo_pe <= v <= hi_pe]
    if len(clean) >= 3:
        return clean
    clean2 = [v for v in pes if v > 0 and v <= hi_pe * 2]
    return clean2 if clean2 else [v for v in pes if v > 0]


def _pb_samples_from_current_bvps(hist: pd.DataFrame, current_bvps: float | None) -> list[float]:
    """用当前每股净资产与历史价格估算 PB 中位数（quote/季报受限时）。"""
    if hist is None or hist.empty or current_bvps is None or current_bvps <= 0:
        return []
    samples: list[float] = []
    last_month = ""
    for ts, row in hist.iterrows():
        try:
            stamp = pd.Timestamp(ts)
        except Exception:
            continue
        month = stamp.strftime("%Y-%m")
        if month == last_month:
            continue
        last_month = month
        px = None
        for col in ("Close", "close"):
            if col in hist.columns:
                px = _f(row[col])
                break
        if px is None:
            px = _f(row.iloc[-1])
        if px is not None and px > 0:
            samples.append(px / current_bvps)
    return samples


def _pe_pb_from_fast_info(t: yf.Ticker) -> dict[str, Any]:
    try:
        fi = t.fast_info
        pe = _f(getattr(fi, "trailing_pe", None))
        pb = _f(getattr(fi, "price_to_book", None))
        last = _f(
            getattr(fi, "last_price", None)
            or getattr(fi, "regular_market_price", None)
            or getattr(fi, "last", None)
        )
        return {"pe": pe, "pb": pb, "regularMarketPrice": last}
    except Exception:
        return {}


def _ensure_pe_pb_medians(
    t: yf.Ticker | None,
    sym: str,
    *,
    shares: float | None,
    current_ttm_eps: float | None,
    current_bvps: float | None,
    current_pe: float | None = None,
    current_pb: float | None = None,
) -> tuple[float | None, float | None, dict[str, Any]]:
    """历史中位数：优先季报样本，不足时用本地日线 + 当前 PE/PB 反推估算。"""
    dbg: dict[str, Any] = {}
    pe_med = pb_med = None
    if t is not None:
        try:
            pe_med, pb_med, dbg = _historical_pe_pb_medians(
                t,
                shares,
                symbol=sym,
                current_ttm_eps=current_ttm_eps,
            )
        except Exception as e:
            _log.debug("_historical_pe_pb_medians %s: %s", sym, e)
    hist = _price_history_df(t, sym)
    dbg = {**dbg, "histBars": len(hist)}
    px = _last_close_from_hist_df(hist) if not hist.empty else None
    median_eps = None
    if current_pe and px and px > 0:
        median_eps = px / float(current_pe)
    elif current_ttm_eps and current_ttm_eps > 0:
        median_eps = current_ttm_eps
    if pe_med is None and median_eps and median_eps > 0 and not hist.empty:
        pes = _filter_pe_samples(
            _pe_samples_from_current_ttm_eps(hist, median_eps),
            hist,
            current_pe=current_pe,
        )
        if pes:
            pe_med = _median(pes)
            dbg["peFallback"] = "impliedEpsFromPe" if current_pe else "currentTtmEpsLocal"
            dbg["peSamples"] = len(pes)
    median_bvps = None
    if current_pb and px and px > 0:
        median_bvps = px / float(current_pb)
    elif current_bvps and current_bvps > 0:
        median_bvps = current_bvps
    if pb_med is None and median_bvps and median_bvps > 0 and not hist.empty:
        pbs = [v for v in _pb_samples_from_current_bvps(hist, median_bvps) if v > 0]
        if pbs:
            pb_med = _median(pbs)
            dbg["pbFallback"] = "impliedBvpsFromPb" if current_pb else "currentBvpsLocal"
            dbg["pbSamples"] = len(pbs)
    return pe_med, pb_med, dbg


def _pe_samples_from_current_ttm_eps(hist: pd.DataFrame, current_ttm_eps: float | None) -> list[float]:
    """财报表被 Yahoo 限流时，用当前 TTM EPS 与历史价格生成保守 PE 中位数回退。"""
    if hist is None or hist.empty or current_ttm_eps is None or current_ttm_eps <= 0:
        return []
    samples: list[float] = []
    last_month = ""
    for ts, row in hist.iterrows():
        try:
            stamp = pd.Timestamp(ts)
        except Exception:
            continue
        month = stamp.strftime("%Y-%m")
        if month == last_month:
            continue
        last_month = month
        px = None
        for col in ("Close", "close"):
            if col in hist.columns:
                px = _f(row[col])
                break
        if px is None:
            px = _f(row.iloc[-1])
        if px is not None and px > 0:
            samples.append(px / current_ttm_eps)
    return samples


def _best_income_df(inc_sources: list[pd.DataFrame]) -> pd.DataFrame | None:
    best: pd.DataFrame | None = None
    best_n = 0
    for inc in inc_sources:
        n = len(_stmt_periods(inc))
        if n > best_n:
            best_n = n
            best = inc
    return best


def _historical_pe_pb_medians(
    t: yf.Ticker,
    shares: float | None,
    *,
    symbol: str | None = None,
    current_ttm_eps: float | None = None,
) -> tuple[float | None, float | None, dict[str, Any]]:
    pbs: list[float] = []
    sym = (symbol or getattr(t, "ticker", None) or "").strip().upper()
    hist = _price_history_df(t, sym) if sym else pd.DataFrame()

    def _merge_pe_samples(pes: list[float], extra: list[float]) -> list[float]:
        seen_pe = {round(x, 4) for x in pes}
        for x in extra:
            k = round(x, 4)
            if k not in seen_pe and 3.0 <= x <= 150.0:
                pes.append(x)
                seen_pe.add(k)
        return pes

    inc_sources: list[pd.DataFrame] = []
    annual_sources: list[pd.DataFrame] = []
    bal_sources: list[pd.DataFrame] = []
    for getter in (
        lambda: t.quarterly_income_stmt,
        lambda: getattr(t, "ttm_income_stmt", None),
        lambda: getattr(t, "income_stmt", None),
        lambda: t.get_income_stmt(freq="quarterly") if hasattr(t, "get_income_stmt") else None,
    ):
        try:
            df = _normalize_financial_df(getter())
            if df is not None and not df.empty:
                inc_sources.append(df)
        except Exception:
            pass
    for getter in (
        lambda: getattr(t, "income_stmt", None),
        lambda: t.get_income_stmt(freq="yearly") if hasattr(t, "get_income_stmt") else None,
    ):
        try:
            df = _normalize_financial_df(getter())
            if df is not None and not df.empty:
                annual_sources.append(df)
        except Exception:
            pass
    for getter in (
        lambda: t.quarterly_balance_sheet,
        lambda: getattr(t, "balance_sheet", None),
        lambda: t.get_balance_sheet(freq="quarterly") if hasattr(t, "get_balance_sheet") else None,
    ):
        try:
            df = _normalize_financial_df(getter())
            if df is not None and not df.empty:
                bal_sources.append(df)
        except Exception:
            pass

    # 优先 TTM 利润表样本；财报日历 EPS 为单季，仅作补充 fallback。
    pes: list[float] = []
    if inc_sources and not hist.empty:
        pes = _pe_pb_samples_from_income(_best_income_df(inc_sources) or inc_sources[0], hist, shares)
    if len(pes) < 3 and annual_sources and not hist.empty:
        annual = _best_income_df(annual_sources) or annual_sources[0]
        pes = _merge_pe_samples(pes, _pe_samples_from_annual_income(annual, hist, shares))
    if len(pes) < 3:
        pes = _merge_pe_samples(pes, _pe_samples_from_earnings_dates(t, hist))
    if len(pes) < 3:
        pes = _merge_pe_samples(pes, _pe_samples_from_quarterly_earnings(t, hist))
    if len(pes) < 3 and sym:
        try:
            from data.earnings_fetch import fetch_earnings_payload

            payload = fetch_earnings_payload(sym)
            events: list[dict[str, Any]] = list(payload.get("events") or [])
            events.extend(payload.get("recentPast") or [])
            events.extend(payload.get("upcoming") or [])
            pes = _merge_pe_samples(pes, _pe_samples_from_earnings_events(events, hist, t))
        except Exception as e:
            _log.debug("earnings cache pe fallback %s: %s", sym, e)
    for bal in bal_sources:
        if not hist.empty:
            pbs.extend(_pb_samples_from_balance(bal, hist, shares))

    pe_fallback = None
    if not hist.empty and current_ttm_eps and current_ttm_eps > 0:
        pes = _merge_pe_samples(pes, _pe_samples_from_current_ttm_eps(hist, current_ttm_eps))
        pe_fallback = "currentTtmEps"

    pes = _filter_pe_samples(pes, hist, current_pe=None) if not hist.empty else [v for v in pes if 3.0 <= v <= 150.0]

    dbg = {"histBars": len(hist), "peSamples": len(pes), "pbSamples": len(pbs)}
    if pe_fallback:
        dbg["peFallback"] = pe_fallback
    return _median(pes), _median(pbs), dbg


def _income_sources(t: yf.Ticker) -> list[pd.DataFrame]:
    out: list[pd.DataFrame] = []
    for getter in (
        lambda: t.quarterly_income_stmt,
        lambda: getattr(t, "ttm_income_stmt", None),
        lambda: getattr(t, "income_stmt", None),
        lambda: t.get_income_stmt(freq="quarterly") if hasattr(t, "get_income_stmt") else None,
    ):
        try:
            df = _normalize_financial_df(getter())
            if df is not None and not df.empty:
                out.append(df)
        except Exception:
            pass
    return out


def _balance_sources(t: yf.Ticker) -> list[pd.DataFrame]:
    out: list[pd.DataFrame] = []
    for getter in (
        lambda: t.quarterly_balance_sheet,
        lambda: getattr(t, "balance_sheet", None),
        lambda: t.get_balance_sheet(freq="quarterly") if hasattr(t, "get_balance_sheet") else None,
    ):
        try:
            df = _normalize_financial_df(getter())
            if df is not None and not df.empty:
                out.append(df)
        except Exception:
            pass
    return out


def _current_ttm_eps(t: yf.Ticker, shares: float | None) -> float | None:
    inc = _best_income_df(_income_sources(t))
    if inc is None or inc.empty:
        return None
    periods = _stmt_periods(inc)
    if len(periods) < 3:
        return None
    window = periods[-4:] if len(periods) >= 4 else periods
    eps_row = _find_stmt_row(
        inc,
        (
            "Diluted EPS",
            "Basic EPS",
            "Diluted Normalized EPS",
            "Normalized Diluted EPS",
        ),
    )
    if eps_row is not None:
        return _ttm_sum([_f(eps_row[c]) for _, c in window], min_quarters=3)
    net_row = _find_stmt_row(
        inc,
        (
            "Net Income Common Stockholders",
            "Net Income",
            "Net Income Continuous Operations",
        ),
    )
    sh_row = _find_stmt_row(inc, ("Diluted Average Shares", "Basic Average Shares", "Share Issued"))
    if net_row is None:
        return None
    ttm_net = _ttm_sum([_f(net_row[c]) for _, c in window], min_quarters=3)
    if ttm_net is None:
        return None
    _, latest_col = periods[-1]
    sh = (_f(sh_row[latest_col]) if sh_row is not None else None) or shares
    if sh is None or sh <= 0:
        return None
    eps = ttm_net / sh
    return eps if eps > 0 else None


def _current_bvps(t: yf.Ticker, shares: float | None) -> float | None:
    for bal in _balance_sources(t):
        eq_row = _find_stmt_row(
            bal,
            (
                "Stockholders Equity",
                "Total Stockholder Equity",
                "Common Stock Equity",
                "Total Equity Gross Minority Interest",
            ),
        )
        if eq_row is None:
            continue
        periods = _stmt_periods(bal)
        if not periods:
            continue
        _, col = periods[-1]
        eq = _f(eq_row[col])
        if eq is None or eq <= 0:
            continue
        sh = _shares_for_column(bal, col, shares)
        if sh is None or sh <= 0:
            continue
        bvps = eq / sh
        if bvps > 0:
            return bvps
    return None


def _resolve_pe_pb_from_financials(
    t: yf.Ticker,
    sym: str,
    session: Any,
    *,
    current_price: float | None = None,
) -> dict[str, Any]:
    """v7/quoteSummary 被限流时：本地 OHLCV 价 + 季报 TTM EPS / 每股净资产。"""
    hist = _price_history_df(t, sym)
    price = current_price or _last_close_from_hist_df(hist)
    if price is None:
        try:
            from data.yahoo_quote_summary import yahoo_chart_meta

            meta = yahoo_chart_meta(sym, session)
            price = _f(meta.get("regularMarketPrice"))
        except Exception:
            price = None
    shares = _resolve_shares(t, {})
    ttm_eps = _current_ttm_eps(t, shares)
    pe = (price / ttm_eps) if price and ttm_eps and ttm_eps > 0 else None
    bvps = _current_bvps(t, shares)
    pb = (price / bvps) if price and bvps and bvps > 0 else None
    if pe is None and pb is None:
        return {}
    sector = industry = ""
    try:
        from data.yahoo_quote_summary import resolve_sector_industry

        sector, industry = resolve_sector_industry(t, sym, session)
    except Exception:
        pass
    return {
        "pe": pe,
        "pb": pb,
        "trailingEps": ttm_eps,
        "regularMarketPrice": price,
        "sector": sector,
        "industry": industry,
        "peSource": "financials",
    }


def _pe_tier(pe: float, median: float) -> tuple[int, str, str]:
    r = pe / median
    if r < 0.6:
        return 120, "极度偏低", "deep_green"
    if r < 0.8:
        return 100, "偏低", "green"
    if r <= 1.2:
        return 100, "正常", "white"
    if r <= 1.5:
        return 80, "略偏高", "light_orange"
    if r <= 2.0:
        return 60, "明显偏高", "orange"
    return 40, "极度偏高", "red"


def _pb_tier(pb: float, median: float) -> tuple[int, str, str]:
    if pb < 1.0:
        return 120, "破净", "deep_green"
    r = pb / median
    if r < 0.8:
        return 100, "偏低", "green"
    if r <= 1.2:
        return 100, "正常", "white"
    if r <= 1.5:
        return 80, "略偏高", "light_orange"
    if r <= 2.0:
        return 60, "明显偏高", "orange"
    return 40, "极度偏高", "red"


def _cap_position(pct: int, max_position_pct: float) -> int:
    cap = int(round(max_position_pct))
    return min(pct, cap)


def _combine_position(
    *,
    pe_pct: int | None,
    pb_pct: int | None,
    pe_label: str,
    pb_label: str,
    pe_active: bool,
    pb_active: bool,
    max_position_pct: float,
) -> int | None:
    """按 PRD 组合表取最终仓位；单指标有效时仅用该指标。"""
    if not pe_active and not pb_active:
        return None
    if not pe_active:
        return _cap_position(pb_pct if pb_pct is not None else 100, max_position_pct)
    if not pb_active:
        return _cap_position(pe_pct if pe_pct is not None else 100, max_position_pct)
    assert pe_pct is not None and pb_pct is not None

    if pe_label == "极度偏高" and pb_label == "极度偏高":
        return _cap_position(30, max_position_pct)
    if pe_label == "极度偏高" or pb_label == "极度偏高":
        return _cap_position(40, max_position_pct)
    if pe_label == "明显偏高" or pb_label == "明显偏高":
        return _cap_position(60, max_position_pct)
    if pe_label == "略偏高" and pb_label == "略偏高":
        return _cap_position(70, max_position_pct)
    if pe_label == "略偏高" or pb_label == "略偏高":
        return _cap_position(80, max_position_pct)

    pe_low = pe_label in ("极度偏低", "偏低")
    pb_low = pb_label in ("破净", "偏低")
    if pe_low and pb_low:
        return _cap_position(120, max_position_pct)

    return _cap_position(min(pe_pct, pb_pct), max_position_pct)


def compute_valuation_position(
    *,
    pe: float | None,
    pb: float | None,
    pe_median: float | None,
    pb_median: float | None,
    sector: str | None,
    industry: str | None,
    max_position_pct: float = 100.0,
) -> dict[str, Any]:
    sector_s = (sector or "").strip()
    industry_s = (industry or "").strip().lower()

    ignore_pb = sector_s in IGNORE_PB_SECTORS or any(
        k in industry_s for k in IGNORE_PB_INDUSTRY_KEYWORDS
    )
    ignore_pe = any(k in industry_s for k in IGNORE_PE_INDUSTRY_KEYWORDS)
    pe_invalid = pe is not None and pe <= 0

    out: dict[str, Any] = {
        "peMedian5y": pe_median,
        "pbMedian5y": pb_median,
        "sector": sector_s or None,
        "industry": industry or None,
        "ignorePe": ignore_pe or pe_invalid,
        "ignorePb": ignore_pb,
    }

    pe_pct: int | None = None
    pe_label = "—"
    pe_color = "gray"
    if pe_invalid or ignore_pe:
        pe_pct = 100
        pe_label = "PE 无效" if pe_invalid else "PE 参考性弱"
        pe_color = "gray"
        out["peTierZh"] = pe_label
        out["peTierColor"] = pe_color
        out["pePositionPct"] = pe_pct
    elif pe is not None and pe > 0:
        if pe_median is not None and pe_median > 0:
            pe_pct, pe_label, pe_color = _pe_tier(pe, pe_median)
            pe_pct = _cap_position(pe_pct, max_position_pct)
            out["peTierZh"] = pe_label
            out["peTierColor"] = pe_color
            out["pePositionPct"] = pe_pct
        else:
            pe_pct = None
            pe_label = "无历史中位数"
            pe_color = "gray"
            out["peTierZh"] = pe_label
            out["peTierColor"] = pe_color
            out["pePositionPct"] = None
            out["peMedianEstimated"] = True

    pb_pct: int | None = None
    pb_label = "—"
    pb_color = "gray"
    if ignore_pb:
        pb_pct = 100
        pb_label = "PB 参考性弱"
        pb_color = "gray"
        out["pbTierZh"] = pb_label
        out["pbTierColor"] = pb_color
        out["pbPositionPct"] = pb_pct
    elif pb is not None and pb < 1.0:
        pb_pct = _cap_position(120, max_position_pct)
        pb_label = "破净"
        pb_color = "deep_green"
        out["pbTierZh"] = pb_label
        out["pbTierColor"] = pb_color
        out["pbPositionPct"] = pb_pct
    elif pb is not None and pb > 0:
        if pb_median is not None and pb_median > 0:
            pb_pct, pb_label, pb_color = _pb_tier(pb, pb_median)
            pb_pct = _cap_position(pb_pct, max_position_pct)
            out["pbTierZh"] = pb_label
            out["pbTierColor"] = pb_color
            out["pbPositionPct"] = pb_pct
        else:
            pb_pct = None
            pb_label = "无历史中位数"
            pb_color = "gray"
            out["pbTierZh"] = pb_label
            out["pbTierColor"] = pb_color
            out["pbPositionPct"] = None
            out["pbMedianEstimated"] = True

    active: list[int] = []
    pe_active_calc = pe_pct is not None and not (pe_invalid or ignore_pe)
    pb_active_calc = pb_pct is not None and not ignore_pb
    if pe_active_calc:
        active.append(pe_pct)  # type: ignore[arg-type]
    if pb_active_calc:
        active.append(pb_pct)  # type: ignore[arg-type]

    combined: int | None = None
    if active:
        combined = _combine_position(
            pe_pct=pe_pct,
            pb_pct=pb_pct,
            pe_label=pe_label,
            pb_label=pb_label,
            pe_active=pe_active_calc,
            pb_active=pb_active_calc,
            max_position_pct=max_position_pct,
        )

    out["combinedPositionPct"] = combined
    out["maxPositionPct"] = max_position_pct

    lines: list[str] = []
    if pe is not None and not ignore_pe and not pe_invalid:
        if pe_median is not None and pe_median > 0:
            med_s = f"{pe_median:.1f}"
            pos_s = f"{pe_pct}%" if pe_pct is not None else "—"
            lines.append(f"PE {pe:.1f}（历史中位数 {med_s}）→ {pe_label} → 建议仓位 {pos_s}")
        else:
            lines.append(f"PE {pe:.1f}（历史中位数暂不可用）→ 无法对比偏离度")
    elif pe_invalid or ignore_pe:
        lines.append(f"PE：{pe_label}（{'仅参考 PB' if pe_invalid else '不参与仓位'}）")

    if pb is not None and not ignore_pb:
        if pb_median is not None and pb_median > 0:
            med_s = f"{pb_median:.2f}"
            pos_s = f"{pb_pct}%" if pb_pct is not None else "—"
            lines.append(f"PB {pb:.2f}（历史中位数 {med_s}）→ {pb_label} → 建议仓位 {pos_s}")
        else:
            lines.append(f"PB {pb:.2f}（历史中位数暂不可用）→ 无法对比偏离度")
    elif ignore_pb and pb is not None:
        if pb_median is not None and pb_median > 0:
            lines.append(
                f"PB {pb:.2f}（历史中位数 {pb_median:.2f}）— 参考性弱，不参与仓位权重"
            )
        else:
            lines.append(f"PB {pb:.2f}（历史中位数暂不可用）— 参考性弱，不参与仓位权重")
    elif ignore_pb:
        lines.append("PB：参考性弱（科技/通信/医疗/电动车等，不参与仓位）")

    if combined is not None:
        lines.append(f"综合仓位建议：{combined}%（取较低值）")

    out["valueNoteZh"] = "\n".join(lines) if lines else "价值参考：PE/PB 暂不可用"
    return out


def fetch_valuation_snapshot(
    symbol: str,
    *,
    max_position_pct: float = 100.0,
    current_price: float | None = None,
) -> dict[str, Any]:
    sym = yahoo_equity_ticker(symbol.strip().upper())
    if not sym:
        return {}
    out: dict[str, Any] = {"symbol": sym}

    global _fundamentals_last_at
    with _fundamentals_sem:
        with _fundamentals_lock:
            wait = 1.0 - (time.time() - _fundamentals_last_at)
            if wait > 0:
                time.sleep(wait)
            _fundamentals_last_at = time.time()

        session = _build_yfinance_session(get_yfinance_proxy_url())
        try:
            from data.yahoo_quote_summary import quote_summary_block, resolve_pe_pb_v7

            t = yf.Ticker(sym, session=session)
            metrics = resolve_pe_pb_v7(sym, session, current_price=current_price)
            pe = metrics.get("pe")
            pb = metrics.get("pb")
            eps = metrics.get("trailingEps")
            sector = str(metrics.get("sector") or "")
            industry = str(metrics.get("industry") or "")
            pe_source = str(metrics.get("peSource") or "v7")

            if pe is None or pb is None:
                fi = _pe_pb_from_fast_info(t)
                if pe is None:
                    pe = fi.get("pe")
                if pb is None:
                    pb = fi.get("pb")
                if fi.get("regularMarketPrice") and not metrics.get("regularMarketPrice"):
                    metrics = {**metrics, "regularMarketPrice": fi.get("regularMarketPrice")}
                if (pe is not None or pb is not None) and pe_source == "v7":
                    pe_source = "fastInfo"

            if pe is None or pb is None:
                stats = quote_summary_block(sym, session, "defaultKeyStatistics").get(
                    "defaultKeyStatistics"
                ) or {}
                detail = quote_summary_block(sym, session, "summaryDetail").get("summaryDetail") or {}
                from data.yahoo_quote_summary import yahoo_chart_meta

                last = (
                    _f(metrics.get("regularMarketPrice"))
                    or _f(yahoo_chart_meta(sym, session).get("regularMarketPrice"))
                    or current_price
                )
                if pe is None:
                    pe = _f(detail.get("trailingPE")) or _f(stats.get("trailingPE"))
                if pb is None:
                    pb = _f(detail.get("priceToBook")) or _f(stats.get("priceToBook"))
                bv = _f(stats.get("bookValue"))
                if pb is None and bv and bv > 0 and last and last > 0:
                    pb = last / bv
                if not sector:
                    ap = quote_summary_block(sym, session, "assetProfile").get("assetProfile") or {}
                    sector = str(ap.get("sector") or "").strip()
                    industry = str(ap.get("industry") or "").strip()
                if pe is not None or pb is not None:
                    if pe_source == "v7":
                        pe_source = "quoteSummary"
                    if eps is None and pe and last and last > 0:
                        eps = last / pe

            if pe is None and pb is None:
                fin = _resolve_pe_pb_from_financials(
                    t, sym, session, current_price=current_price
                )
                if fin:
                    pe = fin.get("pe")
                    pb = fin.get("pb")
                    eps = fin.get("trailingEps") or eps
                    if fin.get("sector"):
                        sector = str(fin.get("sector") or "")
                    if fin.get("industry"):
                        industry = str(fin.get("industry") or "")
                    pe_source = str(fin.get("peSource") or "financials")

            pe_med = pb_med = None
            median_dbg: dict[str, Any] = {}
            if pe is not None or pb is not None:
                try:
                    pe_med, pb_med, median_dbg = _ensure_pe_pb_medians(
                        None,
                        sym,
                        shares=None,
                        current_ttm_eps=eps,
                        current_bvps=None,
                        current_pe=pe if isinstance(pe, (int, float)) else None,
                        current_pb=pb if isinstance(pb, (int, float)) else None,
                    )
                except Exception as e:
                    _log.debug("fetch_valuation_snapshot history %s: %s", sym, e)

            if pe is None and pb is None:
                out["valueNoteZh"] = "价值参考：PE/PB 暂不可用（行情接口限流或缺失，请稍后刷新）"
                return out

            out["pe"] = pe
            out["pb"] = pb
            out["peSource"] = pe_source
            out.update(
                compute_valuation_position(
                    pe=pe,
                    pb=pb,
                    pe_median=pe_med,
                    pb_median=pb_med,
                    sector=sector,
                    industry=industry,
                    max_position_pct=max_position_pct,
                )
            )
            out["medianDebug"] = {**median_dbg, "peSource": pe_source}
            if pe_source in ("computed", "financials"):
                note = str(out.get("valueNoteZh") or "")
                hint = (
                    "当前 PE 为估算（Yahoo 接口受限时与官网可能有偏差）"
                    if pe_source == "computed"
                    else "当前 PE/PB 来自季报与本地日线估算（quote 接口受限时）"
                )
                if hint not in note:
                    out["valueNoteZh"] = f"{note}\n{hint}" if note else hint
            med_hint_parts: list[str] = []
            if median_dbg.get("peFallback") in ("currentTtmEpsLocal", "impliedEpsFromPe"):
                med_hint_parts.append("PE 历史中位数由本地日线+当前 PE 反推 EPS 估算")
            if median_dbg.get("pbFallback") in ("currentBvpsLocal", "impliedBvpsFromPb"):
                med_hint_parts.append("PB 历史中位数由本地日线+当前 PB 反推每股净资产估算")
            if med_hint_parts:
                note = str(out.get("valueNoteZh") or "")
                med_hint = "；".join(med_hint_parts)
                if med_hint not in note:
                    out["valueNoteZh"] = f"{note}\n{med_hint}" if note else med_hint
        except Exception as e:
            _log.warning("fetch_valuation_snapshot %s: %s", sym, e)
            out["valueNoteZh"] = "价值参考：PE/PB 暂不可用（拉取失败）"
        finally:
            try:
                session.close()
            except Exception:
                pass
    return out
