"""兼容层：卖出规则以 `indicators/sell_signals` 为准。"""

from __future__ import annotations

from typing import Any

from indicators.sell_signals import evaluate_sell_snapshot


def derive_sell_signals(
    scores: dict[str, Any],
    toggles: dict[str, bool] | None = None,
) -> tuple[list[str], int]:
    """返回 (signal_id 列表, urgency_score)，供旧代码或简单 chips 使用。"""
    out = evaluate_sell_snapshot(scores, toggles)
    ids = [str(s["id"]) for s in out.get("signals", [])]
    return ids, int(out.get("urgency_score", 0))
