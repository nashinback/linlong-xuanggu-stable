"""买点流水线阶段判定（取当前最高已达阶段，支持跳级）。"""

from __future__ import annotations

from typing import Any

STAGE_LABELS: dict[int, str] = {
    0: "Stage 0 · 底部收敛",
    1: "Alert 1 · 绿区脱离下轨",
    2: "Alert 2 · 反弹确认",
    3: "Alert 3 · 三指标买",
}


def stage_label(stage: int) -> str:
    return STAGE_LABELS.get(stage, f"Stage {stage}")


def eval_pipeline_stage(result: dict[str, Any]) -> int:
    """
    返回 -1（不在流水线）或 0..3。
    优先级：三指标买 > 反弹确认 > 绿区脱离 > 底部收敛。
    """
    if not result.get("ok"):
        return -1
    if bool(result.get("triBuyHit")):
        return 3
    if bool(result.get("bounceConfirmed")):
        return 2
    if bool(result.get("midGreenDetachHit")):
        return 1
    if bool(result.get("bottomConvergence")):
        return 0
    return -1


def merge_stage(existing: int | None, new: int) -> int:
    """只升不降（new=-1 时保持 existing）。"""
    if new < 0:
        return existing if existing is not None and existing >= 0 else -1
    if existing is None or existing < 0:
        return new
    return max(existing, new)
