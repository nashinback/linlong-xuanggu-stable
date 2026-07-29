from jobs.ohlcv_warmup import _apply_warmup_row, _warmup_progress_message


def test_warmup_row_counts_add_up():
    st: dict = {"done": 0, "ok": 0, "failed": 0, "missSkipped": 0, "cacheHits": 0, "total": 4}
    _apply_warmup_row(st, {"ok": True, "cached": False})
    _apply_warmup_row(st, {"ok": True, "cached": True})
    _apply_warmup_row(st, {"miss": True, "cached": True})
    _apply_warmup_row(st, {"ok": False, "error": "x"})
    assert st["done"] == 4
    assert st["ok"] + st["failed"] + st["missSkipped"] == st["done"]
    msg = _warmup_progress_message({**st, "total": 4})
    assert "无数据跳过 1" in msg
    assert "缓存命中 1" in msg
