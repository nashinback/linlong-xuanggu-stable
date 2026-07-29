"""Watchlist 形态参考标签持久化。"""

from __future__ import annotations

import pytest

from db import user_data


@pytest.fixture(autouse=True)
def _fresh_watchlist_db(tmp_path, monkeypatch):
    db = tmp_path / "watchlist.db"
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr("db.user_data.sqlite_db_path", lambda: db)
    user_data.init_user_data_schema()
    yield


def test_watchlist_create_persists_chart_tags():
    row = user_data.watchlist_create(
        "AAPL",
        tags=["系统推荐"],
        note="测试",
        chart_tags=["下降结构", "反弹未确认"],
    )
    assert row["chart_tags"] == ["下降结构", "反弹未确认"]
    items = user_data.watchlist_list_items()
    assert len(items) == 1
    assert items[0]["chart_tags"] == ["下降结构", "反弹未确认"]


def test_watchlist_update_chart_tags():
    created = user_data.watchlist_create("MSFT")
    updated = user_data.watchlist_update(
        created["id"],
        tags=None,
        note=None,
        chart_tags=["下降结构"],
    )
    assert updated["chart_tags"] == ["下降结构"]


def test_watchlist_pin_toggle():
    created = user_data.watchlist_create("NVDA")
    assert created["pinned"] is False
    updated = user_data.watchlist_update(created["id"], tags=None, note=None, pinned=True)
    assert updated["pinned"] is True
    items = user_data.watchlist_list_items()
    assert items[0]["pinned"] is True
