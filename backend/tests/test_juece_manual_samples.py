"""Manual sample checks from user-provided Juece values."""

from screener.juece_cross_events import juece_cross_on_last_bar, scan_decision_from_juece_cross


def _decision(prev_j: float, curr_j: float) -> str:
    return scan_decision_from_juece_cross(juece_cross_on_last_bar(prev_j, curr_j))


def test_manual_samples_aapl_tsla_amd_jpm():
    # AAPL
    assert _decision(39.17, 55.95) == "add"
    assert _decision(33.57, 40.57) == "buy"
    assert _decision(58.75, 53.16) == "sell"
    assert _decision(71.34, 61.55) == "clear"

    # TSLA
    assert _decision(43.36, 57.35) == "add"
    assert _decision(32.17, 39.17) == "buy"
    assert _decision(58.75, 48.96) == "sell"
    assert _decision(72.74, 62.95) == "clear"

    # AMD
    assert _decision(41.97, 51.76) == "add"
    assert _decision(33.57, 43.36) == "buy"
    assert _decision(60.15, 55.95) == "sell"
    assert _decision(72.74, 57.35) == "clear"

    # JPM (user-corrected sequence)
    assert _decision(39.17, 61.55) == "add"
    assert _decision(34.97, 43.36) == "buy"
    assert _decision(61.55, 54.56) == "sell"
    assert _decision(71.34, 62.95) == "clear"
