"""
日线/周线支撑阻力区间：麟龙信号配套的技术分析锚点。

仅给出价位参考，不判断买卖时机。基于真实技术位（低点/高点、均线、布林、斐波那契），
8% 仅作区间宽度上限检查，不用「现价 ± 固定比例」代替技术位。
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

MAX_ZONE_WIDTH_PCT = 8.0
NARROW_HALF_PCT = 1.0


def _bar_dates(ohlcv: pd.DataFrame) -> list[str]:
    """K 线交易日（优先 `_ts` 列，避免用 RangeIndex 当下标）。"""
    if "_ts" in ohlcv.columns:
        out: list[str] = []
        for x in ohlcv["_ts"]:
            if x is None or (isinstance(x, float) and pd.isna(x)):
                out.append("")
                continue
            if hasattr(x, "strftime"):
                try:
                    out.append(pd.Timestamp(x).strftime("%Y-%m-%d"))
                    continue
                except (TypeError, ValueError, OSError):
                    pass
            s = str(x).strip()[:10]
            if s.isdigit() and len(s) <= 3:
                out.append("")
            elif len(s) >= 8 and s[4] == "-":
                out.append(s)
            else:
                out.append("")
        if any(out):
            return out
    if "date" in ohlcv.columns:
        return [str(x)[:10] for x in ohlcv["date"].tolist()]
    if isinstance(ohlcv.index, pd.DatetimeIndex):
        return [pd.Timestamp(x).strftime("%Y-%m-%d") for x in ohlcv.index]
    try:
        parsed = pd.to_datetime(ohlcv.index, errors="coerce")
        if hasattr(parsed, "notna") and parsed.notna().any():
            return [
                pd.Timestamp(x).strftime("%Y-%m-%d") if pd.notna(x) else ""
                for x in parsed
            ]
    except (TypeError, ValueError):
        pass
    return []


def _sma(s: pd.Series, n: int) -> float | None:
    if len(s) < n:
        return None
    v = s.rolling(window=n, min_periods=n).mean().iloc[-1]
    return float(v) if pd.notna(v) else None


def _bollinger(close: pd.Series, n: int = 20, k: float = 2.0) -> tuple[float | None, float | None, float | None]:
    if len(close) < n:
        return None, None, None
    basis = close.rolling(window=n, min_periods=n).mean().iloc[-1]
    std = close.rolling(window=n, min_periods=n).std(ddof=0).iloc[-1]
    if pd.isna(basis) or pd.isna(std):
        return None, None, None
    b = float(basis)
    d = float(std) * k
    return b, b + d, b - d


def _recent_swing_range(
    high: pd.Series, low: pd.Series, lookback: int = 60
) -> tuple[float | None, float | None]:
    if len(high) < 5:
        return None, None
    n = min(lookback, len(high))
    seg_h = high.iloc[-n:]
    seg_l = low.iloc[-n:]
    return float(seg_h.max()), float(seg_l.min())


def _fib_levels(swing_hi: float, swing_lo: float) -> dict[str, float]:
    rng = swing_hi - swing_lo
    if rng <= 0:
        return {}
    return {
        "fib382": swing_lo + rng * 0.382,
        "fib500": swing_lo + rng * 0.5,
        "fib1618": swing_hi + rng * 0.618,
        "fib200": swing_hi + rng * 1.0,
    }


def _labeled_candidates(cands: list[tuple[float | None, str]]) -> list[tuple[float, str]]:
    out: list[tuple[float, str]] = []
    seen: set[float] = set()
    for price, label in cands:
        if price is None or price <= 0 or not np.isfinite(price):
            continue
        key = round(float(price), 4)
        if key in seen:
            continue
        seen.add(key)
        out.append((float(price), label))
    return out


def _build_zone_from_levels(
    levels: list[tuple[float, str]],
    current: float,
    *,
    side: str,
    max_width_pct: float = MAX_ZONE_WIDTH_PCT,
    narrow_half_pct: float = NARROW_HALF_PCT,
) -> tuple[float, float, list[str], bool]:
    """
    从候选技术位中选取离现价最近的 1～2 个组成区间。
    side: support | resistance
  宽度超过 max_width_pct 时，仅保留最近一个技术位并以 ±narrow_half_pct 收窄。
    """
    if current <= 0:
        return current, current, [], False

    if side == "support":
        pool = [(p, lb) for p, lb in levels if p <= current * 1.005]
        if not pool:
            pool = sorted(levels, key=lambda x: x[0])
            pool = pool[:1] if pool else []
    else:
        pool = [(p, lb) for p, lb in levels if p >= current * 0.995]
        if not pool:
            pool = sorted(levels, key=lambda x: x[0], reverse=True)
            pool = pool[:1] if pool else []

    if not pool:
        half = current * (narrow_half_pct / 100.0)
        return current - half, current + half, [], True

    pool.sort(key=lambda x: abs(x[0] - current))

    def _narrow_single(price: float, label: str) -> tuple[float, float, list[str], bool]:
        half = price * (narrow_half_pct / 100.0)
        return price - half, price + half, [label], True

    if len(pool) == 1:
        return _narrow_single(pool[0][0], pool[0][1])

    p1, l1 = pool[0]
    p2, l2 = pool[1]
    lo, hi = min(p1, p2), max(p1, p2)
    width_pct = (hi - lo) / current * 100.0
    labels = [l1, l2]
    if width_pct <= max_width_pct:
        return lo, hi, labels, False
    return _narrow_single(p1, l1)


def _format_labels(labels: list[str]) -> str:
    return " + ".join(labels) if labels else "技术位"


def _weekly_bars(daily: pd.DataFrame) -> pd.DataFrame:
    if daily.empty or "close" not in daily.columns:
        return pd.DataFrame()
    df = daily.copy()
    if "_ts" in df.columns:
        idx = pd.to_datetime(df["_ts"], errors="coerce")
    elif isinstance(df.index, pd.DatetimeIndex):
        idx = df.index
    elif "date" in df.columns:
        idx = pd.to_datetime(df["date"], errors="coerce")
    else:
        idx = pd.RangeIndex(len(df))
    df = df.set_index(idx)
    agg: dict[str, str] = {}
    for col in ("open", "high", "low", "close", "volume"):
        if col in df.columns:
            agg[col] = "max" if col == "high" else "min" if col == "low" else "last"
    if not agg:
        return pd.DataFrame()
    try:
        w = df.resample("W-FRI").agg(agg).dropna(subset=["close"])
        return w.reset_index(drop=True)
    except Exception:
        return pd.DataFrame()


def _zone_summary_zh(
    current: float,
    daily_sup: tuple[float, float, list[str]],
    daily_res: tuple[float, float, list[str]],
    weekly_sup: tuple[float, float, list[str]] | None,
    weekly_res: tuple[float, float, list[str]] | None,
) -> str:
    lines = [f"当前价 ${current:.2f}"]
    d_lo, d_hi, d_lbl = daily_sup
    lines.append(f"日线支撑 ${d_lo:.2f}-${d_hi:.2f}（{_format_labels(d_lbl)}）")
    r_lo, r_hi, r_lbl = daily_res
    lines.append(f"日线阻力 ${r_lo:.2f}-${r_hi:.2f}（{_format_labels(r_lbl)}）")
    if weekly_sup:
        w_lo, w_hi, w_lbl = weekly_sup
        lines.append(f"周线支撑 ${w_lo:.2f}-${w_hi:.2f}（{_format_labels(w_lbl)}）")
    if weekly_res:
        wr_lo, wr_hi, wr_lbl = weekly_res
        lines.append(f"周线阻力 ${wr_lo:.2f}-${wr_hi:.2f}（{_format_labels(wr_lbl)}）")
    return "\n".join(lines)


def flatten_price_zones_snapshot(
    pz: dict[str, Any] | None,
    last_close: float | None = None,
) -> dict[str, Any]:
    """将 compute_price_zones_snapshot 结果压平为 scan / sell_scan 用的 priceZones 字段。"""
    out: dict[str, Any] = {}
    if not isinstance(pz, dict):
        return out
    daily = pz.get("daily")
    if not isinstance(daily, dict):
        return out

    cur = daily.get("currentPrice")
    if cur is not None:
        out["currentPrice"] = float(cur)
        out["lastClose"] = float(cur)
    elif last_close is not None:
        out["currentPrice"] = float(last_close)
        out["lastClose"] = float(last_close)

    buy_zone = daily.get("supportZone") or daily.get("buyZone")
    if isinstance(buy_zone, dict):
        if buy_zone.get("lower") is not None:
            out["buyLo"] = float(buy_zone["lower"])
        if buy_zone.get("upper") is not None:
            out["buyHi"] = float(buy_zone["upper"])
        if buy_zone.get("noteZh"):
            out["supportNoteZh"] = str(buy_zone["noteZh"])

    sell_zone = daily.get("resistanceZone") or daily.get("sellZone")
    if isinstance(sell_zone, dict):
        if sell_zone.get("lower") is not None:
            out["sellLo"] = float(sell_zone["lower"])
        if sell_zone.get("upper") is not None:
            out["sellHi"] = float(sell_zone["upper"])
        if sell_zone.get("noteZh"):
            out["resistanceNoteZh"] = str(sell_zone["noteZh"])

    weekly = pz.get("weekly")
    if isinstance(weekly, dict):
        ws = weekly.get("supportZone")
        if isinstance(ws, dict):
            if ws.get("lower") is not None:
                out["weeklySupportLo"] = float(ws["lower"])
            if ws.get("upper") is not None:
                out["weeklySupportHi"] = float(ws["upper"])
            if ws.get("noteZh"):
                out["weeklySupportNoteZh"] = str(ws["noteZh"])
        wr = weekly.get("resistanceZone")
        if isinstance(wr, dict):
            if wr.get("lower") is not None:
                out["weeklyResistanceLo"] = float(wr["lower"])
            if wr.get("upper") is not None:
                out["weeklyResistanceHi"] = float(wr["upper"])
            if wr.get("noteZh"):
                out["weeklyResistanceNoteZh"] = str(wr["noteZh"])

    zs = daily.get("zoneSummaryZh")
    if zs:
        out["zoneSummaryZh"] = str(zs)

    return out


def compute_price_zones_snapshot(
    ohlcv: pd.DataFrame,
    *,
    current_price: float | None = None,
) -> dict[str, Any]:
    if ohlcv.empty or "close" not in ohlcv.columns:
        return {"meta": {"algorithm": "none"}, "daily": None}

    c = ohlcv["close"].astype(float)
    h = ohlcv["high"].astype(float) if "high" in ohlcv.columns else c
    low = ohlcv["low"].astype(float) if "low" in ohlcv.columns else c
    last_bar = float(c.iloc[-1])
    current = float(current_price) if current_price is not None and current_price > 0 else last_bar

    sma50 = _sma(c, 50)
    _, bb_upper, bb_lower = _bollinger(c, 20, 2.0)

    recent_low = float(low.rolling(20, min_periods=5).min().iloc[-1]) if len(low) >= 5 else None
    recent_high = float(h.rolling(20, min_periods=5).max().iloc[-1]) if len(h) >= 5 else None

    swing_hi, swing_lo = _recent_swing_range(h, low, 60)
    fib = _fib_levels(swing_hi, swing_lo) if swing_hi is not None and swing_lo is not None else {}

    support_levels = _labeled_candidates(
        [
            (recent_low, "近期低点"),
            (sma50, "SMA50"),
            (bb_lower, "布林带下轨"),
            (fib.get("fib382"), "斐波那契38.2%"),
            (fib.get("fib500"), "斐波那契50%"),
        ]
    )
    resistance_levels = _labeled_candidates(
        [
            (recent_high, "近期高点"),
            (bb_upper, "布林带上轨"),
            (fib.get("fib1618"), "斐波那契161.8%"),
            (fib.get("fib200"), "斐波那契200%"),
        ]
    )

    sup_lo, sup_hi, sup_labels, sup_narrowed = _build_zone_from_levels(
        support_levels, current, side="support"
    )
    res_lo, res_hi, res_labels, res_narrowed = _build_zone_from_levels(
        resistance_levels, current, side="resistance"
    )

    sup_width = (sup_hi - sup_lo) / current * 100.0 if current else 0.0
    res_width = (res_hi - res_lo) / current * 100.0 if current else 0.0

    weekly_block: dict[str, Any] | None = None
    w_df = _weekly_bars(ohlcv)
    if not w_df.empty and "close" in w_df.columns:
        wc = w_df["close"].astype(float)
        wh = w_df["high"].astype(float) if "high" in w_df.columns else wc
        w_sma20 = _sma(wc, 20)
        look52 = min(252, len(h))
        w52_hi = float(h.iloc[-look52:].max()) if look52 > 0 else None

        w_sup_levels = _labeled_candidates([(w_sma20, "周线SMA20")])
        w_res_levels = _labeled_candidates([(w52_hi, "52周高点附近")])

        if w_sup_levels:
            ws_lo, ws_hi, ws_lbl, _ = _build_zone_from_levels(w_sup_levels, current, side="support")
        else:
            ws_lo, ws_hi, ws_lbl = sup_lo, sup_hi, ["周线SMA20"]

        if w_res_levels:
            wr_lo, wr_hi, wr_lbl, _ = _build_zone_from_levels(w_res_levels, current, side="resistance")
        else:
            wr_lo, wr_hi, wr_lbl = res_lo, res_hi, ["52周高点附近"]

        weekly_block = {
            "supportZone": {
                "lower": round(ws_lo, 4),
                "upper": round(ws_hi, 4),
                "noteZh": _format_labels(ws_lbl),
            },
            "resistanceZone": {
                "lower": round(wr_lo, 4),
                "upper": round(wr_hi, 4),
                "noteZh": _format_labels(wr_lbl),
            },
        }

    daily_sup = (sup_lo, sup_hi, sup_labels)
    daily_res = (res_lo, res_hi, res_labels)
    weekly_sup = None
    weekly_res = None
    if weekly_block:
        ws = weekly_block["supportZone"]
        wr = weekly_block["resistanceZone"]
        weekly_sup = (float(ws["lower"]), float(ws["upper"]), [ws["noteZh"]])
        weekly_res = (float(wr["lower"]), float(wr["upper"]), [wr["noteZh"]])

    summary = _zone_summary_zh(current, daily_sup, daily_res, weekly_sup, weekly_res)

    return {
        "meta": {
            "algorithm": "ta_support_resistance_v2",
            "note": "麟龙信号决定做不做；本区间为支撑/阻力技术位参考，8% 仅为宽度上限检查。",
            "currentPriceSource": "live" if current_price is not None else "last_bar",
            "lastBarClose": last_bar,
            "anchors": {
                "recentLow": round(recent_low, 4) if recent_low is not None else None,
                "recentHigh": round(recent_high, 4) if recent_high is not None else None,
                "sma50": round(sma50, 4) if sma50 is not None else None,
                "bbLower": round(bb_lower, 4) if bb_lower is not None else None,
                "bbUpper": round(bb_upper, 4) if bb_upper is not None else None,
                "fib382": round(fib["fib382"], 4) if "fib382" in fib else None,
                "fib500": round(fib["fib500"], 4) if "fib500" in fib else None,
                "fib1618": round(fib["fib1618"], 4) if "fib1618" in fib else None,
                "fib200": round(fib["fib200"], 4) if "fib200" in fib else None,
            },
            "supportNarrowed": sup_narrowed,
            "resistanceNarrowed": res_narrowed,
        },
        "daily": {
            "currentPrice": current,
            "lastClose": current,
            "supportZone": {
                "lower": round(sup_lo, 4),
                "upper": round(sup_hi, 4),
                "noteZh": _format_labels(sup_labels),
            },
            "resistanceZone": {
                "lower": round(res_lo, 4),
                "upper": round(res_hi, 4),
                "noteZh": _format_labels(res_labels),
            },
            "buyZone": {"lower": round(sup_lo, 4), "upper": round(sup_hi, 4)},
            "sellZone": {"lower": round(res_lo, 4), "upper": round(res_hi, 4)},
            "supportWidthPct": round(sup_width, 3),
            "resistanceWidthPct": round(res_width, 3),
            "zoneSummaryZh": summary,
        },
        "weekly": weekly_block,
    }
