"""回测核心引擎。"""

from __future__ import annotations

import logging
from typing import Any

import pandas as pd

from backtest.conditions import check_buy_conditions, check_sell_conditions
from core.config import decision_juece_a_span
from data.ohlcv_best import load_best_daily_df
from indicators.decision_curve import DecisionCurveParams, compute_decision_frame
from indicators.mid_direction import compute_mid_direction_frame
from indicators.saturation import compute_saturation_frame

_log = logging.getLogger(__name__)


def _load_symbol_frames(
    symbol: str, start: str, end: str
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame] | None:
    """拉取最长可用日线并计算三指标（复用扫描预热缓存，不按暖机窗口截断）。"""
    df = load_best_daily_df(symbol, purpose="chart", end=end, min_bars=60)
    if df.empty:
        return None
    params = DecisionCurveParams(juece_a_span=decision_juece_a_span())
    mid = compute_mid_direction_frame(df)
    sat = compute_saturation_frame(df)
    dec = compute_decision_frame(df, params)
    return df, mid, sat, dec


def run_backtest(
    symbols: list[str],
    start_date: str,
    end_date: str,
    *,
    buy_conditions: dict[str, bool],
    buy_logic: str = "AND",
    sell_conditions: dict[str, bool],
    max_hold_days: int | None = 30,
    max_loss_pct: float | None = 10.0,
    max_gain_pct: float | None = None,
) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    diagnostics: dict[str, Any] = {
        "symbolsAttempted": 0,
        "symbolsWithData": 0,
        "symbolsWithoutData": 0,
        "buySignalBars": 0,
    }
    start_ts = pd.Timestamp(start_date[:10]).normalize()
    end_ts = pd.Timestamp(end_date[:10]).normalize()

    def _bar_day(ts: Any) -> pd.Timestamp:
        t = pd.Timestamp(ts)
        if t.tz is not None:
            t = t.tz_convert("UTC").tz_localize(None)
        return t.normalize()

    for symbol in symbols:
        sym = symbol.strip().upper()
        if not sym:
            continue
        diagnostics["symbolsAttempted"] += 1
        data_loaded = False
        try:
            loaded = _load_symbol_frames(sym, start_date, end_date)
            if loaded is None:
                diagnostics["symbolsWithoutData"] += 1
                continue
            data_loaded = True
            diagnostics["symbolsWithData"] += 1
            df, mid, sat, dec = loaded
            in_position = False
            entry_idx: int | None = None
            entry_price: float | None = None
            entry_date = None
            signal_date = None
            entry_signals: list[str] = []
            last_entry_signal_idx: int | None = None

            for i in range(1, len(df) - 1):
                bar_date = _bar_day(df.index[i])
                if bar_date < start_ts or bar_date > end_ts:
                    continue
                if not in_position:
                    ok, buy_hits = check_buy_conditions(
                        mid, sat, dec, df, i, buy_conditions, buy_logic
                    )
                    if ok:
                        diagnostics["buySignalBars"] += 1
                    if ok and (last_entry_signal_idx is None or i > last_entry_signal_idx + 1):
                        entry_idx = i + 1
                        if entry_idx >= len(df):
                            break
                        entry_price = float(df["open"].iloc[entry_idx])
                        entry_date = _bar_day(df.index[entry_idx])
                        signal_date = bar_date
                        entry_signals = buy_hits
                        in_position = True
                        last_entry_signal_idx = i
                else:
                    assert entry_idx is not None and entry_price is not None
                    current_bar = _bar_day(df.index[i])
                    current_price = float(df["close"].iloc[i])
                    hold_days = (current_bar - entry_date).days if entry_date is not None else 0
                    current_return = (current_price - entry_price) / entry_price

                    sell_ok, sell_hits = check_sell_conditions(mid, sat, dec, df, i, sell_conditions)
                    exit_reason = None
                    if sell_ok:
                        exit_reason = "signal"
                    elif max_hold_days and hold_days >= max_hold_days:
                        exit_reason = "max_hold"
                    elif max_loss_pct is not None and current_return <= -max_loss_pct / 100.0:
                        exit_reason = "stop_loss"
                    elif max_gain_pct is not None and current_return >= max_gain_pct / 100.0:
                        exit_reason = "take_profit"

                    if exit_reason:
                        exit_price = current_price
                        results.append(
                            {
                                "symbol": sym,
                                "signal_date": str(signal_date)[:10] if signal_date is not None else None,
                                "entry_date": str(entry_date)[:10],
                                "entry_price": round(entry_price, 4),
                                "entry_signals": entry_signals,
                                "exit_signal_date": str(current_bar)[:10],
                                "exit_date": str(current_bar)[:10],
                                "exit_price": round(exit_price, 4),
                                "exit_signals": sell_hits if exit_reason == "signal" else [],
                                "hold_days": hold_days,
                                "return_pct": round(current_return * 100.0, 2),
                                "exit_reason": exit_reason,
                                "win": current_return > 0,
                            }
                        )
                        in_position = False
                        entry_idx = None
                        entry_price = None
                        entry_date = None
                        signal_date = None
        except Exception as e:
            _log.debug("backtest %s: %s", sym, e)
            if not data_loaded:
                diagnostics["symbolsWithoutData"] += 1
    return {"trades": results, "diagnostics": diagnostics}
