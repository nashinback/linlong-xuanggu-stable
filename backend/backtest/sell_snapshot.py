"""持仓页回测卖出条件末根快照（与回测工具默认五项一致）。"""

from __future__ import annotations

from typing import Any

import pandas as pd

from backtest.conditions import check_sell_conditions

# 与回测页默认勾选的五项集中卖出条件一致
DEFAULT_PORTFOLIO_SELL_CONDITIONS: dict[str, bool] = {
    "mid_green": True,
    "juece_cross_s": True,
    "red_divergence": True,
    "upper_below_zero": True,
    "juece_cross_c": True,
}

SELL_LABEL_ZH: dict[str, str] = {
    "方向转绿": "方向线转绿（S-MD-01）",
    "Juece下穿56": "Juece 下穿56（S-DC-01）",
    "红柱顶背离": "红柱顶背离（S-MD-03）",
    "黄线跌破0": "超买线跌穿零轴（S-MD-02）",
    "Juece下穿71": "Juece 下穿71（S-DC-02）",
}


def backtest_sell_snapshot(
    mid: pd.DataFrame,
    sat: pd.DataFrame,
    dec: pd.DataFrame,
    ohlcv: pd.DataFrame,
    *,
    conditions: dict[str, bool] | None = None,
) -> dict[str, Any]:
    """末根 K 线是否触发任一集中卖出条件。"""
    if mid.empty or sat.empty or dec.empty or ohlcv.empty:
        return {"backtestSellHit": False, "backtestSellHits": [], "backtestSellHitsZh": []}
    i = len(mid) - 1
    conds = conditions if conditions is not None else DEFAULT_PORTFOLIO_SELL_CONDITIONS
    ok, hits = check_sell_conditions(mid, sat, dec, ohlcv, i, conds)
    hits_zh = [SELL_LABEL_ZH.get(h, h) for h in hits]
    return {
        "backtestSellHit": ok,
        "backtestSellHits": hits,
        "backtestSellHitsZh": hits_zh,
    }
