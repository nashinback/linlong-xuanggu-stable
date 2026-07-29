"""轻量 Yahoo quoteSummary（单模块），用于 sector / 上市日等，避免完整 t.info 过重或为空。"""

from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import quote as url_quote

import pandas as pd

_log = logging.getLogger(__name__)


def _raw_num(x: Any) -> float | None:
    if x is None:
        return None
    if isinstance(x, dict):
        x = x.get("raw", x.get("fmt"))
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def yahoo_v7_quote(sym: str, session: Any) -> dict[str, Any]:
    """Yahoo v7/finance/quote — 与官网 trailing P/E、盘前/盘后价同源。"""
    sym_u = sym.strip().upper()
    if not sym_u or session is None:
        return {}
    hosts = ("query1.finance.yahoo.com", "query2.finance.yahoo.com")
    for host in hosts:
        url = f"https://{host}/v7/finance/quote?symbols={url_quote(sym_u)}"
        for attempt in range(2):
            try:
                r = session.get(url, timeout=20)
                if r.status_code == 429:
                    time.sleep(1.2 * (attempt + 1))
                    continue
                if r.status_code in (403, 503):
                    break
                r.raise_for_status()
                payload = r.json()
            except Exception as e:
                _log.debug("v7 quote %s %s attempt %s: %s", sym_u, host, attempt, e)
                break
            results = (payload.get("quoteResponse") or {}).get("result") or []
            if not results:
                break
            row = results[0]
            if isinstance(row, dict) and row:
                return row
    return {}


def yahoo_chart_extended_prices(sym: str, session: Any) -> dict[str, float | None]:
    """v8 chart：meta + 当日 1m 线末笔盘前/盘后（与 Yahoo 页更接近）。"""
    sym_u = sym.strip().upper()
    if not sym_u or session is None:
        return {"preMarket": None, "postMarket": None, "regularMarketPrice": None}
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{url_quote(sym_u)}?interval=1m&range=1d&includePrePost=true"
    )
    try:
        r = session.get(url, timeout=25)
        r.raise_for_status()
        payload = r.json()
    except Exception as e:
        _log.debug("chart extended %s: %s", sym_u, e)
        return {"preMarket": None, "postMarket": None, "regularMarketPrice": None}
    results = (payload.get("chart") or {}).get("result") or []
    if not results:
        return {"preMarket": None, "postMarket": None, "regularMarketPrice": None}
    result = results[0]
    meta = result.get("meta") or {}
    pre = _raw_num(meta.get("preMarketPrice"))
    post = _raw_num(meta.get("postMarketPrice"))
    regular = _raw_num(meta.get("regularMarketPrice")) or _raw_num(meta.get("chartPreviousClose"))

    from datetime import time as dt_time
    from zoneinfo import ZoneInfo

    _et = ZoneInfo("America/New_York")
    timestamps = result.get("timestamp") or []
    quotes = (result.get("indicators") or {}).get("quote") or []
    closes = quotes[0].get("close") if quotes else []
    if timestamps and closes:
        last_pre = last_post = None
        for ts, cl in zip(timestamps, closes):
            if cl is None:
                continue
            try:
                px = float(cl)
            except (TypeError, ValueError):
                continue
            if not (px > 0):
                continue
            try:
                et = pd.Timestamp(ts, unit="s", tz="UTC").tz_convert(_et)
            except Exception:
                continue
            hm = et.time()
            if dt_time(4, 0) <= hm < dt_time(9, 30):
                last_pre = px
            elif dt_time(16, 0) <= hm < dt_time(20, 0):
                last_post = px
        if pre is None and last_pre is not None:
            pre = last_pre
        if post is None and last_post is not None:
            post = last_post

    return {"preMarket": pre, "postMarket": post, "regularMarketPrice": regular}


def yahoo_chart_meta(sym: str, session: Any) -> dict[str, Any]:
    """Yahoo v8 chart meta — 盘前/盘后价常与官网一致，v7 失败时的补充。"""
    sym_u = sym.strip().upper()
    if not sym_u or session is None:
        return {}
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{url_quote(sym_u)}?interval=1m&range=1d&includePrePost=true"
    )
    try:
        r = session.get(url, timeout=20)
        r.raise_for_status()
        payload = r.json()
    except Exception as e:
        _log.debug("chart meta %s: %s", sym_u, e)
        return {}
    results = (payload.get("chart") or {}).get("result") or []
    if not results:
        return {}
    meta = results[0].get("meta") or {}
    return meta if isinstance(meta, dict) else {}


def _trailing_pe_from_price_eps(
    price: float | None,
    eps: float | None,
    reported_pe: float | None,
) -> float | None:
    """Trailing P/E = 现价 / TTM EPS（与 Yahoo 页面一致）。"""
    if price is not None and price > 0 and eps is not None and eps > 0:
        return price / eps
    return reported_pe


def quote_summary_block(sym: str, session: Any, module: str) -> dict[str, Any]:
    sym_u = sym.strip().upper()
    if not sym_u or session is None:
        return {}
    url = (
        "https://query2.finance.yahoo.com/v10/finance/quoteSummary/"
        f"{url_quote(sym_u)}?modules={module}"
    )
    try:
        r = session.get(url, timeout=20)
        r.raise_for_status()
        payload = r.json()
    except Exception as e:
        _log.debug("quoteSummary %s %s: %s", sym_u, module, e)
        return {}
    results = (payload.get("quoteSummary") or {}).get("result") or []
    if not results:
        return {}
    block = results[0]
    return block if isinstance(block, dict) else {}


def resolve_sector_industry(
    t: Any,
    sym: str,
    session: Any,
) -> tuple[str, str]:
    sector = industry = ""
    ap = quote_summary_block(sym, session, "assetProfile").get("assetProfile") or {}
    sector = str(ap.get("sector") or "").strip()
    industry = str(ap.get("industry") or "").strip()
    if sector and industry:
        return sector, industry

    sp = quote_summary_block(sym, session, "summaryProfile").get("summaryProfile") or {}
    if not sector:
        sector = str(sp.get("sector") or sp.get("sectorDisp") or "").strip()
    if not industry:
        industry = str(sp.get("industry") or sp.get("industryDisp") or "").strip()
    if sector and industry:
        return sector, industry

    try:
        raw = getattr(t, "info", None) or {}
        if isinstance(raw, dict):
            if not sector:
                sector = str(raw.get("sector") or "").strip()
            if not industry:
                industry = str(raw.get("industry") or "").strip()
    except Exception as e:
        _log.debug("info sector %s: %s", sym, e)
    return sector, industry


def resolve_extended_market_prices(sym: str, session: Any) -> dict[str, float | None]:
    """盘前/盘后/现价（v7 + chart 1m 末笔）。"""
    ext = yahoo_chart_extended_prices(sym, session)
    q = yahoo_v7_quote(sym, session)
    pre = _raw_num(q.get("preMarketPrice")) or ext.get("preMarket")
    post = _raw_num(q.get("postMarketPrice")) or ext.get("postMarket")
    regular = (
        _raw_num(q.get("regularMarketPrice"))
        or ext.get("regularMarketPrice")
    )
    return {
        "preMarket": pre,
        "postMarket": post,
        "regularMarketPrice": regular,
    }


def resolve_authoritative_trailing_eps(
    sym: str,
    session: Any,
    t: Any | None = None,
    *,
    metrics_eps: float | None = None,
) -> float | None:
    """TTM EPS（禁止由 trailingPE 反推，避免 PE 锁死在错误值）。"""
    if metrics_eps is not None and metrics_eps > 0:
        return metrics_eps
    q = yahoo_v7_quote(sym, session)
    eps = _raw_num(q.get("epsTrailingTwelveMonths"))
    if eps is not None and eps > 0:
        return eps
    stats = quote_summary_block(sym, session, "defaultKeyStatistics").get("defaultKeyStatistics") or {}
    fin = quote_summary_block(sym, session, "financialData").get("financialData") or {}
    eps = _raw_num(stats.get("trailingEps")) or _raw_num(fin.get("epsTrailingTwelveMonths"))
    if eps is not None and eps > 0:
        return eps
    if t is not None:
        try:
            fi = t.fast_info
            eps = _raw_num(getattr(fi, "trailing_eps", None) or getattr(fi, "eps", None))
            if eps is not None and eps > 0:
                return eps
        except Exception:
            pass
        try:
            raw = getattr(t, "info", None) or {}
            if isinstance(raw, dict):
                eps = _raw_num(raw.get("trailingEps"))
                if eps is not None and eps > 0:
                    return eps
        except Exception:
            pass
    return None


def resolve_pe_pb_v7(
    sym: str,
    session: Any,
    *,
    current_price: float | None = None,
) -> dict[str, Any]:
    """单次 v7/quote 请求获取 PE/PB，避免 quoteSummary 连发触发 429。"""
    q = yahoo_v7_quote(sym, session)
    if not q:
        return {}
    pe = _raw_num(q.get("trailingPE"))
    pb = _raw_num(q.get("priceToBook"))
    last = _raw_num(q.get("regularMarketPrice")) or current_price
    eps = _raw_num(q.get("epsTrailingTwelveMonths"))
    if pe is None:
        pe = _trailing_pe_from_price_eps(last, eps, None)
    return {
        "pe": pe,
        "pb": pb,
        "trailingEps": eps,
        "regularMarketPrice": last,
        "sector": str(q.get("sector") or "").strip(),
        "industry": str(q.get("industry") or "").strip(),
        "peSource": "v7" if _raw_num(q.get("trailingPE")) is not None else "computed",
    }


def resolve_pe_pb_metrics(
    sym: str,
    session: Any,
    *,
    current_price: float | None = None,
    t: Any | None = None,
) -> dict[str, float | None]:
    """与 Yahoo 页一致：优先 v7/quoteSummary 的 trailingPE、priceToBook。"""
    q = yahoo_v7_quote(sym, session)
    ext = yahoo_chart_extended_prices(sym, session)
    pe = _raw_num(q.get("trailingPE"))
    pb = _raw_num(q.get("priceToBook"))
    last = (
        _raw_num(q.get("regularMarketPrice"))
        or ext.get("regularMarketPrice")
        or current_price
    )
    eps = resolve_authoritative_trailing_eps(
        sym, session, t, metrics_eps=_raw_num(q.get("epsTrailingTwelveMonths"))
    )

    stats = quote_summary_block(sym, session, "defaultKeyStatistics").get("defaultKeyStatistics") or {}
    fin = quote_summary_block(sym, session, "financialData").get("financialData") or {}
    detail = quote_summary_block(sym, session, "summaryDetail").get("summaryDetail") or {}
    if pe is None:
        pe = _raw_num(stats.get("trailingPE")) or _raw_num(detail.get("trailingPE"))
    if pb is None:
        pb = _raw_num(stats.get("priceToBook")) or _raw_num(detail.get("priceToBook"))
    if eps is None:
        eps = resolve_authoritative_trailing_eps(sym, session, t, metrics_eps=None)
    bv = _raw_num(stats.get("bookValue"))
    if pb is None and bv is not None and bv > 0 and last is not None and last > 0:
        pb = last / bv
    if pe is None:
        pe = _trailing_pe_from_price_eps(last, eps, None)
        pe_source = "computed"
    elif _raw_num(q.get("trailingPE")) is not None and abs(pe - float(_raw_num(q.get("trailingPE")))) < 0.01:
        pe_source = "v7"
    elif _raw_num(stats.get("trailingPE")) is not None or _raw_num(detail.get("trailingPE")) is not None:
        pe_source = "quoteSummary"
    else:
        pe_source = "trailingPE"

    return {
        "pe": pe,
        "pb": pb,
        "trailingEps": eps,
        "regularMarketPrice": last,
        "bookValue": bv,
        "peSource": pe_source,
    }


def resolve_listing_cutoff_date(t: Any, sym: str, session: Any) -> date | None:
    """最早可信财报日：不早于上市日（略留缓冲）。"""
    epoch: int | None = None
    try:
        raw = getattr(t, "info", None) or {}
        if isinstance(raw, dict) and raw.get("firstTradeDateEpoch"):
            epoch = int(raw["firstTradeDateEpoch"])
    except Exception:
        epoch = None
    if epoch is None:
        sp = quote_summary_block(sym, session, "summaryProfile").get("summaryProfile") or {}
        try:
            if sp.get("firstTradeDateEpoch"):
                epoch = int(sp["firstTradeDateEpoch"])
        except (TypeError, ValueError):
            epoch = None
    if epoch is None:
        return None
    try:
        return datetime.fromtimestamp(epoch, tz=timezone.utc).date()
    except (OSError, OverflowError, ValueError):
        return None
