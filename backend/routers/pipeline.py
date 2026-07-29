"""自动化买点流水线 API。"""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from db.pipeline_store import pipeline_active_list, pipeline_history_list
from db.prd_cache import user_prefs_patch
from screener.pipeline_runner import (
    create_pipeline_task,
    get_pipeline_task,
    pipeline_settings_from_prefs,
    pipeline_settings_hash,
    pipeline_status,
    run_pipeline_sync,
)

router = APIRouter(prefix="/pipeline", tags=["pipeline"])


class PipelineSettingsBody(BaseModel):
    finvizFilters: dict[str, str] = Field(default_factory=dict)
    priceMin: float | None = None
    priceMax: float | None = None
    autoStart: bool = False


class PipelineRunBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    force: bool = False
    run_async: bool = Field(default=True, alias="async")


@router.get("/status")
async def pipeline_get_status() -> dict[str, Any]:
    st = await asyncio.to_thread(pipeline_status)
    active = await asyncio.to_thread(pipeline_active_list)
    history = await asyncio.to_thread(pipeline_history_list, limit=100)
    by_stage: dict[str, list[dict[str, Any]]] = {"0": [], "1": [], "2": [], "3": []}
    for row in active:
        key = str(row.get("stage", 0))
        if key not in by_stage:
            by_stage[key] = []
        by_stage[key].append(row)
    return {
        **st,
        "active": active,
        "activeByStage": by_stage,
        "history": history,
    }


@router.patch("/settings")
async def pipeline_patch_settings(body: PipelineSettingsBody) -> dict[str, Any]:
    patch: dict[str, Any] = {
        "pipelineFinvizFilters": body.finvizFilters,
        "pipelinePriceMin": body.priceMin,
        "pipelinePriceMax": body.priceMax,
        "pipelineAutoStart": body.autoStart,
    }
    merged = await asyncio.to_thread(user_prefs_patch, patch)
    settings = pipeline_settings_from_prefs(merged)
    return {
        "prefs": merged,
        "settings": settings,
        "settingsHash": pipeline_settings_hash(settings),
    }


@router.post("/run")
async def pipeline_run(body: PipelineRunBody) -> dict[str, Any]:
    if body.run_async:
        try:
            task_id = await asyncio.to_thread(create_pipeline_task, force=body.force)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"taskId": task_id, "status": "queued"}
    try:
        result = await asyncio.to_thread(run_pipeline_sync, force=body.force)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e
    return result


@router.get("/run/status/{task_id}")
async def pipeline_run_status(task_id: str) -> dict[str, Any]:
    row = await asyncio.to_thread(get_pipeline_task, task_id)
    if not row:
        raise HTTPException(status_code=404, detail="任务不存在或已过期")
    return row
