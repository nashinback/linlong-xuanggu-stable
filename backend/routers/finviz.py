"""Finviz 筛选抓取 API。"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from finviz.filter_groups import FILTER_GROUPS, ALL_GROUPED
from finviz.scraper import SIGNALS, load_filters
from finviz.tasks import create_finviz_task, get_finviz_task

_log = logging.getLogger(__name__)
router = APIRouter(prefix="/finviz", tags=["finviz"])


class FinvizScrapeBody(BaseModel):
    selected_filters: dict[str, str] = Field(default_factory=dict)
    signal: str = Field(default="", description="SIGNALS 中的 filter tag，空为全部")
    force_usa: bool = False


@router.get("/signals")
async def finviz_signals() -> dict[str, Any]:
    return {"signals": [{"label": k, "value": v} for k, v in SIGNALS.items()]}


@router.get("/filters")
async def finviz_filters(reload: bool = False) -> dict[str, Any]:
    try:
        filters = await asyncio.to_thread(load_filters, reload)
    except Exception as e:
        _log.exception("finviz load_filters")
        raise HTTPException(status_code=502, detail=f"加载 Finviz 筛选条件失败：{e}") from e
    return {
        "groups": FILTER_GROUPS,
        "other": sorted(set(filters.keys()) - ALL_GROUPED),
        "filters": filters,
    }


@router.post("/scrape/start")
async def finviz_scrape_start(body: FinvizScrapeBody) -> dict[str, Any]:
    """后台抓取：立即返回 taskId，前端轮询 /scrape/status/{taskId}。"""
    task_id = await asyncio.to_thread(
        create_finviz_task,
        selected_filters=body.selected_filters,
        signal=body.signal or "",
        force_usa=body.force_usa,
    )
    return {"taskId": task_id, "status": "queued"}


@router.get("/scrape/status/{task_id}")
async def finviz_scrape_status(task_id: str) -> dict[str, Any]:
    row = await asyncio.to_thread(get_finviz_task, task_id)
    if not row:
        raise HTTPException(status_code=404, detail="任务不存在或已过期（重启后端后需重新抓取）")
    out: dict[str, Any] = {
        "taskId": row.get("taskId"),
        "status": row.get("status"),
        "progress": row.get("progress"),
        "total": row.get("total"),
        "pagesDone": row.get("pagesDone"),
        "pagesTotal": row.get("pagesTotal"),
        "error": row.get("error"),
        "complete": row.get("complete"),
        "count": row.get("count"),
    }
    if row.get("status") in ("done", "partial", "error"):
        out["tickers"] = row.get("tickers") or []
        out["csv"] = row.get("csv") or ""
    return out
