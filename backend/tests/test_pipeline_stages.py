"""底部收敛 + 流水线阶段判定。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from indicators.bottom_convergence import bottom_convergence_tag
from indicators.mid_direction import compute_mid_direction_frame
from screener.pipeline_stages import eval_pipeline_stage, merge_stage, stage_label


def _uptrend_ohlcv(n: int = 30) -> pd.DataFrame:
    t = pd.date_range("2024-01-01", periods=n, freq="D")
    i = np.arange(n, dtype=float)
    c = 50.0 + i * 0.8
    return pd.DataFrame(
        {"open": c, "high": c + 1.5, "low": c - 1.0, "close": c, "volume": 1e6},
        index=t,
    )


def _deep_green_squeeze_mid(n: int = 80) -> pd.DataFrame:
    ohlc = _uptrend_ohlcv(n)
    ohlc["close"] = 80.0 - np.linspace(0, 25, n)
    ohlc["high"] = ohlc["close"] + 0.5
    ohlc["low"] = ohlc["close"] - 0.5
    mid = compute_mid_direction_frame(ohlc)
    # 末段：全负 + 窄带
    for col in ("diff", "mb", "upper", "lower"):
        mid.loc[mid.index[-10:], col] = -0.05
    mid.loc[mid.index[-1], "upper"] = -0.04
    mid.loc[mid.index[-1], "diff"] = -0.05
    mid.loc[mid.index[-1], "lower"] = -0.06
    # 历史宽带
    mid.loc[mid.index[-40:-10], "upper"] = -0.02
    mid.loc[mid.index[-40:-10], "lower"] = -0.20
    mid.loc[mid.index[-40:-10], "diff"] = -0.15
    return mid


def test_bottom_convergence_false_on_uptrend():
    ohlc = _uptrend_ohlcv(60)
    mid = compute_mid_direction_frame(ohlc)
    assert bottom_convergence_tag(mid) is False


def test_bottom_convergence_synthetic_deep_squeeze():
    mid = _deep_green_squeeze_mid()
    assert bottom_convergence_tag(mid) is True


def test_eval_pipeline_stage_priority():
    assert eval_pipeline_stage({"ok": True, "triBuyHit": True, "bounceConfirmed": True}) == 3
    assert eval_pipeline_stage({"ok": True, "bounceConfirmed": True, "midGreenDetachHit": True}) == 2
    assert eval_pipeline_stage({"ok": True, "midGreenDetachHit": True, "bottomConvergence": True}) == 1
    assert eval_pipeline_stage({"ok": True, "bottomConvergence": True}) == 0
    assert eval_pipeline_stage({"ok": True}) == -1


def test_merge_stage_only_rises():
    assert merge_stage(1, 2) == 2
    assert merge_stage(2, 1) == 2
    assert merge_stage(None, 0) == 0
    assert merge_stage(1, -1) == 1


def test_stage_label():
    assert "三指标买" in stage_label(3)
