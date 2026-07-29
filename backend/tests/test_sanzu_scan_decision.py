"""麟龙三指标组合买/卖（末根）单元测试。"""

from screener.sanzu_scan_decision import tri_indicator_buy_hit, tri_indicator_sell_hit


def _scores(**kw):
    base = {
        "trend": "up",
        "satSignal": "hot",
        "juece": 40.0,
        "mb": 1.0,
    }
    base.update(kw)
    return base


def test_tri_buy_needs_cross_b_or_a():
    assert tri_indicator_buy_hit(_scores(), juece_cross={"B": True, "A": False, "S": False, "C": False})
    assert tri_indicator_buy_hit(_scores(), juece_cross={"B": False, "A": True, "S": False, "C": False})
    assert not tri_indicator_buy_hit(_scores(), juece_cross={"B": False, "A": False, "S": False, "C": False})
    # 仅 Juece 高位、无穿越 → 不买
    assert not tri_indicator_buy_hit(_scores(juece=50.0), juece_cross={})


def test_tri_buy_needs_trend_up_and_sat_hot():
    assert not tri_indicator_buy_hit(
        _scores(trend="down"), juece_cross={"B": True, "A": False, "S": False, "C": False}
    )
    assert not tri_indicator_buy_hit(
        _scores(satSignal="neutral"), juece_cross={"B": True, "A": False, "S": False, "C": False}
    )


def test_tri_sell_needs_cross_s_or_c():
    s = _scores(trend="down", satSignal="neutral", juece=50.0)
    assert tri_indicator_sell_hit(s, juece_cross={"B": False, "A": False, "S": True, "C": False})
    assert tri_indicator_sell_hit(s, juece_cross={"B": False, "A": False, "S": False, "C": True})
    assert not tri_indicator_sell_hit(s, juece_cross={"B": False, "A": False, "S": False, "C": False})


def test_tri_sell_mid_and_sat():
    cross = {"B": False, "A": False, "S": True, "C": False}
    assert tri_indicator_sell_hit(
        _scores(trend="down", satSignal="neutral", juece=50.0, mb=1.0), juece_cross=cross
    )
    assert tri_indicator_sell_hit(
        _scores(trend="up", satSignal="neutral", juece=50.0, mb=-0.1), juece_cross=cross
    )
    assert not tri_indicator_sell_hit(
        _scores(trend="up", satSignal="neutral", juece=50.0, mb=1.0), juece_cross=cross
    )
    assert not tri_indicator_sell_hit(
        _scores(trend="down", satSignal="hot", juece=50.0), juece_cross=cross
    )
    assert not tri_indicator_sell_hit(
        _scores(trend="down", satSignal="no_volume", juece=50.0), juece_cross=cross
    )
