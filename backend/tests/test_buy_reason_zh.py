"""买入标签说明单元测试。"""

from screener.buy_signal_labels import buy_label_zh, buy_reason_zh


def test_buy_b_only_not_tri():
    snap = {
        "ok": True,
        "triBuyHit": False,
        "buyHit": True,
        "addHit": False,
        "scores": {"trend": "up", "satSignal": "neutral"},
        "jueceCrossLabels": ["买B"],
    }
    can, label = buy_label_zh(snap)
    assert can is True
    assert label == "可关注·买B"
    reason = buy_reason_zh(snap)
    assert "买B" in reason
    assert "sat=neutral" in reason
    assert "三指标买" in reason or "三指标" in reason


def test_tri_buy_reason():
    snap = {
        "ok": True,
        "triBuyHit": True,
        "buyHit": True,
        "scores": {"trend": "up", "satSignal": "hot"},
        "jueceCrossLabels": ["买B"],
    }
    can, label = buy_label_zh(snap)
    assert can and "三指标" in label
    assert "triBuyHit" in buy_reason_zh(snap)
