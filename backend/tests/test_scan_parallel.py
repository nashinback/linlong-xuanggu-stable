from core.config import get_scan_parallel, get_scan_progress_sse_every
from screener.scan_stream_logic import process_scan_symbol_result


def test_scan_parallel_default():
    n = get_scan_parallel()
    assert 1 <= n <= 24


def test_process_scan_symbol_hit_event():
    grs_diag = {
        "greenToRed": 0,
        "satHot": 0,
        "satAppeared": 0,
        "strictHit": 0,
        "relaxedHit": 0,
    }
    lines, counted, is_err, bar = process_scan_symbol_result(
        task_id="t1",
        sym="AAPL",
        result={
            "ok": True,
            "symbol": "AAPL",
            "triBuyHit": True,
            "buyHit": True,
            "triSellHit": False,
            "greenToRedSatHit": False,
            "jueceCross": {"B": True, "A": False, "S": False, "C": False},
            "jueceCrossLabels": ["买入B"],
            "scores": {"p": 40, "barDate": "2026-06-20"},
            "barDate": "2026-06-20",
            "signals": [],
            "urgency_score": 0,
        },
        error=None,
        scan_mode="default",
        scan_mode_l="default",
        intersect=True,
        track_grs=False,
        grs_diag=grs_diag,
    )
    assert counted is True
    assert is_err is False
    assert bar == "2026-06-20"
    assert any("event: hit" in ln for ln in lines)


def test_progress_sse_every_sane():
    assert get_scan_progress_sse_every() >= 1
