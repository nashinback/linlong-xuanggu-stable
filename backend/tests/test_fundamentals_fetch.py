"""fundamentals 缓存失效逻辑。"""

from data.fundamentals_fetch import _cache_stale_no_median


def test_cache_stale_when_pe_median_missing_despite_ignore_pb():
    """科技股 ignorePb 时仍应要求 PE 中位数，旧缓存不得长期命中。"""
    data = {
        "pe": 35.0,
        "pb": 40.0,
        "ignorePb": True,
        "ignorePe": False,
        "peMedian5y": None,
        "pbMedian5y": None,
        "valueNoteZh": "PE 35.1（历史中位数暂不可用）→ 无法对比偏离度",
    }
    assert _cache_stale_no_median(data) is True


def test_cache_stale_when_sector_missing():
    data = {
        "pe": 35.0,
        "pb": 40.0,
        "sector": None,
        "industry": None,
        "ignorePb": False,
        "peMedian5y": 28.0,
    }
    assert _cache_stale_no_median(data) is True


def test_cache_fresh_when_pe_median_present_ignore_pb():
    data = {
        "pe": 35.0,
        "pb": 40.0,
        "sector": "Technology",
        "industry": "Consumer Electronics",
        "ignorePb": True,
        "ignorePe": False,
        "peMedian5y": 28.5,
        "pbMedian5y": None,
        "valueNoteZh": "PE 35.1（历史中位数 28.5）→ 略偏高",
    }
    assert _cache_stale_no_median(data) is False
