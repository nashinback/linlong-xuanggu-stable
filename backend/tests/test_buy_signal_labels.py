from screener.buy_signal_labels import buy_fields_from_snap, buy_label_zh


def test_buy_label_tri():
    can, label = buy_label_zh({"triBuyHit": True, "buyHit": True})
    assert can is True
    assert label == "可买入·三指标买"


def test_buy_fields_from_snap():
    fields = buy_fields_from_snap(
        {
            "ok": True,
            "triBuyHit": False,
            "buyHit": True,
            "addHit": False,
            "scores": {"p": 55, "close": 10.5, "trend": "up", "satSignal": "hot"},
            "priceZones": {"buyLo": 9.5, "buyHi": 10.2, "lastClose": 10.5},
        }
    )
    assert fields["canBuy"] is True
    assert fields["buyLabelZh"] == "可关注·买B"
    assert fields["buyLo"] == 9.5
    assert fields["p"] == 55
