"""红区脱离上轨检测。"""

import pandas as pd

from indicators.mid_red_detach_upper import (
    mid_red_detach_upper_consecutive_days,
    mid_red_detach_upper_hit,
)


def test_mid_red_detach_upper_hit_synthetic():
    diff = [0.4] * 20 + [1.92, 1.88, 1.85, 1.82, 1.79, 1.20]
    upper = [0.42] * 20 + [1.94, 1.90, 1.87, 1.84, 1.81, 1.78]
    mid = pd.DataFrame({"diff": diff, "upper": upper})
    assert mid_red_detach_upper_hit(mid) is True


def test_mid_red_detach_upper_false_when_flat():
    diff = [0.1] * 30
    upper = [0.12] * 30
    mid = pd.DataFrame({"diff": diff, "upper": upper})
    assert mid_red_detach_upper_hit(mid) is False


def test_mid_red_detach_false_when_diff_above_upper():
    diff = [1.0, 1.05, 1.02]
    upper = [0.9, 0.92, 0.94]
    mid = pd.DataFrame({"diff": diff, "upper": upper})
    assert mid_red_detach_upper_hit(mid) is False


def test_mid_red_detach_false_when_not_hugging():
    """未贴轨、间距已大，不应触发。"""
    diff = [5.0, 4.9, 4.8, 4.7, 4.6] + [4.5] * 22
    upper = [5.2, 6.0, 6.1, 6.2, 6.3] + [6.4] * 22
    mid = pd.DataFrame({"diff": diff, "upper": upper})
    assert mid_red_detach_upper_hit(mid) is False


def test_mid_red_detach_false_on_weekend_last_bar():
    diff = [0.4] * 25 + [1.92, 1.88, 1.85, 1.82, 1.79, 1.20]
    upper = [0.42] * 25 + [1.94, 1.90, 1.87, 1.84, 1.81, 1.78]
    idx = pd.date_range("2026-05-08", periods=len(diff), freq="D")
    assert idx[-1].weekday() == 6  # Sunday
    mid = pd.DataFrame({"diff": diff, "upper": upper}, index=idx)
    assert mid_red_detach_upper_hit(mid) is False


def test_msft_cached_multi_day_streak():
    from db.ohlcv_cache import get_cached_with_meta_full
    from indicators.mid_direction import candles_to_ohlcv_df, compute_mid_direction_frame

    candles, *_ = get_cached_with_meta_full("MSFT", "1d", "2y", allow_stale=True)
    if not candles:
        return
    mid = compute_mid_direction_frame(candles_to_ohlcv_df(candles))
    assert mid_red_detach_upper_hit(mid.loc[:"2026-06-04"]) is False
    assert mid_red_detach_upper_hit(mid.loc[:"2026-06-05"]) is True
    assert mid_red_detach_upper_hit(mid.loc[:"2026-06-09"]) is True
    assert mid_red_detach_upper_consecutive_days(mid.loc[:"2026-06-09"]) == 3
