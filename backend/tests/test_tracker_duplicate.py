"""信号追踪器：买入日期、重复检测、远期收益偏移。"""

import pytest

from db.signal_tracker_store import init_signal_tracker_table, tracker_create, tracker_find_duplicate
from db.paths import sqlite_db_path


@pytest.fixture(autouse=True)
def _fresh_tracker_table(tmp_path, monkeypatch):
    db = tmp_path / "t.db"
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr("db.signal_tracker_store.sqlite_db_path", lambda: db)
    init_signal_tracker_table()
    yield


def test_tracker_duplicate_detection():
    tracker_create(
        {
            "symbol": "AAPL",
            "scan_date": "2026-06-25",
            "buy_price": 200.5,
            "buy_price_filled": 1,
        }
    )
    dup = tracker_find_duplicate("AAPL", "2026-06-25", 200.5)
    assert dup is not None
    with pytest.raises(ValueError, match="重复记录"):
        tracker_create(
            {
                "symbol": "AAPL",
                "scan_date": "2026-06-25",
                "buy_price": 200.5,
                "buy_price_filled": 1,
            }
        )


def test_resolve_buy_defaults_to_next_open():
    import pandas as pd

    from data.tracker_snapshot import resolve_buy_date_and_price

    idx = pd.date_range("2026-06-22", periods=10, freq="B")
    df = pd.DataFrame({"close": range(10), "open": [100.0 + i for i in range(10)]}, index=idx)

    def fake_load(sym, period=None):
        return df

    import data.tracker_snapshot as mod

    orig = mod._load_daily_df
    mod._load_daily_df = fake_load
    try:
        bd, bp = resolve_buy_date_and_price("TEST", "2026-06-25")
        assert bd == "2026-06-26"
        assert bp == 100.0 + idx.get_loc(pd.Timestamp("2026-06-26"))
    finally:
        mod._load_daily_df = orig


def test_resolve_buy_honors_explicit_buy_date_open():
    import pandas as pd

    from data.tracker_snapshot import resolve_buy_date_and_price

    idx = pd.date_range("2026-06-22", periods=10, freq="B")
    df = pd.DataFrame({"close": range(10), "open": [50.0 + i for i in range(10)]}, index=idx)

    def fake_load(sym, period=None):
        return df

    import data.tracker_snapshot as mod

    orig = mod._load_daily_df
    mod._load_daily_df = fake_load
    try:
        bd, bp = resolve_buy_date_and_price("TEST", "2026-06-25", buy_date="2026-06-29")
        assert bd == "2026-06-29"
        assert bp == 50.0 + idx.get_loc(pd.Timestamp("2026-06-29"))
    finally:
        mod._load_daily_df = orig


def test_resolve_buy_returns_tuple_when_no_ohlcv():
    import data.tracker_snapshot as mod

    def empty_load(sym, period=None):
        import pandas as pd
        return pd.DataFrame()

    orig = mod._load_daily_df
    mod._load_daily_df = empty_load
    try:
        out = mod.resolve_buy_date_and_price("NOPE", "2026-06-25")
        assert out == (None, None)
    finally:
        mod._load_daily_df = orig


def test_manual_route_no_data_allows_pending_entry():
    from fastapi.testclient import TestClient
    from main import app
    import data.tracker_snapshot as mod

    def empty_load(sym, period=None):
        import pandas as pd
        return pd.DataFrame()

    orig = mod._load_daily_df
    mod._load_daily_df = empty_load
    try:
        client = TestClient(app)
        r = client.post("/api/tracker/manual", json={"symbol": "ZZZZ", "scan_date": "2026-07-10"})
        assert r.status_code == 200, r.text
        j = r.json()
        assert j["symbol"] == "ZZZZ"
        assert j["scan_date"] == "2026-07-10"
        assert not j.get("buy_price_filled")
    finally:
        mod._load_daily_df = orig


def test_fill_pending_buy_when_monday_bar_exists():
    import pandas as pd
    import data.tracker_snapshot as mod

    idx = pd.date_range("2026-07-06", periods=6, freq="B")
    df = pd.DataFrame({"open": [10, 11, 12, 13, 14, 15], "close": [10, 11, 12, 13, 14, 15]}, index=idx)

    def fake_load(sym, period=None):
        return df

    orig = mod._load_daily_df
    mod._load_daily_df = fake_load
    try:
        row = {"symbol": "T", "scan_date": "2026-07-10", "buy_price_filled": False}
        patch = mod.fill_pending_buy_entry(row)
        assert patch.get("buy_price") == 15.0
        assert patch.get("buy_date") == "2026-07-13"
    finally:
        mod._load_daily_df = orig


def test_fill_pending_buy_waits_until_next_bar_exists():
    import pandas as pd
    import data.tracker_snapshot as mod

    idx = pd.date_range("2026-07-06", periods=5, freq="B")
    df = pd.DataFrame({"open": [10, 11, 12, 13, 14], "close": [10, 11, 12, 13, 14]}, index=idx)

    def fake_load(sym, period=None):
        return df

    orig = mod._load_daily_df
    mod._load_daily_df = fake_load
    try:
        row = {"symbol": "T", "scan_date": "2026-07-10", "buy_price_filled": False}
        assert mod.fill_pending_buy_entry(row) == {}
    finally:
        mod._load_daily_df = orig


def test_forward_offsets_from_entry_day_after_signal():
    import pandas as pd

    from data.tracker_snapshot import forward_prices_from_scan

    idx = pd.date_range("2026-06-22", periods=20, freq="B")
    closes = [100.0 + i for i in range(len(idx))]
    df = pd.DataFrame({"close": closes, "open": closes}, index=idx)

    def fake_load(sym, period=None):
        return df

    import data.tracker_snapshot as mod

    orig = mod._load_daily_df
    mod._load_daily_df = fake_load
    try:
        signal_day = "2026-06-25"
        buy_price = 200.0
        out = forward_prices_from_scan("TEST", signal_day, buy_price)
        assert out.get("buy_date") == "2026-06-26"
        signal_idx = idx.get_loc(pd.Timestamp(signal_day))
        entry_idx = signal_idx + 1
        expected_1d_close = float(closes[entry_idx + 1])
        expected_ret = round((expected_1d_close - buy_price) / buy_price * 100.0, 2)
        assert out["return_1d"] == expected_ret
        assert "return_3d" in out
    finally:
        mod._load_daily_df = orig


def test_forward_offsets_honors_explicit_buy_date():
    import pandas as pd

    from data.tracker_snapshot import forward_prices_from_scan

    idx = pd.date_range("2026-06-22", periods=20, freq="B")
    closes = [50.0 + i for i in range(len(idx))]
    df = pd.DataFrame({"close": closes, "open": closes}, index=idx)

    def fake_load(sym, period=None):
        return df

    import data.tracker_snapshot as mod

    orig = mod._load_daily_df
    mod._load_daily_df = fake_load
    try:
        out = forward_prices_from_scan("TEST", "2026-06-25", 100.0, buy_date="2026-06-29")
        entry_idx = idx.get_loc(pd.Timestamp("2026-06-29"))
        expected_1d_close = float(closes[entry_idx + 1])
        expected_ret = round((expected_1d_close - 100.0) / 100.0 * 100.0, 2)
        assert out["return_1d"] == expected_ret
    finally:
        mod._load_daily_df = orig
