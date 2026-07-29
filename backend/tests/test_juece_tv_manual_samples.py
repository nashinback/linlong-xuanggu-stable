"""Regression: TV Juece samples + cross labels (user screenshots)."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import pytest

from screener.juece_cross_events import juece_cross_on_last_bar, scan_decision_from_juece_cross
from tests.tv_juece_manual_samples import (
    TV_JUECE_BY_SYMBOL,
    TV_JUECE_CROSS_SAMPLES,
    _LABEL_TO_DECISION,
    juece_from_p,
)

_FIXTURE_DIR = os.getenv("TV_P_PARTS_FIXTURE_DIR", "").strip()


def _decision(prev_j: float, curr_j: float) -> str:
    return scan_decision_from_juece_cross(juece_cross_on_last_bar(prev_j, curr_j))


@pytest.mark.parametrize("sample", TV_JUECE_CROSS_SAMPLES, ids=lambda s: f"{s.symbol}-{s.date}-{s.label}")
def test_tv_cross_labels_from_juece_pairs(sample):
    by_sym = TV_JUECE_BY_SYMBOL[sample.symbol]
    prev_j = by_sym[sample.prev_date]
    curr_j = by_sym[sample.date]
    assert _decision(prev_j, curr_j) == _LABEL_TO_DECISION[sample.label]


@pytest.mark.parametrize("symbol", sorted(TV_JUECE_BY_SYMBOL))
def test_tv_juece_mae_when_fixture_present(symbol: str):
    if not _FIXTURE_DIR:
        pytest.skip("set TV_P_PARTS_FIXTURE_DIR to folder with SYMBOL_*_p_parts.csv")
    folder = Path(_FIXTURE_DIR)
    matches = sorted(folder.glob(f"{symbol}_*_p_parts.csv"))
    if not matches:
        pytest.skip(f"no p_parts fixture for {symbol} in {folder}")
    df = pd.read_csv(matches[-1])
    tv_map = TV_JUECE_BY_SYMBOL[symbol]
    sub = df[df["time"].isin(tv_map)].copy()
    assert len(sub) == len(tv_map), f"missing dates for {symbol}"
    sub["tv"] = sub["time"].map(tv_map)
    err = (sub["P_total"].map(juece_from_p) - sub["tv"]).abs()
    assert float(err.mean()) < 0.35, {symbol: err.to_dict()}
    assert float(err.max()) < 0.55, {symbol: err.to_dict()}
