"""用户偏好（单用户本地）：调度间隔记忆、卖出信号开关等 JSON。"""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Body
from pydantic import BaseModel, ConfigDict, Field

from db.prd_cache import user_prefs_get, user_prefs_patch

router = APIRouter(prefix="/settings", tags=["settings"])


class SettingsPatch(BaseModel):
    """
    合并进 SQLite `user_prefs`：
    - **推荐**：`{"patch": {"uiTheme": "dark", ...}}`
    - **等价**：`{"uiTheme": "dark"}`（顶层键会与 `patch` 合并，`patch` 同名字段优先）
    """

    model_config = ConfigDict(extra="allow")

    patch: dict[str, Any] = Field(
        default_factory=dict,
        description="与已有 prefs 浅合并（顶层键）。",
        examples=[{"uiTheme": "dark", "sellSignalToggles": {"S01_MID_BEAR": True}}],
    )


def _merge_patch_payload(body: SettingsPatch) -> dict[str, Any]:
    flat = {k: v for k, v in (body.model_extra or {}).items()}
    return {**flat, **body.patch}


@router.get("/")
async def settings_get():
    prefs = await asyncio.to_thread(user_prefs_get)
    return {
        "prefs": prefs,
        "hints": {
            "schedulerPortfolioMinutes": "mirror env SCHEDULER_PORTFOLIO_MINUTES; informational",
            "sellSignalToggles": "map signal id -> bool, e.g. {'S01_MID_BEAR': true}",
            "uiTheme": "light | dark",
            "csvSymbolPool": "string[] — 从 CSV 导入的美股代码列表",
            "csvSymbolPoolImportedAt": "number — 最近一次 CSV 导入的 Unix 毫秒时间戳",
            "pipelineFinvizFilters": "dict — 自动化买点流水线 Finviz 筛选",
            "pipelinePriceMin": "number | null — 流水线价格下限",
            "pipelinePriceMax": "number | null — 流水线价格上限",
            "pipelineAutoStart": "bool — 9:00 后进 Tab 是否自动开跑（不再询问）",
            "pipelineLastRunDate": "string — 最近一次成功跑批日期 (CN yyyy-mm-dd)",
            "pipelineLastSettingsHash": "string — 上次跑批时的设置 hash",
        },
        "patchExamples": {
            "nested": {"patch": {"uiTheme": "dark"}},
            "flat": {"uiTheme": "dark"},
        },
        "placeholder": False,
    }


@router.patch("/")
async def settings_patch(
    body: Annotated[
        SettingsPatch,
        Body(
            openapi_examples={
                "nested": {
                    "summary": "推荐：放在 patch 里",
                    "description": "与 GET 返回的 prefs 浅合并",
                    "value": {"patch": {"uiTheme": "dark"}},
                },
                "flat": {
                    "summary": "扁平：顶层直接写 uiTheme",
                    "value": {"uiTheme": "dark"},
                },
            },
        ),
    ],
):
    combined = _merge_patch_payload(body)
    merged = await asyncio.to_thread(user_prefs_patch, combined)
    return {"prefs": merged, "placeholder": False}
