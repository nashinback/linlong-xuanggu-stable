from __future__ import annotations

from indicators.sell_signals import evaluate_sell_snapshot, sell_toggles_from_prefs


def test_sell_toggle_false_filters_signal():
    scores = {
        "trend": "down",
        "sat": None,
        "satSignal": "no_volume",
        "p": None,
        "juece": None,
        "jueceA": None,
        "close": 100.0,
        "upper": 200.0,
        "lower": 50.0,
    }
    all_on = evaluate_sell_snapshot(scores, None)
    ids = {s["id"] for s in all_on["signals"]}
    assert "S01_MID_BEAR" in ids

    off = evaluate_sell_snapshot(scores, {"S01_MID_BEAR": False})
    ids2 = {s["id"] for s in off["signals"]}
    assert "S01_MID_BEAR" not in ids2


def test_sell_toggles_from_prefs_json_strings():
    prefs = {"sellSignalToggles": {"S01_MID_BEAR": "false", "S02_MID_FLAT_WEAK": "true"}}
    t = sell_toggles_from_prefs(prefs)
    assert t is not None
    assert t["S01_MID_BEAR"] is False
    assert t["S02_MID_FLAT_WEAK"] is True
