"""行情 enrich 一致性。"""

from data.quote_enrich import finalize_quote_snapshot


def test_finalize_quote_snapshot_strips_extended_fields():
    q = finalize_quote_snapshot(
        {
            "symbol": "AAPL",
            "last": 180.0,
            "preMarketLast": 179.0,
            "postMarketLast": 181.5,
            "extendedHintZh": "盘后 181.50",
        },
    )
    assert q.get("last") == 180.0
    assert q.get("extendedHintZh") is None
    assert q.get("preMarket") is None
    assert q.get("postMarket") is None
