"""earnings 上市日过滤。"""

from datetime import date, timedelta

from data.earnings_fetch import _filter_events_after_listing, _parse_ymd


def test_filter_pre_ipo_earnings():
    listing = date(2022, 8, 2)
    events = [
        {"date": "2007-03-26", "reportedEps": -142.5},
        {"date": "2023-05-15", "reportedEps": 0.12},
        {"date": "2024-02-10", "reportedEps": 0.08},
    ]
    kept = _filter_events_after_listing(events, listing)
    dates = [_parse_ymd(e["date"]) for e in kept]
    assert date(2007, 3, 26) not in dates
    assert date(2023, 5, 15) in dates
    assert date(2024, 2, 10) in dates


def test_filter_without_listing_keeps_all():
    events = [{"date": "2007-03-26"}, {"date": "2024-01-01"}]
    assert len(_filter_events_after_listing(events, None)) == 2
