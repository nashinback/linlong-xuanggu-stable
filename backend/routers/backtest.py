"""回测 API。"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backtest.engine import run_backtest
from backtest.statistics import summarize_backtest
from db.signal_tracker_store import tracker_list
from db.user_data import watchlist_list_items
from screener.universe_fetch import load_universe_symbols_full

_log = logging.getLogger(__name__)
router = APIRouter(prefix="/backtest", tags=["backtest"])

DISCLAIMER_ZH = "历史回测结果不代表未来表现，仅供参考。"


class BacktestRunBody(BaseModel):
    pool: str = Field(description="single | SP500 | NASDAQ100 | custom | watchlist")
    symbol: str | None = None
    symbols: list[str] = Field(default_factory=list)
    range_preset: str = Field(default="1y", description="6mo | 1y | 2y | 3y | custom")
    start_date: str | None = None
    end_date: str | None = None
    buy_conditions: dict[str, bool] = Field(default_factory=dict)
    buy_logic: str = "AND"
    sell_conditions: dict[str, bool] = Field(default_factory=dict)
    max_hold_days: int | None = 30
    max_loss_pct: float | None = 10.0
    max_gain_pct: float | None = None


def _resolve_dates(body: BacktestRunBody) -> tuple[str, str]:
    today = date.today()
    end = (body.end_date or str(today))[:10]
    preset = (body.range_preset or "1y").lower()
    if preset == "custom" and body.start_date:
        return body.start_date[:10], end
    months = {"6mo": 6, "1y": 12, "2y": 24, "3y": 36}.get(preset, 12)
    start = today - timedelta(days=int(months * 30.5))
    return str(start), end


async def _resolve_symbols(body: BacktestRunBody) -> list[str]:
    pool = (body.pool or "single").strip().lower()
    if pool == "single":
        sym = (body.symbol or "").strip().upper()
        if not sym:
            raise HTTPException(status_code=400, detail="单只股票需填写 symbol")
        return [sym]
    if pool == "custom":
        syms = [s.strip().upper() for s in body.symbols if str(s).strip()]
        if not syms:
            raise HTTPException(status_code=400, detail="自定义组合为空")
        return syms[:200]
    if pool == "watchlist":
        items = await asyncio.to_thread(watchlist_list_items)
        syms = [str(i["symbol"]).upper() for i in items]
        if not syms:
            raise HTTPException(status_code=400, detail="自选股为空")
        return syms
    if pool == "tracker":
        rows = await asyncio.to_thread(tracker_list)
        syms = [str(r["symbol"]).upper() for r in rows]
        if not syms:
            raise HTTPException(status_code=400, detail="信号追踪器为空，请先在追踪器中添加股票")
        return syms[:200]
    u = pool.upper()
    if u not in ("SP500", "NASDAQ100"):
        u = "SP500"
    syms = await asyncio.to_thread(load_universe_symbols_full, u)
    return syms[:500]


@router.post("/run")
async def backtest_run(body: BacktestRunBody) -> dict[str, Any]:
    """同步回测（小股票池）。大池请用 POST /backtest/start + GET /backtest/status/{task_id}。"""
    start, end = _resolve_dates(body)
    symbols = await _resolve_symbols(body)
    if not symbols:
        raise HTTPException(status_code=400, detail="股票池为空")
    if len(symbols) > 30:
        raise HTTPException(
            status_code=400,
            detail=f"股票数 {len(symbols)} 过多，请使用异步回测：POST /api/backtest/start",
        )

    buy = body.buy_conditions or {
        "mid_red": True,
        "sat_hot": True,
        "juece_cross_b": True,
    }
    sell = body.sell_conditions or {
        "mid_green": True,
        "juece_cross_s": True,
    }

    out = await asyncio.to_thread(
        run_backtest,
        symbols,
        start,
        end,
        buy_conditions=buy,
        buy_logic=body.buy_logic or "AND",
        sell_conditions=sell,
        max_hold_days=body.max_hold_days,
        max_loss_pct=body.max_loss_pct,
        max_gain_pct=body.max_gain_pct,
    )
    trades = out.get("trades") or []
    diagnostics = out.get("diagnostics") or {}
    summary = summarize_backtest(
        trades,
        diagnostics=diagnostics,
        buy_conditions=buy,
        buy_logic=body.buy_logic or "AND",
    )
    return {
        "startDate": start,
        "endDate": end,
        "symbolCount": len(symbols),
        "trades": trades,
        "summary": summary,
        "diagnostics": diagnostics,
        "disclaimerZh": DISCLAIMER_ZH,
    }


@router.post("/start")
async def backtest_start(body: BacktestRunBody) -> dict[str, Any]:
    """异步回测：立即返回 task_id，前端轮询 /status。"""
    from backtest.tasks import create_backtest_task

    start, end = _resolve_dates(body)
    symbols = await _resolve_symbols(body)
    if not symbols:
        raise HTTPException(status_code=400, detail="股票池为空")

    buy = body.buy_conditions or {
        "mid_red": True,
        "sat_hot": True,
        "juece_cross_b": True,
    }
    sell = body.sell_conditions or {
        "mid_green": True,
        "juece_cross_s": True,
    }

    task_id = await asyncio.to_thread(
        create_backtest_task,
        symbols=symbols,
        start=start,
        end=end,
        buy_conditions=buy,
        buy_logic=body.buy_logic or "AND",
        sell_conditions=sell,
        max_hold_days=body.max_hold_days,
        max_loss_pct=body.max_loss_pct,
        max_gain_pct=body.max_gain_pct,
    )
    return {
        "taskId": task_id,
        "status": "queued",
        "symbolCount": len(symbols),
        "startDate": start,
        "endDate": end,
        "disclaimerZh": DISCLAIMER_ZH,
    }


@router.post("/cancel/{task_id}")
async def backtest_cancel(task_id: str) -> dict[str, Any]:
    from backtest.tasks import cancel_backtest_task

    ok = await asyncio.to_thread(cancel_backtest_task, task_id)
    if not ok:
        raise HTTPException(status_code=404, detail="任务不存在或已结束")
    return {"ok": True, "taskId": task_id, "status": "cancelled"}


@router.get("/status/{task_id}")
async def backtest_status(task_id: str) -> dict[str, Any]:
    from backtest.tasks import get_backtest_task

    row = await asyncio.to_thread(get_backtest_task, task_id)
    if not row:
        raise HTTPException(status_code=404, detail="任务不存在或已过期（重启后端后需重新回测）")
    out: dict[str, Any] = {
        "taskId": row.get("taskId"),
        "status": row.get("status"),
        "progress": row.get("progress"),
        "total": row.get("total"),
        "currentSymbol": row.get("currentSymbol"),
        "startDate": row.get("startDate"),
        "endDate": row.get("endDate"),
        "symbolCount": row.get("symbolCount"),
        "error": row.get("error"),
        "disclaimerZh": DISCLAIMER_ZH,
        "diagnostics": row.get("diagnostics"),
    }
    if row.get("status") == "done" and row.get("result"):
        res = row["result"]
        out["trades"] = res.get("trades")
        out["summary"] = res.get("summary")
        out["diagnostics"] = res.get("diagnostics")
    if row.get("status") in ("cancelled",) and row.get("result"):
        res = row["result"]
        out["trades"] = res.get("trades")
        out["summary"] = res.get("summary")
        out["diagnostics"] = res.get("diagnostics")
    return out


class BacktestHistorySaveBody(BaseModel):
    id: str
    createdAt: int
    form: dict[str, Any] = Field(default_factory=dict)
    summary: dict[str, Any] = Field(default_factory=dict)
    disclaimer: str = ""


class BacktestLastSaveBody(BaseModel):
    form: dict[str, Any] = Field(default_factory=dict)
    summary: dict[str, Any] = Field(default_factory=dict)
    disclaimer: str = ""


@router.get("/history")
async def backtest_history_list_api() -> dict[str, Any]:
    from db.backtest_history_store import backtest_history_list

    items = await asyncio.to_thread(backtest_history_list)
    return {"items": items, "count": len(items)}


@router.post("/history")
async def backtest_history_save_api(body: BacktestHistorySaveBody) -> dict[str, Any]:
    from db.backtest_history_store import backtest_history_save

    if not body.id.strip():
        raise HTTPException(status_code=400, detail="id 不能为空")
    if not body.summary:
        raise HTTPException(status_code=400, detail="summary 不能为空")
    saved = await asyncio.to_thread(
        backtest_history_save,
        body.id.strip(),
        created_at=body.createdAt,
        form=body.form,
        summary=body.summary,
        disclaimer=body.disclaimer,
    )
    return {"ok": True, "item": saved}


@router.delete("/history/{entry_id}")
async def backtest_history_delete_api(entry_id: str) -> dict[str, Any]:
    from db.backtest_history_store import backtest_history_delete

    ok = await asyncio.to_thread(backtest_history_delete, entry_id)
    if not ok:
        raise HTTPException(status_code=404, detail="记录不存在")
    return {"ok": True, "id": entry_id}


@router.get("/history/last")
async def backtest_last_result_api() -> dict[str, Any]:
    from db.backtest_history_store import backtest_last_result_get

    row = await asyncio.to_thread(backtest_last_result_get)
    if not row:
        return {"item": None}
    return {"item": row}


@router.put("/history/last")
async def backtest_last_result_save_api(body: BacktestLastSaveBody) -> dict[str, Any]:
    from db.backtest_history_store import backtest_last_result_save

    if not body.summary:
        raise HTTPException(status_code=400, detail="summary 不能为空")
    await asyncio.to_thread(
        backtest_last_result_save,
        form=body.form,
        summary=body.summary,
        disclaimer=body.disclaimer,
    )
    return {"ok": True}


@router.get("/tooltips")
async def backtest_tooltips() -> dict[str, Any]:
    return {
        "buy": {
            "mid_red": (
                "中期方向线由三条线组成：DIFF线（主线）、UPPER线（超买线/黄线）、LOWER线（超卖线/蓝线）。"
                "此条件判断的是 DIFF线：DIFF = EMA12 − EMA50。当 DIFF > 0 时显示红色，说明短期均线在长期均线上方，"
                "股价处于中期上升趋势，是做多的基本前提。"
            ),
            "sat_hot": (
                "今日的「量价效率」达到过去 N 天的最高点（饱和度为真 / SAT 热），说明主力资金活跃，"
                "成交量和价格配合良好，是短期买入时机的触发信号。"
            ),
            "juece_cross_b": (
                "综合 24 个技术指标的评分曲线（决策曲线 Juece）从低位向上穿越 36 分（B 线），"
                "是最基础的买入参考信号，代表市场动能开始转正。"
            ),
            "juece_cross_a": (
                "决策曲线向上穿越 44 分（A 线），比 B 信号更强，代表买入动能得到进一步确认，"
                "胜率通常高于只满足 B 信号的情况。"
            ),
            "diff_golden_cross": (
                "中期方向线的 DIFF 线从负值（绿色）向上穿越零轴变为正值（红色）的那一天，"
                "说明中期趋势刚刚由空头转为多头，是趋势转折的起点信号。"
            ),
            "juece_44_71": (
                "决策曲线处于 44～71 的健康区间：不太弱（低于 44 代表动能不足），也不太强（高于 71 代表超买可能回调），"
                "是最适合买入的状态区间。"
            ),
            "tri_indicator_buy": (
                "与扫描页 triBuyHit 一致：中期红柱（trend=up）+ 饱和度 hot + 末根 Juece 上穿 36（B）或 44（A），三条件须同时成立。"
                "见 docs/SANZU_SCAN_RULES.md。"
            ),
        },
        "sell": {
            "mid_green": (
                "中期方向线的 DIFF 线从正值（红色）变为负值（绿色），说明短期均线（EMA12）跌破长期均线（EMA50），"
                "中期趋势由多头转为空头，是最直接的离场信号（S-MD-01）。"
            ),
            "juece_cross_s": (
                "决策曲线从 56 分以上跌破 56 分（S 线），原版麟龙指标明确标注的卖出信号，"
                "说明多头动能开始明显减弱（S-DC-01）。"
            ),
            "juece_cross_c": (
                "决策曲线从高位（71 分以上）回落跌破 71 分（C 线），原版标注为弱势警示，"
                "说明强势行情结束，需要提高警惕（S-DC-02）。"
            ),
            "upper_below_zero": (
                "中期方向线的 UPPER 线（黄线/超买线）从正值跌破零轴变为负值，"
                "原版说法「黄线跌破 0 轴，股价容易变盘」，通常比 DIFF 转绿早几天出现，是提前预警信号（S-MD-02）。"
            ),
            "red_divergence": (
                "中期方向线的 DIFF 线出现两个红色柱子，后一个柱子的高点低于前一个柱子的高点（DIFF 值在降低），"
                "但同期股价却创新高——说明上涨动能在减退，量价出现背离，容易形成顶部反转（S-MD-03）。"
            ),
            "tri_indicator_sell": (
                "与扫描/持仓 triSellHit 一致：中期绿柱或 MB<0 + 饱和度 neutral + 末根 Juece 下穿 56（S）或 71（C），三条件须同时成立。"
                "见 docs/SANZU_SCAN_RULES.md。"
            ),
        },
        "risk": {
            "max_hold": (
                "超过这个天数无论盈亏强制卖出，防止无限期持有占用资金。"
                "适合短线操作者设置较短天数，中线操作者设置较长天数。"
            ),
            "max_loss": (
                "买入后价格下跌超过这个比例自动卖出，控制单次最大损失，防止小亏变大亏。"
                "建议结合自己的风险承受能力设置。"
            ),
            "max_gain": (
                "买入后价格上涨超过这个比例自动卖出，锁定利润。"
                "设置此选项可以测试「固定比例止盈」策略的历史效果，与「靠卖出信号离场」策略做对比。"
            ),
            "buy_price_note": "买入价格：触发信号当天的下一个交易日开盘价（自动从历史数据获取）。",
            "sell_price_note": "卖出价格：触发卖出信号当天的收盘价。",
        },
        "disclaimerZh": DISCLAIMER_ZH,
    }
