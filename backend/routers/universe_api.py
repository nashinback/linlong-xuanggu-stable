"""股票池规模与分批拉取（供前端分段扫描）。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Query

from screener.universe_fetch import load_universe_symbols_full

router = APIRouter(prefix="/universe", tags=["universe"])
_log = logging.getLogger(__name__)

_SUPPORTED = frozenset({"SP500", "NASDAQ100", "ALL_US", "RUSSELL2000"})


@router.get("/stats")
async def universe_stats() -> dict:
    """
    各内置股票池可扫描的**完整**只数（不受 SCAN_MAX_SYMBOLS 截断）。
    ALL_US / RUSSELL2000 为 Nasdaq Trader 美股列表代理，非官方 Russell 成分股。
    """
    out: dict[str, object] = {
        "noteZh": (
            "SP500/NASDAQ100 来自 Wikipedia；ALL_US/RUSSELL2000 来自 nasdaqtraded.txt（纳斯达克挂牌美股代理）。"
            "自定义列表请用扫描页 CSV 股票池导入。"
            "本系统不覆盖：未在 Yahoo/Stooq 有 OHLCV 的代码、部分 OTC/粉单、非美股。"
        ),
        "pools": {},
    }
    pools: dict[str, dict] = {}
    for u in ("SP500", "NASDAQ100", "ALL_US", "RUSSELL2000"):
        try:
            syms = load_universe_symbols_full(u)
            pools[u] = {"count": len(syms), "sample": syms[:5]}
        except Exception as e:
            _log.warning("universe stats %s failed: %s", u, e)
            pools[u] = {"count": 0, "error": str(e)}
    out["pools"] = pools
    return out


@router.get("/symbols")
async def universe_symbols(
    universe: str = Query(..., description="SP500 | NASDAQ100 | ALL_US | RUSSELL2000"),
    offset: int = Query(0, ge=0),
    limit: int = Query(500, ge=1, le=2000),
) -> dict:
    u = (universe or "").strip().upper()
    if u not in _SUPPORTED:
        raise HTTPException(status_code=400, detail=f"unsupported universe: {u}")
    try:
        full = load_universe_symbols_full(u)
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    slice_syms = full[offset : offset + limit]
    return {
        "universe": u,
        "total": len(full),
        "offset": offset,
        "limit": limit,
        "returned": len(slice_syms),
        "symbols": slice_syms,
    }
