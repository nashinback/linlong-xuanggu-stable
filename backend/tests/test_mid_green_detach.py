"""中期·绿区脱离下轨扫描。"""

import pandas as pd

from indicators.mid_green_detach import (
    mid_green_detach_lower_consecutive_days,
    mid_green_detach_lower_hit,
)


def test_mid_green_detach_lower_hit_synthetic():
    """构造：绿区下行贴轨后末根 DIFF 脱离 LOWER。"""
    diff = [-0.4] * 20 + [-1.92, -1.88, -1.85, -1.82, -1.79, -1.58]
    lower = [-0.42] * 20 + [-1.94, -1.90, -1.87, -1.84, -1.81, -1.78]
    mid = pd.DataFrame({"diff": diff, "lower": lower})
    assert mid_green_detach_lower_hit(mid) is True
    assert mid_green_detach_lower_consecutive_days(mid) == 1


def test_mid_green_detach_false_when_flat():
    n = 30
    close = pd.Series([100.0] * n)
    from indicators.mid_direction import compute_mid_direction_frame

    ohlcv = pd.DataFrame(
        {"open": close, "high": close + 1, "low": close - 1, "close": close, "volume": 1e6}
    )
    mid = compute_mid_direction_frame(ohlcv)
    assert mid_green_detach_lower_hit(mid) is False
