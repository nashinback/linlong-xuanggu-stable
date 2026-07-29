"""
麟龙三指标扫描决策：中期方向线 + 饱和度 + 决策曲线，组合成「买」「卖」布尔（末根快照）。

说明：你在 TradingView 里的用法包含穿越、波浪、共振等**需多根 K 线或主观判断**的内容；
扫描引擎只有**最后一根** OHLCV 上的数值快照，因此这里用**可机读、与 Pine 刻度一致**的近似规则，
便于先跑通产品闭环；后续可按你的细则改成「穿越事件」或分周期共振等。

**买入（三条件同时满足）**
1. **中期**：`trend == "up"` — DIFF（EMA12−EMA50）> 0，红柱一侧。
2. **饱和度**：`satSignal == "hot"` — 与 TV「饱和度为真时可考虑买入」一致。
3. **决策**：末根 **Juece 上穿 36（B）或上穿 44（A）** — 与 Pine `ta.crossover` 一致（非仅「末根在 B 线上方」）。

**卖出（三条件同时满足）**
1. **中期**：`trend == "down"` **或** `MB < 0` — 绿柱或黄线跌破 0 轴。
2. **饱和度**：`satSignal == "neutral"` — 有量未 hot；`no_volume` 不判卖。
3. **决策**：末根 **Juece 下穿 56（S）或下穿 71（C）** — 与 Pine `ta.crossunder` 一致（非仅「末根在 S 线下方」）。
"""

from __future__ import annotations

import math
from typing import Any


def tri_indicator_buy_hit(scores: dict[str, Any], *, juece_cross: dict[str, bool] | None = None) -> bool:
    if str(scores.get("trend") or "") != "up":
        return False
    if str(scores.get("satSignal") or "") != "hot":
        return False
    cross = juece_cross or {}
    return bool(cross.get("B") or cross.get("A"))


def tri_indicator_sell_hit(scores: dict[str, Any], *, juece_cross: dict[str, bool] | None = None) -> bool:
    trend = str(scores.get("trend") or "")
    mb = scores.get("mb")
    mid_bear = trend == "down"
    if mb is not None:
        try:
            mbv = float(mb)
            if not (math.isnan(mbv) or math.isinf(mbv)) and mbv < 0.0:
                mid_bear = True
        except (TypeError, ValueError):
            pass
    if not mid_bear:
        return False
    if str(scores.get("satSignal") or "") != "neutral":
        return False
    cross = juece_cross or {}
    return bool(cross.get("S") or cross.get("C"))


def scan_emit_indicators_hit(*, buy_hit: bool, sell_hit: bool, intersect_with_indicators: bool) -> bool:
    """与 Finviz 交集时：任一侧三指标组合成立则推送该行（买或卖）。"""
    if not intersect_with_indicators:
        return True
    return buy_hit or sell_hit
