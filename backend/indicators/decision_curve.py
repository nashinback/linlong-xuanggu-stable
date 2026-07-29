"""
Decision curve (决策曲线): **P**（默认 TV Pine P01…P24+P25+P26+P27）→ **Juece** / **JueceA**；`meta.referenceLines` 为 **TradingView 分位横线** B/A/S/C（与 Pine `hline` 一致）。

**Juece**：默认 **`(36 + P) * 1.36`**；展开式设 **`DECISION_JUECE_LINEAR_FORM=1`**（见 `core.config`）。

**P**：默认 **`decision_curve_pine.compute_p_pine`**；分项矩阵 **`compute_p_pine_components`**（对表用）；回退 24 条布尔占位设 **`DECISION_CURVE_LEGACY_24_RULES=1`**。
详见 **`docs/DECISION_CURVE_TRADINGVIEW_PARITY.md`**。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from core.config import decision_curve_use_legacy_24_rules, decision_juece_legacy_parentheses
from indicators.api_time import api_time_from_ts
from indicators.decision_curve_pine import compute_p_pine, pine_submetric_names


@dataclass(frozen=True)
class DecisionCurveParams:
    """Smoothing for JueceA (EMA span on Juece)."""

    juece_a_span: int = 5
    """TradingView 决策曲线分位线（与 Juece 同刻度）：B=36，A=44，S=56，C=71。"""
    line_b: float = 36.0
    line_a: float = 44.0
    line_s: float = 56.0
    line_c: float = 71.0


def _sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(window=n, min_periods=n).mean()


def _ema(s: pd.Series, span: int) -> pd.Series:
    return s.ewm(span=span, adjust=False, min_periods=span).mean()


def _i(x: pd.Series) -> pd.Series:
    """0/1 Series as int for stacking."""
    return x.astype(int)


def compute_decision_frame(
    ohlcv: pd.DataFrame,
    params: DecisionCurveParams | None = None,
) -> pd.DataFrame:
    """
    Adds: p, juece, juece_a。默认 P 为 TV Pine + 麟龙补齐项（27 子项）之和；可选回退 24 条占位规则。
    """
    p = params or DecisionCurveParams()
    if ohlcv.empty:
        return pd.DataFrame()

    out = ohlcv.copy()
    if decision_curve_use_legacy_24_rules():
        c = out["close"].astype(float)
        h = out["high"].astype(float)
        low = out["low"].astype(float)
        o = out["open"].astype(float)
        v = pd.to_numeric(out["volume"], errors="coerce") if "volume" in out.columns else pd.Series(np.nan, index=out.index)

        rng = (h - low).replace(0, np.nan)
        pos = (c - low) / rng

        sma5 = _sma(c, 5)
        sma10 = _sma(c, 10)
        sma20 = _sma(c, 20)
        sma60 = _sma(c, 60)
        vol_ma20 = _sma(v.fillna(0), 20)

        rules: list[pd.Series] = [
            _i(c > c.shift(1)),
            _i(c > sma5),
            _i(c > sma10),
            _i(c > sma20),
            _i(c > sma60),
            _i(sma5 > sma10),
            _i(sma10 > sma20),
            _i(sma20 > sma60),
            _i(pos > 0.6),
            _i(pos < 0.4),
            _i(c > o),
            _i(v > vol_ma20),
            _i(c > c.rolling(5).max().shift(1)),
            _i(c < c.rolling(5).min().shift(1)),
            _i((c - c.shift(5)) / (c.shift(5).abs() + 1e-9) > 0.02),
            _i((c - c.shift(10)) / (c.shift(10).abs() + 1e-9) > 0.03),
            _i(h > h.shift(1)),
            _i(low < low.shift(1)),
            _i(_sma(c, 3) > _sma(c, 8)),
            _i(_ema(c, 12) > _ema(c, 26)),
            _i(c > _sma(c, 30)),
            _i(c > _sma(c, 120)),
            _i((h - low) / (c.abs() + 1e-9) > 0.02),
            _i(v.fillna(0) > v.shift(1).fillna(0)),
        ]
        if len(rules) != 24:
            raise RuntimeError(f"decision_curve: expected 24 rules, got {len(rules)}")

        stack = pd.concat(rules, axis=1)
        p_score = stack.sum(axis=1).clip(0, 24)
    else:
        p_score = compute_p_pine(out)

    if decision_juece_legacy_parentheses():
        juece = (36.0 + p_score) * 1.36
    else:
        juece = 36.0 + p_score * 1.36
    juece_a = _ema(juece, p.juece_a_span)

    out["p"] = p_score
    out["juece"] = juece
    out["juece_a"] = juece_a
    return out


def _json_float(x: Any) -> float | None:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if np.isnan(v) or np.isinf(v):
        return None
    return v


def decision_curve_rows_for_api(
    ohlcv: pd.DataFrame,
    params: DecisionCurveParams | None = None,
    *,
    tail: int | None = None,
    max_rows: int = 8000,
    intraday: bool = False,
) -> list[dict[str, Any]]:
    """
    返回决策曲线序列供前端绘图。

    - ``tail=None``：与 OHLCV 对齐，取 **全部** 已算出的 bar（上限 ``max_rows``，避免 ``max`` 区间 JSON 过大）。
    - ``tail=N``：仅末 N 根（仍受 ``max_rows`` 约束）。
    """
    full = compute_decision_frame(ohlcv, params)
    if full.empty:
        return []
    n = len(full)
    cap = max(1, int(max_rows))
    if tail is None:
        t = min(n, cap)
    else:
        t = min(max(1, int(tail)), n, cap)
    tail_df = full.iloc[-t:].copy()
    rows: list[dict[str, Any]] = []
    for idx, r in tail_df.iterrows():
        ts = r.get("_ts")
        if ts is None or (isinstance(ts, float) and pd.isna(ts)):
            ts = idx
        time_v = api_time_from_ts(ts, intraday=intraday)

        rows.append(
            {
                "time": time_v,
                "p": _json_float(r.get("p")),
                "juece": _json_float(r.get("juece")),
                "jueceA": _json_float(r.get("juece_a")),
            }
        )
    return rows


def decision_curve_meta(params: DecisionCurveParams | None = None) -> dict[str, Any]:
    pr = params or DecisionCurveParams()
    legacy = decision_juece_legacy_parentheses()
    formula = "(36 + P) * 1.36" if legacy else "36 + P * 1.36"
    legacy24 = decision_curve_use_legacy_24_rules()
    sub_names = (
        [
            "close_gt_prev",
            "close_gt_sma5",
            "close_gt_sma10",
            "close_gt_sma20",
            "close_gt_sma60",
            "sma5_gt_sma10",
            "sma10_gt_sma20",
            "sma20_gt_sma60",
            "close_pos_in_range_gt_0_6",
            "close_pos_in_range_lt_0_4",
            "close_gt_open",
            "volume_gt_vol_ma20",
            "close_gt_prior_5d_high",
            "close_lt_prior_5d_low",
            "roc5_gt_2pct",
            "roc10_gt_3pct",
            "high_gt_prev_high",
            "low_lt_prev_low",
            "sma3_gt_sma8",
            "ema12_gt_ema26",
            "close_gt_sma30",
            "close_gt_sma120",
            "range_over_close_gt_2pct",
            "volume_gt_prev_volume",
        ]
        if legacy24
        else pine_submetric_names()
    )
    return {
        "algorithm": "baseline_24_rule_score_juece" if legacy24 else "tv_pine_p27_zhugu_v4",
        "note": (
            "24-rule legacy placeholder when DECISION_CURVE_LEGACY_24_RULES=1; else full P01..P24+P25+P26+P27."
            " 权威见 docs/SPEC_AUTHORITY.md。"
        ),
        "jueceFormula": formula,
        "legacyParentheses": legacy,
        "legacy24Rules": legacy24,
        "jueceFormulaNoteZh": (
            "默认与作者 TradingView「决策曲线」一致：(36+P)*1.36。"
            "若需展开式 36+P*1.36，设 DECISION_JUECE_LINEAR_FORM=1，或 DECISION_JUECE_LEGACY_PARENTHESES=0。"
        ),
        "referenceLines": {
            "B": pr.line_b,
            "A": pr.line_a,
            "S": pr.line_s,
            "C": pr.line_c,
        },
        "params": {
            "jueceASpan": pr.juece_a_span,
        },
        "subMetricNames": sub_names,
    }
