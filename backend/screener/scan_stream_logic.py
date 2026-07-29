"""扫描 SSE 单股结果 → 事件列表（并行扫描与单测共用）。"""

from __future__ import annotations

import json
from typing import Any

from screener.juece_cross_events import scan_decision_from_juece_cross, scan_emit_hit


def sse_line(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def process_scan_symbol_result(
    *,
    task_id: str,
    sym: str,
    result: dict[str, Any] | None,
    error: str | None,
    scan_mode: str,
    scan_mode_l: str,
    intersect: bool,
    track_grs: bool,
    grs_diag: dict[str, int],
) -> tuple[list[str], bool, bool, str | None]:
    """
  返回 (sse_lines, counted_as_scanned, counted_as_error, sample_bar_date)。
  """
    lines: list[str] = []
    if error:
        if error == "cancelled":
            return lines, False, False, None
        lines.append(
            sse_line(
                "symbol_error",
                {"task_id": task_id, "symbol": sym, "message": error},
            )
        )
        return lines, True, True, None

    sample_bar: str | None = None
    bd = result.get("barDate") or (result.get("scores") or {}).get("barDate")
    if isinstance(bd, str) and bd.strip():
        sample_bar = bd.strip()[:10]

    juece_cross = result.get("jueceCross") or {}
    tri_buy = bool(result.get("triBuyHit"))
    tri_sell = bool(result.get("triSellHit"))
    grs_hit = bool(result.get("greenToRedSatHit"))
    mgd_hit = bool(result.get("midGreenDetachHit"))
    mgd_consec = int(result.get("midGreenDetachConsecutiveDays") or 0)
    mru_hit = bool(result.get("midRedDetachUpperHit"))
    mru_consec = int(result.get("midRedDetachConsecutiveDays") or 0)

    if track_grs:
        if result.get("greenToRed"):
            grs_diag["greenToRed"] += 1
        if result.get("satHot"):
            grs_diag["satHot"] += 1
        if result.get("satAppeared"):
            grs_diag["satAppeared"] += 1
        if grs_hit and scan_mode_l == "green_to_red_sat_strict":
            grs_diag["strictHit"] += 1
        if grs_hit and scan_mode_l == "green_to_red_sat":
            grs_diag["relaxedHit"] += 1
        if result.get("greenToRed") or result.get("satHot") or result.get("satAppeared"):
            scores = result.get("scores") or {}
            lines.append(
                sse_line(
                    "grs_partial",
                    {
                        "task_id": task_id,
                        "symbol": result["symbol"],
                        "greenToRed": bool(result.get("greenToRed")),
                        "satHot": bool(result.get("satHot")),
                        "satAppeared": bool(result.get("satAppeared")),
                        "greenToRedSatHit": grs_hit,
                        "diff": scores.get("diff"),
                        "sat": scores.get("sat"),
                    },
                )
            )

    emit = scan_emit_hit(
        intersect_with_indicators=intersect,
        scan_mode=scan_mode,
        juece_cross=juece_cross,
        green_to_red_sat_hit_flag=grs_hit,
        mid_green_detach_hit_flag=mgd_hit,
        mid_red_detach_upper_hit_flag=mru_hit,
        tri_buy_hit=tri_buy,
        tri_sell_hit=tri_sell,
    )
    if emit:
        juece_dec = str(result.get("jueceScanDecision") or scan_decision_from_juece_cross(juece_cross))
        if scan_mode_l in ("green_to_red_sat", "green_to_red_sat_strict"):
            scan_decision = "green_to_red_sat" if grs_hit else "none"
        elif scan_mode_l == "mid_green_detach":
            scan_decision = "mid_green_detach" if mgd_hit else "none"
        elif scan_mode_l == "mid_red_detach":
            scan_decision = "mid_red_detach" if mru_hit else "none"
        elif juece_dec != "none":
            scan_decision = juece_dec
        elif grs_hit:
            scan_decision = "green_to_red_sat"
        else:
            scan_decision = (
                "both"
                if tri_buy and tri_sell
                else ("buy" if tri_buy else "sell" if tri_sell else "none")
            )
        lines.append(
            sse_line(
                "hit",
                {
                    "task_id": task_id,
                    "symbol": result["symbol"],
                    "scores": result.get("scores", {}),
                    "signals": result.get("signals", []),
                    "urgency_score": result.get("urgency_score", 0),
                    "indicatorHit": bool(result.get("buyHit")),
                    "buyHit": bool(result.get("buyHit")),
                    "addHit": bool(result.get("addHit")),
                    "sellHit": bool(result.get("sellHit")),
                    "clearHit": bool(result.get("clearHit")),
                    "triBuyHit": tri_buy,
                    "triSellHit": tri_sell,
                    "jueceCross": juece_cross,
                    "jueceCrossLabels": result.get("jueceCrossLabels") or [],
                    "greenToRed": bool(result.get("greenToRed")),
                    "satHot": bool(result.get("satHot")),
                    "satAppeared": bool(result.get("satAppeared")),
                    "greenToRedSatHit": grs_hit,
                    "midGreenDetachHit": mgd_hit,
                    "midGreenDetachConsecutiveDays": mgd_consec,
                    "midRedDetachUpperHit": mru_hit,
                    "midRedDetachConsecutiveDays": mru_consec,
                    "scanDecision": scan_decision,
                    "scanMode": scan_mode,
                    "intersect_with_indicators": intersect,
                    "provider": result.get("provider"),
                    "descendingStructure": bool(result.get("descendingStructure")),
                    "ascendingStructure": bool(result.get("ascendingStructure")),
                    "bounceUnconfirmed": bool(result.get("bounceUnconfirmed")),
                    "bounceConfirmed": bool(result.get("bounceConfirmed")),
                    "pullbackUnconfirmed": bool(result.get("pullbackUnconfirmed")),
                    "ascendingExhaustion": bool(result.get("ascendingExhaustion")),
                    "chartTagsZh": result.get("chartTagsZh") or [],
                },
            )
        )

    return lines, True, False, sample_bar
