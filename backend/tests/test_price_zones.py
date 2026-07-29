"""技术分析支撑/阻力价带单元测试。"""

import pandas as pd

from indicators.price_zones import compute_price_zones_snapshot, flatten_price_zones_snapshot


def _make_df(n: int = 120, base: float = 100.0) -> pd.DataFrame:
    close = [base + (i % 20) * 0.3 - (i % 7) * 0.1 for i in range(n)]
    high = [c + 0.5 for c in close]
    low = [c - 0.5 for c in close]
    return pd.DataFrame({"high": high, "low": low, "close": close})


def test_support_resistance_from_technical_levels():
    df = _make_df()
    current = float(df["close"].iloc[-1])
    snap = compute_price_zones_snapshot(df, current_price=current)
    assert snap["meta"]["algorithm"] == "ta_support_resistance_v2"
    daily = snap["daily"]
    assert daily is not None
    assert daily["supportZone"]["lower"] <= daily["supportZone"]["upper"]
    assert daily["resistanceZone"]["lower"] <= daily["resistanceZone"]["upper"]
    assert "双底" not in (daily.get("zoneSummaryZh") or "")
    assert "M头" not in (daily.get("zoneSummaryZh") or "")
    assert daily["currentPrice"] == current


def test_zone_width_capped_at_8pct_or_narrowed():
    df = _make_df(base=200.0)
    current = 100.0
    snap = compute_price_zones_snapshot(df, current_price=current)
    daily = snap["daily"]
    assert daily is not None
    sup_w = daily["supportWidthPct"]
    res_w = daily["resistanceWidthPct"]
    assert sup_w <= 8.01
    assert res_w <= 8.01


def test_flatten_uses_current_price():
    df = _make_df()
    live = 42.5
    snap = compute_price_zones_snapshot(df, current_price=live)
    flat = flatten_price_zones_snapshot(snap)
    assert flat["currentPrice"] == live
    assert flat["lastClose"] == live
    assert flat.get("buyLo") is not None
    assert flat.get("sellHi") is not None
    assert flat.get("zoneSummaryZh")


def test_no_simple_percent_band_when_wide():
    """宽跨度技术位时应收窄到单点 ±1%，而非现价±8%。"""
    n = 80
    close = [50.0] * 40 + [100.0] * 40
    high = [c + 1 for c in close]
    low = [c - 1 for c in close]
    df = pd.DataFrame({"high": high, "low": low, "close": close})
    snap = compute_price_zones_snapshot(df, current_price=100.0)
    daily = snap["daily"]
    assert daily is not None
    sup = daily["supportZone"]
    width = (sup["upper"] - sup["lower"]) / 100.0 * 100.0
    assert width <= 8.01
    assert sup["lower"] != 92.0 or sup["upper"] != 100.0
