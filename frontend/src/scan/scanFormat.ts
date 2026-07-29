import type { CSSProperties } from "react";

import type { ScanHitFilter, ScanHitRow, UiTheme } from "./types";

function normalizeDecision(decision: string): string {
  const d = decision.trim().toLowerCase();
  if (d.includes("clear")) return "clear";
  if (d.includes("sell")) return "sell";
  if (d.includes("buy")) return "buy";
  if (d.includes("add")) return "add";
  if (d === "green_to_red_sat") return d;
  if (d === "mid_green_detach") return d;
  if (d === "mid_red_detach") return d;
  if (d === "both") return d;
  if (d === "none" || !d) return "none";
  return d;
}

export function formatScanDecisionLabel(decision: string): string {
  const d = normalizeDecision(decision);
  if (d === "green_to_red_sat") return "绿转红+饱和";
  if (d === "mid_green_detach") return "绿区脱离下轨";
  if (d === "mid_red_detach") return "红区脱离上轨";
  if (d === "buy") return "买B";
  if (d === "add") return "加仓A";
  if (d === "sell") return "卖S";
  if (d === "clear") return "清盘C";
  if (d === "both") return "买·卖";
  if (d === "none") return "—";
  return decision;
}

export function scanDecisionColor(decision: string, theme: UiTheme): string {
  const d = normalizeDecision(decision);
  if (d === "green_to_red_sat" || d === "buy" || d === "mid_green_detach") return theme === "dark" ? "#7dcea0" : "#080";
  if (d === "add") return theme === "dark" ? "#81c784" : "#2e7d32";
  if (d === "clear") return theme === "dark" ? "#e57373" : "#b71c1c";
  if (d === "mid_red_detach") return theme === "dark" ? "#f48fb1" : "#c2185b";
  if (d === "sell") return theme === "dark" ? "#f1948a" : "#c0392b";
  if (d === "both") return theme === "dark" ? "#f4d03f" : "#b7950b";
  return theme === "dark" ? "#777" : "#888";
}

export function formatJueceValue(juece: number | null | undefined): string {
  if (juece == null || Number.isNaN(Number(juece))) return "—";
  return Number(juece).toFixed(2);
}

/** 命中表主摘要：麟龙买卖点（Juece 穿越 + 三指标组合），不含 15 类卖形态 */
export function buildScanHitLinchongSummary(h: {
  jueceCrossLabels?: string[];
  triBuyHit?: boolean;
  triSellHit?: boolean;
  greenToRedSatHit?: boolean;
  midGreenDetachHit?: boolean;
  midRedDetachUpperHit?: boolean;
  scanDecision?: string;
}): string {
  const bits: string[] = [];
  if (h.triBuyHit) bits.push("三指标买");
  if (h.triSellHit) bits.push("三指标卖");
  if (h.greenToRedSatHit) bits.push("绿转红+饱和");
  if (h.midGreenDetachHit) bits.push("绿区脱离下轨");
  if (h.midRedDetachUpperHit) bits.push("红区脱离上轨");
  for (const l of h.jueceCrossLabels ?? []) {
    if (l && !bits.includes(l)) bits.push(l);
  }
  if (!bits.length) {
    const dl = formatScanDecisionLabel(h.scanDecision ?? "none");
    if (dl !== "—") bits.push(dl);
  }
  return bits.length ? bits.join(" · ") : "—";
}

export function formatSellRefSignalsTooltip(signals: string[] | undefined): string {
  if (!signals?.length) return "15 类卖出参考信号（形态库），非麟龙三指标卖；本行未触发时可忽略";
  return `15 类卖出参考：${signals.join("、")}（形态参考，非三指标卖）`;
}

export const CHART_TAG_DESCENDING_STRUCTURE = "下降结构";
export const CHART_TAG_ASCENDING_STRUCTURE = "上升结构";
export const CHART_TAG_BOUNCE_UNCONFIRMED = "反弹未确认";
export const CHART_TAG_BOUNCE_CONFIRMED = "反弹确认";
export const CHART_TAG_PULLBACK_UNCONFIRMED = "回调未确认";
export const CHART_TAG_ASCENDING_EXHAUSTION = "上升乏力";

export type ChartTagHitFields = {
  chartTagsZh?: string[];
  descendingStructure?: boolean;
  ascendingStructure?: boolean;
  bounceUnconfirmed?: boolean;
  bounceConfirmed?: boolean;
  pullbackUnconfirmed?: boolean;
  ascendingExhaustion?: boolean;
};

/** 从扫描命中行收集形态参考标签（优先 chartTagsZh，否则由布尔标记推导） */
export function collectChartTagsFromHit(h: ChartTagHitFields): string[] {
  const fromList = (h.chartTagsZh ?? []).filter((x): x is string => typeof x === "string" && Boolean(x));
  if (fromList.length) return fromList;
  const tags: string[] = [];
  if (h.descendingStructure) tags.push(CHART_TAG_DESCENDING_STRUCTURE);
  if (h.ascendingStructure) tags.push(CHART_TAG_ASCENDING_STRUCTURE);
  if (h.bounceUnconfirmed) tags.push(CHART_TAG_BOUNCE_UNCONFIRMED);
  if (h.bounceConfirmed) tags.push(CHART_TAG_BOUNCE_CONFIRMED);
  if (h.pullbackUnconfirmed) tags.push(CHART_TAG_PULLBACK_UNCONFIRMED);
  if (h.ascendingExhaustion) tags.push(CHART_TAG_ASCENDING_EXHAUSTION);
  return tags;
}

/** 形态参考列展示 */
export function formatChartTagsLabel(tags: string[] | undefined): string {
  if (!tags?.length) return "—";
  return tags.join(" · ");
}

export function formatChartTagsTooltip(h: ChartTagHitFields): string {
  const lines: string[] = ["形态参考（不影响三指标买/卖判定）："];
  if (h.descendingStructure) {
    lines.push("· 下降结构：近20日高点、低点均呈下移（一浪低于一浪）");
  }
  if (h.ascendingStructure) {
    lines.push("· 上升结构：近20日高点、低点均呈上移（一浪高于一浪）");
  }
  if (h.bounceUnconfirmed) {
    lines.push("· 反弹未确认：MB<0 或 DIFF 翻红≤3根");
  }
  if (h.bounceConfirmed) {
    lines.push("· 反弹确认：MB≥0 且 DIFF 翻红≥4根");
  }
  if (h.pullbackUnconfirmed) {
    lines.push("· 回调未确认：MB>0 且 DIFF 翻绿1–3根");
  }
  if (h.ascendingExhaustion) {
    lines.push("· 上升乏力：上升结构 + 非sat热 + DIFF红柱连续缩短");
  }
  if (lines.length === 1) {
    lines.push("· 未触发结构或动能参考标签");
  }
  return lines.join("\n");
}

export const RECOMMENDED_BUY_CSV_HEADER = ["代码", "P", "Juece", "决策", "三指标买", "形态参考"] as const;

export function recommendedBuyToCsvRow(h: ScanHitRow): (string | number | boolean | null)[] {
  return [
    h.symbol,
    h.p ?? "",
    formatJueceValue(h.juece),
    formatScanDecisionLabel(h.scanDecision),
    h.triBuyHit,
    formatChartTagsLabel(collectChartTagsFromHit(h)),
  ];
}

export function filterScanHits(hits: ScanHitRow[], filter: ScanHitFilter): ScanHitRow[] {
  switch (filter) {
    case "triBuy":
      return hits.filter((h) => h.triBuyHit);
    case "triSell":
      return hits.filter((h) => h.triSellHit);
    case "jueceBuy":
      return hits.filter((h) => h.buyHit || h.addHit);
    case "grs":
      return hits.filter((h) => h.greenToRedSatHit || h.scanMode.includes("green_to_red_sat"));
    default:
      return hits;
  }
}

export const SCAN_HIT_FILTER_LABELS: Record<ScanHitFilter, string> = {
  all: "全部",
  triBuy: "三指标买",
  triSell: "三指标卖",
  jueceBuy: "买B/加仓A",
  grs: "绿转红+饱和",
};

export const SCAN_HIT_CSV_HEADER = [
  "代码",
  "P",
  "Juece",
  "15类参考分",
  "决策",
  "Juece穿越",
  "买B",
  "加仓A",
  "卖S",
  "清盘C",
  "三指标买",
  "三指标卖",
  "绿转红饱和",
  "扫描模式",
  "形态参考",
  "麟龙信号摘要",
  "15类参考信号",
] as const;

export function scanHitToCsvRow(h: ScanHitRow): (string | number | boolean | null)[] {
  return [
    h.symbol,
    h.p ?? "",
    formatJueceValue(h.juece),
    h.urgency_score,
    formatScanDecisionLabel(h.scanDecision),
    h.jueceCrossLabels.join("、"),
    h.buyHit,
    h.addHit,
    h.sellHit,
    h.clearHit,
    h.triBuyHit,
    h.triSellHit,
    h.greenToRedSatHit,
    h.scanMode,
    formatChartTagsLabel(collectChartTagsFromHit(h)),
    h.signalSummary,
    (h.sellRefSignals ?? []).join("、"),
  ];
}

export function exportBtnStyle(theme: UiTheme): CSSProperties {
  return {
    fontSize: 12,
    cursor: "pointer",
    padding: "4px 10px",
    borderRadius: 4,
    border: theme === "dark" ? "1px solid #555" : "1px solid #ccc",
    background: theme === "dark" ? "#2a2a2a" : "#f5f5f5",
    color: theme === "dark" ? "#ddd" : "#333",
  };
}

/** 红/绿区脱离：连续命中 ≥ 此天数时标亮 */
export const DETACH_STREAK_HIGHLIGHT_MIN = 3;

export function isDetachStreakHighlighted(days: number | null | undefined): boolean {
  return (days ?? 0) >= DETACH_STREAK_HIGHLIGHT_MIN;
}

export function detachStreakHighlightLiStyle(
  theme: UiTheme,
  variant: "green" | "red",
  days: number | null | undefined,
): CSSProperties | undefined {
  if (!isDetachStreakHighlighted(days)) return undefined;
  if (variant === "green") {
    return theme === "dark"
      ? {
          marginLeft: -6,
          padding: "4px 8px",
          borderRadius: 4,
          background: "rgba(102, 187, 106, 0.22)",
          border: "1px solid #81c784",
          boxShadow: "inset 0 0 0 1px rgba(129, 199, 132, 0.35)",
        }
      : {
          marginLeft: -6,
          padding: "4px 8px",
          borderRadius: 4,
          background: "#e8f5e9",
          border: "1px solid #43a047",
          boxShadow: "inset 0 0 0 1px rgba(67, 160, 71, 0.2)",
        };
  }
  return theme === "dark"
    ? {
        marginLeft: -6,
        padding: "4px 8px",
        borderRadius: 4,
        background: "rgba(244, 143, 177, 0.24)",
        border: "1px solid #f48fb1",
        boxShadow: "inset 0 0 0 1px rgba(244, 143, 177, 0.35)",
      }
    : {
        marginLeft: -6,
        padding: "4px 8px",
        borderRadius: 4,
        background: "#fce4ec",
        border: "1px solid #e91e63",
        boxShadow: "inset 0 0 0 1px rgba(233, 30, 99, 0.15)",
      };
}

export function detachStreakHighlightTextStyle(
  theme: UiTheme,
  variant: "green" | "red",
  days: number | null | undefined,
): CSSProperties {
  const highlighted = isDetachStreakHighlighted(days);
  if (variant === "green") {
    return {
      color: highlighted ? (theme === "dark" ? "#a5d6a7" : "#1b5e20") : undefined,
      fontWeight: highlighted ? 700 : 400,
    };
  }
  return {
    color: highlighted ? (theme === "dark" ? "#f8bbd0" : "#880e4f") : undefined,
    fontWeight: highlighted ? 700 : 400,
  };
}
