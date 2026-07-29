import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";

import type { DecisionCurvePoint, DecisionCurveRefLines } from "./DecisionCurveChart";
import type { MidDirectionApiPoint, SaturationApiPoint } from "./MidSatSubCharts";
import type { Candle } from "./MiniChart";
import { mergeSymbolLists } from "./symbolCsv";
import { CsvSymbolPoolPanel } from "./CsvSymbolPoolPanel";
import { buildCsv, downloadTextFile, timestampForFilename } from "./downloadExport";
import { fmtBuyTierSummary, fmtResistanceSummary, fmtSellTierSummary, fmtSupportSummary, fmtUsd2, fmtZoneBlock } from "./buyTierFormat";
import {
  chartRangeOptionsForInterval,
  defaultRangeForInterval,
  isIntradayInterval,
} from "./chartTime";
import { SyncedStockCharts, type ChartPriceZonesFlat } from "./SyncedStockCharts";
import { ChartEarningsBanner, type ChartEarningsSummary } from "./chart/ChartEarningsBanner";
import { EarningsSnippet } from "./components/EarningsSnippet";
import { PortfolioEarningsBanner } from "./components/PortfolioEarningsBanner";
import { GreenToRedSatPanel } from "./scan/GreenToRedSatPanel";
import { ScanDailyWorkflowCard } from "./scan/ScanDailyWorkflowCard";
import { ScanEventLog } from "./scan/ScanEventLog";
import { ScanHitsList } from "./scan/ScanHitsList";
import { ScanRunningBanner } from "./scan/ScanRunningBanner";
import {
  formatBannerMainLine,
  formatBannerSubLine,
  intervalScanLabel,
  resolveScanBannerContext,
  type ScanBannerContext,
  type ScanSymbolProgress,
} from "./scan/scanBanner";
import { WarmupCard } from "./scan/WarmupCard";
import { ValueNoteBlock } from "./ValueNoteBlock";
import {
  SCAN_HIT_CSV_HEADER,
  RECOMMENDED_BUY_CSV_HEADER,
  exportBtnStyle,
  filterScanHits,
  formatJueceValue,
  formatScanDecisionLabel,
  formatChartTagsLabel,
  formatChartTagsTooltip,
  collectChartTagsFromHit,
  buildScanHitLinchongSummary,
  recommendedBuyToCsvRow,
  scanHitToCsvRow,
  detachStreakHighlightLiStyle,
  detachStreakHighlightTextStyle,
  isDetachStreakHighlighted,
} from "./scan/scanFormat";
import { buySignalBadgeStyle, buySignalHint } from "./scan/buySignalUi";
import {
  clearBatchScanJob,
  loadBatchScanJob,
  migrateLegacyBatchScanJob,
  saveBatchScanJob,
  type BatchScanJob,
} from "./scan/batchScanJob";

migrateLegacyBatchScanJob();
import { BacktestPage } from "./pages/BacktestPage";
import { FinvizPage } from "./pages/FinvizPage";
import { BuyPipelinePage } from "./pages/BuyPipelinePage";
import { PipelineSettingsPanel } from "./components/PipelineSettingsPanel";
import { SignalTrackerPage } from "./pages/SignalTrackerPage";
import type {
  GrsPartialRow,
  LogLine,
  ScanCacheStats,
  ScanHitFilter,
  ScanHitRow,
  ScanLastMeta,
  UiTheme,
  WarmupConfig,
  WarmupStatus,
} from "./scan/types";

type ScanInterval = "1d" | "1wk";

type WlColumnSortKey = "symbol" | "last" | "created_at" | "canBuy" | "chartTags" | "buyRef" | "tags" | "note" | "p";

function scanIntervalFromBody(body: Record<string, unknown>): ScanInterval {
  return String(body.interval ?? "1d") === "1wk" ? "1wk" : "1d";
}

function sanitizeSymbolInput(raw: string): string {
  return raw
    .trim()
    .toUpperCase()
    .replace(/[''`\u2019\u2018]/g, "");
}

function formatBuyScanError(error?: string): string | undefined {
  if (!error) return undefined;
  if (error.includes("miss_cache")) {
    return "暂无行情（批量扫描曾标记无数据），请点「刷新」重试";
  }
  if (error.includes("no OHLCV")) {
    return "拉取行情失败，请点「刷新」或检查网络/代理";
  }
  return error;
}

type PendingDeleteItem = { kind: "portfolio" | "watchlist"; id: string; symbol: string };

const WL_SORT_FIELD_LABELS: Record<WlColumnSortKey, string> = {
  symbol: "代码",
  last: "现价",
  created_at: "加入时间",
  canBuy: "可否买入",
  chartTags: "形态参考",
  buyRef: "买入参考价",
  tags: "标签",
  note: "备注",
  p: "P值",
};

const SCAN_HITS_STORAGE_KEY = "us-stock-screener:last-scan-hits:v1";
const WEEKLY_SCAN_HITS_STORAGE_KEY = "us-stock-screener:last-weekly-scan-hits:v1";

function normalizeStoredScanHit(h: ScanHitRow): ScanHitRow {
  const row: ScanHitRow = {
    ...h,
    scanMode: h.scanMode ?? "default",
    addHit: h.addHit ?? false,
    clearHit: h.clearHit ?? false,
    triBuyHit: h.triBuyHit ?? false,
    triSellHit: h.triSellHit ?? false,
    greenToRedSatHit: h.greenToRedSatHit ?? false,
    midGreenDetachHit: h.midGreenDetachHit ?? false,
    jueceCrossLabels: h.jueceCrossLabels ?? [],
    chartTagsZh: collectChartTagsFromHit(h),
    descendingStructure: h.descendingStructure ?? false,
    ascendingStructure: h.ascendingStructure ?? false,
    bounceUnconfirmed: h.bounceUnconfirmed ?? false,
    bounceConfirmed: h.bounceConfirmed ?? false,
    pullbackUnconfirmed: h.pullbackUnconfirmed ?? false,
    ascendingExhaustion: h.ascendingExhaustion ?? false,
  };
  const legacyRef = (h as ScanHitRow & { triggeredSignals?: string[] }).triggeredSignals;
  const sellRefSignals = row.sellRefSignals ?? legacyRef ?? [];
  return {
    ...row,
    sellRefSignals,
    signalSummary: buildScanHitLinchongSummary(row),
  };
}

function loadScanHitsFromStorage(key = SCAN_HITS_STORAGE_KEY): { hits: ScanHitRow[]; savedAt: number | null } {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return { hits: [], savedAt: null };
    const j = JSON.parse(raw) as { hits?: ScanHitRow[]; savedAt?: number };
    if (!Array.isArray(j.hits) || j.hits.length === 0) return { hits: [], savedAt: null };
    return {
      hits: j.hits.map(normalizeStoredScanHit),
      savedAt: typeof j.savedAt === "number" ? j.savedAt : null,
    };
  } catch {
    return { hits: [], savedAt: null };
  }
}

function persistScanHitsToStorage(key: string, hits: ScanHitRow[]) {
  try {
    localStorage.setItem(key, JSON.stringify({ savedAt: Date.now(), hits: hits.slice(-500) }));
  } catch {
    /* ignore quota / private mode */
  }
}

/** 与前端默认文本框、后端 `ScanStartRequest` 有意对齐 */
const SCAN_DEFAULT_BODY = {
  universe: "SP500",
  intersect_with_indicators: true,
  max_symbols: 50,
} as const;

function parseImportedAtPref(raw: unknown): number | null {
  if (typeof raw === "number" && Number.isFinite(raw) && raw > 0) return raw;
  if (typeof raw === "string" && /^\d+$/.test(raw.trim())) {
    const n = Number(raw);
    return Number.isFinite(n) && n > 0 ? n : null;
  }
  return null;
}

function formatCsvPoolImportedAt(ts: number): string {
  try {
    return new Date(ts).toLocaleString("zh-CN", { hour12: false });
  } catch {
    return "";
  }
}

type Tab = "scan" | "weeklyScan" | "portfolio" | "watchlist" | "chart" | "validate" | "finviz" | "pipeline" | "settings";
type ValidateSub = "tracker" | "backtest";

function parseScanBodyText(raw: string): Record<string, unknown> {
  try {
    const parsed: unknown = JSON.parse(raw.trim() || "{}");
    if (parsed !== null && typeof parsed === "object" && !Array.isArray(parsed)) {
      return { ...SCAN_DEFAULT_BODY, ...(parsed as Record<string, unknown>) };
    }
  } catch {
    /* use default */
  }
  return { ...SCAN_DEFAULT_BODY };
}

function stringifyScanBody(cfg: Record<string, unknown>): string {
  return JSON.stringify({ ...SCAN_DEFAULT_BODY, ...cfg }, null, 2);
}

/** 持仓/自选/K 线自动刷新间隔（毫秒） */
const DATA_REFRESH_MS = 5 * 60 * 1000;
/** 持仓页盘中三指标/卖S：比行情刷新更勤，避免开盘闪断后提示不收回 */
const PORTFOLIO_SELL_SCAN_REFRESH_MS = 2 * 60 * 1000;

function urgencyLevelStyle(score: number, theme: UiTheme): { color: string; fontWeight?: number } {
  const s = Number(score) || 0;
  if (s >= 70) return { color: theme === "dark" ? "#ef9a9a" : "#b71c1c", fontWeight: 700 };
  if (s >= 40) return { color: theme === "dark" ? "#ffb74d" : "#e65100", fontWeight: 600 };
  return { color: theme === "dark" ? "#a5d6a7" : "#2e7d32" };
}

function parseApiErrorText(raw: string): string {
  try {
    const j = JSON.parse(raw) as { detail?: unknown };
    const d = j.detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d)) {
      return d
        .map((x) => (typeof x === "object" && x && "msg" in x ? String((x as { msg?: string }).msg) : String(x)))
        .join("；");
    }
  } catch {
    /* plain text */
  }
  return raw;
}

function quotePriceMain(row: {
  last?: number | null;
  lastClose?: number | null;
}): number | null {
  const v = row.last ?? row.lastClose;
  return v != null && Number.isFinite(v) ? v : null;
}

function quoteExtendedHint(_row: {
  extendedHintZh?: string | null;
  marketPhase?: string | null;
  preMarket?: number | null;
  postMarket?: number | null;
  preMarketLast?: number | null;
  postMarketLast?: number | null;
}): string | null {
  return null;
}

type SellSig = { id: string; labelZh: string; stars: number };

type SellCatalogItem = { id: string; labelZh: string; stars: number };

type PortfolioRow = {
  id: string;
  symbol: string;
  shares: number | null;
  cost_basis: number | null;
  note: string | null;
  created_at: string;
  updated_at: string;
  last?: number | null;
  preMarket?: number | null;
  postMarket?: number | null;
  preMarketLast?: number | null;
  postMarketLast?: number | null;
  extendedHintZh?: string | null;
  marketPhase?: string | null;
  quoteError?: string;
  urgency_score?: number;
  signals?: SellSig[];
  scanError?: string;
  /** 麟龙三指标末根卖出组合（绿柱/MB<0 + sat中性 + Juece下穿56/71） */
  triSellHit?: boolean;
  sellHit?: boolean;
  clearHit?: boolean;
  /** 回测工具五项集中卖出条件（末根任一触发） */
  backtestSellHit?: boolean;
  backtestSellHits?: string[];
  backtestSellHitsZh?: string[];
  /** 红区脱离上轨（中期方向线卖出参考） */
  midRedDetachUpperHit?: boolean;
  midRedDetachConsecutiveDays?: number;
  jueceCrossLabels?: string[];
  trend?: string;
  satSignal?: string;
  canBuy?: boolean;
  buyLabelZh?: string;
  triBuyHit?: boolean;
  buyHit?: boolean;
  addHit?: boolean;
  p?: number | null;
  buyLo?: number | null;
  buyHi?: number | null;
  lastClose?: number | null;
  sellLo?: number | null;
  sellHi?: number | null;
  supportNoteZh?: string | null;
  resistanceNoteZh?: string | null;
  zoneSummaryZh?: string | null;
  buyReasonZh?: string | null;
  valueNoteZh?: string | null;
  juece?: number | null;
  scanBarDate?: string | null;
};

type SellScanResultRow = {
  symbol: string;
  ok: boolean;
  error?: string;
  urgency_score?: number;
  signals?: SellSig[];
  triSellHit?: boolean;
  sellHit?: boolean;
  clearHit?: boolean;
  /** 回测工具五项集中卖出条件（末根任一触发） */
  backtestSellHit?: boolean;
  backtestSellHits?: string[];
  backtestSellHitsZh?: string[];
  midRedDetachUpperHit?: boolean;
  jueceCrossLabels?: string[];
  scores?: { trend?: string; satSignal?: string; juece?: number | null };
  canBuy?: boolean;
  buyLabelZh?: string;
  triBuyHit?: boolean;
  buyHit?: boolean;
  addHit?: boolean;
  p?: number | null;
  buyLo?: number | null;
  buyHi?: number | null;
  lastClose?: number | null;
  sellLo?: number | null;
  sellHi?: number | null;
  supportNoteZh?: string | null;
  resistanceNoteZh?: string | null;
  zoneSummaryZh?: string | null;
  buyReasonZh?: string | null;
};

type BuyScanResultRow = {
  symbol: string;
  ok: boolean;
  error?: string;
  canBuy?: boolean;
  buyLabelZh?: string;
  triBuyHit?: boolean;
  buyHit?: boolean;
  addHit?: boolean;
  triSellHit?: boolean;
  p?: number | null;
  lastClose?: number | null;
  buyLo?: number | null;
  buyHi?: number | null;
  jueceCrossLabels?: string[];
  trend?: string;
  satSignal?: string;
  supportNoteZh?: string | null;
  zoneSummaryZh?: string | null;
  buyReasonZh?: string | null;
  chartTagsZh?: string[];
  descendingStructure?: boolean;
  ascendingStructure?: boolean;
  bounceUnconfirmed?: boolean;
  bounceConfirmed?: boolean;
  pullbackUnconfirmed?: boolean;
  ascendingExhaustion?: boolean;
};

type WatchlistRow = {
  id: string;
  symbol: string;
  tags: string[];
  chartTagsZh?: string[];
  descendingStructure?: boolean;
  ascendingStructure?: boolean;
  bounceUnconfirmed?: boolean;
  bounceConfirmed?: boolean;
  pullbackUnconfirmed?: boolean;
  ascendingExhaustion?: boolean;
  sort_order?: number;
  note: string | null;
  created_at: string;
  updated_at: string;
  canBuy?: boolean;
  buyLabelZh?: string;
  buyScanError?: string;
  triBuyHit?: boolean;
  buyHit?: boolean;
  addHit?: boolean;
  triSellHit?: boolean;
  p?: number | null;
  lastClose?: number | null;
  buyLo?: number | null;
  buyHi?: number | null;
  jueceCrossLabels?: string[];
  trend?: string;
  satSignal?: string;
  supportNoteZh?: string | null;
  zoneSummaryZh?: string | null;
  buyReasonZh?: string | null;
  valueNoteZh?: string | null;
  last?: number | null;
  preMarket?: number | null;
  postMarket?: number | null;
  preMarketLast?: number | null;
  postMarketLast?: number | null;
  extendedHintZh?: string | null;
  marketPhase?: string | null;
  quoteError?: string;
};

function normalizeWatchlistRow(row: WatchlistRow & { chart_tags?: string[] }): WatchlistRow {
  const chartTagsZh =
    row.chartTagsZh ??
    (Array.isArray(row.chart_tags)
      ? row.chart_tags.filter((x): x is string => typeof x === "string" && Boolean(x))
      : []);
  const { chart_tags: _omit, ...rest } = row;
  return { ...rest, symbol: sanitizeSymbolInput(rest.symbol), chartTagsZh, sort_order: Number(row.sort_order ?? 0) };
}

function watchlistScanSourceTags(h: ScanHitRow, interval: ScanInterval): string[] {
  const isWeekly = interval === "1wk";
  const isMgd = Boolean(h.midGreenDetachHit || h.scanMode?.includes("mid_green_detach"));
  if (isMgd) return [isWeekly ? "周线绿区脱离下轨" : "日线绿区脱离下轨"];
  const isMrd = Boolean(h.midRedDetachUpperHit || h.scanMode?.includes("mid_red_detach"));
  if (isMrd) return [isWeekly ? "周线红区脱离上轨" : "日线红区脱离上轨"];
  const isGrs = Boolean(h.greenToRedSatHit || h.scanMode?.includes("green_to_red_sat"));
  if (isGrs) return [isWeekly ? "周线专项扫描" : "日线专项扫描"];
  if (h.triBuyHit) return [isWeekly ? "周线系统推荐" : "日线系统推荐"];
  return [isWeekly ? "周线扫描命中" : "日线扫描命中"];
}

function scanHitChartTags(h: ScanHitRow): string[] {
  return collectChartTagsFromHit(h);
}

function mergeWatchlistRow(existing: WatchlistRow, fromApi: WatchlistRow & { chart_tags?: string[] }): WatchlistRow {
  const normalized = normalizeWatchlistRow(fromApi);
  return {
    ...existing,
    ...normalized,
    chartTagsZh: normalized.chartTagsZh?.length ? normalized.chartTagsZh : existing.chartTagsZh,
  };
}

function mergePortfolioScanFields(row: PortfolioRow, s: SellScanResultRow): PortfolioRow {
  return {
    ...row,
    urgency_score: s.ok ? s.urgency_score ?? 0 : 0,
    signals: s.ok ? s.signals ?? [] : [],
    scanError: s.ok ? undefined : s.error,
    triSellHit: s.ok ? Boolean(s.triSellHit) : false,
    sellHit: s.ok ? Boolean(s.sellHit) : false,
    clearHit: s.ok ? Boolean(s.clearHit) : false,
    backtestSellHit: s.ok ? Boolean(s.backtestSellHit) : false,
    backtestSellHits: s.ok ? (s.backtestSellHits ?? []) : [],
    backtestSellHitsZh: s.ok ? (s.backtestSellHitsZh ?? []) : [],
    midRedDetachUpperHit: s.ok ? Boolean(s.midRedDetachUpperHit) : false,
    midRedDetachConsecutiveDays: s.ok ? Number(s.midRedDetachConsecutiveDays ?? 0) : 0,
    jueceCrossLabels: s.ok ? s.jueceCrossLabels ?? [] : [],
    trend: s.ok ? s.scores?.trend : undefined,
    satSignal: s.ok ? s.scores?.satSignal : undefined,
    juece: s.ok ? (s.scores?.juece ?? null) : undefined,
    scanBarDate: s.ok ? ((s.scores as { barDate?: string } | undefined)?.barDate?.slice(0, 10) ?? null) : undefined,
    canBuy: s.ok ? Boolean(s.canBuy) : false,
    buyLabelZh: s.ok ? s.buyLabelZh : "—",
    triBuyHit: s.ok ? Boolean(s.triBuyHit) : false,
    buyHit: s.ok ? Boolean(s.buyHit) : false,
    addHit: s.ok ? Boolean(s.addHit) : false,
    p: s.ok ? (s.p ?? null) : null,
    buyLo: s.ok ? (s.buyLo ?? null) : null,
    buyHi: s.ok ? (s.buyHi ?? null) : null,
    lastClose: s.ok ? (s.lastClose ?? row.lastClose ?? null) : row.lastClose,
    sellLo: s.ok ? (s.sellLo ?? null) : null,
    sellHi: s.ok ? (s.sellHi ?? null) : null,
    supportNoteZh: s.ok ? (s.supportNoteZh ?? null) : null,
    resistanceNoteZh: s.ok ? (s.resistanceNoteZh ?? null) : null,
    zoneSummaryZh: s.ok ? (s.zoneSummaryZh ?? null) : null,
    buyReasonZh: s.ok ? (s.buyReasonZh ?? null) : null,
  };
}

function mergeWatchlistScanFields(row: WatchlistRow, s: BuyScanResultRow): WatchlistRow {
  return {
    ...row,
    canBuy: s.ok ? Boolean(s.canBuy) : false,
    buyLabelZh: s.ok ? s.buyLabelZh : "—",
    buyScanError: s.ok ? undefined : formatBuyScanError(s.error),
    triBuyHit: s.ok ? Boolean(s.triBuyHit) : false,
    buyHit: s.ok ? Boolean(s.buyHit) : false,
    addHit: s.ok ? Boolean(s.addHit) : false,
    triSellHit: s.ok ? Boolean(s.triSellHit) : false,
    p: s.ok ? (s.p ?? null) : null,
    lastClose: s.ok ? (s.lastClose ?? row.lastClose ?? null) : row.lastClose,
    buyLo: s.ok ? (s.buyLo ?? null) : null,
    buyHi: s.ok ? (s.buyHi ?? null) : null,
    jueceCrossLabels: s.ok ? s.jueceCrossLabels ?? [] : [],
    trend: s.ok ? s.trend : undefined,
    satSignal: s.ok ? s.satSignal : undefined,
    supportNoteZh: s.ok ? (s.supportNoteZh ?? null) : null,
    zoneSummaryZh: s.ok ? (s.zoneSummaryZh ?? null) : null,
    buyReasonZh: s.ok ? (s.buyReasonZh ?? null) : null,
    chartTagsZh: s.ok ? (s.chartTagsZh ?? []) : row.chartTagsZh,
    descendingStructure: s.ok ? Boolean(s.descendingStructure) : row.descendingStructure,
    ascendingStructure: s.ok ? Boolean(s.ascendingStructure) : row.ascendingStructure,
    bounceUnconfirmed: s.ok ? Boolean(s.bounceUnconfirmed) : row.bounceUnconfirmed,
    bounceConfirmed: s.ok ? Boolean(s.bounceConfirmed) : row.bounceConfirmed,
    pullbackUnconfirmed: s.ok ? Boolean(s.pullbackUnconfirmed) : row.pullbackUnconfirmed,
    ascendingExhaustion: s.ok ? Boolean(s.ascendingExhaustion) : row.ascendingExhaustion,
  };
}

type BatchPzRow = {
  symbol: string;
  ok: boolean;
  error?: string;
  lastClose?: number;
  buyLo?: number;
  buyHi?: number;
  sellLo?: number;
  sellHi?: number;
  supportNoteZh?: string;
  resistanceNoteZh?: string;
  zoneSummaryZh?: string;
};

type BatchPzApiRow = {
  symbol: string;
  ok: boolean;
  error?: string;
  lastClose?: number;
  priceZones?: {
    daily?: {
      currentPrice?: number;
      lastClose?: number;
      buyZone?: { lower?: number; upper?: number };
      sellZone?: { lower?: number; upper?: number };
      supportZone?: { lower?: number; upper?: number; noteZh?: string };
      resistanceZone?: { lower?: number; upper?: number; noteZh?: string };
      zoneSummaryZh?: string | null;
    };
  };
};

function portfolioSanzuSellLabel(p: PortfolioRow): string | null {
  if (p.triSellHit) return "三指标卖";
  if (p.clearHit) return "清盘C";
  if (p.sellHit) return "卖S";
  return null;
}

function portfolioSanzuSellHint(p: PortfolioRow): string {
  const parts: string[] = [];
  if (p.scanBarDate) parts.push(`末根=${p.scanBarDate}`);
  if (p.juece != null && !Number.isNaN(p.juece)) parts.push(`Juece=${p.juece.toFixed(2)}`);
  if (p.trend) parts.push(`中期=${p.trend}`);
  if (p.satSignal) parts.push(`sat=${p.satSignal}`);
  if (p.jueceCrossLabels?.length) parts.push(p.jueceCrossLabels.join("/"));
  if (p.triSellHit) {
    parts.push("绿柱或MB<0 + sat中性 + Juece下穿56或71");
  }
  parts.push("提示按末根K线穿越计算，盘中会随刷新更新");
  return parts.join(" · ");
}

function portfolioBacktestSellHint(p: PortfolioRow): string {
  return p.backtestSellHitsZh?.join("；") || p.backtestSellHits?.join("；") || "回测集中卖出条件末根触发";
}

/** 持仓排序：麟龙三指标卖 / 卖S / 清盘C 优先 */
function portfolioSellSortKey(p: PortfolioRow): number {
  if (p.triSellHit) return 4;
  if (p.clearHit) return 3;
  if (p.sellHit) return 2;
  return 0;
}

function sortPortfolioRows(rows: PortfolioRow[]): PortfolioRow[] {
  return [...rows].sort((a, b) => {
    const ca = a.created_at ?? "";
    const cb = b.created_at ?? "";
    if (ca !== cb) return cb.localeCompare(ca);
    const sa = portfolioSellSortKey(a);
    const sb = portfolioSellSortKey(b);
    if (sb !== sa) return sb - sa;
    const ua = a.urgency_score ?? 0;
    const ub = b.urgency_score ?? 0;
    if (ub !== ua) return ub - ua;
    return a.symbol.localeCompare(b.symbol);
  });
}

function fmtPortfolioShares(v: number | null | undefined): string | null {
  if (v == null || !Number.isFinite(v)) return null;
  return Number.isInteger(v) ? String(v) : v.toFixed(2);
}

function fmtPortfolioCost(v: number | null | undefined): string | null {
  if (v == null || !Number.isFinite(v)) return null;
  return v.toFixed(2);
}

function portfolioPositionSummary(p: PortfolioRow): {
  text: string | null;
  pnl: number | null;
  pnlPct: number | null;
} {
  const parts: string[] = [];
  const sh = fmtPortfolioShares(p.shares);
  const cost = fmtPortfolioCost(p.cost_basis);
  if (sh != null) parts.push(`${sh} 股`);
  if (cost != null) parts.push(`成本 $${cost}`);
  const px = quotePriceMain(p);
  let pnl: number | null = null;
  let pnlPct: number | null = null;
  if (px != null && p.shares != null && p.cost_basis != null && p.cost_basis > 0) {
    pnl = (px - p.cost_basis) * p.shares;
    pnlPct = ((px - p.cost_basis) / p.cost_basis) * 100;
  }
  return { text: parts.length ? parts.join(" · ") : null, pnl, pnlPct };
}

function fmtWlJoinedAt(iso: string | undefined | null): string {
  if (!iso?.trim()) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 19).replace("T", " ");
  return d.toLocaleString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function tierFieldsFromPzDaily(
  daily: NonNullable<NonNullable<BatchPzApiRow["priceZones"]>["daily"]> | null | undefined,
): Partial<BatchPzRow> {
  if (!daily) return {};
  const sup = daily.supportZone ?? daily.buyZone;
  const res = daily.resistanceZone ?? daily.sellZone;
  return {
    buyLo: sup?.lower != null ? Number(sup.lower) : undefined,
    buyHi: sup?.upper != null ? Number(sup.upper) : undefined,
    sellLo: res?.lower != null ? Number(res.lower) : undefined,
    sellHi: res?.upper != null ? Number(res.upper) : undefined,
    supportNoteZh: sup?.noteZh ?? undefined,
    resistanceNoteZh: res?.noteZh ?? undefined,
    zoneSummaryZh: daily.zoneSummaryZh ?? undefined,
  };
}

function mapApiBatchPzRow(r: BatchPzApiRow): BatchPzRow {
  if (!r.ok) return { symbol: r.symbol, ok: false, error: r.error };
  const d = r.priceZones?.daily;
  const lc = d?.currentPrice ?? d?.lastClose ?? r.lastClose;
  return {
    symbol: r.symbol,
    ok: true,
    lastClose: lc != null ? Number(lc) : undefined,
    ...tierFieldsFromPzDaily(d),
  };
}

function chunkSymbols(symbols: string[], batchSize: number): string[][] {
  const size = Math.max(1, Math.min(200, batchSize));
  const out: string[][] = [];
  for (let i = 0; i < symbols.length; i += size) out.push(symbols.slice(i, i + size));
  return out;
}

export default function App() {
  const [tab, setTab] = useState<Tab>("scan");
  const [validateSub, setValidateSub] = useState<ValidateSub>("tracker");
  const [lines, setLines] = useState<LogLine[]>([]);
  const [running, setRunning] = useState(false);
  const esRef = useRef<EventSource | null>(null);

  const [portfolio, setPortfolio] = useState<PortfolioRow[]>([]);
  const [portfolioLoading, setPortfolioLoading] = useState(false);
  const [sellScanLoading, setSellScanLoading] = useState(false);
  const [sellScanAt, setSellScanAt] = useState<string | null>(null);
  const [wl, setWl] = useState<WatchlistRow[]>([]);
  const [wlLoading, setWlLoading] = useState(false);
  const [buyScanLoading, setBuyScanLoading] = useState(false);
  const [buyScanAt, setBuyScanAt] = useState<string | null>(null);
  const [psym, setPsym] = useState("AAPL");
  const [pshares, setPshares] = useState("");
  const [pcost, setPcost] = useState("");
  const [portfolioPositionEdit, setPortfolioPositionEdit] = useState<{
    id: string;
    symbol: string;
    shares: string;
    cost_basis: string;
  } | null>(null);
  const [portfolioPositionMsg, setPortfolioPositionMsg] = useState("");
  const [portfolioBacktestSellOpen, setPortfolioBacktestSellOpen] = useState(false);
  const [wlsym, setWlsym] = useState("MSFT");
  const [msg, setMsg] = useState("");
  const [pendingDelete, setPendingDelete] = useState<{
    kind: "portfolio" | "watchlist";
    id: string;
    symbol: string;
  } | null>(null);
  const [scanBody, setScanBody] = useState(
    '{\n  "universe": "SP500",\n  "intersect_with_indicators": true,\n  "max_symbols": 50\n}',
  );
  const [scanEnvHint, setScanEnvHint] = useState("");
  const [settingsText, setSettingsText] = useState("{}");
  const [settingsMsg, setSettingsMsg] = useState("");
  const [sellCatalog, setSellCatalog] = useState<SellCatalogItem[]>([]);
  const [sellToggles, setSellToggles] = useState<Record<string, boolean>>({});
  const [chartSym, setChartSym] = useState("AAPL");
  /** 与 Yahoo `range` 一致，见 `backend/data/ohlcv.py` ALLOWED_PERIODS */
  const [chartRange, setChartRange] = useState("6mo");
  /** 与 Yahoo `interval` 一致；K 线页支持 1d / 1wk / 60m 等 */
  const [chartInterval, setChartInterval] = useState("1d");
  const chartRangeOptions = useMemo(() => chartRangeOptionsForInterval(chartInterval), [chartInterval]);
  const chartIntraday = isIntradayInterval(chartInterval);
  const [chartCandles, setChartCandles] = useState<Candle[]>([]);
  const [chartDividendDates, setChartDividendDates] = useState<string[]>([]);
  const [chartErr, setChartErr] = useState("");
  const [chartDecisionSeries, setChartDecisionSeries] = useState<DecisionCurvePoint[]>([]);
  const [chartDecisionRefLines, setChartDecisionRefLines] = useState<DecisionCurveRefLines | null>(null);
  const [chartJueceFormula, setChartJueceFormula] = useState("(36 + P) * 1.36");
  const [chartMidSeries, setChartMidSeries] = useState<MidDirectionApiPoint[]>([]);
  const [chartSatSeries, setChartSatSeries] = useState<SaturationApiPoint[]>([]);
  const [chartPriceZones, setChartPriceZones] = useState<ChartPriceZonesFlat | null>(null);
  const [chartIndErr, setChartIndErr] = useState("");
  const [chartEarnings, setChartEarnings] = useState<ChartEarningsSummary | null>(null);
  const [chartEarningsLoading, setChartEarningsLoading] = useState(false);
  const [chartEarningsHttpError, setChartEarningsHttpError] = useState("");
  const [theme, setTheme] = useState<UiTheme>("light");

  const [trackerDraft, setTrackerDraft] = useState<{
    symbol: string;
    scan_date: string;
    scan_close_price: number | null;
    diff_value: number | null;
    juece_value: number | null;
    sat_value: number | null;
    triggered_signals: string[];
    chart_tags?: string[];
  } | null>(null);
  const [trackerBuyPrice, setTrackerBuyPrice] = useState("");
  const [trackerBuyDate, setTrackerBuyDate] = useState("");
  const [trackerComment, setTrackerComment] = useState("");
  const [trackerAddBusy, setTrackerAddBusy] = useState<Set<string>>(() => new Set());
  const [trackerSyms, setTrackerSyms] = useState<Set<string>>(() => new Set());
  const [trackerRefreshToken, setTrackerRefreshToken] = useState(0);
  const [trackerMsg, setTrackerMsg] = useState("");

  const [scanHits, setScanHits] = useState<ScanHitRow[]>(() => loadScanHitsFromStorage(SCAN_HITS_STORAGE_KEY).hits);
  const [weeklyScanHits, setWeeklyScanHits] = useState<ScanHitRow[]>(
    () => loadScanHitsFromStorage(WEEKLY_SCAN_HITS_STORAGE_KEY).hits,
  );
  const [scanHitsRestoreInfo, setScanHitsRestoreInfo] = useState<{ savedAt: number; count: number } | null>(
    () => {
      const { hits, savedAt } = loadScanHitsFromStorage(SCAN_HITS_STORAGE_KEY);
      if (hits.length > 0 && savedAt) return { savedAt, count: hits.length };
      return null;
    },
  );
  const [weeklyScanHitsRestoreInfo, setWeeklyScanHitsRestoreInfo] = useState<{
    savedAt: number;
    count: number;
  } | null>(() => {
    const { hits, savedAt } = loadScanHitsFromStorage(WEEKLY_SCAN_HITS_STORAGE_KEY);
    if (hits.length > 0 && savedAt) return { savedAt, count: hits.length };
    return null;
  });
  const runningTaskIntervalRef = useRef<ScanInterval | null>(null);
  const [dailyGrsPartialRows, setDailyGrsPartialRows] = useState<GrsPartialRow[]>([]);
  const [weeklyGrsPartialRows, setWeeklyGrsPartialRows] = useState<GrsPartialRow[]>([]);
  const scanHitSeq = useRef(0);
  const scanHitsRef = useRef(scanHits);
  const weeklyScanHitsRef = useRef(weeklyScanHits);
  const wlLoadGenRef = useRef(0);
  const dataFetchedAt = useRef({ portfolio: 0, portfolioSellScan: 0, watchlist: 0, chart: 0 });
  const portfolioRef = useRef<PortfolioRow[]>([]);
  const portfolioHeadScrollRef = useRef<HTMLDivElement>(null);
  const portfolioBodyHScrollRef = useRef<HTMLDivElement>(null);
  const portfolioFootScrollRef = useRef<HTMLDivElement>(null);
  const portfolioHScrollLock = useRef(false);
  const [portfolioHydrating, setPortfolioHydrating] = useState<Set<string>>(() => new Set());
  const [watchlistHydrating, setWatchlistHydrating] = useState<Set<string>>(() => new Set());
  const scanLockRef = useRef(false);
  const batchAbortRef = useRef(false);
  const activeScanRejectRef = useRef<((reason: Error) => void) | null>(null);
  const [dailyScanMeta, setDailyScanMeta] = useState<ScanLastMeta>(null);
  const [weeklyScanMeta, setWeeklyScanMeta] = useState<ScanLastMeta>(null);
  const [scanBatchSize, setScanBatchSize] = useState(80);
  const [greenSatUniverse, setGreenSatUniverse] = useState("ALL_US");
  const [batchProgress, setBatchProgress] = useState<{ current: number; total: number } | null>(null);
  const [universeStatsText, setUniverseStatsText] = useState("");
  const [warmupStatus, setWarmupStatus] = useState<WarmupStatus | null>(null);
  const [warmupConfig, setWarmupConfig] = useState<WarmupConfig | null>(null);
  const [warmupMsg, setWarmupMsg] = useState("");
  const [buyPzRows, setBuyPzRows] = useState<BatchPzRow[]>([]);
  const [buyPzLoading, setBuyPzLoading] = useState(false);
  const [recWlBatchBusy, setRecWlBatchBusy] = useState(false);
  const [wlAddBusy, setWlAddBusy] = useState<Set<string>>(() => new Set());
  const [scanHitFilter, setScanHitFilter] = useState<ScanHitFilter>("all");
  const [scanCacheStats, setScanCacheStats] = useState<ScanCacheStats | null>(null);
  const [scanParallel, setScanParallel] = useState<number | null>(null);
  const [wlNoteEditId, setWlNoteEditId] = useState<string | null>(null);
  const [wlNoteDraft, setWlNoteDraft] = useState("");
  const [pfNoteEditId, setPfNoteEditId] = useState<string | null>(null);
  const [pfNoteDraft, setPfNoteDraft] = useState("");
  const [wlSortField, setWlSortField] = useState<"" | WlColumnSortKey>("");
  const [wlSortDir, setWlSortDir] = useState<"asc" | "desc">("asc");
  const [wlDragId, setWlDragId] = useState<string | null>(null);
  const [pfAddBusy, setPfAddBusy] = useState<Set<string>>(() => new Set());
  const [activeScanInterval, setActiveScanInterval] = useState<ScanInterval | null>(null);
  const [activeScanBanner, setActiveScanBanner] = useState<ScanBannerContext | null>(null);
  const [scanSymbolProgress, setScanSymbolProgress] = useState<ScanSymbolProgress | null>(null);
  const deleteQueueRef = useRef<PendingDeleteItem[]>([]);
  const deletePumpRunningRef = useRef(false);

  const [csvSymbolPool, setCsvSymbolPool] = useState<string[]>([]);
  const [csvSymbolPoolImportedAt, setCsvSymbolPoolImportedAt] = useState<number | null>(null);
  const [csvPoolMsg, setCsvPoolMsg] = useState("");
  const csvPoolSaveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const csvPoolRevisionRef = useRef(0);
  const [showAdvancedScanJson, setShowAdvancedScanJson] = useState(false);
  const [pendingBatchJobs, setPendingBatchJobs] = useState<Record<ScanInterval, BatchScanJob | null>>(() => ({
    "1d": loadBatchScanJob("1d"),
    "1wk": loadBatchScanJob("1wk"),
  }));

  const saveCsvSymbolPoolToServer = useCallback(async (symbols: string[], importedAt?: number | null) => {
    const patch: Record<string, unknown> = { csvSymbolPool: symbols };
    if (importedAt != null && importedAt > 0) {
      patch.csvSymbolPoolImportedAt = importedAt;
    } else if (importedAt === null) {
      patch.csvSymbolPoolImportedAt = null;
    }
    try {
      const r = await fetch("/api/settings/", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ patch }),
      });
      if (!r.ok) return;
      const j = (await r.json()) as { prefs?: Record<string, unknown> };
      const savedAt = parseImportedAtPref(j.prefs?.csvSymbolPoolImportedAt);
      if (savedAt != null) setCsvSymbolPoolImportedAt(savedAt);
    } catch {
      /* ignore */
    }
  }, []);

  const persistCsvSymbolPoolDebounced = useCallback(
    (symbols: string[]) => {
      if (csvPoolSaveTimerRef.current) clearTimeout(csvPoolSaveTimerRef.current);
      csvPoolSaveTimerRef.current = setTimeout(() => {
        void saveCsvSymbolPoolToServer(symbols);
      }, 600);
    },
    [saveCsvSymbolPoolToServer],
  );

  const loadCsvSymbolPoolFromSettings = useCallback(async () => {
    const revAtStart = csvPoolRevisionRef.current;
    try {
      const r = await fetch("/api/settings/");
      if (!r.ok) return;
      const j = (await r.json()) as { prefs?: Record<string, unknown> };
      if (revAtStart !== csvPoolRevisionRef.current) return;
      const raw = j.prefs?.csvSymbolPool;
      if (!Array.isArray(raw)) return;
      const list = raw
        .map((s) => String(s).trim().toUpperCase())
        .filter((s) => /^[A-Z0-9][A-Z0-9.\-]{0,10}[A-Z0-9]$|^[A-Z0-9]$/.test(s));
      setCsvSymbolPool(list);
      setCsvSymbolPoolImportedAt(parseImportedAtPref(j.prefs?.csvSymbolPoolImportedAt));
    } catch {
      /* ignore */
    }
  }, []);

  const importSymbolsToCsvPool = useCallback(
    (incoming: string[], sourceLabel: string) => {
      csvPoolRevisionRef.current += 1;
      const ts = Date.now();
      const when = formatCsvPoolImportedAt(ts);
      setCsvSymbolPool((prev) => {
        const merged = mergeSymbolLists(prev, incoming);
        void saveCsvSymbolPoolToServer(merged, ts);
        setCsvPoolMsg(
          `已从${sourceLabel}导入 ${incoming.length} 只股票到 CSV 股票池（当前共 ${merged.length} 只）` +
            (when ? ` · 导入时间 ${when}` : ""),
        );
        return merged;
      });
      setCsvSymbolPoolImportedAt(ts);
    },
    [saveCsvSymbolPoolToServer],
  );

  const updateCsvSymbolPool = useCallback(
    (next: string[], importedAt?: number | null) => {
      if (importedAt != null && importedAt > 0) {
        csvPoolRevisionRef.current += 1;
        setCsvSymbolPool(next);
        setCsvSymbolPoolImportedAt(importedAt);
        void saveCsvSymbolPoolToServer(next, importedAt);
        return;
      }
      if (importedAt === null) {
        csvPoolRevisionRef.current += 1;
        setCsvSymbolPool(next);
        setCsvSymbolPoolImportedAt(null);
        void saveCsvSymbolPoolToServer(next, null);
        return;
      }
      setCsvSymbolPool(next);
      persistCsvSymbolPoolDebounced(next);
    },
    [persistCsvSymbolPoolDebounced, saveCsvSymbolPoolToServer],
  );

  const applyPrefsTheme = useCallback((prefs: Record<string, unknown> | undefined) => {
    const t = prefs?.uiTheme;
    if (t === "dark" || t === "light") setTheme(t);
  }, []);

  /** 扫描进度/错误日志（ capped，避免长任务撑爆 DOM） */
  const pushScanLog = useCallback((text: string) => {
    setLines((prev) => {
      const next = [...prev, { t: Date.now(), text }];
      return next.length > 150 ? next.slice(-150) : next;
    });
  }, []);

  const clearScanHitsForInterval = useCallback((iv: ScanInterval) => {
    if (iv === "1wk") {
      setWeeklyScanHits([]);
      setWeeklyScanHitsRestoreInfo(null);
      setWeeklyGrsPartialRows([]);
      try {
        localStorage.removeItem(WEEKLY_SCAN_HITS_STORAGE_KEY);
      } catch {
        /* ignore */
      }
    } else {
      setScanHits([]);
      setScanHitsRestoreInfo(null);
      setDailyGrsPartialRows([]);
      try {
        localStorage.removeItem(SCAN_HITS_STORAGE_KEY);
      } catch {
        /* ignore */
      }
    }
    scanHitSeq.current = 0;
  }, []);

  const reconcileStaleScanState = useCallback(() => {
    if (scanLockRef.current && !esRef.current) {
      scanLockRef.current = false;
      pushScanLog("检测到扫描锁残留，已自动解锁");
    }
    if (running && !scanLockRef.current && !esRef.current) {
      setRunning(false);
      setActiveScanInterval(null);
      setBatchProgress(null);
      setActiveScanBanner(null);
      setScanSymbolProgress(null);
      pushScanLog("检测到扫描状态残留，已自动重置");
    }
  }, [pushScanLog, running]);

  const syncPortfolioHorizontalScroll = useCallback((from: "head" | "body" | "foot") => {
    const head = portfolioHeadScrollRef.current;
    const body = portfolioBodyHScrollRef.current;
    const foot = portfolioFootScrollRef.current;
    if (!head || !body || portfolioHScrollLock.current) return;
    portfolioHScrollLock.current = true;
    const x =
      from === "head" ? head.scrollLeft : from === "foot" ? (foot?.scrollLeft ?? 0) : body.scrollLeft;
    if (head.scrollLeft !== x) head.scrollLeft = x;
    if (body.scrollLeft !== x) body.scrollLeft = x;
    if (foot && foot.scrollLeft !== x) foot.scrollLeft = x;
    portfolioHScrollLock.current = false;
  }, []);

  const hydratePortfolioSymbol = useCallback(async (sym: string) => {
    const up = sym.trim().toUpperCase();
    if (!up) return;
    setPortfolioHydrating((prev) => new Set(prev).add(up));
    try {
      const pr = await fetch("/api/portfolio/?enrich=true");
      if (pr.ok) {
        const pj = (await pr.json()) as { items?: PortfolioRow[] };
        const enriched = (pj.items ?? []).find((i) => i.symbol.toUpperCase() === up);
        if (enriched) {
          setPortfolio((prev) =>
            prev.map((p) => (p.symbol.toUpperCase() === up ? { ...p, ...enriched, symbol: up } : p)),
          );
        }
      }
      const sr = await fetch("/api/sell_scan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbols: [up] }),
      });
      const rawS = await sr.text();
      if (sr.ok) {
        let sj: { results?: SellScanResultRow[] } = {};
        try {
          sj = JSON.parse(rawS) as typeof sj;
        } catch {
          /* ignore */
        }
        const hit = sj.results?.find((x) => x.symbol.toUpperCase() === up);
        if (hit) {
          setPortfolio((prev) => {
            const next = prev.map((p) => (p.symbol.toUpperCase() === up ? mergePortfolioScanFields(p, hit) : p));
            portfolioRef.current = next;
            return next;
          });
          dataFetchedAt.current.portfolioSellScan = Date.now();
        }
      } else if (!sr.ok) {
        setMsg((m) => (m ? `${m}; ` : "") + `sell_scan ${sr.status}: ${rawS}`);
      }
    } catch (e) {
      setMsg(String(e));
    } finally {
      setPortfolioHydrating((prev) => {
        const next = new Set(prev);
        next.delete(up);
        return next;
      });
    }
  }, []);

  const hydrateWatchlistSymbol = useCallback(async (sym: string, opts?: { quotesOnly?: boolean }) => {
    const up = sym.trim().toUpperCase();
    if (!up) return;
    setWatchlistHydrating((prev) => new Set(prev).add(up));
    try {
      if (!opts?.quotesOnly) {
        const wr = await fetch("/api/watchlist/?enrich=true");
        if (wr.ok) {
          const wj = (await wr.json()) as { items?: WatchlistRow[] };
          const enriched = (wj.items ?? []).find((i) => i.symbol.toUpperCase() === up);
          if (enriched) {
            setWl((prev) =>
              prev.map((w) =>
                w.symbol.toUpperCase() === up
                  ? mergeWatchlistRow(w, enriched as WatchlistRow & { chart_tags?: string[] })
                  : w,
              ),
            );
          }
        }
      }
      const br = await fetch("/api/watchlist/buy_scan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbols: [up], refresh: true }),
      });
      const rawB = await br.text();
      if (br.ok) {
        let bj: { results?: BuyScanResultRow[] } = {};
        try {
          bj = JSON.parse(rawB) as typeof bj;
        } catch {
          /* ignore */
        }
        const hit = bj.results?.find((x) => x.symbol.toUpperCase() === up);
        if (hit) {
          setWl((prev) =>
            prev.map((w) => (w.symbol.toUpperCase() === up ? mergeWatchlistScanFields(w, hit) : w)),
          );
        }
      } else {
        setMsg((m) => (m ? `${m}; ` : "") + `buy_scan ${br.status}: ${rawB}`);
      }
    } catch (e) {
      setMsg(String(e));
    } finally {
      setWatchlistHydrating((prev) => {
        const next = new Set(prev);
        next.delete(up);
        return next;
      });
    }
  }, []);

  const loadPortfolio = useCallback(async (force = false) => {
    const quotesStale =
      force || Date.now() - dataFetchedAt.current.portfolio >= DATA_REFRESH_MS;
    const scanStale =
      force || Date.now() - dataFetchedAt.current.portfolioSellScan >= PORTFOLIO_SELL_SCAN_REFRESH_MS;
    if (!quotesStale && !scanStale) return;

    setMsg("");
    let rows: PortfolioRow[] = portfolioRef.current;

    if (quotesStale) {
      setPortfolioLoading(true);
      setSellScanAt(null);
      try {
        const pr = await fetch("/api/portfolio/?enrich=true");
        const rawP = await pr.text();
        if (!pr.ok) {
          setMsg(rawP);
          if (!scanStale) return;
        } else {
        const pj = JSON.parse(rawP) as { items: PortfolioRow[] };
        rows = [...(pj.items || [])];
        setPortfolio(rows);
        portfolioRef.current = rows;
        dataFetchedAt.current.portfolio = Date.now();
        }
      } catch (e) {
        setMsg(String(e));
        if (rows.length > 0) setPortfolio(rows);
      } finally {
        setPortfolioLoading(false);
      }
    }

    if (!scanStale) {
      return;
    }

    setSellScanLoading(true);
    try {
      const sr = await fetch("/api/sell_scan", { method: "POST" });
      const rawS = await sr.text();
      let sj: {
        run_at?: string;
        results?: Array<{
          symbol: string;
          ok: boolean;
          error?: string;
          urgency_score?: number;
          signals?: SellSig[];
  triSellHit?: boolean;
  sellHit?: boolean;
  clearHit?: boolean;
  backtestSellHit?: boolean;
  backtestSellHits?: string[];
  backtestSellHitsZh?: string[];
  midRedDetachUpperHit?: boolean;
  midRedDetachConsecutiveDays?: number;
  jueceCrossLabels?: string[];
          scores?: { trend?: string; satSignal?: string; juece?: number | null };
          canBuy?: boolean;
          buyLabelZh?: string;
          triBuyHit?: boolean;
          buyHit?: boolean;
          addHit?: boolean;
          p?: number | null;
          buyLo?: number | null;
          buyHi?: number | null;
          lastClose?: number | null;
          patternSummaryZh?: string | null;
          sellLo?: number | null;
          sellHi?: number | null;
          buyIdealLo?: number | null;
          buyIdealHi?: number | null;
          buyAcceptLo?: number | null;
          buyAcceptHi?: number | null;
          buyAbandonAbove?: number | null;
          buyPositionZh?: string | null;
          sellIdealLo?: number | null;
          sellIdealHi?: number | null;
          sellAcceptLo?: number | null;
          sellAcceptHi?: number | null;
          sellAbandonBelow?: number | null;
          sellPositionZh?: string | null;
          buyReasonZh?: string | null;
          valueNoteZh?: string | null;
        }>;
        sellSignalToggleMeta?: {
          allSignalsExplicitlyOff?: boolean;
          hintZh?: string | null;
        };
      } = {};
      try {
        sj = JSON.parse(rawS) as typeof sj;
      } catch {
        /* ignore */
      }
      if (sr.ok && sj.results) {
        setSellScanAt(sj.run_at ?? null);
        const bySym = new Map(sj.results.map((x) => [x.symbol.toUpperCase(), x]));
        rows = rows.map((it) => {
          const s = bySym.get(it.symbol.toUpperCase());
          if (!s) return it;
          return mergePortfolioScanFields(it, s);
        });
        const meta = sj.sellSignalToggleMeta;
        if (meta?.allSignalsExplicitlyOff && meta.hintZh) {
          setMsg((m) => (m ? `${m} ` : "") + meta.hintZh);
        } else {
          const holds = rows.length;
          const nOk = sj.results.filter((x) => x.ok).length;
          if (holds > 0 && nOk === 0 && sj.results.length > 0) {
            setMsg(
              (m) =>
                (m ? `${m} ` : "") +
                "卖出扫描未能成功计算任何持仓（多为 OHLCV 拉取失败）；请查看「卖出信号」列红色说明，或检查 /api/debug/proxy 与网络。",
            );
          }
        }
      } else if (!sr.ok) {
        setMsg((m) => (m ? `${m}; ` : "") + `sell_scan ${sr.status}: ${rawS}`);
      }

      const sorted = sortPortfolioRows(rows);
      setPortfolio(sorted);
      portfolioRef.current = sorted;
      dataFetchedAt.current.portfolioSellScan = Date.now();
    } catch (e) {
      setMsg(String(e));
    } finally {
      setSellScanLoading(false);
    }
  }, []);

  const loadWatchlist = useCallback(async (force = false) => {
    if (!force && Date.now() - dataFetchedAt.current.watchlist < DATA_REFRESH_MS) return;
    const gen = ++wlLoadGenRef.current;
    const stale = () => wlLoadGenRef.current !== gen;
    setWlLoading(true);
    setBuyScanAt(null);
    let rows: WatchlistRow[] = [];
    try {
      const r = await fetch("/api/watchlist/?enrich=true");
      const raw = await r.text();
      if (stale()) return;
      if (!r.ok) {
        setMsg(raw);
        return;
      }
      const j = JSON.parse(raw) as { items: Array<WatchlistRow & { chart_tags?: string[] }> };
      rows = (j.items || []).map(normalizeWatchlistRow);
      if (stale()) return;
      setWl(rows);
      dataFetchedAt.current.watchlist = Date.now();
    } catch (e) {
      if (stale()) return;
      setMsg(String(e));
      setWl(rows.length > 0 ? rows : []);
    } finally {
      if (!stale()) setWlLoading(false);
    }

    if (stale()) return;
    setBuyScanLoading(true);
    try {
      const br = await fetch("/api/watchlist/buy_scan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh: force }),
      });
      const rawB = await br.text();
      if (stale()) return;
      let bj: {
        run_at?: string;
        results?: Array<{
          symbol: string;
          ok: boolean;
          error?: string;
          canBuy?: boolean;
          buyLabelZh?: string;
          triBuyHit?: boolean;
          buyHit?: boolean;
          addHit?: boolean;
          triSellHit?: boolean;
          p?: number | null;
          lastClose?: number | null;
          buyLo?: number | null;
          buyHi?: number | null;
          jueceCrossLabels?: string[];
          trend?: string;
          satSignal?: string;
          patternSummaryZh?: string | null;
          sellLo?: number | null;
          sellHi?: number | null;
          buyIdealLo?: number | null;
          buyIdealHi?: number | null;
          buyAcceptLo?: number | null;
          buyAcceptHi?: number | null;
          buyAbandonAbove?: number | null;
          buyPositionZh?: string | null;
          sellIdealLo?: number | null;
          sellIdealHi?: number | null;
          sellAcceptLo?: number | null;
          sellAcceptHi?: number | null;
          sellAbandonBelow?: number | null;
          sellPositionZh?: string | null;
          buyReasonZh?: string | null;
          valueNoteZh?: string | null;
        }>;
      } = {};
      try {
        bj = JSON.parse(rawB) as typeof bj;
      } catch {
        /* ignore */
      }
      if (br.ok && bj.results) {
        setBuyScanAt(bj.run_at ?? null);
        const bySym = new Map(bj.results.map((x) => [x.symbol.toUpperCase(), x]));
        rows = rows.map((it) => {
          const s = bySym.get(it.symbol.toUpperCase());
          if (!s) return it;
          return {
            ...it,
            canBuy: s.ok ? Boolean(s.canBuy) : false,
            buyLabelZh: s.ok ? s.buyLabelZh : "—",
            buyScanError: s.ok ? undefined : formatBuyScanError(s.error),
            triBuyHit: s.ok ? Boolean(s.triBuyHit) : false,
            buyHit: s.ok ? Boolean(s.buyHit) : false,
            addHit: s.ok ? Boolean(s.addHit) : false,
            triSellHit: s.ok ? Boolean(s.triSellHit) : false,
            p: s.ok ? (s.p ?? null) : null,
            lastClose: s.ok ? (s.lastClose ?? null) : null,
            buyLo: s.ok ? (s.buyLo ?? null) : null,
            buyHi: s.ok ? (s.buyHi ?? null) : null,
            jueceCrossLabels: s.ok ? s.jueceCrossLabels ?? [] : [],
            trend: s.ok ? s.trend : undefined,
            satSignal: s.ok ? s.satSignal : undefined,
            supportNoteZh: s.ok ? (s.supportNoteZh ?? null) : null,
            zoneSummaryZh: s.ok ? (s.zoneSummaryZh ?? null) : null,
            buyReasonZh: s.ok ? (s.buyReasonZh ?? null) : null,
            valueNoteZh: s.ok ? (s.valueNoteZh ?? null) : null,
            chartTagsZh: s.ok ? (s.chartTagsZh ?? []) : it.chartTagsZh,
            descendingStructure: s.ok ? Boolean(s.descendingStructure) : it.descendingStructure,
            ascendingStructure: s.ok ? Boolean(s.ascendingStructure) : it.ascendingStructure,
            bounceUnconfirmed: s.ok ? Boolean(s.bounceUnconfirmed) : it.bounceUnconfirmed,
            bounceConfirmed: s.ok ? Boolean(s.bounceConfirmed) : it.bounceConfirmed,
            pullbackUnconfirmed: s.ok ? Boolean(s.pullbackUnconfirmed) : it.pullbackUnconfirmed,
            ascendingExhaustion: s.ok ? Boolean(s.ascendingExhaustion) : it.ascendingExhaustion,
          };
        });
        rows.sort((a, b) => {
          const oa = a.sort_order ?? 0;
          const ob = b.sort_order ?? 0;
          if (oa !== ob) return oa - ob;
          return a.symbol.localeCompare(b.symbol);
        });
      } else if (!br.ok) {
        setMsg((m) => (m ? `${m}; ` : "") + `buy_scan ${br.status}: ${rawB}`);
      }
      if (stale()) return;
      setWl(rows);
    } catch (e) {
      if (!stale()) setMsg(String(e));
    } finally {
      if (!stale()) setBuyScanLoading(false);
    }
  }, []);

  const loadSettings = useCallback(async () => {
    setSettingsMsg("");
    const [r, cr] = await Promise.all([fetch("/api/settings/"), fetch("/api/sell_scan/catalog")]);
    if (!r.ok) {
      setSettingsMsg(await r.text());
      return;
    }
    const j = (await r.json()) as { prefs?: Record<string, unknown> };
    const prefs = j.prefs ?? {};
    setSettingsText(JSON.stringify(prefs, null, 2));
    applyPrefsTheme(prefs);

    let catalog: SellCatalogItem[] = [];
    if (cr.ok) {
      const cj = (await cr.json()) as { items?: SellCatalogItem[] };
      catalog = Array.isArray(cj.items) ? cj.items : [];
    }
    setSellCatalog(catalog);
    const rawSt = prefs["sellSignalToggles"];
    const toggles: Record<string, boolean> = {};
    for (const it of catalog) {
      let on = true;
      if (rawSt && typeof rawSt === "object" && !Array.isArray(rawSt) && it.id in (rawSt as Record<string, unknown>)) {
        on = Boolean((rawSt as Record<string, unknown>)[it.id]);
      }
      toggles[it.id] = on;
    }
    setSellToggles(toggles);
  }, [applyPrefsTheme]);

  /** 并发/乱序 `loadChart` 时丢弃过期响应，避免「先出 K 线一瞬再被旧请求清空」整页空白（与几天前同类 race 同源）。 */
  const chartLoadGenRef = useRef(0);

  const loadChart = useCallback(async (symOverride?: string, force = false) => {
    if (!force && Date.now() - dataFetchedAt.current.chart < DATA_REFRESH_MS) return;
    const gen = ++chartLoadGenRef.current;
    const stale = () => chartLoadGenRef.current !== gen;

    setChartErr("");
    setChartIndErr("");
    setChartEarnings(null);
    setChartEarningsHttpError("");
    const sym = (symOverride ?? chartSym).trim().toUpperCase();
    setChartEarningsLoading(Boolean(sym));
    if (!sym) {
      if (stale()) return;
      setChartEarningsLoading(false);
      setChartCandles([]);
      setChartDividendDates([]);
      setChartDecisionSeries([]);
      setChartDecisionRefLines(null);
      setChartJueceFormula("(36 + P) * 1.36");
      setChartMidSeries([]);
      setChartSatSeries([]);
      setChartPriceZones(null);
      return;
    }
    const enc = encodeURIComponent(sym);
    const rangeQ = encodeURIComponent(chartRange.trim() || "6mo");
    const intvQ = encodeURIComponent(chartInterval.trim() || "1d");
    const refreshQ = force ? "&refresh=1" : "";
    const [rData, rInd, rDiv] = await Promise.all([
      fetch(`/api/stock/${enc}/data?interval=${intvQ}&range=${rangeQ}${refreshQ}`),
      fetch(`/api/stock/${enc}/indicators?interval=${intvQ}&range=${rangeQ}${refreshQ}`),
      fetch(`/api/stock/${enc}/dividends`),
    ]);
    if (stale()) return;

    if (!rData.ok) {
      const errText = await rData.text();
      if (stale()) return;
      setChartErr(errText);
      setChartCandles([]);
      setChartDividendDates([]);
      setChartDecisionSeries([]);
      setChartDecisionRefLines(null);
      setChartJueceFormula("(36 + P) * 1.36");
      setChartMidSeries([]);
      setChartSatSeries([]);
      setChartPriceZones(null);
      setChartEarningsLoading(false);
      return;
    }
    const j = (await rData.json()) as {
      candles: Array<{ time?: string | number; open: number; high: number; low: number; close: number; volume?: number }>;
    };
    if (stale()) return;
    const list: Candle[] = (j.candles || [])
      .map((c) => ({
        time: c.time != null && typeof c.time === "number" ? c.time : String(c.time ?? ""),
        open: Number(c.open),
        high: Number(c.high),
        low: Number(c.low),
        close: Number(c.close),
        volume: c.volume != null && !Number.isNaN(Number(c.volume)) ? Number(c.volume) : undefined,
      }))
      .filter((c) => c.time);
    setChartCandles(list);

    if (rDiv.ok) {
      try {
        let dj = (await rDiv.json()) as { dividends?: Array<{ date?: string }> };
        let divDates = (dj.dividends ?? [])
          .map((d) => String(d.date ?? "").slice(0, 10))
          .filter((d) => d.length === 10);
        if (!divDates.length) {
          const rDivRetry = await fetch(`/api/stock/${enc}/dividends?refresh=1`);
          if (rDivRetry.ok) {
            dj = (await rDivRetry.json()) as { dividends?: Array<{ date?: string }> };
            divDates = (dj.dividends ?? [])
              .map((d) => String(d.date ?? "").slice(0, 10))
              .filter((d) => d.length === 10);
          }
        }
        if (!stale()) setChartDividendDates(divDates);
      } catch {
        if (!stale()) setChartDividendDates([]);
      }
    } else if (!stale()) {
      setChartDividendDates([]);
    }

    if (!rInd.ok) {
      const indErr = await rInd.text();
      if (stale()) return;
      setChartIndErr(indErr);
      setChartDecisionSeries([]);
      setChartDecisionRefLines(null);
      setChartJueceFormula("(36 + P) * 1.36");
      setChartMidSeries([]);
      setChartSatSeries([]);
      setChartPriceZones(null);
      setChartEarningsLoading(false);
      return;
    }
    const ij = (await rInd.json()) as {
      decisionCurve?: {
        meta?: { referenceLines?: DecisionCurveRefLines; jueceFormula?: string };
        series?: DecisionCurvePoint[];
      };
      midDirection?: { series?: MidDirectionApiPoint[] };
      saturation?: { series?: SaturationApiPoint[] };
      priceZones?: { flat?: ChartPriceZonesFlat; daily?: { zoneSummaryZh?: string } };
    };
    if (stale()) return;
    const pzFlat = ij.priceZones?.flat;
    if (pzFlat) {
      setChartPriceZones(pzFlat);
    } else {
      setChartPriceZones(
        ij.priceZones?.daily?.zoneSummaryZh ? { zoneSummaryZh: ij.priceZones.daily.zoneSummaryZh } : null,
      );
    }
    const mid = ij.midDirection?.series;
    setChartMidSeries(Array.isArray(mid) ? mid : []);
    const sat = ij.saturation?.series;
    setChartSatSeries(Array.isArray(sat) ? sat : []);

    const dc = ij.decisionCurve;
    setChartDecisionSeries(Array.isArray(dc?.series) ? dc!.series! : []);
    setChartDecisionRefLines(dc?.meta?.referenceLines ?? null);
    const jf = dc?.meta?.jueceFormula;
    setChartJueceFormula(typeof jf === "string" && jf.trim() ? jf.trim() : "(36 + P) * 1.36");

    const dcSeries = Array.isArray(dc?.series) ? dc!.series! : [];
    const lastDc = dcSeries.length > 0 ? dcSeries[dcSeries.length - 1] : null;
    const midArr = Array.isArray(mid) ? mid : [];
    const lastMidRow = midArr.length > 0 ? midArr[midArr.length - 1] : null;
    const earnQs = new URLSearchParams();
    const tr = lastMidRow?.trend;
    if (tr) earnQs.set("trend", String(tr));
    const jv = lastDc?.juece;
    if (jv != null && !Number.isNaN(Number(jv))) earnQs.set("juece", String(jv));
    const earnBase = earnQs.toString() ? `/api/earnings/${enc}?${earnQs}` : `/api/earnings/${enc}`;
    try {
      let rEarn = await fetch(earnBase);
      if (!rEarn.ok) rEarn = await fetch(`${earnBase}${earnBase.includes("?") ? "&" : "?"}refresh=1`);
      if (stale()) return;
      if (rEarn.ok) {
        const ej = (await rEarn.json()) as ChartEarningsSummary;
        if (!stale()) {
          setChartEarnings(ej);
          setChartEarningsHttpError("");
        }
      } else if (!stale()) {
        setChartEarnings(null);
        setChartEarningsHttpError((await rEarn.text()) || `HTTP ${rEarn.status}`);
      }
    } catch (e) {
      if (!stale()) {
        setChartEarnings(null);
        setChartEarningsHttpError(String(e));
      }
    }
    if (!stale()) setChartEarningsLoading(false);

    const loadFundamentals = async (refresh = false) => {
      const q = refresh ? "?refresh=1" : "";
      const r = await fetch(`/api/stock/${enc}/fundamentals${q}`);
      if (!r.ok) return null;
      return (await r.json()) as { pe?: number; pb?: number; valueNoteZh?: string };
    };
    void loadFundamentals(false)
      .then(async (fund) => {
        if ((!fund || (fund.pe == null && fund.pb == null && !fund.valueNoteZh)) && !stale()) {
          fund = await loadFundamentals(true);
        }
        if (stale() || !fund) return;
        setChartPriceZones((prev) => ({
          ...(prev ?? pzFlat ?? {}),
          ...(fund.pe != null ? { pe: fund.pe } : {}),
          ...(fund.pb != null ? { pb: fund.pb } : {}),
          ...(fund.valueNoteZh ? { valueNoteZh: fund.valueNoteZh } : {}),
        }));
      })
      .catch(() => {});

    dataFetchedAt.current.chart = Date.now();
  }, [chartSym, chartRange, chartInterval]);

  /** 避免把 `loadChart` 放进「进 K 线 tab / 改 range·interval」的 effect 依赖：`loadChart` 随 `chartSym` 变引用会反复 teardown 拉数，易与 StrictMode 叠加出现「闪一下再白屏」。 */
  const loadChartRef = useRef(loadChart);
  loadChartRef.current = loadChart;

  const gotoStockChart = useCallback(
    (symbol: string) => {
      const u = sanitizeSymbolInput(symbol);
      if (!u) return;
      const alreadyOnChart = tab === "chart";
      setChartSym(u);
      setTab("chart");
      // 从其它 tab 切到 K 线时由 useEffect 触发一次 loadChart，避免与这里双发请求导致乱序覆盖（闪一下再空白）
      if (alreadyOnChart) void loadChart(u, true);
    },
    [loadChart, tab],
  );

  const hitsOnScanPage = tab === "weeklyScan" ? weeklyScanHits : scanHits;
  const hitsRestoreInfoOnPage = tab === "weeklyScan" ? weeklyScanHitsRestoreInfo : scanHitsRestoreInfo;
  const scanIntervalOnPage: ScanInterval = tab === "weeklyScan" ? "1wk" : "1d";
  const lastScanMetaOnPage = tab === "weeklyScan" ? weeklyScanMeta : dailyScanMeta;
  const grsPartialRowsOnPage = tab === "weeklyScan" ? weeklyGrsPartialRows : dailyGrsPartialRows;
  const pendingBatchJobOnPage = pendingBatchJobs[scanIntervalOnPage];
  const runningOnPage = running && activeScanInterval === scanIntervalOnPage;
  const batchProgressOnPage = runningOnPage ? batchProgress : null;

  const scanBannerMainLine = useMemo(() => {
    if (activeScanBanner) {
      return formatBannerMainLine(activeScanBanner, batchProgress, scanSymbolProgress);
    }
    if (running) {
      return `${intervalScanLabel(activeScanInterval === "1wk" ? "1wk" : "1d")} · 扫描中`;
    }
    return "";
  }, [activeScanBanner, activeScanInterval, batchProgress, running, scanSymbolProgress]);

  const scanBannerSubLine = useMemo(
    () => formatBannerSubLine(scanCacheStats, scanParallel),
    [scanCacheStats, scanParallel],
  );

  const intervalForTab = useCallback(
    (): ScanInterval => (tab === "weeklyScan" ? "1wk" : "1d"),
    [tab],
  );

  const greenToRedSatHits = useMemo(
    () =>
      hitsOnScanPage.filter(
        (h) => h.scanMode === "green_to_red_sat" || h.scanMode === "green_to_red_sat_strict",
      ),
    [hitsOnScanPage],
  );

  const midGreenDetachHits = useMemo(
    () => hitsOnScanPage.filter((h) => h.scanMode === "mid_green_detach"),
    [hitsOnScanPage],
  );

  const midRedDetachHits = useMemo(
    () => hitsOnScanPage.filter((h) => h.scanMode === "mid_red_detach"),
    [hitsOnScanPage],
  );

  const grsGreenToRedList = useMemo(
    () =>
      grsPartialRowsOnPage
        .filter((r) => r.greenToRed)
        .sort((a, b) => a.symbol.localeCompare(b.symbol)),
    [grsPartialRowsOnPage],
  );
  const grsSatHotList = useMemo(
    () => grsPartialRowsOnPage.filter((r) => r.satHot).sort((a, b) => a.symbol.localeCompare(b.symbol)),
    [grsPartialRowsOnPage],
  );
  const grsSatAppearedList = useMemo(
    () => grsPartialRowsOnPage.filter((r) => r.satAppeared).sort((a, b) => a.symbol.localeCompare(b.symbol)),
    [grsPartialRowsOnPage],
  );

  const recommendedBuys = useMemo(() => {
    const seen = new Set<string>();
    const hits = hitsOnScanPage.filter((h) => {
      if (!(h.triBuyHit && (h.scanMode === "default" || !h.scanMode))) return false;
      const up = h.symbol.toUpperCase();
      if (seen.has(up)) return false;
      seen.add(up);
      return true;
    });
    return [...hits]
      .sort((a, b) => {
        const pa = a.p ?? -9999;
        const pb = b.p ?? -9999;
        if (pb !== pa) return pb - pa;
        return a.symbol.localeCompare(b.symbol);
      });
  }, [hitsOnScanPage]);

  const buyPzBySym = useMemo(() => {
    const m: Record<string, BatchPzRow> = {};
    for (const r of buyPzRows) m[r.symbol.toUpperCase()] = r;
    return m;
  }, [buyPzRows]);

  const watchlistSyms = useMemo(() => new Set(wl.map((w) => w.symbol.toUpperCase())), [wl]);

  const filteredScanHits = useMemo(
    () => filterScanHits(hitsOnScanPage, scanHitFilter),
    [hitsOnScanPage, scanHitFilter],
  );

  const wlDisplay = useMemo(() => {
    let rows = wl;
    if (wlSortField) {
      const mul = wlSortDir === "asc" ? 1 : -1;
      return [...rows].sort((a, b) => {
        if (wlSortField === "symbol") return mul * a.symbol.localeCompare(b.symbol);
        if (wlSortField === "created_at") return mul * (a.created_at ?? "").localeCompare(b.created_at ?? "");
        if (wlSortField === "canBuy") return mul * (Number(a.canBuy) - Number(b.canBuy));
        if (wlSortField === "chartTags") {
          const ta = (a.chartTagsZh ?? []).join(",");
          const tb = (b.chartTagsZh ?? []).join(",");
          return mul * ta.localeCompare(tb);
        }
        if (wlSortField === "buyRef") {
          const la = a.buyLo ?? a.buyHi ?? Number.NEGATIVE_INFINITY;
          const lb = b.buyLo ?? b.buyHi ?? Number.NEGATIVE_INFINITY;
          return mul * (la - lb);
        }
        if (wlSortField === "tags") {
          const ta = (a.tags ?? []).join(",");
          const tb = (b.tags ?? []).join(",");
          return mul * ta.localeCompare(tb);
        }
        if (wlSortField === "note") return mul * (a.note ?? "").localeCompare(b.note ?? "");
        if (wlSortField === "p") return mul * ((a.p ?? -9999) - (b.p ?? -9999));
        if (wlSortField === "last") {
          const la = a.last ?? a.lastClose ?? Number.NEGATIVE_INFINITY;
          const lb = b.last ?? b.lastClose ?? Number.NEGATIVE_INFINITY;
          return mul * (la - lb);
        }
        return 0;
      });
    }
    return [...rows].sort((a, b) => {
      const oa = a.sort_order ?? 0;
      const ob = b.sort_order ?? 0;
      if (oa !== ob) return oa - ob;
      return a.symbol.localeCompare(b.symbol);
    });
  }, [wl, wlSortField, wlSortDir]);

  const recommendedWatchlistNote = useCallback((h: ScanHitRow) => {
    const p = h.p != null ? ` · P=${h.p}` : "";
    return `系统推荐·三指标买${p}`;
  }, []);

  const addWlSymbol = useCallback(
    async (
      symbol: string,
      opts?: {
        note?: string;
        tags?: string[];
        chart_tags?: string[];
        quiet?: boolean;
        trustScanCache?: boolean;
      },
    ): Promise<{ ok: true; created: boolean } | { ok: false; reason: string }> => {
      const sym = sanitizeSymbolInput(symbol);
      if (!sym) return { ok: false, reason: "empty symbol" };
      setWlAddBusy((prev) => new Set(prev).add(sym));
      try {
        const r = await fetch("/api/watchlist/", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            symbol: sym,
            trust_scan_cache: Boolean(opts?.trustScanCache),
            ...(opts?.tags && opts.tags.length > 0 ? { tags: opts.tags } : {}),
            ...(opts?.note != null ? { note: opts.note } : {}),
            ...(opts?.chart_tags && opts.chart_tags.length > 0 ? { chart_tags: opts.chart_tags } : {}),
          }),
        });
        if (r.ok) {
          const row = normalizeWatchlistRow((await r.json()) as WatchlistRow & { chart_tags?: string[] });
          let mergedRow = { ...row, symbol: sym };
          const needsPatch =
            opts?.note != null ||
            (opts?.tags && opts.tags.length > 0) ||
            (opts?.chart_tags && opts.chart_tags.length > 0);
          if (needsPatch) {
            const pr = await fetch(`/api/watchlist/${row.id}`, {
              method: "PATCH",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                ...(opts.tags ? { tags: opts.tags } : {}),
                ...(opts.note != null ? { note: opts.note } : {}),
                ...(opts.chart_tags && opts.chart_tags.length > 0 ? { chart_tags: opts.chart_tags } : {}),
              }),
            });
            if (pr.ok) {
              mergedRow = normalizeWatchlistRow({
                ...((await pr.json()) as WatchlistRow & { chart_tags?: string[] }),
                symbol: sym,
              });
            } else {
              mergedRow = {
                ...mergedRow,
                ...(opts.tags ? { tags: opts.tags } : {}),
                ...(opts.note != null ? { note: opts.note } : {}),
                ...(opts.chart_tags && opts.chart_tags.length > 0
                  ? { chartTagsZh: opts.chart_tags }
                  : {}),
              };
            }
          }
          setWl((prev) => {
            const idx = prev.findIndex((w) => w.symbol.toUpperCase() === sym);
            if (idx >= 0) {
              const next = [...prev];
              next[idx] = { ...next[idx], ...mergedRow, symbol: sym, sort_order: mergedRow.sort_order ?? 0 };
              return next;
            }
            return [{ ...mergedRow, symbol: sym, sort_order: 0 }, ...prev.map((w, i) => ({ ...w, sort_order: i + 1 }))];
          });
          dataFetchedAt.current.watchlist = Date.now();
          wlLoadGenRef.current += 1;
          void hydrateWatchlistSymbol(sym, { quotesOnly: Boolean(opts?.trustScanCache) });
          if (!opts?.quiet) setMsg("");
          return { ok: true, created: true };
        }
        const t = await r.text();
        if (r.status === 400 && t.includes("already in watchlist")) {
          const listRes = await fetch("/api/watchlist/");
          if (listRes.ok) {
            const data = (await listRes.json()) as { items?: WatchlistRow[] };
            const existing = (data.items ?? []).find((w) => w.symbol.toUpperCase() === sym);
            if (existing?.id) {
              let merged = { ...existing };
              const needsPatch =
                opts?.note != null ||
                (opts?.tags && opts.tags.length > 0) ||
                (opts?.chart_tags && opts.chart_tags.length > 0);
              if (needsPatch) {
                const pr = await fetch(`/api/watchlist/${existing.id}`, {
                  method: "PATCH",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({
                    ...(opts.tags ? { tags: opts.tags } : {}),
                    ...(opts.note != null ? { note: opts.note } : {}),
                    ...(opts.chart_tags && opts.chart_tags.length > 0 ? { chart_tags: opts.chart_tags } : {}),
                  }),
                });
                if (pr.ok) {
                  merged = normalizeWatchlistRow({
                    ...((await pr.json()) as WatchlistRow & { chart_tags?: string[] }),
                    symbol: sym,
                  });
                } else {
                  merged = {
                    ...merged,
                    ...(opts.tags ? { tags: opts.tags } : {}),
                    ...(opts.note != null ? { note: opts.note } : {}),
                    ...(opts.chart_tags && opts.chart_tags.length > 0
                      ? { chartTagsZh: opts.chart_tags }
                      : {}),
                  };
                }
              }
              setWl((prev) => {
                const idx = prev.findIndex((w) => w.symbol.toUpperCase() === sym);
                if (idx >= 0) {
                  const next = [...prev];
                  next[idx] = { ...next[idx], ...merged, symbol: sym };
                  return next;
                }
                return [...prev, merged];
              });
              dataFetchedAt.current.watchlist = Date.now();
              wlLoadGenRef.current += 1;
            }
          }
          return { ok: true, created: false };
        }
        const errMsg = parseApiErrorText(t);
        if (!opts?.quiet) setMsg(errMsg);
        return { ok: false, reason: errMsg };
      } finally {
        setWlAddBusy((prev) => {
          const next = new Set(prev);
          next.delete(sym);
          return next;
        });
      }
    },
    [hydrateWatchlistSymbol],
  );

  const addRecommendedToWatchlist = useCallback(
    async (h: ScanHitRow) => {
      const res = await addWlSymbol(h.symbol, {
        note: recommendedWatchlistNote(h),
        tags: watchlistScanSourceTags(h, scanIntervalOnPage),
        chart_tags: scanHitChartTags(h),
        trustScanCache: true,
      });
      if (res.ok && res.created) pushScanLog(`[自选] 已添加 ${h.symbol}`);
      else if (res.ok && !res.created) pushScanLog(`[自选] ${h.symbol} 已在自选中`);
      else if (!res.ok) pushScanLog(`[自选] ${h.symbol} 添加失败：${res.reason}`);
    },
    [addWlSymbol, pushScanLog, recommendedWatchlistNote, scanIntervalOnPage],
  );

  const addAllRecommendedToWatchlist = useCallback(async () => {
    if (!recommendedBuys.length) return;
    setRecWlBatchBusy(true);
    try {
      let added = 0;
      let skipped = 0;
      let failed = 0;
      for (const h of recommendedBuys) {
        const res = await addWlSymbol(h.symbol, {
          note: recommendedWatchlistNote(h),
          tags: watchlistScanSourceTags(h, scanIntervalOnPage),
          chart_tags: scanHitChartTags(h),
          quiet: true,
          trustScanCache: true,
        });
        if (res.ok && res.created) added += 1;
        else if (res.ok && !res.created) skipped += 1;
        else failed += 1;
      }
      pushScanLog(`[自选] 批量完成：新增 ${added}，已存在 ${skipped}${failed ? `，失败 ${failed}` : ""}`);
    } finally {
      setRecWlBatchBusy(false);
    }
  }, [addWlSymbol, pushScanLog, recommendedBuys, recommendedWatchlistNote, scanIntervalOnPage]);

  const addGrsToWatchlist = useCallback(
    async (symbol: string) => {
      const tag = scanIntervalOnPage === "1wk" ? "周线专项扫描" : "日线专项扫描";
      const res = await addWlSymbol(symbol, {
        note: "专项扫描·绿转红+饱和",
        tags: [tag],
        trustScanCache: true,
      });
      if (res.ok && res.created) pushScanLog(`[自选] 已添加 ${symbol}（专项扫描）`);
      else if (res.ok && !res.created) pushScanLog(`[自选] ${symbol} 已在自选中，已更新标签为专项扫描`);
      else if (!res.ok) pushScanLog(`[自选] ${symbol} 添加失败：${res.reason}`);
    },
    [addWlSymbol, pushScanLog, scanIntervalOnPage],
  );

  const addMidGreenDetachToWatchlist = useCallback(
    async (symbol: string) => {
      const tag = scanIntervalOnPage === "1wk" ? "周线绿区脱离下轨" : "日线绿区脱离下轨";
      const res = await addWlSymbol(symbol, {
        note: "专项扫描·绿区脱离下轨",
        tags: [tag],
        trustScanCache: true,
      });
      if (res.ok && res.created) pushScanLog(`[自选] 已添加 ${symbol}（绿区脱离下轨）`);
      else if (res.ok && !res.created) pushScanLog(`[自选] ${symbol} 已在自选中，已更新标签`);
      else if (!res.ok) pushScanLog(`[自选] ${symbol} 添加失败：${res.reason}`);
    },
    [addWlSymbol, pushScanLog, scanIntervalOnPage],
  );

  const addMidRedDetachToWatchlist = useCallback(
    async (symbol: string) => {
      const tag = scanIntervalOnPage === "1wk" ? "周线红区脱离上轨" : "日线红区脱离上轨";
      const res = await addWlSymbol(symbol, {
        note: "专项扫描·红区脱离上轨",
        tags: [tag],
        trustScanCache: true,
      });
      if (res.ok && res.created) pushScanLog(`[自选] 已添加 ${symbol}（红区脱离上轨）`);
      else if (res.ok && !res.created) pushScanLog(`[自选] ${symbol} 已在自选中，已更新标签`);
      else if (!res.ok) pushScanLog(`[自选] ${symbol} 添加失败：${res.reason}`);
    },
    [addWlSymbol, pushScanLog, scanIntervalOnPage],
  );

  const addMidRedDetachToPortfolio = useCallback(
    async (symbol: string) => {
      const sym = symbol.trim().toUpperCase();
      if (!sym || pfAddBusy.has(sym)) return;
      setPfAddBusy((prev) => new Set(prev).add(sym));
      pushScanLog(`[持仓] 正在添加 ${sym}…`);
      try {
        const r = await fetch("/api/portfolio/", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ symbol: sym, note: "专项扫描·红区脱离上轨" }),
        });
        const t = await r.text();
        if (!r.ok) {
          pushScanLog(`[持仓] ${sym} 添加失败：${parseApiErrorText(t)}`);
          return;
        }
        const row = JSON.parse(t) as PortfolioRow;
        setPortfolio((prev) => {
          const filtered = prev.filter((p) => p.symbol.toUpperCase() !== sym);
          return sortPortfolioRows([row, ...filtered]);
        });
        dataFetchedAt.current.portfolio = 0;
        dataFetchedAt.current.portfolioSellScan = 0;
        pushScanLog(`[持仓] 已添加 ${sym}（列表顶部）；可到持仓页点「刷新」查看告警`);
      } catch (e) {
        pushScanLog(`[持仓] ${sym} 添加失败：${String(e)}`);
      } finally {
        setPfAddBusy((prev) => {
          const next = new Set(prev);
          next.delete(sym);
          return next;
        });
      }
    },
    [pfAddBusy, pushScanLog],
  );

  const addHitToWatchlist = useCallback(
    async (h: ScanHitRow) => {
      const tags = watchlistScanSourceTags(h, scanIntervalOnPage);
      const note = h.triBuyHit
        ? recommendedWatchlistNote(h)
        : `扫描命中·${formatScanDecisionLabel(h.scanDecision)}${h.p != null ? ` · P=${h.p}` : ""}`;
      const res = await addWlSymbol(h.symbol, { note, tags, chart_tags: scanHitChartTags(h), trustScanCache: true });
      if (res.ok && res.created) pushScanLog(`[自选] 已添加 ${h.symbol}`);
      else if (res.ok && !res.created) pushScanLog(`[自选] ${h.symbol} 已在自选中，已同步标签/备注`);
      else if (!res.ok) pushScanLog(`[自选] ${h.symbol} 添加失败：${res.reason}`);
    },
    [addWlSymbol, pushScanLog, recommendedWatchlistNote, scanIntervalOnPage],
  );

  const loadTrackerSyms = useCallback(async () => {
    try {
      const r = await fetch("/api/tracker/symbols");
      if (!r.ok) return;
      const j = (await r.json()) as { symbols?: string[] };
      setTrackerSyms(new Set((j.symbols ?? []).map((s) => s.toUpperCase())));
    } catch {
      /* ignore */
    }
  }, []);

  useEffect(() => {
    void loadTrackerSyms();
  }, [loadTrackerSyms]);

  const hitTrackerSignals = useCallback((h: ScanHitRow) => {
    return buildScanHitLinchongSummary(h)
      .split(" · ")
      .filter((v) => v && v !== "—");
  }, []);

  const quickAddHitToTracker = useCallback(
    async (h: ScanHitRow) => {
      const sym = h.symbol.toUpperCase();
      if (trackerAddBusy.has(sym) || trackerSyms.has(sym)) return;
      setTrackerAddBusy((prev) => new Set(prev).add(sym));
      try {
        const raw = (h.scanDate || "").slice(0, 10);
        const scanDate = raw && !raw.startsWith("1970") ? raw : "";
        const body: Record<string, unknown> = {
          symbol: sym,
          use_next_open: true,
          auto_snapshot: true,
        };
        if (scanDate) {
          body.scan_date = scanDate;
        }
        const chartTags = scanHitChartTags(h);
        if (chartTags.length) {
          body.chart_tags = chartTags;
        }
        const r = await fetch("/api/tracker/", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });
        const text = await r.text();
        if (!r.ok) throw new Error(parseApiErrorText(text));
        setTrackerSyms((prev) => new Set(prev).add(sym));
        setTrackerRefreshToken((t) => t + 1);
        try {
          sessionStorage.removeItem("us-stock-screener:tracker-cache:v1");
        } catch {
          /* ignore */
        }
        pushScanLog(`[追踪] 已加入 ${sym}`);
      } catch (e) {
        pushScanLog(`[追踪] ${sym} 添加失败：${String(e)}`);
      } finally {
        setTrackerAddBusy((prev) => {
          const next = new Set(prev);
          next.delete(sym);
          return next;
        });
      }
    },
    [hitTrackerSignals, pushScanLog, trackerAddBusy, trackerSyms],
  );

  const openTrackerFromHit = useCallback((h: ScanHitRow) => {
    const raw = (h.scanDate || "").slice(0, 10);
    const barDate = raw && !raw.startsWith("1970") ? raw : "";
    setTrackerDraft({
      symbol: h.symbol.toUpperCase(),
      scan_date: barDate,
      scan_close_price: h.scanClosePrice ?? null,
      diff_value: h.diff ?? null,
      juece_value: h.juece ?? null,
      sat_value: h.sat ?? null,
      triggered_signals: hitTrackerSignals(h),
      chart_tags: scanHitChartTags(h),
    });
    setTrackerBuyPrice("");
    setTrackerBuyDate("");
    setTrackerComment("");
    setTrackerMsg("");
  }, [hitTrackerSignals]);

  const submitTrackerDraft = useCallback(async () => {
    if (!trackerDraft) return;
    const priceStr = trackerBuyPrice.trim();
    const buyDayStr = trackerBuyDate.trim();
    let buyPrice: number | undefined;
    if (priceStr) {
      const price = Number(priceStr);
      if (!Number.isFinite(price) || price <= 0) {
        setTrackerMsg("买入价须为正数，或留空由系统取买入日开盘价");
        return;
      }
      buyPrice = price;
    }
    const sym = trackerDraft.symbol;
    const validScanDate =
      trackerDraft.scan_date && !trackerDraft.scan_date.startsWith("1970") ? trackerDraft.scan_date : "";
    setTrackerAddBusy((prev) => new Set(prev).add(sym));
    setTrackerMsg("");
    try {
      const body: Record<string, unknown> = {
        symbol: sym,
        comment: trackerComment.trim() || null,
        auto_snapshot: true,
      };
      if (buyPrice != null) body.buy_price = buyPrice;
      if (buyDayStr) body.buy_date = buyDayStr;
      if (validScanDate) body.scan_date = validScanDate;
      if (trackerDraft.chart_tags?.length) body.chart_tags = trackerDraft.chart_tags;
      const r = await fetch("/api/tracker/", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const raw = await r.text();
      if (!r.ok) throw new Error(parseApiErrorText(raw));
      setTrackerDraft(null);
      setTrackerSyms((prev) => new Set(prev).add(sym));
      setTrackerRefreshToken((t) => t + 1);
      try {
        sessionStorage.removeItem("us-stock-screener:tracker-cache:v1");
      } catch {
        /* ignore */
      }
      pushScanLog(`[追踪] 已加入 ${sym}`);
    } catch (e) {
      setTrackerMsg(String(e));
    } finally {
      setTrackerAddBusy((prev) => {
        const next = new Set(prev);
        next.delete(sym);
        return next;
      });
    }
  }, [pushScanLog, trackerBuyDate, trackerBuyPrice, trackerComment, trackerDraft]);

  const exportRecommendedBuysCsv = useCallback(() => {
    if (!recommendedBuys.length) return;
    const csv = buildCsv(
      [...RECOMMENDED_BUY_CSV_HEADER],
      recommendedBuys.map(recommendedBuyToCsvRow),
    );
    downloadTextFile(`recommended-buys-${timestampForFilename()}.csv`, csv);
    pushScanLog(`已导出系统推荐买入 ${recommendedBuys.length} 条`);
  }, [recommendedBuys, pushScanLog]);

  const portfolioSanzuSellAlerts = useMemo(
    () =>
      portfolio.filter(
        (p) => p.triSellHit || p.sellHit || p.clearHit,
      ),
    [portfolio],
  );

  const portfolioBacktestSellAlerts = useMemo(
    () => portfolio.filter((p) => p.backtestSellHit),
    [portfolio],
  );

  const portfolioMidRedDetachAlerts = useMemo(
    () => portfolio.filter((p) => p.midRedDetachUpperHit),
    [portfolio],
  );

  const portfolioEarningsInputs = useMemo(
    () =>
      portfolio.map((p) => ({
        symbol: p.symbol,
        trend: p.trend,
        juece: p.juece,
      })),
    [portfolio],
  );

  const exportGreenToRedSatCsv = useCallback(() => {
    if (!greenToRedSatHits.length) {
      pushScanLog("专项扫描结果为空，请先运行专项扫描");
      return;
    }
    const csv = buildCsv(
      ["代码", "P", "紧迫度", "决策", "信号摘要"],
      greenToRedSatHits.map((h) => [
        h.symbol,
        h.p ?? "",
        h.urgency_score,
        formatScanDecisionLabel(h.scanDecision),
        h.signalSummary,
      ]),
    );
    downloadTextFile(`scan-green-to-red-sat-${timestampForFilename()}.csv`, csv);
    pushScanLog(`已导出专项扫描结果 ${greenToRedSatHits.length} 只`);
  }, [greenToRedSatHits, pushScanLog]);

  const exportMidGreenDetachCsv = useCallback(() => {
    if (!midGreenDetachHits.length) {
      pushScanLog("绿区脱离下轨结果为空，请先运行专项扫描");
      return;
    }
    const csv = buildCsv(
      ["代码", "DIFF", "连续命中天数", "P", "决策", "信号摘要"],
      midGreenDetachHits.map((h) => [
        h.symbol,
        h.diff ?? "",
        h.midGreenDetachConsecutiveDays ?? "",
        h.p ?? "",
        formatScanDecisionLabel(h.scanDecision),
        h.signalSummary,
      ]),
    );
    downloadTextFile(`scan-mid-green-detach-${timestampForFilename()}.csv`, csv);
    pushScanLog(`已导出绿区脱离下轨 ${midGreenDetachHits.length} 只`);
  }, [midGreenDetachHits, pushScanLog]);

  const exportMidRedDetachCsv = useCallback(() => {
    if (!midRedDetachHits.length) {
      pushScanLog("红区脱离上轨结果为空，请先运行专项扫描");
      return;
    }
    const csv = buildCsv(
      ["代码", "DIFF", "连续命中天数", "扫描日", "收盘价", "决策", "信号摘要"],
      midRedDetachHits.map((h) => [
        h.symbol,
        h.diff ?? "",
        h.midRedDetachConsecutiveDays ?? "",
        h.scanDate ?? "",
        h.scanClosePrice ?? "",
        formatScanDecisionLabel(h.scanDecision),
        h.signalSummary,
      ]),
    );
    downloadTextFile(`scan-mid-red-detach-${timestampForFilename()}.csv`, csv);
    pushScanLog(`已导出红区脱离上轨 ${midRedDetachHits.length} 只`);
  }, [midRedDetachHits, pushScanLog]);

  const exportWatchlistCsv = useCallback(() => {
    if (!wl.length) {
      setMsg("自选股为空，无法导出");
      return;
    }
    const csv = buildCsv(
      ["代码", "标签", "形态参考", "备注", "可否买入", "买入参考低", "买入参考高", "加入时间"],
      wlDisplay.map((w) => [
        w.symbol,
        (w.tags || []).join(";"),
        formatChartTagsLabel(w.chartTagsZh),
        w.note ?? "",
        w.buyLabelZh ?? "",
        w.buyLo ?? "",
        w.buyHi ?? "",
        w.created_at ?? "",
      ]),
    );
    downloadTextFile(`watchlist-${timestampForFilename()}.csv`, csv);
    setMsg(`已导出自选股 ${wlDisplay.length} 条`);
  }, [wl.length, wlDisplay]);

  const exportGrsPartialCsv = useCallback(() => {
    if (!grsPartialRowsOnPage.length) {
      pushScanLog("专项分解列表为空，请先运行专项扫描");
      return;
    }
    const csv = buildCsv(
      ["代码", "绿转红", "sat热", "sat刚出现", "同时命中", "末根DIFF", "末根sat"],
      grsPartialRowsOnPage.map((r) => [
        r.symbol,
        r.greenToRed ? 1 : 0,
        r.satHot ? 1 : 0,
        r.satAppeared ? 1 : 0,
        r.greenToRedSatHit ? 1 : 0,
        r.diff ?? "",
        r.sat ?? "",
      ]),
    );
    downloadTextFile(`scan-grs-partial-${timestampForFilename()}.csv`, csv);
    pushScanLog(`已导出专项分解 ${grsPartialRowsOnPage.length} 只`);
  }, [grsPartialRowsOnPage, pushScanLog]);

  const exportScanHitsCsv = useCallback(() => {
    if (!hitsOnScanPage.length) {
      pushScanLog("扫描命中为空，请先运行扫描");
      return;
    }
    const csv = buildCsv([...SCAN_HIT_CSV_HEADER], hitsOnScanPage.map(scanHitToCsvRow));
    downloadTextFile(`scan-hits-${timestampForFilename()}.csv`, csv);
    pushScanLog(`已导出扫描命中 ${hitsOnScanPage.length} 条`);
  }, [hitsOnScanPage, pushScanLog]);

  const exportPortfolioCsv = useCallback(() => {
    if (!portfolio.length) {
      pushScanLog("持仓为空");
      return;
    }
    const header = [
      "symbol",
      "last",
      "urgency",
      "canBuy",
      "buyLabel",
      "triSellHit",
      "shares",
      "cost_basis",
      "note",
      "signals",
    ];
    const rows = portfolio.map((p) => [
      p.symbol,
      quotePriceMain(p)?.toFixed(2) ?? "",
      String(p.urgency_score ?? ""),
      p.canBuy === true ? "Y" : p.canBuy === false ? "N" : "",
      p.buyLabelZh ?? "",
      p.triSellHit ? "Y" : "",
      p.shares != null ? String(p.shares) : "",
      p.cost_basis != null ? String(p.cost_basis) : "",
      p.note ?? "",
      (p.signals ?? []).map((s) => s.labelZh).join("|"),
    ]);
    downloadTextFile(`portfolio-${timestampForFilename()}.csv`, buildCsv(header, rows));
    pushScanLog(`已导出持仓 ${portfolio.length} 条`);
  }, [portfolio, pushScanLog]);

  const loadBatchPriceZones = useCallback(async (symbols: string[]) => {
    const r = await fetch("/api/stock/batch_price_zones", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symbols, ohlcv_range: "" }),
    });
    const j = (await r.json()) as { results?: BatchPzApiRow[]; detail?: unknown };
    if (!r.ok) {
      const det = j.detail;
      const msg = typeof det === "string" ? det : `HTTP ${r.status}`;
      throw new Error(msg);
    }
    return (j.results ?? []).map(mapApiBatchPzRow);
  }, []);

  const loadBuyPriceRefs = useCallback(async () => {
    const syms = recommendedBuys.map((h) => h.symbol);
    if (!syms.length) {
      setMsg("请先完成扫描；需命中表中存在「买入侧」推荐（见下方绿色「系统推荐」）。");
      return;
    }
    setBuyPzLoading(true);
    setMsg("");
    try {
      const rows = await loadBatchPriceZones(syms);
      setBuyPzRows(rows);
    } catch (e) {
      setMsg(String(e));
      setBuyPzRows([]);
    } finally {
      setBuyPzLoading(false);
    }
  }, [recommendedBuys, loadBatchPriceZones]);

  const buyRecKey = useMemo(() => recommendedBuys.map((h) => h.symbol).join(","), [recommendedBuys]);
  useEffect(() => {
    if (!buyRecKey) {
      setBuyPzRows([]);
      return;
    }
    let cancelled = false;
    setBuyPzLoading(true);
    void loadBatchPriceZones(buyRecKey.split(","))
      .then((rows) => {
        if (!cancelled) setBuyPzRows(rows);
      })
      .catch((e) => {
        if (!cancelled) {
          setMsg(String(e));
          setBuyPzRows([]);
        }
      })
      .finally(() => {
        if (!cancelled) setBuyPzLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [buyRecKey, loadBatchPriceZones]);

  useEffect(() => {
    if (tab !== "chart") return;
    void loadChartRef.current(undefined, true);
  }, [chartSym, tab]);

  useEffect(() => {
    const allowed = chartRangeOptionsForInterval(chartInterval).map((o) => o.value);
    if (!allowed.includes(chartRange)) {
      setChartRange(defaultRangeForInterval(chartInterval));
    }
  }, [chartInterval, chartRange]);


  useEffect(() => {
    scanHitsRef.current = scanHits;
    if (scanHits.length > 0) persistScanHitsToStorage(SCAN_HITS_STORAGE_KEY, scanHits);
  }, [scanHits]);

  useEffect(() => {
    weeklyScanHitsRef.current = weeklyScanHits;
    if (weeklyScanHits.length > 0) persistScanHitsToStorage(WEEKLY_SCAN_HITS_STORAGE_KEY, weeklyScanHits);
  }, [weeklyScanHits]);

  useEffect(() => {
    const onUnload = () => {
      if (scanHitsRef.current.length > 0) {
        persistScanHitsToStorage(SCAN_HITS_STORAGE_KEY, scanHitsRef.current);
      }
      if (weeklyScanHitsRef.current.length > 0) {
        persistScanHitsToStorage(WEEKLY_SCAN_HITS_STORAGE_KEY, weeklyScanHitsRef.current);
      }
    };
    window.addEventListener("beforeunload", onUnload);
    return () => window.removeEventListener("beforeunload", onUnload);
  }, []);

  const warmupLogRef = useRef({ done: 0, running: false });

  const loadWarmupStatus = useCallback(async () => {
    try {
      const r = await fetch("/api/scan/warmup/status");
      if (!r.ok) return;
      const j = (await r.json()) as typeof warmupStatus;
      setWarmupStatus(j);
      const prev = warmupLogRef.current;
      const running = Boolean(j?.running);
      const done = j?.done ?? 0;
      if (running && (done !== prev.done || !prev.running)) {
        pushScanLog(
          `[预热] ${done}/${j?.total ?? "?"} · 成功 ${j?.ok ?? 0} · 失败 ${j?.failed ?? 0} · 跳过 ${j?.missSkipped ?? 0}${j?.cacheHits ? ` · 缓存命中 ${j.cacheHits}` : ""}`,
        );
      }
      warmupLogRef.current = { done, running };
    } catch {
      /* ignore */
    }
  }, [pushScanLog]);

  const loadWarmupConfig = useCallback(async () => {
    try {
      const r = await fetch("/api/scan/warmup/config");
      if (!r.ok) return;
      const j = (await r.json()) as NonNullable<typeof warmupConfig>;
      setWarmupConfig(j);
    } catch {
      /* ignore */
    }
  }, []);

  const startWarmupNow = useCallback(async () => {
    setWarmupMsg("");
    try {
      const u = (warmupConfig?.universe ?? greenSatUniverse).trim().toUpperCase() || "ALL_US";
      pushScanLog(`[预热] 请求启动：${u}（停止后须点本按钮重新开始；「刷新状态」仅查询进度）`);
      const r = await fetch(`/api/scan/warmup/start?universe=${encodeURIComponent(u)}`, {
        method: "POST",
      });
      const j = (await r.json()) as { accepted?: boolean; messageZh?: string };
      setWarmupMsg(j.messageZh ?? (j.accepted ? "预热已开始" : "未能启动"));
      if (j.accepted) warmupLogRef.current = { done: 0, running: true };
      void loadWarmupStatus();
    } catch (e) {
      setWarmupMsg(String(e));
    }
  }, [greenSatUniverse, loadWarmupStatus, pushScanLog, warmupConfig?.universe]);

  const cancelWarmup = useCallback(async () => {
    try {
      pushScanLog("[预热] 已请求停止（完成后可点「立即预热」再开）");
      const r = await fetch("/api/scan/warmup/cancel", { method: "POST" });
      const j = (await r.json()) as { messageZh?: string };
      setWarmupMsg(j.messageZh ?? "已请求停止");
      void loadWarmupStatus();
    } catch (e) {
      setWarmupMsg(String(e));
    }
  }, [loadWarmupStatus, pushScanLog]);

  useEffect(() => {
    void (async () => {
      try {
        const r = await fetch("/api/settings/");
        if (!r.ok) return;
        const j = (await r.json()) as { prefs?: Record<string, unknown> };
        applyPrefsTheme(j.prefs);
      } catch {
        /* ignore */
      }
    })();
  }, [applyPrefsTheme]);

  useEffect(() => {
    void loadCsvSymbolPoolFromSettings();
  }, [loadCsvSymbolPoolFromSettings]);

  useEffect(() => {
    if (tab !== "chart") return;
    void loadChartRef.current(undefined, false);
  }, [tab]);

  useEffect(() => {
    if (tab !== "chart") return;
    void loadChartRef.current(undefined, true);
  }, [chartRange, chartInterval]);

  useEffect(() => {
    if (tab === "portfolio") void loadPortfolio(false);
    if (tab === "watchlist" || tab === "scan") void loadWatchlist(false);
    if (tab === "settings") void loadSettings();
    if (tab !== "scan") return;
    void loadWarmupConfig();
    void loadWarmupStatus();
    const poll = window.setInterval(() => void loadWarmupStatus(), 4000);
    void (async () => {
      try {
        const r = await fetch("/api/debug/scan-env");
        if (!r.ok) return;
        const j = (await r.json()) as {
          get_scan_max_symbols?: number;
          SCAN_MAX_SYMBOLS_raw?: string | null;
        };
        const envCap = j.get_scan_max_symbols ?? 25;
        const raw = j.SCAN_MAX_SYMBOLS_raw;
        setScanEnvHint(
          raw != null && String(raw).trim() !== ""
            ? `服务器 backend/.env 里 SCAN_MAX_SYMBOLS=${raw}（未在 JSON 写 max_symbols 时生效）。建议在下方 JSON 加 "max_symbols": 50 覆盖。`
            : `服务器默认每次最多扫约 ${envCap} 只（可在 JSON 里写 "max_symbols": 1–200）。`,
        );
      } catch {
        setScanEnvHint("");
      }
      try {
        const ur = await fetch("/api/universe/stats");
        if (ur.ok) {
          const uj = (await ur.json()) as {
            pools?: Record<string, { count?: number }>;
            noteZh?: string;
          };
          const p = uj.pools ?? {};
          const sp = p.SP500?.count ?? "?";
          const nq = p.NASDAQ100?.count ?? "?";
          const all = p.ALL_US?.count ?? "?";
          setUniverseStatsText(
            `内置池完整规模（可分批扫完）：标普500 约 ${sp} 只 · 纳指100 约 ${nq} 只 · 全美挂牌代理(ALL_US) 约 ${all} 只。自定义列表请用上方 CSV 股票池。`,
          );
        }
      } catch {
        setUniverseStatsText("");
      }
    })();
    return () => window.clearInterval(poll);
  }, [tab, loadPortfolio, loadWatchlist, loadSettings, loadWarmupConfig, loadWarmupStatus]);

  useEffect(() => {
    portfolioRef.current = portfolio;
  }, [portfolio]);

  useEffect(() => {
    if (tab !== "portfolio") return;
    const id = window.setInterval(() => void loadPortfolio(false), PORTFOLIO_SELL_SCAN_REFRESH_MS);
    return () => window.clearInterval(id);
  }, [tab, loadPortfolio]);

  useEffect(() => {
    if (tab !== "watchlist") return;
    const id = window.setInterval(() => void loadWatchlist(false), DATA_REFRESH_MS);
    return () => window.clearInterval(id);
  }, [tab, loadWatchlist]);

  useEffect(() => {
    if (tab !== "chart") return;
    const id = window.setInterval(() => void loadChartRef.current(undefined, false), DATA_REFRESH_MS);
    return () => window.clearInterval(id);
  }, [tab]);

  const buildScanBodyWithCsvPool = useCallback(
    (base: Record<string, unknown>, pool: string[]) => {
      const merged = { ...base };
      const mx =
        merged.max_symbols != null && !Number.isNaN(Number(merged.max_symbols))
          ? Math.max(1, Math.min(200, Number(merged.max_symbols)))
          : 50;
      if (pool.length > 0) {
        const syms = pool.slice(0, mx);
        return {
          body: {
            ...merged,
            universe: "CUSTOM",
            symbols: syms,
          },
          poolLabel: `CSV 股票池（单批 ${syms.length} 只；全池 ${pool.length} 只）`,
        };
      }
      return {
        body: merged,
        poolLabel: `股票池 ${String(merged.universe ?? "SP500")}`,
      };
    },
    [],
  );

  const fetchUniverseFullPool = useCallback(async (universe: string): Promise<string[]> => {
    const u = (universe || "SP500").trim().toUpperCase();
    const pageSize = 2000;
    let offset = 0;
    const all: string[] = [];
    for (;;) {
      const r = await fetch(
        `/api/universe/symbols?universe=${encodeURIComponent(u)}&offset=${offset}&limit=${pageSize}`,
      );
      const j = (await r.json()) as { symbols?: string[]; total?: number; detail?: string };
      if (!r.ok) {
        throw new Error(typeof j.detail === "string" ? j.detail : `拉取 ${u} 失败：HTTP ${r.status}`);
      }
      const batch = j.symbols ?? [];
      all.push(...batch);
      const total = j.total ?? all.length;
      offset += batch.length;
      if (!batch.length || offset >= total) break;
    }
    return all;
  }, []);

  const attachScanEventSource = useCallback(
    (
      task_id: string,
      scanMode: string,
      taskInterval: ScanInterval,
      opts?: { releaseLock?: boolean; onDone?: () => void; onFail?: (msg: string) => void },
    ) => {
      const url = `/api/scan/stream?task_id=${encodeURIComponent(task_id)}`;
      const es = new EventSource(url);
      esRef.current = es;
      const release = opts?.releaseLock !== false;
      const setScanMeta = taskInterval === "1wk" ? setWeeklyScanMeta : setDailyScanMeta;
      const setGrsPartial = taskInterval === "1wk" ? setWeeklyGrsPartialRows : setDailyGrsPartialRows;
      const appendHit = taskInterval === "1wk" ? setWeeklyScanHits : setScanHits;
      let finished = false;

      const finish = (failMsg?: string) => {
        if (finished) return;
        finished = true;
        es.close();
        esRef.current = null;
        if (release) {
          scanLockRef.current = false;
          runningTaskIntervalRef.current = null;
          setActiveScanInterval(null);
          setRunning(false);
          setBatchProgress(null);
          setActiveScanBanner(null);
          setScanSymbolProgress(null);
          setScanMeta((prev) =>
            prev ? { ...prev, running: false, scanFinished: failMsg ? prev.scanFinished : true } : null,
          );
        }
        if (failMsg) opts?.onFail?.(failMsg);
        else opts?.onDone?.();
      };

      es.addEventListener("progress", (ev) => {
        const raw = (ev as MessageEvent).data as string;
        try {
          const p = JSON.parse(raw) as {
            phase?: string;
            cacheStats?: ScanCacheStats;
            done?: number;
            total?: number;
            current_symbol?: string;
            parallel?: number;
            detail?: string;
          };
          if (p.parallel != null) setScanParallel(p.parallel);
          if (p.phase === "cache_check" && p.cacheStats) {
            setScanCacheStats(p.cacheStats);
            setScanSymbolProgress({ phase: "cache_check" });
            const cs = p.cacheStats;
            pushScanLog(
              `[缓存] 就绪 ${cs.cacheReady ?? 0}/${cs.total ?? "?"} · 无数据跳过 ${cs.missMarked ?? 0} · 待拉 ${cs.needFetch ?? 0} · ${cs.postClose ? "盘后" : "盘中"} · 应有 bar ${cs.expectedBarDate ?? "—"}`,
            );
            return;
          }
          if (p.phase === "indicators" && p.detail?.includes("并行")) {
            setScanSymbolProgress({ phase: "indicators" });
            pushScanLog(`[扫描] ${p.detail}`);
            return;
          }
          if (p.current_symbol || (p.done != null && p.total != null)) {
            const doneN = Number(p.done ?? 0);
            const totalN = Number(p.total ?? 0);
            setScanSymbolProgress({ phase: "scanning", done: doneN, total: totalN });
            if (p.current_symbol && doneN > 0 && (doneN % 50 === 0 || doneN === totalN)) {
              pushScanLog(`[progress] ${doneN}/${totalN} · 最近 ${p.current_symbol}`);
            }
            return;
          }
        } catch {
          /* fall through */
        }
        pushScanLog(`[progress] ${raw}`);
      });
      es.addEventListener("symbol_error", (ev) =>
        pushScanLog(`[symbol_error] ${(ev as MessageEvent).data}`),
      );
      es.addEventListener("task_error", (ev) => pushScanLog(`[task_error] ${(ev as MessageEvent).data}`));
      es.addEventListener("hit", (ev) => {
        const raw = (ev as MessageEvent).data as string;
        try {
          const payload = JSON.parse(raw) as {
            symbol?: string;
            urgency_score?: number;
            indicatorHit?: boolean;
            buyHit?: boolean;
            addHit?: boolean;
            sellHit?: boolean;
            clearHit?: boolean;
            triBuyHit?: boolean;
            triSellHit?: boolean;
            greenToRedSatHit?: boolean;
            midGreenDetachHit?: boolean;
            midGreenDetachConsecutiveDays?: number;
            midRedDetachUpperHit?: boolean;
            midRedDetachConsecutiveDays?: number;
            jueceCrossLabels?: string[];
            scanMode?: string;
            scanDecision?: string;
            scores?: { p?: number | null; barDate?: string; close?: number; diff?: number; juece?: number; sat?: number };
            signals?: Array<{ labelZh?: string }>;
            descendingStructure?: boolean;
            ascendingStructure?: boolean;
            bounceUnconfirmed?: boolean;
            bounceConfirmed?: boolean;
            pullbackUnconfirmed?: boolean;
            ascendingExhaustion?: boolean;
            chartTagsZh?: string[];
          };
          const sym = String(payload.symbol ?? "").toUpperCase();
          if (!sym) return;
          const sigs = (payload.signals || [])
            .map((s) => s.labelZh)
            .filter((x): x is string => Boolean(x))
            .slice(0, 4);
          const sellRefSignals = sigs;
          const buyHit = Boolean(payload.buyHit ?? payload.indicatorHit);
          scanHitSeq.current += 1;
          const scores = payload.scores ?? {};
          const barDate = typeof scores.barDate === "string" ? scores.barDate.slice(0, 10) : "";
          const jueceCrossLabels = Array.isArray(payload.jueceCrossLabels)
            ? payload.jueceCrossLabels.filter((x): x is string => typeof x === "string")
            : [];
          const triBuyHit = Boolean(payload.triBuyHit);
          const triSellHit = Boolean(payload.triSellHit);
          const greenToRedSatHit = Boolean(payload.greenToRedSatHit);
          const midGreenDetachHit = Boolean(payload.midGreenDetachHit);
          const midGreenDetachConsecutiveDays = Number(payload.midGreenDetachConsecutiveDays ?? 0);
          const midRedDetachUpperHit = Boolean(payload.midRedDetachUpperHit);
          const midRedDetachConsecutiveDays = Number(payload.midRedDetachConsecutiveDays ?? 0);
          const scanDecision = String(payload.scanDecision ?? "none");
          const descendingStructure = Boolean(payload.descendingStructure);
          const ascendingStructure = Boolean(payload.ascendingStructure);
          const bounceUnconfirmed = Boolean(payload.bounceUnconfirmed);
          const bounceConfirmed = Boolean(payload.bounceConfirmed);
          const pullbackUnconfirmed = Boolean(payload.pullbackUnconfirmed);
          const ascendingExhaustion = Boolean(payload.ascendingExhaustion);
          const chartTagsZh = collectChartTagsFromHit({
            chartTagsZh: Array.isArray(payload.chartTagsZh)
              ? payload.chartTagsZh.filter((x): x is string => typeof x === "string")
              : [],
            descendingStructure,
            ascendingStructure,
            bounceUnconfirmed,
            bounceConfirmed,
            pullbackUnconfirmed,
            ascendingExhaustion,
          });
          const row: ScanHitRow = {
            key: `${Date.now()}-${scanHitSeq.current}`,
            symbol: sym,
            urgency_score: Number(payload.urgency_score ?? 0),
            indicatorHit: buyHit,
            buyHit,
            addHit: Boolean(payload.addHit),
            sellHit: Boolean(payload.sellHit),
            clearHit: Boolean(payload.clearHit),
            triBuyHit,
            triSellHit,
            greenToRedSatHit,
            midGreenDetachHit,
            midGreenDetachConsecutiveDays,
            midRedDetachUpperHit,
            midRedDetachConsecutiveDays,
            jueceCrossLabels,
            scanMode: String(payload.scanMode ?? scanMode),
            scanDecision,
            p: scores.p != null && !Number.isNaN(Number(scores.p)) ? Number(scores.p) : null,
            sellRefSignals,
            signalSummary: buildScanHitLinchongSummary({
              jueceCrossLabels,
              triBuyHit,
              triSellHit,
              greenToRedSatHit,
              midGreenDetachHit,
              midRedDetachUpperHit,
              scanDecision,
            }),
            scanDate: barDate || undefined,
            scanClosePrice:
              scores.close != null && !Number.isNaN(Number(scores.close)) ? Number(scores.close) : null,
            diff: scores.diff != null && !Number.isNaN(Number(scores.diff)) ? Number(scores.diff) : null,
            juece: scores.juece != null && !Number.isNaN(Number(scores.juece)) ? Number(scores.juece) : null,
            sat: scores.sat != null && !Number.isNaN(Number(scores.sat)) ? Number(scores.sat) : null,
            descendingStructure,
            ascendingStructure,
            bounceUnconfirmed,
            bounceConfirmed,
            pullbackUnconfirmed,
            ascendingExhaustion,
            chartTagsZh,
          };
          appendHit((prev) => {
            const idx = prev.findIndex((h) => h.symbol === sym);
            if (idx >= 0) {
              const next = [...prev];
              next[idx] = { ...row, key: prev[idx]!.key };
              return next;
            }
            return [...prev, row];
          });
        } catch {
          pushScanLog(`[hit] ${raw}`);
        }
      });
      es.addEventListener("grs_partial", (ev) => {
        const raw = (ev as MessageEvent).data as string;
        try {
          const payload = JSON.parse(raw) as {
            symbol?: string;
            greenToRed?: boolean;
            satHot?: boolean;
            satAppeared?: boolean;
            greenToRedSatHit?: boolean;
            diff?: number | null;
            sat?: number | null;
          };
          const sym = String(payload.symbol ?? "").toUpperCase();
          if (!sym) return;
          const row: GrsPartialRow = {
            key: sym,
            symbol: sym,
            greenToRed: Boolean(payload.greenToRed),
            satHot: Boolean(payload.satHot),
            satAppeared: Boolean(payload.satAppeared),
            greenToRedSatHit: Boolean(payload.greenToRedSatHit),
            diff:
              payload.diff != null && !Number.isNaN(Number(payload.diff)) ? Number(payload.diff) : null,
            sat: payload.sat != null && !Number.isNaN(Number(payload.sat)) ? Number(payload.sat) : null,
          };
          setGrsPartial((prev) => {
            const idx = prev.findIndex((r) => r.symbol === sym);
            if (idx < 0) return [...prev, row];
            const copy = [...prev];
            copy[idx] = row;
            return copy;
          });
        } catch {
          pushScanLog(`[grs_partial] ${raw}`);
        }
      });
      es.addEventListener("done", (ev) => {
        const raw = (ev as MessageEvent).data as string;
        pushScanLog(`[done] ${raw}`);
        try {
          const payload = JSON.parse(raw) as {
            summary?: {
              greenToRedSatDiag?: {
                greenToRed?: number;
                satHot?: number;
                satAppeared?: number;
                relaxedHit?: number;
                strictHit?: number;
              };
              expectedBarDate?: string;
              sampleBarDate?: string | null;
              duration_ms?: number;
              parallel?: number;
              scanned?: number;
            };
          };
          const d = payload.summary?.greenToRedSatDiag;
          if (payload.summary?.duration_ms != null) {
            const sec = Math.round(payload.summary.duration_ms / 1000);
            const par = payload.summary.parallel;
            const n = payload.summary.scanned;
            pushScanLog(
              `[耗时] ${sec}s · 已扫 ${n ?? "?"} 只${par ? ` · 并行 ${par}` : ""}`,
            );
          }
          if (d) {
            pushScanLog(
              `[专项统计] 绿转红 ${d.greenToRed ?? 0} · sat热 ${d.satHot ?? 0} · sat刚出现 ${d.satAppeared ?? 0} · 命中 ${d.relaxedHit ?? d.strictHit ?? 0}`,
            );
          }
          const exp = payload.summary?.expectedBarDate;
          const sample = payload.summary?.sampleBarDate;
          const scanned = payload.summary?.scanned;
          if (scanned != null) {
            setScanMeta((prev) => (prev ? { ...prev, symbolCount: scanned, scanFinished: true } : prev));
          }
          if (exp) {
            const barKind = taskInterval === "1wk" ? "周线" : "日线";
            const lag =
              sample && sample < exp
                ? `（末根 K 线 ${sample}，落后于应有 ${exp}，请检查网络/Yahoo）`
                : sample
                  ? `（末根 K 线 ${sample}）`
                  : "";
            pushScanLog(`[数据日期] 应有最新${barKind} ${exp}${lag}`);
          }
        } catch {
          /* ignore */
        }
        finish();
      });
      es.onerror = () => {
        if (finished) return;
        // 勿用 SSE event 名 error（会与连接错误冲突）；此处仅处理真实断线
        if (es.readyState === EventSource.CONNECTING) {
          es.close();
        }
        if (es.readyState === EventSource.CLOSED) {
          pushScanLog("[eventsource] connection error (is backend running on :8004?)");
          finish("SSE 连接失败");
        }
      };
    },
    [pushScanLog],
  );

  const startScanTask = useCallback(
    (
      mergedBody: Record<string, unknown>,
      poolLabel: string,
      opts?: { appendHits?: boolean; appendLogs?: boolean; releaseLock?: boolean },
    ): Promise<void> => {
      const releaseLock = opts?.releaseLock !== false;
      reconcileStaleScanState();
      if (releaseLock && scanLockRef.current) {
        pushScanLog("已有扫描任务在进行，已忽略本次点击（请勿连点）");
        return Promise.resolve();
      }
      if (releaseLock) scanLockRef.current = true;

      esRef.current?.close();
      esRef.current = null;
      if (!opts?.appendLogs) setLines([]);
      if (!opts?.appendHits) {
        const iv = scanIntervalFromBody(mergedBody);
        runningTaskIntervalRef.current = iv;
        if (iv === "1wk") {
          setWeeklyScanHits([]);
          setWeeklyScanHitsRestoreInfo(null);
          setWeeklyGrsPartialRows([]);
          try {
            localStorage.removeItem(WEEKLY_SCAN_HITS_STORAGE_KEY);
          } catch {
            /* ignore */
          }
        } else {
          setScanHits([]);
          setScanHitsRestoreInfo(null);
          setDailyGrsPartialRows([]);
          try {
            localStorage.removeItem(SCAN_HITS_STORAGE_KEY);
          } catch {
            /* ignore */
          }
        }
        setScanCacheStats(null);
        setScanParallel(null);
        scanHitSeq.current = 0;
      }

      const scanMode = String(mergedBody.scan_mode ?? "default");
      const scanIv = scanIntervalFromBody(mergedBody);
      if (releaseLock) {
        setRunning(true);
        setActiveScanInterval(scanIv);
        setActiveScanBanner(
          resolveScanBannerContext(mergedBody, {
            interval: scanIv,
            mode: "single",
            csvPoolLength: csvSymbolPool.length,
            poolTotal: Array.isArray(mergedBody.symbols)
              ? (mergedBody.symbols as unknown[]).length
              : undefined,
            batchSize: scanBatchSize,
          }),
        );
        setScanSymbolProgress(null);
      }
      const setScanMeta = scanIv === "1wk" ? setWeeklyScanMeta : setDailyScanMeta;
      setScanMeta({ mode: scanMode, poolLabel, running: true, interval: scanIv, scanFinished: false });

      return new Promise((resolve, reject) => {
        activeScanRejectRef.current = reject;
        void (async () => {
          try {
            if (scanMode === "green_to_red_sat" && !opts?.appendLogs) {
              pushScanLog(
                "扫描模式：绿转红（末根 DIFF≤0→>0）+ 末根饱和度 hot（sat=1）；不要求 sat 必须 0→1。严格 0→1 用 scan_mode=green_to_red_sat_strict",
              );
            }
            pushScanLog(`股票池：${poolLabel}`);
            const res = await fetch("/api/scan/start", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(mergedBody),
            });
            const rawText = await res.text();
            let data: {
              task_id?: string;
              symbol_count?: number;
              max_symbols?: number;
              first_symbols?: string[];
              pool_source?: string;
              detail?: string;
            } = {};
            try {
              data = JSON.parse(rawText) as typeof data;
            } catch {
              data = {};
            }
            if (!res.ok) {
              const msg = typeof data.detail === "string" ? data.detail : rawText || `HTTP ${res.status}`;
              pushScanLog(`扫描启动失败：${msg}`);
              if (releaseLock) {
                scanLockRef.current = false;
                runningTaskIntervalRef.current = null;
                setActiveScanInterval(null);
                setRunning(false);
                setBatchProgress(null);
                setActiveScanBanner(null);
                setScanSymbolProgress(null);
              }
              setScanMeta((prev) => (prev ? { ...prev, running: false } : null));
              reject(new Error(msg));
              return;
            }
            if (!data.task_id) {
              pushScanLog("扫描启动失败：无 task_id");
              if (releaseLock) {
                scanLockRef.current = false;
                runningTaskIntervalRef.current = null;
                setActiveScanInterval(null);
                setRunning(false);
                setBatchProgress(null);
                setActiveScanBanner(null);
                setScanSymbolProgress(null);
              }
              reject(new Error("no task_id"));
              return;
            }
            pushScanLog(`task_id=${data.task_id}`);
            if (data.pool_source) pushScanLog(`pool_source=${data.pool_source}`);
            if (data.symbol_count != null) {
              const preview = (data.first_symbols ?? []).slice(0, 8).join(", ");
              pushScanLog(
                `本批扫描 ${data.symbol_count} 只` + (preview ? `；示例：${preview}` : ""),
              );
              const reqN = Array.isArray(mergedBody.symbols) ? mergedBody.symbols.length : null;
              if (reqN != null && data.symbol_count < reqN) {
                pushScanLog(
                  `警告：请求 ${reqN} 只但服务器只扫 ${data.symbol_count} 只（请重启后端或检查 max_symbols）`,
                );
              }
            }
            attachScanEventSource(data.task_id, scanMode, scanIv, {
              releaseLock,
              onDone: () => {
                activeScanRejectRef.current = null;
                resolve();
              },
              onFail: (m) => {
                activeScanRejectRef.current = null;
                reject(new Error(m));
              },
            });
          } catch (e) {
            activeScanRejectRef.current = null;
            if (releaseLock) {
              scanLockRef.current = false;
              setActiveScanInterval(null);
              setRunning(false);
              setBatchProgress(null);
              setActiveScanBanner(null);
              setScanSymbolProgress(null);
            }
            reject(e);
          }
        })();
      });
    },
    [attachScanEventSource, csvSymbolPool.length, pushScanLog, reconcileStaleScanState, scanBatchSize],
  );

  const runBatchedScan = useCallback(
    async (
      allSymbols: string[],
      bodyTemplate: Record<string, unknown>,
      labelPrefix: string,
      opts?: { startBatchIndex?: number; preserveHits?: boolean },
    ) => {
      reconcileStaleScanState();
      if (scanLockRef.current) {
        pushScanLog("已有扫描在进行，请等待完成");
        return;
      }
      const unique = [...new Set(allSymbols.map((s) => s.trim().toUpperCase()).filter(Boolean))];
      if (!unique.length) {
        pushScanLog("股票池为空，无法分批扫描");
        return;
      }
      const batches = chunkSymbols(unique, scanBatchSize);
      const batchIv = scanIntervalFromBody(bodyTemplate);
      const startIdx = opts?.startBatchIndex ?? 0;
      if (startIdx >= batches.length) {
        clearBatchScanJob(batchIv);
        setPendingBatchJobs((prev) => ({ ...prev, [batchIv]: null }));
        pushScanLog("分批任务已全部完成");
        return;
      }
      batchAbortRef.current = false;
      scanLockRef.current = true;
      runningTaskIntervalRef.current = batchIv;
      setActiveScanInterval(batchIv);
      setRunning(true);
      setActiveScanBanner(
        resolveScanBannerContext(bodyTemplate, {
          interval: batchIv,
          mode: "batch",
          poolTotal: unique.length,
          csvPoolLength: csvSymbolPool.length,
          batchSize: scanBatchSize,
        }),
      );
      setScanSymbolProgress(null);
      setBatchProgress({ current: startIdx, total: batches.length });
      if (!opts?.preserveHits && startIdx === 0) {
        setLines([]);
        if (batchIv === "1wk") {
          setWeeklyScanHits([]);
          setWeeklyScanHitsRestoreInfo(null);
          setWeeklyGrsPartialRows([]);
          try {
            localStorage.removeItem(WEEKLY_SCAN_HITS_STORAGE_KEY);
          } catch {
            /* ignore */
          }
        } else {
          setScanHits([]);
          setScanHitsRestoreInfo(null);
          setDailyGrsPartialRows([]);
          try {
            localStorage.removeItem(SCAN_HITS_STORAGE_KEY);
          } catch {
            /* ignore */
          }
        }
        setScanCacheStats(null);
        setScanParallel(null);
        scanHitSeq.current = 0;
      }
      const jobBase: BatchScanJob = {
        pool: unique,
        nextBatchIndex: startIdx,
        bodyTemplate,
        labelPrefix,
        scanBatchSize,
        savedAt: Date.now(),
      };
      saveBatchScanJob(batchIv, jobBase);
      setPendingBatchJobs((prev) => ({ ...prev, [batchIv]: jobBase }));
      pushScanLog(
        startIdx > 0
          ? `续扫分批：从第 ${startIdx + 1}/${batches.length} 批继续，共 ${unique.length} 只`
          : `开始分批扫描：共 ${unique.length} 只，${batches.length} 批，每批最多 ${scanBatchSize} 只`,
      );

      let nextIdx = startIdx;
      try {
        for (let i = startIdx; i < batches.length; i++) {
          if (batchAbortRef.current) {
            pushScanLog("分批扫描已停止（进度已保存，可点「续扫」）");
            break;
          }
          const batch = batches[i]!;
          setBatchProgress({ current: i + 1, total: batches.length });
          const body = {
            ...bodyTemplate,
            universe: "CUSTOM",
            symbols: batch,
            max_symbols: batch.length,
          };
          await startScanTask(
            body,
            `${labelPrefix} · 批次 ${i + 1}/${batches.length}（本批 ${batch.length} 只 / 全局 ${unique.length} 只）`,
            {
              appendHits: Boolean(opts?.preserveHits || i > 0 || startIdx > 0),
              appendLogs: Boolean(opts?.preserveHits || i > 0 || startIdx > 0),
              releaseLock: false,
            },
          );
          nextIdx = i + 1;
          const progressed: BatchScanJob = { ...jobBase, nextBatchIndex: nextIdx, savedAt: Date.now() };
          saveBatchScanJob(batchIv, progressed);
          setPendingBatchJobs((prev) => ({ ...prev, [batchIv]: progressed }));
          if (!batchAbortRef.current && i < batches.length - 1) {
            pushScanLog(`批次 ${i + 1}/${batches.length} 已完成，开始下一批…`);
          }
          if (batchAbortRef.current) {
            pushScanLog("分批扫描已停止（进度已保存，可点「续扫」）");
            break;
          }
        }
        if (!batchAbortRef.current && nextIdx >= batches.length) {
          clearBatchScanJob(batchIv);
          setPendingBatchJobs((prev) => ({ ...prev, [batchIv]: null }));
          const setScanMeta = batchIv === "1wk" ? setWeeklyScanMeta : setDailyScanMeta;
          setScanMeta((prev) =>
            prev
              ? { ...prev, symbolCount: unique.length, scanFinished: true, running: false }
              : {
                  mode: String(bodyTemplate.scan_mode ?? "default"),
                  poolLabel: labelPrefix,
                  running: false,
                  symbolCount: unique.length,
                  interval: batchIv,
                  scanFinished: true,
                },
          );
          pushScanLog(`分批扫描全部完成：${batches.length} 批，合计 ${unique.length} 只。命中见下方列表。`);
        }
      } catch (e) {
        const msg = String(e);
        if (batchAbortRef.current || msg.includes("用户停止")) {
          pushScanLog("分批扫描已停止（进度已保存，可点「续扫」）");
        } else {
          pushScanLog(`分批扫描中断：${msg}（可点「续扫」从第 ${nextIdx + 1} 批继续）`);
        }
      } finally {
        batchAbortRef.current = false;
        activeScanRejectRef.current = null;
        scanLockRef.current = false;
        runningTaskIntervalRef.current = null;
        setActiveScanInterval(null);
        setRunning(false);
        setBatchProgress(null);
        setActiveScanBanner(null);
        setScanSymbolProgress(null);
        const setScanMeta = batchIv === "1wk" ? setWeeklyScanMeta : setDailyScanMeta;
        setScanMeta((prev) => (prev ? { ...prev, running: false } : null));
        if (nextIdx < batches.length) {
          const partial: BatchScanJob = { ...jobBase, nextBatchIndex: nextIdx, savedAt: Date.now() };
          saveBatchScanJob(batchIv, partial);
          setPendingBatchJobs((prev) => ({ ...prev, [batchIv]: partial }));
        }
      }
    },
    [csvSymbolPool.length, pushScanLog, reconcileStaleScanState, scanBatchSize, startScanTask],
  );

  const stopScan = useCallback(() => {
    if (!scanLockRef.current && !running) return;
    batchAbortRef.current = true;
    esRef.current?.close();
    esRef.current = null;
    activeScanRejectRef.current?.(new Error("用户停止"));
    activeScanRejectRef.current = null;
    scanLockRef.current = false;
    const iv = runningTaskIntervalRef.current ?? "1d";
    const setScanMeta = iv === "1wk" ? setWeeklyScanMeta : setDailyScanMeta;
    runningTaskIntervalRef.current = null;
    setActiveScanInterval(null);
    setRunning(false);
    setBatchProgress(null);
    setActiveScanBanner(null);
    setScanSymbolProgress(null);
    setScanMeta((prev) => (prev ? { ...prev, running: false } : null));
    pushScanLog("已停止扫描（页面已解锁；分批任务可点「续扫」）");
  }, [pushScanLog, running]);

  const resumeBatchedScan = useCallback(async () => {
    const iv = intervalForTab();
    const job = pendingBatchJobs[iv] ?? loadBatchScanJob(iv);
    if (!job) {
      pushScanLog(`没有可续扫的${iv === "1wk" ? "周线" : "日线"}分批任务`);
      return;
    }
    setScanBatchSize(job.scanBatchSize);
    await runBatchedScan(job.pool, job.bodyTemplate, job.labelPrefix, {
      startBatchIndex: job.nextBatchIndex,
      preserveHits: true,
    });
  }, [intervalForTab, pendingBatchJobs, pushScanLog, runBatchedScan]);

  const discardPendingBatchJob = useCallback(() => {
    const iv = intervalForTab();
    clearBatchScanJob(iv);
    setPendingBatchJobs((prev) => ({ ...prev, [iv]: null }));
    pushScanLog(`已清除${iv === "1wk" ? "周线" : "日线"}未完成的断点续扫任务`);
  }, [intervalForTab, pushScanLog]);

  const runBatchedFromCsvPool = useCallback(
    async (scanMode: string, label: string) => {
      if (!csvSymbolPool.length) {
        pushScanLog("CSV 股票池为空：请先在上方导入 CSV");
        return;
      }
      const iv = intervalForTab();
      const merged = parseScanBodyText(scanBody);
      const { symbols: _s, universe: _u, ...rest } = merged;
      await runBatchedScan(
        csvSymbolPool,
        {
          ...rest,
          preferCsvPool: true,
          intersect_with_indicators: merged.intersect_with_indicators !== false,
          scan_mode: scanMode,
          interval: iv,
        },
        label,
      );
    },
    [csvSymbolPool, intervalForTab, pushScanLog, runBatchedScan, scanBody],
  );

  const runScan = useCallback(
    async (overrideBody?: Record<string, unknown>) => {
      reconcileStaleScanState();
      const mergedBody = overrideBody ?? parseScanBodyText(scanBody);
      if (overrideBody) setScanBody(stringifyScanBody(mergedBody));
      const useCsv =
        csvSymbolPool.length > 0 &&
        (String(mergedBody.universe ?? "").toUpperCase() === "CUSTOM" ||
          mergedBody.preferCsvPool === true);
      const pool = useCsv ? csvSymbolPool : [];
      const { body, poolLabel } = buildScanBodyWithCsvPool(mergedBody, pool);
      await startScanTask(body, poolLabel);
    },
    [buildScanBodyWithCsvPool, csvSymbolPool, reconcileStaleScanState, scanBody, startScanTask],
  );

  const runGreenToRedSatScan = useCallback(async () => {
    if (!csvSymbolPool.length) {
      pushScanLog("CSV 股票池为空：请先导入 CSV");
      return;
    }
    const iv = intervalForTab();
    const { body, poolLabel } = buildScanBodyWithCsvPool(
      {
        ...SCAN_DEFAULT_BODY,
        intersect_with_indicators: true,
        scan_mode: "green_to_red_sat",
        max_symbols: scanBatchSize,
        interval: iv,
      },
      csvSymbolPool,
    );
    await startScanTask(body, poolLabel);
  }, [buildScanBodyWithCsvPool, csvSymbolPool, intervalForTab, pushScanLog, scanBatchSize, startScanTask]);

  const runBatchedGreenToRedSatScan = useCallback(async () => {
    try {
      await runBatchedFromCsvPool("green_to_red_sat", `专项（绿转红+饱和 · CSV ${csvSymbolPool.length} 只）`);
    } catch (e) {
      pushScanLog(String(e));
    }
  }, [csvSymbolPool.length, pushScanLog, runBatchedFromCsvPool]);

  const runBatchedGreenToRedSatStrictScan = useCallback(async () => {
    try {
      await runBatchedFromCsvPool(
        "green_to_red_sat_strict",
        `专项（绿转红+饱和·严格 · CSV ${csvSymbolPool.length} 只）`,
      );
    } catch (e) {
      pushScanLog(String(e));
    }
  }, [csvSymbolPool.length, pushScanLog, runBatchedFromCsvPool]);

  const runBatchedGreenToRedSatUniverseScan = useCallback(async () => {
    try {
      const u = greenSatUniverse.trim().toUpperCase() || "ALL_US";
      pushScanLog(`正在拉取 ${u} 完整列表…`);
      const pool = await fetchUniverseFullPool(u);
      if (!pool.length) {
        pushScanLog(`${u} 列表为空`);
        return;
      }
      pushScanLog(`全市场专项：${u} 共 ${pool.length} 只，将分批扫描（无 OHLCV 的代码会跳过，不中断）`);
      await runBatchedScan(
        pool,
        {
          intersect_with_indicators: true,
          scan_mode: "green_to_red_sat",
          interval: intervalForTab(),
          universe: u,
        },
        `专项（绿转红+饱和 · ${u}）`,
      );
    } catch (e) {
      pushScanLog(String(e));
    }
  }, [fetchUniverseFullPool, greenSatUniverse, intervalForTab, pushScanLog, runBatchedScan]);

  const runMidGreenDetachScan = useCallback(async () => {
    if (!csvSymbolPool.length) {
      pushScanLog("CSV 股票池为空：请先导入 CSV");
      return;
    }
    const iv = intervalForTab();
    const { body, poolLabel } = buildScanBodyWithCsvPool(
      {
        ...SCAN_DEFAULT_BODY,
        intersect_with_indicators: true,
        scan_mode: "mid_green_detach",
        max_symbols: scanBatchSize,
        interval: iv,
      },
      csvSymbolPool,
    );
    await startScanTask(body, poolLabel);
  }, [buildScanBodyWithCsvPool, csvSymbolPool, intervalForTab, pushScanLog, scanBatchSize, startScanTask]);

  const runBatchedMidGreenDetachScan = useCallback(async () => {
    try {
      await runBatchedFromCsvPool(
        "mid_green_detach",
        `专项（绿区脱离下轨 · CSV ${csvSymbolPool.length} 只）`,
      );
    } catch (e) {
      pushScanLog(String(e));
    }
  }, [csvSymbolPool.length, pushScanLog, runBatchedFromCsvPool]);

  const runBatchedMidGreenDetachUniverseScan = useCallback(async () => {
    try {
      const u = greenSatUniverse.trim().toUpperCase() || "ALL_US";
      pushScanLog(`正在拉取 ${u} 完整列表…`);
      const pool = await fetchUniverseFullPool(u);
      if (!pool.length) {
        pushScanLog(`${u} 列表为空`);
        return;
      }
      pushScanLog(`全市场专项：${u} 共 ${pool.length} 只（绿区脱离下轨）`);
      await runBatchedScan(
        pool,
        {
          intersect_with_indicators: true,
          scan_mode: "mid_green_detach",
          interval: intervalForTab(),
          universe: u,
        },
        `专项（绿区脱离下轨 · ${u}）`,
      );
    } catch (e) {
      pushScanLog(String(e));
    }
  }, [fetchUniverseFullPool, greenSatUniverse, intervalForTab, pushScanLog, runBatchedScan]);

  const runMidRedDetachScan = useCallback(async () => {
    if (!csvSymbolPool.length) {
      pushScanLog("CSV 股票池为空：请先导入 CSV");
      return;
    }
    const iv = intervalForTab();
    const { body, poolLabel } = buildScanBodyWithCsvPool(
      {
        ...SCAN_DEFAULT_BODY,
        intersect_with_indicators: true,
        scan_mode: "mid_red_detach",
        max_symbols: scanBatchSize,
        interval: iv,
      },
      csvSymbolPool,
    );
    await startScanTask(body, poolLabel);
  }, [buildScanBodyWithCsvPool, csvSymbolPool, intervalForTab, scanBatchSize, startScanTask]);

  const runBatchedMidRedDetachScan = useCallback(async () => {
    try {
      await runBatchedFromCsvPool(
        "mid_red_detach",
        `专项（红区脱离上轨 · CSV ${csvSymbolPool.length} 只）`,
      );
    } catch (e) {
      pushScanLog(String(e));
    }
  }, [csvSymbolPool.length, pushScanLog, runBatchedFromCsvPool]);

  const runBatchedMidRedDetachUniverseScan = useCallback(async () => {
    try {
      const u = greenSatUniverse.trim().toUpperCase() || "ALL_US";
      pushScanLog(`正在拉取 ${u} 完整列表…`);
      const pool = await fetchUniverseFullPool(u);
      if (!pool.length) {
        pushScanLog(`${u} 列表为空`);
        return;
      }
      pushScanLog(`全市场专项：${u} 共 ${pool.length} 只（红区脱离上轨）`);
      await runBatchedScan(
        pool,
        {
          intersect_with_indicators: true,
          scan_mode: "mid_red_detach",
          interval: intervalForTab(),
          universe: u,
        },
        `专项（红区脱离上轨 · ${u}）`,
      );
    } catch (e) {
      pushScanLog(String(e));
    }
  }, [fetchUniverseFullPool, greenSatUniverse, intervalForTab, pushScanLog, runBatchedScan]);

  const runBatchedDefaultScan = useCallback(
    async (overrideBody?: Record<string, unknown>) => {
      try {
        reconcileStaleScanState();
        const mergedBody = overrideBody ?? parseScanBodyText(scanBody);
        if (overrideBody) setScanBody(stringifyScanBody(mergedBody));
        const scanIv = scanIntervalFromBody(mergedBody);
        clearScanHitsForInterval(scanIv);
        pushScanLog(`开始新扫描，已清空${scanIv === "1wk" ? "周线" : "日线"}命中列表`);

        let pool: string[] = [];
        let label = "默认扫描";
        if (mergedBody.preferCsvPool === true || String(mergedBody.universe ?? "").toUpperCase() === "CUSTOM") {
          pool = csvSymbolPool.length
            ? [...csvSymbolPool]
            : Array.isArray(mergedBody.symbols)
              ? (mergedBody.symbols as unknown[]).map((s) => String(s).toUpperCase())
              : [];
          label = pool.length ? `CSV（${pool.length} 只）` : "CUSTOM";
        } else {
          const u = String(mergedBody.universe ?? "SP500");
          pushScanLog(`正在拉取 ${u} 完整列表…`);
          pool = await fetchUniverseFullPool(u);
          label = u;
        }
        if (!pool.length) {
          pushScanLog("股票池为空");
          return;
        }
        const intersect = mergedBody.intersect_with_indicators !== false;
        const { symbols: _drop, universe: _u, preferCsvPool: _p, ...rest } = mergedBody;
        await runBatchedScan(
          pool,
          {
            ...rest,
            intersect_with_indicators: intersect,
            scan_mode: mergedBody.scan_mode ?? "default",
            interval: scanIv,
          },
          label,
        );
      } catch (e) {
        pushScanLog(String(e));
      }
    },
    [clearScanHitsForInterval, csvSymbolPool, fetchUniverseFullPool, pushScanLog, reconcileStaleScanState, runBatchedScan, scanBody],
  );

  const runScanPreset = useCallback(
    (cfg: Record<string, unknown>, mode: "single" | "batch") => {
      reconcileStaleScanState();
      if (running) {
        pushScanLog(
          `当前${activeScanInterval === "1wk" ? "周线" : "日线"}扫描进行中，请先点「停止扫描」`,
        );
        return;
      }
      const merged = {
        ...SCAN_DEFAULT_BODY,
        ...cfg,
        max_symbols: cfg.max_symbols ?? scanBatchSize,
        interval: cfg.interval ?? intervalForTab(),
      };
      setScanBody(stringifyScanBody(merged));
      if (mode === "batch") void runBatchedDefaultScan(merged);
      else void runScan(merged);
    },
    [activeScanInterval, intervalForTab, pushScanLog, reconcileStaleScanState, runBatchedDefaultScan, runScan, running, scanBatchSize],
  );

  const runDailyScanLesson = useCallback(
    (target: "SP500" | "CSV", interval: ScanInterval = "1d") => {
      const ivLabel = interval === "1wk" ? "周线" : "日线";
      pushScanLog(`[日课] 开始 · ${target === "CSV" ? "CSV 股票池" : "SP500"} · ${ivLabel}系统推荐扫描`);
      if (warmupStatus?.running) {
        pushScanLog("[日课] 预热仍在进行，扫描会较慢但仍可运行");
      } else if (
        !warmupStatus?.finishedAt ||
        Date.now() - Number(warmupStatus.finishedAt) > 36 * 3600000
      ) {
        pushScanLog("[日课] 提示：若偏慢可先点「收盘预热」或日课区的「仅预热」");
      }
      if (target === "CSV") {
        if (!csvSymbolPool.length) {
          pushScanLog("[日课] CSV 股票池为空，请从 Finviz 或本页上传 CSV");
          setCsvPoolMsg("日课中止：CSV 股票池为空");
          return;
        }
        runScanPreset(
          {
            universe: "CUSTOM",
            preferCsvPool: true,
            intersect_with_indicators: true,
            interval,
          },
          "batch",
        );
      } else {
        runScanPreset({ universe: "SP500", intersect_with_indicators: true, interval }, "batch");
      }
      pushScanLog("[日课] 扫描已启动；完成后在命中表点「追踪」，再到「验证 → 信号追踪器」看胜率");
    },
    [csvSymbolPool.length, pushScanLog, runScanPreset, warmupStatus?.finishedAt, warmupStatus?.running],
  );

  const gotoTrackerValidate = useCallback(() => {
    setTab("validate");
    setValidateSub("tracker");
  }, []);

  const addPortfolio = async () => {
    setMsg("");
    const sym = psym.trim().toUpperCase();
    if (!sym) return;
    const sharesRaw = pshares.trim();
    const costRaw = pcost.trim();
    const shares = sharesRaw ? Number(sharesRaw) : null;
    const cost_basis = costRaw ? Number(costRaw) : null;
    if (sharesRaw && (!Number.isFinite(shares!) || shares! <= 0)) {
      setMsg("股数须为正数");
      return;
    }
    if (costRaw && (!Number.isFinite(cost_basis!) || cost_basis! <= 0)) {
      setMsg("成本须为正数");
      return;
    }
    const r = await fetch("/api/portfolio/", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symbol: sym, shares, cost_basis }),
    });
    const t = await r.text();
    if (!r.ok) {
      setMsg(parseApiErrorText(t));
      return;
    }
    const row = JSON.parse(t) as PortfolioRow;
    setPortfolio((prev) => {
      const filtered = prev.filter((p) => p.symbol.toUpperCase() !== sym);
      return sortPortfolioRows([row, ...filtered]);
    });
    setPsym("");
    setPshares("");
    setPcost("");
    dataFetchedAt.current.portfolio = 0;
    dataFetchedAt.current.portfolioSellScan = 0;
  };

  const openPortfolioPositionEdit = (p: PortfolioRow) => {
    setPortfolioPositionEdit({
      id: p.id,
      symbol: p.symbol,
      shares: p.shares != null && Number.isFinite(p.shares) ? String(p.shares) : "",
      cost_basis: p.cost_basis != null && Number.isFinite(p.cost_basis) ? String(p.cost_basis) : "",
    });
    setPortfolioPositionMsg("");
  };

  const savePortfolioPositionEdit = async () => {
    if (!portfolioPositionEdit) return;
    const sharesRaw = portfolioPositionEdit.shares.trim();
    const costRaw = portfolioPositionEdit.cost_basis.trim();
    const shares = sharesRaw ? Number(sharesRaw) : null;
    const cost_basis = costRaw ? Number(costRaw) : null;
    if (sharesRaw && (!Number.isFinite(shares!) || shares! <= 0)) {
      setPortfolioPositionMsg("股数须为正数");
      return;
    }
    if (costRaw && (!Number.isFinite(cost_basis!) || cost_basis! <= 0)) {
      setPortfolioPositionMsg("成本须为正数");
      return;
    }
    if (!sharesRaw && !costRaw) {
      setPortfolioPositionMsg("请至少填写股数或成本");
      return;
    }
    try {
      const r = await fetch(`/api/portfolio/${portfolioPositionEdit.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...(sharesRaw ? { shares } : {}),
          ...(costRaw ? { cost_basis } : {}),
        }),
      });
      const raw = await r.text();
      if (!r.ok) throw new Error(parseApiErrorText(raw));
      const row = JSON.parse(raw) as PortfolioRow;
      setPortfolio((prev) => prev.map((it) => (it.id === row.id ? { ...it, ...row } : it)));
      setPortfolioPositionEdit(null);
    } catch (e) {
      setPortfolioPositionMsg(String(e));
    }
  };

  const requestDeletePortfolio = (id: string, symbol: string) => {
    setPendingDelete({ kind: "portfolio", id, symbol });
  };

  const requestDeleteWatchlist = (id: string, symbol: string) => {
    setPendingDelete({ kind: "watchlist", id, symbol });
  };

  const pumpDeleteQueue = useCallback(async () => {
    if (deletePumpRunningRef.current) return;
    deletePumpRunningRef.current = true;
    try {
      while (deleteQueueRef.current.length > 0) {
        const item = deleteQueueRef.current.shift()!;
        try {
          const url =
            item.kind === "watchlist" ? `/api/watchlist/${item.id}` : `/api/portfolio/${item.id}`;
          const r = await fetch(url, { method: "DELETE" });
          if (!r.ok) {
            const errText = await r.text();
            setMsg(parseApiErrorText(errText));
            if (item.kind === "watchlist") await loadWatchlist(true);
            else await loadPortfolio(true);
          }
        } catch (e) {
          setMsg(String(e));
          if (item.kind === "watchlist") await loadWatchlist(true);
          else await loadPortfolio(true);
        }
      }
    } finally {
      deletePumpRunningRef.current = false;
    }
  }, [loadPortfolio, loadWatchlist]);

  const confirmPendingDelete = async () => {
    if (!pendingDelete) return;
    const item = pendingDelete;
    setPendingDelete(null);
    if (item.kind === "portfolio") {
      setPortfolio((rows) => rows.filter((p) => p.id !== item.id));
    } else {
      setWl((rows) => rows.filter((w) => w.id !== item.id));
    }
    deleteQueueRef.current.push(item);
    void pumpDeleteQueue();
  };

  const saveWatchlistNote = async (id: string) => {
    const note = wlNoteDraft.trim();
    try {
      const r = await fetch(`/api/watchlist/${id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ note: note || null }),
      });
      if (!r.ok) {
        setMsg(await r.text());
        return;
      }
      setWl((rows) => rows.map((w) => (w.id === id ? { ...w, note: note || null } : w)));
      setWlNoteEditId(null);
      setWlNoteDraft("");
    } catch (e) {
      setMsg(String(e));
    }
  };

  const savePortfolioNote = async (id: string) => {
    const note = pfNoteDraft.trim();
    try {
      const r = await fetch(`/api/portfolio/${id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ note: note || null }),
      });
      if (!r.ok) {
        setMsg(await r.text());
        return;
      }
      setPortfolio((rows) => rows.map((p) => (p.id === id ? { ...p, note: note || null } : p)));
      setPfNoteEditId(null);
      setPfNoteDraft("");
    } catch (e) {
      setMsg(String(e));
    }
  };

  const reorderWatchlistRows = async (fromId: string, toId: string) => {
    if (!fromId || !toId || fromId === toId) return;
    const fromIdx = wl.findIndex((w) => w.id === fromId);
    const toIdx = wl.findIndex((w) => w.id === toId);
    if (fromIdx < 0 || toIdx < 0) return;
    const next = [...wl];
    const [moved] = next.splice(fromIdx, 1);
    next.splice(toIdx, 0, moved);
    const withOrder = next.map((w, i) => ({ ...w, sort_order: i }));
    const prevWl = wl;
    setWlSortField("");
    setWl(withOrder);
    try {
      const r = await fetch("/api/watchlist/reorder", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ids: withOrder.map((w) => w.id) }),
      });
      if (!r.ok) {
        setWl(prevWl);
        setMsg(await r.text());
      }
    } catch (e) {
      setWl(prevWl);
      setMsg(String(e));
    }
  };

  const addWl = async () => {
    const res = await addWlSymbol(wlsym);
    if (res.ok) setWlsym("");
  };

  const saveSettings = async () => {
    setSettingsMsg("");
    try {
      const patch = JSON.parse(settingsText || "{}") as Record<string, unknown>;
      if (sellCatalog.length > 0) {
        const prev =
          patch["sellSignalToggles"] &&
          typeof patch["sellSignalToggles"] === "object" &&
          !Array.isArray(patch["sellSignalToggles"])
            ? { ...(patch["sellSignalToggles"] as Record<string, unknown>) }
            : {};
        const merged: Record<string, unknown> = { ...prev };
        for (const it of sellCatalog) {
          merged[it.id] = sellToggles[it.id] ?? true;
        }
        patch["sellSignalToggles"] = merged;
      }
      const r = await fetch("/api/settings/", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ patch }),
      });
      if (!r.ok) {
        setSettingsMsg(await r.text());
        return;
      }
      const j = (await r.json()) as { prefs?: Record<string, unknown> };
      const prefs = j.prefs ?? {};
      setSettingsText(JSON.stringify(prefs, null, 2));
      applyPrefsTheme(j.prefs);
      const rawSt = prefs["sellSignalToggles"];
      if (sellCatalog.length > 0) {
        setSellToggles((prev) => {
          const next = { ...prev };
          for (const it of sellCatalog) {
            let on = true;
            if (rawSt && typeof rawSt === "object" && !Array.isArray(rawSt) && it.id in (rawSt as Record<string, unknown>)) {
              on = Boolean((rawSt as Record<string, unknown>)[it.id]);
            }
            next[it.id] = on;
          }
          return next;
        });
      }
    } catch (e) {
      setSettingsMsg(String(e));
    }
  };

  const btn = (id: Tab, label: string) => (
    <button
      type="button"
      onClick={() => setTab(id)}
      style={{
        marginRight: 8,
        fontWeight: tab === id ? 700 : 400,
        border:
          tab === id
            ? theme === "dark"
              ? "2px solid #aaa"
              : "2px solid #333"
            : theme === "dark"
              ? "1px solid #555"
              : "1px solid #ccc",
        background: theme === "dark" ? "#1e1e1e" : undefined,
        color: theme === "dark" ? "#eaeaea" : undefined,
      }}
    >
      {label}
    </button>
  );

  const muted = theme === "dark" ? "#b8b8b8" : "#444";
  const dim = theme === "dark" ? "#9a9a9a" : "#555";
  const shell: CSSProperties =
    theme === "dark"
      ? {
          fontFamily: "system-ui",
          padding: "16px 20px",
          width: "100%",
          maxWidth: "100%",
          boxSizing: "border-box",
          minHeight: "100vh",
          background: "#121212",
          color: "#eaeaea",
        }
      : {
          fontFamily: "system-ui",
          padding: "16px 20px",
          width: "100%",
          maxWidth: "100%",
          boxSizing: "border-box",
          minHeight: "100vh",
        };

  return (
    <div style={shell}>
      <div
        style={{
          position: "sticky",
          top: 0,
          zIndex: 200,
          background: theme === "dark" ? "#121212" : "#fff",
          paddingBottom: 10,
          marginBottom: 8,
          borderBottom: theme === "dark" ? "1px solid #333" : "1px solid #e0e0e0",
        }}
      >
      <h1 style={{ fontSize: "1.25rem", marginTop: 0 }}>US Stock Screener（MVP）</h1>
      <p style={{ color: muted, fontSize: 14, marginTop: 0 }}>
        后端：<code>uvicorn main:app --reload --host 127.0.0.1 --port 8004</code>（<code>backend</code>）。数据默认在{" "}
        <code>%LOCALAPPDATA%\us-stock-screener\data.db</code>（可用环境变量 <code>DATA_DIR</code> 覆盖）。
      </p>
      <div style={{ marginBottom: 0 }}>
        {btn("scan", "日线扫描")}
        {btn("weeklyScan", "周线扫描")}
        {btn("portfolio", "持仓")}
        {btn("watchlist", "自选股")}
        {btn("chart", "K线")}
        {btn("finviz", "Finviz筛选")}
        {btn("pipeline", "自动买点")}
        <button
          type="button"
          onClick={() => setTab("validate")}
          style={{
            marginRight: 8,
            fontWeight: tab === "validate" ? 700 : 400,
            border:
              tab === "validate"
                ? theme === "dark"
                  ? "2px solid #aaa"
                  : "2px solid #333"
                : theme === "dark"
                  ? "1px solid #555"
                  : "1px solid #ccc",
            background: theme === "dark" ? "#1e1e1e" : undefined,
            color: theme === "dark" ? "#eaeaea" : undefined,
          }}
        >
          📊 验证
        </button>
        {btn("settings", "设置")}
      </div>
      </div>
      {tab === "validate" ? (
        <div style={{ marginBottom: 12, display: "flex", gap: 8 }}>
          <button
            type="button"
            onClick={() => setValidateSub("tracker")}
            style={{
              fontWeight: validateSub === "tracker" ? 700 : 400,
              border: validateSub === "tracker" ? "2px solid #2e7d32" : "1px solid #ccc",
              padding: "4px 10px",
              fontSize: 13,
            }}
          >
            信号追踪器
          </button>
          <button
            type="button"
            onClick={() => setValidateSub("backtest")}
            style={{
              fontWeight: validateSub === "backtest" ? 700 : 400,
              border: validateSub === "backtest" ? "2px solid #2e7d32" : "1px solid #ccc",
              padding: "4px 10px",
              fontSize: 13,
            }}
          >
            回测工具
          </button>
        </div>
      ) : null}

      {(tab === "scan" || tab === "weeklyScan") && (
        <>
          {tab === "weeklyScan" ? (
            <p style={{ fontSize: 13, color: dim, marginBottom: 12, lineHeight: 1.55 }}>
              <strong>周线扫描</strong>：CSV 池、专项（绿转红+饱和）、系统推荐、命中表均按<strong>周线 K 线</strong>计算，与日线扫描分开保存。
              日课流程请在「日线扫描」页完成。
            </p>
          ) : null}
          {running ? (
            <ScanRunningBanner
              theme={theme}
              mainLine={scanBannerMainLine}
              subLine={scanBannerSubLine}
              onStop={stopScan}
            />
          ) : null}
          {!runningOnPage && pendingBatchJobOnPage ? (
            <div
              style={{
                marginBottom: 12,
                padding: "10px 12px",
                borderRadius: 6,
                border: theme === "dark" ? "1px solid #1565c0" : "1px solid #90caf9",
                background: theme === "dark" ? "#0d1a2a" : "#e3f2fd",
                fontSize: 12,
                lineHeight: 1.55,
              }}
            >
              <strong>未完成的{scanIntervalOnPage === "1wk" ? "周线" : "日线"}分批扫描：</strong>
              {pendingBatchJobOnPage.labelPrefix} · 共 {pendingBatchJobOnPage.pool.length} 只 · 下一批{" "}
              {pendingBatchJobOnPage.nextBatchIndex + 1} /{" "}
              {Math.ceil(pendingBatchJobOnPage.pool.length / pendingBatchJobOnPage.scanBatchSize)}
              <div style={{ marginTop: 8, display: "flex", flexWrap: "wrap", gap: 8 }}>
                <button type="button" onClick={() => void resumeBatchedScan()}>
                  续扫
                </button>
                <button type="button" onClick={discardPendingBatchJob}>
                  清除断点
                </button>
              </div>
            </div>
          ) : null}
          {tab === "scan" ? (
          <ScanDailyWorkflowCard
            theme={theme}
            dim={dim}
            running={runningOnPage}
            warmupStatus={warmupStatus}
            scanHitCount={hitsOnScanPage.length}
            triBuyCount={recommendedBuys.length}
            csvPoolCount={csvSymbolPool.length}
            trackerCount={trackerSyms.size}
            lastScanMeta={lastScanMetaOnPage}
            interval="1d"
            onRunLesson={(t) => runDailyScanLesson(t, "1d")}
            onStartWarmup={() => void startWarmupNow()}
            onGotoTracker={gotoTrackerValidate}
          />
          ) : null}
          <WarmupCard
            theme={theme}
            dim={dim}
            warmupStatus={warmupStatus}
            warmupConfig={warmupConfig}
            warmupMsg={warmupMsg}
            greenSatUniverse={greenSatUniverse}
            onStart={() => void startWarmupNow()}
            onCancel={() => void cancelWarmup()}
            onRefresh={() => void loadWarmupStatus()}
          />
          <CsvSymbolPoolPanel
            theme={theme}
            dim={dim}
            symbols={csvSymbolPool}
            importedAt={csvSymbolPoolImportedAt}
            onSymbolsChange={updateCsvSymbolPool}
            msg={csvPoolMsg}
            onMsgChange={setCsvPoolMsg}
          />

          <GreenToRedSatPanel
            theme={theme}
            dim={dim}
            muted={muted}
            running={runningOnPage}
            batchProgress={batchProgressOnPage}
            scanBatchSize={scanBatchSize}
            onScanBatchSizeChange={setScanBatchSize}
            csvPoolCount={csvSymbolPool.length}
            onRunCsvSingle={() => void runGreenToRedSatScan()}
            onRunCsvBatched={() => void runBatchedGreenToRedSatScan()}
            onRunCsvBatchedStrict={() => void runBatchedGreenToRedSatStrictScan()}
            greenSatUniverse={greenSatUniverse}
            onGreenSatUniverseChange={setGreenSatUniverse}
            onRunUniverseBatched={() => void runBatchedGreenToRedSatUniverseScan()}
            greenToRedSatHits={greenToRedSatHits}
            grsPartialRows={grsPartialRowsOnPage}
            grsGreenToRedList={grsGreenToRedList}
            grsSatHotList={grsSatHotList}
            grsSatAppearedList={grsSatAppearedList}
            lastScanMeta={lastScanMetaOnPage}
            interval={scanIntervalOnPage}
            onExportHits={exportGreenToRedSatCsv}
            onExportPartial={exportGrsPartialCsv}
            onGotoChart={gotoStockChart}
            onAddToWatchlist={(symbol) => void addGrsToWatchlist(symbol)}
            wlAddBusy={wlAddBusy}
            watchlistSyms={watchlistSyms}
            midGreenDetachHits={midGreenDetachHits}
            onRunMidGreenDetachCsvSingle={() => void runMidGreenDetachScan()}
            onRunMidGreenDetachCsvBatched={() => void runBatchedMidGreenDetachScan()}
            onRunMidGreenDetachUniverseBatched={() => void runBatchedMidGreenDetachUniverseScan()}
            onExportMidGreenDetachHits={exportMidGreenDetachCsv}
            onAddMidGreenDetachToWatchlist={(symbol) => void addMidGreenDetachToWatchlist(symbol)}
            midRedDetachHits={midRedDetachHits}
            onRunMidRedDetachCsvSingle={() => void runMidRedDetachScan()}
            onRunMidRedDetachCsvBatched={() => void runBatchedMidRedDetachScan()}
            onRunMidRedDetachUniverseBatched={() => void runBatchedMidRedDetachUniverseScan()}
            onExportMidRedDetachHits={exportMidRedDetachCsv}
            onAddMidRedDetachToWatchlist={(symbol) => void addMidRedDetachToWatchlist(symbol)}
            onAddMidRedDetachToPortfolio={(symbol) => void addMidRedDetachToPortfolio(symbol)}
            pfAddBusy={pfAddBusy}
          />

          <div
            style={{
              marginBottom: 16,
              padding: 12,
              borderRadius: 6,
              border: theme === "dark" ? "1px solid #2e7d32" : "1px solid #81c784",
              background: theme === "dark" ? "#142018" : "#e8f5e9",
            }}
          >
            <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 6, color: theme === "dark" ? "#a5d6a7" : "#1b5e20" }}>
              {scanIntervalOnPage === "1wk" ? "周线" : ""}系统推荐扫描（一键，无需 JSON）
            </div>
            <p style={{ fontSize: 12, color: dim, marginBottom: 10, lineHeight: 1.55 }}>
              按<strong>{scanIntervalOnPage === "1wk" ? "周线" : "日线"}</strong>末根 K 线命中规则：末根{" "}
              <strong>Juece 买 B / 加仓 A / 卖 S / 清盘 C</strong>，或麟龙三指标组合（买：红柱+sat热+上穿36/44；卖：绿柱/MB&lt;0+sat中性+下穿56/71）。
              「分批扫完全部」会扫完整个股票池；建议先完成上方<strong>收盘预热</strong>。扫描时按<strong>末根 K 线日期</strong>自动选择增量范围（隔几天补 5d、隔数月补 1y 等），无需每天打开。
              <strong> 系统推荐买入</strong>仅展示 <code>triBuyHit</code>（三条件同时满足），不含单独 Juece 买B。
            </p>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
              <button
                type="button"
                disabled={runningOnPage}
                onClick={() =>
                  runScanPreset(
                    { universe: "SP500", intersect_with_indicators: true },
                    "batch",
                  )
                }
              >
                SP500 · 分批扫完
              </button>
              <button
                type="button"
                disabled={runningOnPage}
                onClick={() =>
                  runScanPreset(
                    { universe: "SP500", intersect_with_indicators: true },
                    "single",
                  )
                }
              >
                SP500 · 单批试跑
              </button>
              <button
                type="button"
                disabled={runningOnPage}
                onClick={() =>
                  runScanPreset(
                    { universe: "NASDAQ100", intersect_with_indicators: true },
                    "batch",
                  )
                }
              >
                NASDAQ100 · 分批扫完
              </button>
              <button
                type="button"
                disabled={runningOnPage}
                onClick={() =>
                  runScanPreset(
                    { universe: "NASDAQ100", intersect_with_indicators: true },
                    "single",
                  )
                }
              >
                NASDAQ100 · 单批试跑
              </button>
              <button
                type="button"
                disabled={runningOnPage}
                onClick={() =>
                  runScanPreset(
                    { universe: "ALL_US", intersect_with_indicators: true },
                    "batch",
                  )
                }
                style={{ fontWeight: 700 }}
              >
                全市场 · 分批扫完
              </button>
              <button
                type="button"
                disabled={runningOnPage}
                onClick={() =>
                  runScanPreset(
                    { universe: "ALL_US", intersect_with_indicators: true },
                    "single",
                  )
                }
              >
                全市场 · 单批试跑
              </button>
              <button
                type="button"
                disabled={runningOnPage || !csvSymbolPool.length}
                onClick={() =>
                  runScanPreset(
                    { universe: "CUSTOM", preferCsvPool: true, intersect_with_indicators: true },
                    "batch",
                  )
                }
              >
                CSV 池 · 分批扫完
              </button>
              <button
                type="button"
                disabled={runningOnPage || !csvSymbolPool.length}
                onClick={() =>
                  runScanPreset(
                    { universe: "CUSTOM", preferCsvPool: true, intersect_with_indicators: true },
                    "single",
                  )
                }
              >
                CSV 池 · 单批试跑
              </button>
            </div>
          </div>

          <details
            style={{ marginBottom: 12 }}
            open={showAdvancedScanJson}
            onToggle={(e) => setShowAdvancedScanJson((e.target as HTMLDetailsElement).open)}
          >
            <summary style={{ cursor: "pointer", fontWeight: 600, fontSize: 14, marginBottom: 8 }}>
              高级 · JSON 请求体（可选）
            </summary>
          <p style={{ color: muted, fontSize: 13, marginBottom: 8 }}>
            一般用户请用上方面板与一键按钮即可。此处供调试 <code>universe</code>、<code>max_symbols</code> 等参数。
          </p>
          {universeStatsText ? (
            <p style={{ fontSize: 12, color: dim, marginBottom: 8, lineHeight: 1.55 }}>{universeStatsText}</p>
          ) : null}
          {scanEnvHint ? (
            <p
              style={{
                fontSize: 12,
                color: theme === "dark" ? "#ffe082" : "#6d4c00",
                background: theme === "dark" ? "#2a2410" : "#fff8e1",
                border: theme === "dark" ? "1px solid #5d4e1f" : "1px solid #ffe082",
                borderRadius: 6,
                padding: "8px 10px",
                marginBottom: 8,
                lineHeight: 1.55,
              }}
            >
              {scanEnvHint}
            </p>
          ) : null}
          <textarea
            value={scanBody}
            onChange={(e) => setScanBody(e.target.value)}
            spellCheck={false}
            style={{
              width: "100%",
              minHeight: 120,
              fontFamily: "ui-monospace, monospace",
              fontSize: 12,
              marginBottom: 8,
              background: theme === "dark" ? "#1e1e1e" : undefined,
              color: theme === "dark" ? "#eaeaea" : undefined,
              border: theme === "dark" ? "1px solid #444" : undefined,
            }}
          />
          <button
            type="button"
            onClick={(e) => {
              e.preventDefault();
              void runScan();
            }}
            disabled={runningOnPage}
          >
            {runningOnPage && !batchProgressOnPage ? "扫描中…" : "单批扫描（POST /api/scan/start）"}
          </button>
          <button
            type="button"
            onClick={(e) => {
              e.preventDefault();
              void runBatchedDefaultScan();
            }}
            disabled={runningOnPage}
            style={{ marginLeft: 8 }}
          >
            {batchProgressOnPage
              ? `分批扫完全部 ${batchProgressOnPage.current}/${batchProgressOnPage.total}…`
              : "分批扫完全部股票池"}
          </button>
          <span style={{ marginLeft: 10, fontSize: 12, color: dim }}>
            每批
            <input
              type="number"
              min={1}
              max={200}
              value={scanBatchSize}
              onChange={(e) => setScanBatchSize(Math.min(200, Math.max(1, Number(e.target.value) || 50)))}
              style={{ width: 52, margin: "0 4px" }}
              disabled={running}
            />
            只
          </span>
          <p style={{ fontSize: 11, color: dim, marginTop: 8, lineHeight: 1.55 }}>
            <strong>单批</strong>只扫当前池的前 N 只（N = JSON 的 <code>max_symbols</code> 或服务器上限）。
            <strong>分批扫完全部</strong>会按 CSV 股票池 / JSON 的 universe / CUSTOM 列表逐批扫完，命中累加在同一表。
          </p>
          <p style={{ fontSize: 11, color: dim, marginTop: 4, lineHeight: 1.55 }}>
            默认扫描在 <code>intersect_with_indicators:true</code> 时推送：末根 <strong>Juece 穿越</strong>（上穿 36 买B / 44 加仓A；下穿 56 卖S / 71 清盘C），或麟龙三指标组合（<code>triBuyHit</code>：红柱+sat热+上穿36/44；<code>triSellHit</code>：绿柱/MB&lt;0+sat中性+下穿56/71）。
            「系统推荐 · 买入侧」<strong>仅</strong>取 <code>triBuyHit</code>（三指标买），不含单独买B或加仓A。
          </p>
          </details>

          <div
            style={{
              marginTop: 16,
              padding: 12,
              borderRadius: 6,
              border: theme === "dark" ? "1px solid #2e7d32" : "1px solid #a5d6a7",
              background: theme === "dark" ? "#142018" : "#e8f5e9",
            }}
          >
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: 12,
                flexWrap: "wrap",
                marginBottom: 6,
              }}
            >
              <div style={{ fontWeight: 700, fontSize: 14, color: theme === "dark" ? "#c8e6c9" : "#1b5e20" }}>
                {scanIntervalOnPage === "1wk" ? "周线" : ""}系统推荐 · 买入侧（三指标买，按 P 排序）
              </div>
              {recommendedBuys.length > 0 ? (
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                  <button
                    type="button"
                    onClick={() => void exportRecommendedBuysCsv()}
                    style={{ fontSize: 12, padding: "4px 10px" }}
                  >
                    导出推荐 CSV
                  </button>
                  <button
                    type="button"
                    onClick={() => void addAllRecommendedToWatchlist()}
                    disabled={recWlBatchBusy}
                    style={{ fontSize: 12, padding: "4px 10px" }}
                  >
                    {recWlBatchBusy ? "加入中…" : "全部加入自选"}
                  </button>
                </div>
              ) : null}
            </div>
            <p style={{ fontSize: 12, color: dim, marginBottom: 10, lineHeight: 1.55 }}>
              仅 <strong>三指标买</strong>（<code>triBuyHit</code>）：红柱 + sat热 + 末根 Juece 上穿 36/44，三条件须同时满足。按 <strong>P</strong>{" "}
              从高到低展示全部命中；<strong>形态参考</strong>（结构 / 动能标签，可多标签并存）供决策过滤，不改变三指标判定。
            </p>
            {recommendedBuys.length === 0 ? (
              <p style={{ fontSize: 13, color: muted, margin: 0 }}>
                暂无三指标买。扫描完成但 0 只也属正常；请用上方面板完成一次{scanIntervalOnPage === "1wk" ? "周线" : "日线"}扫描。
              </p>
            ) : (
              <ul style={{ margin: 0, paddingLeft: 18, lineHeight: 1.85 }}>
                {recommendedBuys.map((h) => {
                  const sym = h.symbol.toUpperCase();
                  const inWl = watchlistSyms.has(sym);
                  const adding = wlAddBusy.has(sym);
                  const tracking = trackerAddBusy.has(sym);
                  const inTracker = trackerSyms.has(sym);
                  return (
                  <li key={h.symbol}>
                    <strong>{h.symbol}</strong>{" "}
                    <span style={{ color: dim, fontSize: 12 }}>
                      P={h.p ?? "—"} · J={formatJueceValue(h.juece)} ·{" "}
                      {h.triBuyHit ? "三指标买" : formatScanDecisionLabel(h.scanDecision)}
                      {collectChartTagsFromHit(h).length ? (
                        <>
                          {" "}
                          ·{" "}
                          <span title={formatChartTagsTooltip(h)} style={{ color: theme === "dark" ? "#f0b27a" : "#b45f06" }}>
                            {formatChartTagsLabel(collectChartTagsFromHit(h))}
                          </span>
                        </>
                      ) : null}
                    </span>{" "}
                    <button
                      type="button"
                      onClick={() => gotoStockChart(h.symbol)}
                      style={{
                        marginLeft: 8,
                        fontSize: 12,
                        cursor: "pointer",
                        padding: "2px 8px",
                        borderRadius: 4,
                        border: theme === "dark" ? "1px solid #555" : "1px solid #aaa",
                        background: theme === "dark" ? "#2a2a2a" : "#fff",
                        color: theme === "dark" ? "#eaeaea" : undefined,
                      }}
                    >
                      看 K 线
                    </button>{" "}
                    <button
                      type="button"
                      onClick={() => void quickAddHitToTracker(h)}
                      disabled={tracking || inTracker}
                      style={{
                        marginLeft: 4,
                        fontSize: 12,
                        cursor: tracking || inTracker ? "default" : "pointer",
                        padding: "2px 8px",
                        borderRadius: 4,
                        border: theme === "dark" ? "1px solid #555" : "1px solid #aaa",
                        background: inTracker
                          ? theme === "dark"
                            ? "#1a2433"
                            : "#e3f2fd"
                          : theme === "dark"
                            ? "#2a2a2a"
                            : "#fff",
                        color: inTracker ? (theme === "dark" ? "#90caf9" : "#1565c0") : undefined,
                        opacity: tracking || inTracker ? 0.85 : 1,
                      }}
                      title={inTracker ? "已在信号追踪器" : "加入信号追踪器"}
                    >
                      {tracking ? "加入中…" : inTracker ? "已在追踪" : "加入追踪"}
                    </button>{" "}
                    <button
                      type="button"
                      onClick={() => void addRecommendedToWatchlist(h)}
                      disabled={inWl || adding || recWlBatchBusy}
                      style={{
                        marginLeft: 4,
                        fontSize: 12,
                        cursor: inWl || adding || recWlBatchBusy ? "default" : "pointer",
                        padding: "2px 8px",
                        borderRadius: 4,
                        border: theme === "dark" ? "1px solid #555" : "1px solid #aaa",
                        background: inWl
                          ? theme === "dark"
                            ? "#1a2a1a"
                            : "#f1f8e9"
                          : theme === "dark"
                            ? "#2a2a2a"
                            : "#fff",
                        color: inWl
                          ? theme === "dark"
                            ? "#81c784"
                            : "#2e7d32"
                          : theme === "dark"
                            ? "#eaeaea"
                            : undefined,
                        opacity: inWl || adding || recWlBatchBusy ? 0.85 : 1,
                      }}
                    >
                      {adding ? "加入中…" : inWl ? "已在自选" : "加入自选"}
                    </button>
                  </li>
                  );
                })}
              </ul>
            )}
            <div
              style={{
                marginTop: 14,
                paddingTop: 12,
                borderTop: theme === "dark" ? "1px solid #2e4d32" : "1px solid #c8e6c9",
              }}
            >
              <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 6, color: theme === "dark" ? "#c8e6c9" : "#1b5e20" }}>
                今日买入 · 参考价格区间
              </div>
              <p style={{ fontSize: 11, color: dim, marginBottom: 8, lineHeight: 1.55 }}>
                扫描出现「系统推荐」后会<strong>自动</strong>拉取日线支撑/阻力区间（近期高低点、SMA50、布林、斐波那契）；8% 仅为区间宽度上限。做不做仍以麟龙三指标为准。
              </p>
              <button
                type="button"
                onClick={() => void loadBuyPriceRefs()}
                disabled={buyPzLoading || recommendedBuys.length === 0}
                style={{ marginBottom: buyPzRows.length || buyPzLoading ? 10 : 0 }}
              >
                {buyPzLoading ? "加载价带中…" : "手动刷新价带"}
              </button>
              {buyPzLoading && !buyPzRows.length ? (
                <p style={{ fontSize: 11, color: dim, margin: "0 0 8px" }}>正在为推荐列表计算买入参考价…</p>
              ) : null}
              {buyPzRows.length > 0 ? (
                <table
                  style={{
                    width: "100%",
                    fontSize: 12,
                    borderCollapse: "collapse",
                    background: theme === "dark" ? "#0f1810" : "#fff",
                    border: theme === "dark" ? "1px solid #2e4d32" : "1px solid #c8e6c9",
                  }}
                >
                  <thead>
                    <tr style={{ textAlign: "left", borderBottom: "1px solid #ccc" }}>
                      <th style={{ padding: "6px 8px" }}>代码</th>
                      <th style={{ padding: "6px 8px" }}>日线支撑</th>
                      <th style={{ padding: "6px 8px" }}>现价</th>
                      <th style={{ padding: "6px 8px" }} />
                    </tr>
                  </thead>
                  <tbody>
                    {buyPzRows.map((z) => (
                      <tr key={z.symbol} style={{ borderBottom: theme === "dark" ? "1px solid #333" : "1px solid #eee" }}>
                        <td style={{ padding: "6px 8px" }}>
                          <strong>{z.symbol}</strong>
                        </td>
                        <td style={{ padding: "6px 8px", fontSize: 11, maxWidth: 280, lineHeight: 1.45 }}>
                          {z.ok ? fmtSupportSummary(z) || `${fmtUsd2(z.buyLo)} ~ ${fmtUsd2(z.buyHi)}` : (
                            <span style={{ color: "crimson" }} title={z.error}>
                              {z.error ?? "失败"}
                            </span>
                          )}
                        </td>
                        <td style={{ padding: "6px 8px" }}>{fmtUsd2(z.lastClose)}</td>
                        <td style={{ padding: "6px 8px" }}>
                          <button
                            type="button"
                            onClick={() => gotoStockChart(z.symbol)}
                            style={{ fontSize: 11, padding: "2px 8px", cursor: "pointer" }}
                          >
                            K 线
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : null}
            </div>
          </div>

          {hitsRestoreInfoOnPage ? (
            <div
              style={{
                marginTop: 12,
                marginBottom: 4,
                padding: "8px 12px",
                fontSize: 12,
                borderRadius: 6,
                border: theme === "dark" ? "1px solid #444" : "1px solid #ccc",
                background: theme === "dark" ? "#1a1a1a" : "#f5f5f5",
                display: "flex",
                flexWrap: "wrap",
                alignItems: "center",
                gap: 8,
              }}
            >
              <span>
                <strong>浏览器本地恢复</strong>（非本次扫描进度）：已载入上次保存的{" "}
                <strong>{hitsRestoreInfoOnPage.count}</strong> 条{scanIntervalOnPage === "1wk" ? "周线" : "日线"}
                命中（保存于 {new Date(hitsRestoreInfoOnPage.savedAt).toLocaleString()}，最多保留 500 条）。
                {lastScanMetaOnPage?.scanFinished && lastScanMetaOnPage.symbolCount != null ? (
                  <>
                    {" "}
                    本次扫描已扫 <strong>{lastScanMetaOnPage.symbolCount}</strong> 只。
                  </>
                ) : null}{" "}
                下方「扫描命中」为完整列表；「系统推荐」「专项」仅为子集筛选。
              </span>
              <button
                type="button"
                onClick={() =>
                  scanIntervalOnPage === "1wk"
                    ? setWeeklyScanHitsRestoreInfo(null)
                    : setScanHitsRestoreInfo(null)
                }
                style={{ fontSize: 11, padding: "2px 8px" }}
              >
                知道了
              </button>
            </div>
          ) : null}

          <ScanHitsList
            theme={theme}
            dim={dim}
            scanHits={filteredScanHits}
            totalCount={hitsOnScanPage.length}
            hitFilter={scanHitFilter}
            onHitFilterChange={setScanHitFilter}
            lastScanMeta={lastScanMetaOnPage}
            onExport={exportScanHitsCsv}
            watchlistSyms={watchlistSyms}
            onAddToWatchlist={(h) => void addHitToWatchlist(h)}
            onAddToTracker={openTrackerFromHit}
            wlAddBusy={wlAddBusy}
            trackerAddBusy={trackerAddBusy}
            trackerSyms={trackerSyms}
            buyPzBySym={buyPzBySym}
          />

          <ScanEventLog lines={lines} />

        </>
      )}

      {tab === "portfolio" && (() => {
        const stickyCol: CSSProperties = {
          position: "sticky",
          left: 0,
          zIndex: 3,
          background: theme === "dark" ? "#121212" : "#fff",
          boxShadow: theme === "dark" ? "2px 0 8px rgba(0,0,0,0.45)" : "2px 0 8px rgba(0,0,0,0.08)",
        };
        const stickyColHead: CSSProperties = {
          ...stickyCol,
          zIndex: 5,
        };
        const headBg = theme === "dark" ? "#121212" : "#fff";
        return (
        <div>
          <style>{`.portfolio-body-h-scroll{scrollbar-width:none;-ms-overflow-style:none}.portfolio-body-h-scroll::-webkit-scrollbar{display:none;height:0}`}</style>
          <PortfolioEarningsBanner
            theme={theme}
            dim={dim}
            items={portfolioEarningsInputs}
            onGotoChart={gotoStockChart}
          />
          <div>
          {portfolioSanzuSellAlerts.length > 0 ? (
            <div
              style={{
                marginBottom: 14,
                padding: 12,
                borderRadius: 6,
                border: theme === "dark" ? "1px solid #c62828" : "1px solid #ef9a9a",
                background: theme === "dark" ? "#2a1414" : "#ffebee",
              }}
            >
              <div
                style={{
                  fontWeight: 700,
                  fontSize: 14,
                  marginBottom: 8,
                  color: theme === "dark" ? "#ffcdd2" : "#b71c1c",
                }}
              >
                麟龙三指标 · 卖出提示（{portfolioSanzuSellAlerts.length} 只持仓）
              </div>
              <p style={{ fontSize: 12, color: dim, margin: "0 0 10px", lineHeight: 1.55 }}>
                末根满足：<strong>三指标卖</strong>（绿柱或 MB&lt;0 + sat中性 + Juece下穿56/71），或末根 Juece <strong>卖S / 清盘C</strong>（末根相对前一根的穿越，非盘中瞬时价）。持仓页约每 2 分钟自动重算；盘中 Juece 回升后提示会收回。请结合盘面自行决策，非自动下单指令。
              </p>
              <ul style={{ margin: 0, paddingLeft: 18, lineHeight: 1.85, fontSize: 13 }}>
                {portfolioSanzuSellAlerts.map((p) => {
                  const lbl = portfolioSanzuSellLabel(p);
                  return (
                    <li key={p.id}>
                      <strong>{p.symbol}</strong>{" "}
                      <span
                        style={{
                          color: theme === "dark" ? "#ef9a9a" : "#c62828",
                          fontWeight: 600,
                          fontSize: 12,
                        }}
                        title={portfolioSanzuSellHint(p)}
                      >
                        {lbl}
                        {p.jueceCrossLabels?.length ? ` · ${p.jueceCrossLabels.join("/")}` : ""}
                      </span>
                      <span style={{ color: dim, fontSize: 11, marginLeft: 6 }}>
                        {p.trend ? `中期=${p.trend}` : ""}
                        {p.satSignal ? ` · sat=${p.satSignal}` : ""}
                      </span>
                      <button
                        type="button"
                        onClick={() => gotoStockChart(p.symbol)}
                        style={{ marginLeft: 8, fontSize: 12, padding: "2px 8px", cursor: "pointer" }}
                      >
                        看 K 线
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          ) : null}
          {portfolioMidRedDetachAlerts.length > 0 ? (
            <div
              style={{
                marginBottom: 14,
                padding: 12,
                borderRadius: 6,
                border: theme === "dark" ? "1px solid #ad1457" : "1px solid #f48fb1",
                background: theme === "dark" ? "#2a1018" : "#fce4ec",
              }}
            >
              <div
                style={{
                  fontWeight: 700,
                  fontSize: 14,
                  marginBottom: 8,
                  color: theme === "dark" ? "#f48fb1" : "#880e4f",
                }}
              >
                中期方向线 · 红区脱离上轨（{portfolioMidRedDetachAlerts.length} 只持仓）
              </div>
              <p style={{ fontSize: 12, color: dim, margin: "0 0 10px", lineHeight: 1.55 }}>
                末根仍在红区（DIFF&gt;0），DIFF 回落，且与 UPPER 间距 &gt; 0.5 并继续拉大——常对应阶段高点附近的<strong>卖出参考</strong>。请结合麟龙三指标卖与其它信号综合判断。
              </p>
              <ul style={{ margin: 0, paddingLeft: 18, lineHeight: 1.85, fontSize: 13 }}>
                {portfolioMidRedDetachAlerts.map((p) => (
                  <li
                    key={p.id}
                    style={detachStreakHighlightLiStyle(theme, "red", p.midRedDetachConsecutiveDays)}
                  >
                    <strong
                      style={
                        isDetachStreakHighlighted(p.midRedDetachConsecutiveDays)
                          ? { color: theme === "dark" ? "#f8bbd0" : "#880e4f" }
                          : undefined
                      }
                    >
                      {p.symbol}
                    </strong>
                    <span
                      style={{
                        marginLeft: 8,
                        fontSize: 12,
                        color: theme === "dark" ? "#f48fb1" : "#ad1457",
                        fontWeight: 600,
                        ...detachStreakHighlightTextStyle(theme, "red", p.midRedDetachConsecutiveDays),
                      }}
                    >
                      红区脱离上轨
                      {(p.midRedDetachConsecutiveDays ?? 0) > 0 ? (
                        <>
                          {` · 连续第 ${p.midRedDetachConsecutiveDays} 天`}
                          {isDetachStreakHighlighted(p.midRedDetachConsecutiveDays) ? " ★" : ""}
                        </>
                      ) : null}
                    </span>
                    <span style={{ color: dim, fontSize: 11, marginLeft: 6 }}>
                      {p.trend ? `中期=${p.trend}` : ""}
                      {p.satSignal ? ` · sat=${p.satSignal}` : ""}
                    </span>
                    <button
                      type="button"
                      onClick={() => gotoStockChart(p.symbol)}
                      style={{ marginLeft: 8, fontSize: 12, padding: "2px 8px", cursor: "pointer" }}
                    >
                      看 K 线
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {portfolioBacktestSellAlerts.length > 0 ? (
            <div
              style={{
                marginBottom: 14,
                padding: 12,
                borderRadius: 6,
                border: theme === "dark" ? "1px solid #e65100" : "1px solid #ffcc80",
                background: theme === "dark" ? "#2a1a10" : "#fff3e0",
              }}
            >
              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 8,
                  marginBottom: portfolioBacktestSellOpen ? 8 : 0,
                }}
              >
                <div
                  style={{
                    fontWeight: 700,
                    fontSize: 14,
                    color: theme === "dark" ? "#ffcc80" : "#e65100",
                  }}
                >
                  回测集中卖出 · 参考（{portfolioBacktestSellAlerts.length} 只）
                </div>
                <button
                  type="button"
                  onClick={() => setPortfolioBacktestSellOpen((v) => !v)}
                  style={{ fontSize: 12, padding: "4px 10px" }}
                >
                  {portfolioBacktestSellOpen ? "收起" : "展开明细"}
                </button>
              </div>
              {!portfolioBacktestSellOpen ? (
                <p style={{ fontSize: 11, color: dim, margin: "8px 0 0", lineHeight: 1.5 }}>
                  与上方<strong>麟龙三指标卖</strong>独立：末根触发回测工具五项卖出条件之一即列入。默认折叠，需要时展开。
                </p>
              ) : (
                <>
                  <p style={{ fontSize: 12, color: dim, margin: "0 0 10px", lineHeight: 1.55 }}>
                    末根触发回测工具五项卖出条件之一即提示：方向线转绿、Juece 下穿56/71、红柱顶背离、超买线跌穿零轴。请结合盘面自行决策，非自动下单指令。
                  </p>
                  <ul style={{ margin: 0, paddingLeft: 18, lineHeight: 1.85, fontSize: 13 }}>
                    {portfolioBacktestSellAlerts.map((p) => (
                      <li key={p.id}>
                        <strong>{p.symbol}</strong>{" "}
                        <span
                          style={{
                            color: theme === "dark" ? "#ffcc80" : "#e65100",
                            fontWeight: 600,
                            fontSize: 12,
                          }}
                          title={portfolioBacktestSellHint(p)}
                        >
                          {p.backtestSellHitsZh?.join(" · ") || p.backtestSellHits?.join(" · ") || "集中卖出"}
                        </span>
                        <button
                          type="button"
                          onClick={() => gotoStockChart(p.symbol)}
                          style={{ marginLeft: 8, fontSize: 12, padding: "2px 8px", cursor: "pointer" }}
                        >
                          看 K 线
                        </button>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </div>
          ) : null}
          <div
            style={{
              marginBottom: 14,
              padding: 12,
              borderRadius: 6,
              border: theme === "dark" ? "1px solid #2e4d32" : "1px solid #c8e6c9",
              background: theme === "dark" ? "#0f1810" : "#f1f8e9",
            }}
          >
            <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 6, color: theme === "dark" ? "#c8e6c9" : "#1b5e20" }}>
              关于「可否买入」与买入参考价
            </div>
            <p style={{ fontSize: 12, color: dim, margin: 0, lineHeight: 1.6 }}>
              与自选页同源：<strong>三指标买</strong>（红柱 + sat热 + Juece上穿36/44）为「可买入」；单独买B/加仓A 为「可关注」。
              买入参考价为日线<strong>支撑区间</strong>（近期低点、SMA50、布林、斐波那契等），<strong>刷新时随 sell_scan 一并返回</strong>。
            </p>
          </div>
          <div
            style={{
              marginBottom: 14,
              padding: 12,
              borderRadius: 6,
              border: theme === "dark" ? "1px solid #5d4037" : "1px solid #ffccbc",
              background: theme === "dark" ? "#1a1410" : "#fff8f0",
            }}
          >
            <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 6, color: theme === "dark" ? "#ffccbc" : "#bf360c" }}>
              关于「15类参考」与麟龙三指标卖
            </div>
            <p style={{ fontSize: 12, color: dim, margin: 0, lineHeight: 1.6 }}>
              <strong>麟龙三指标卖</strong>（表列 + 顶部红色提示）为权威卖点：triSellHit / 卖S / 清盘C。
              <strong>15类参考分</strong>来自形态库加权，仅作次要参考；表格默认按<strong>三指标卖优先</strong>排序，其次 15 类参考分。
              可在「设置」页用 <code>sellSignalToggles</code> 开关 15 类信号。
              {sellCatalog.length > 0 ? (
                <>
                  {" "}
                  当前启用 {Object.values(sellToggles).filter(Boolean).length}/{sellCatalog.length} 类信号。
                </>
              ) : null}
            </p>
          </div>
          <p style={{ color: muted, fontSize: 13, marginBottom: 8 }}>
            「刷新」会请求 <code>/api/portfolio/?enrich=true</code>（现价较慢）并 <code>POST /api/sell_scan</code>
            合并三指标买卖信号与参考价；表格按<strong>麟龙三指标卖</strong>优先排序，其次 15 类参考分。
            在持仓页时，卖出信号约每 <strong>2 分钟</strong>自动重算（盘中与 K 线同源刷新）。
          </p>
          {msg && <p style={{ color: "crimson", fontSize: 13 }}>{msg}</p>}
          {sellScanAt && (
            <p style={{ color: dim, fontSize: 12 }}>
              最近持仓扫描：<code>{sellScanAt}</code>
              {sellScanLoading ? " · 信号更新中…" : ""}
            </p>
          )}
          {!sellScanAt && sellScanLoading ? (
            <p style={{ color: dim, fontSize: 12 }}>三指标/卖出信号计算中…</p>
          ) : null}
          <div
            style={{
              marginBottom: 14,
              padding: 12,
              borderRadius: 6,
              border: theme === "dark" ? "1px solid #8d3a2f" : "1px solid #ffccbc",
              background: theme === "dark" ? "#221410" : "#fff3e0",
            }}
          >
            <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 6, color: theme === "dark" ? "#ffccbc" : "#bf360c" }}>
              卖出参考 · 价格区间
            </div>
            <p style={{ fontSize: 12, color: dim, marginBottom: 0, lineHeight: 1.55 }}>
              点<strong>刷新（行情+买卖扫描）</strong>后，下表「参考卖出区间」会随 <code>sell_scan</code> 自动带出日线阻力区间（近期高点、布林、斐波那契等）。仅作价位参考，不判断卖出时机。
            </p>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <input value={psym} onChange={(e) => setPsym(e.target.value)} placeholder="代码如 AAPL" />
            <input
              value={pshares}
              onChange={(e) => setPshares(e.target.value)}
              placeholder="股数（选填）"
              style={{ width: 88 }}
              inputMode="decimal"
            />
            <input
              value={pcost}
              onChange={(e) => setPcost(e.target.value)}
              placeholder="成本价（选填）"
              style={{ width: 100 }}
              inputMode="decimal"
            />
            <button type="button" onClick={addPortfolio}>
              添加持仓
            </button>
            <button type="button" onClick={() => void loadPortfolio(true)} disabled={portfolioLoading || sellScanLoading}>
              {portfolioLoading ? "加载行情…" : sellScanLoading ? "扫描信号…" : "刷新（行情+买卖扫描）"}
            </button>
            <button
              type="button"
              onClick={() => void exportPortfolioCsv()}
              disabled={!portfolio.length}
              style={exportBtnStyle(theme)}
            >
              导出持仓 CSV
            </button>
          </div>
          </div>
          <div
            style={{ marginTop: 8, borderTop: theme === "dark" ? "1px solid #333" : "1px solid #ddd" }}
          >
          <div
            ref={portfolioHeadScrollRef}
            onScroll={() => syncPortfolioHorizontalScroll("head")}
            style={{
              flexShrink: 0,
              overflowX: "auto",
              overflowY: "hidden",
              borderBottom: theme === "dark" ? "1px solid #444" : "1px solid #ccc",
              background: headBg,
            }}
          >
          <table style={{ width: "100%", minWidth: 1420, tableLayout: "fixed", borderCollapse: "collapse", fontSize: 13 }}>
            <colgroup>
              <col style={{ width: "7%" }} />
              <col style={{ width: "6%" }} />
              <col style={{ width: "8%" }} />
              <col style={{ width: "9%" }} />
              <col style={{ width: "14%" }} />
              <col style={{ width: "12%" }} />
              <col style={{ width: "6%" }} />
              <col style={{ width: "14%" }} />
              <col style={{ width: "12%" }} />
              <col style={{ width: "8%" }} />
              <col style={{ width: "8%" }} />
            </colgroup>
            <thead>
              <tr style={{ textAlign: "left", background: headBg }}>
                <th style={{ padding: "6px 4px", ...stickyColHead, background: headBg }}>代码</th>
                <th style={{ padding: "6px 4px", background: headBg }}>现价</th>
                <th style={{ padding: "6px 4px", background: headBg }} title="15 类卖出形态加权分，仅作次要参考，非麟龙三指标卖">
                  15类参考
                </th>
                <th style={{ padding: "6px 4px", background: headBg }}>麟龙三指标卖</th>
                <th style={{ padding: "6px 4px", background: headBg }}>参考卖出区间</th>
                <th style={{ padding: "6px 4px", background: headBg }}>15类信号</th>
                <th style={{ padding: "6px 4px", background: headBg }}>可否买入</th>
                <th style={{ padding: "6px 4px", background: headBg }}>买入参考价</th>
                <th style={{ padding: "6px 4px", background: headBg }}>备注</th>
                <th style={{ padding: "6px 4px", background: headBg }}>股数/成本</th>
                <th style={{ padding: "6px 4px", background: headBg }} />
              </tr>
            </thead>
          </table>
          </div>
          <div style={{ paddingTop: 0 }}>
          <div
            ref={portfolioBodyHScrollRef}
            className="portfolio-body-h-scroll"
            onScroll={() => syncPortfolioHorizontalScroll("body")}
            style={{ overflowX: "auto", overflowY: "visible" }}
          >
          <table style={{ width: "100%", minWidth: 1420, tableLayout: "fixed", borderCollapse: "collapse", fontSize: 13 }}>
            <colgroup>
              <col style={{ width: "7%" }} />
              <col style={{ width: "6%" }} />
              <col style={{ width: "8%" }} />
              <col style={{ width: "9%" }} />
              <col style={{ width: "14%" }} />
              <col style={{ width: "12%" }} />
              <col style={{ width: "6%" }} />
              <col style={{ width: "14%" }} />
              <col style={{ width: "12%" }} />
              <col style={{ width: "8%" }} />
              <col style={{ width: "8%" }} />
            </colgroup>
            <tbody>
              {portfolio.map((p) => {
                const buyBadge = buySignalBadgeStyle(p, theme);
                const buyLabel = p.scanError ? "计算失败" : p.buyLabelZh ?? "—";
                const rowHydrating = portfolioHydrating.has(p.symbol.toUpperCase());
                const pos = portfolioPositionSummary(p);
                return (
                <tr
                  key={p.id}
                  style={{
                    borderBottom: theme === "dark" ? "1px solid #333" : "1px solid #eee",
                    verticalAlign: "top",
                  }}
                >
                  <td style={{ padding: "8px 4px", ...stickyCol }}>
                    <strong>{p.symbol}</strong>
                    {p.p != null ? (
                      <span style={{ marginLeft: 6, fontSize: 11, color: dim, fontWeight: 400 }}>P={p.p}</span>
                    ) : null}
                    <EarningsSnippet
                      symbol={p.symbol}
                      theme={theme}
                      dim={dim}
                      trend={p.trend}
                      juece={p.juece}
                      compact
                      dateOnly
                    />
                  </td>
                  <td style={{ padding: "8px 4px", whiteSpace: "nowrap" }}>
                    {quotePriceMain(p) != null ? (
                      <span>{quotePriceMain(p)!.toFixed(2)}</span>
                    ) : p.quoteError ? (
                      <span style={{ color: "#a50" }} title={p.quoteError}>
                        —
                      </span>
                    ) : (
                      <span style={{ color: "#888" }}>—</span>
                    )}
                  </td>
                  <td
                    style={{
                      padding: "8px 4px",
                      ...urgencyLevelStyle(p.urgency_score ?? 0, theme),
                      whiteSpace: "nowrap",
                      textAlign: "center",
                    }}
                    title="15 类卖出形态加权分（形态库参考，非麟龙三指标卖）"
                  >
                    {p.urgency_score ?? 0}
                  </td>
                  <td style={{ padding: "8px 4px", minWidth: 72, maxWidth: 120 }}>
                    {p.scanError ? (
                      <span style={{ color: "crimson", fontSize: 12 }}>—</span>
                    ) : portfolioSanzuSellLabel(p) ? (
                      <span
                        style={{
                          fontSize: 12,
                          fontWeight: 700,
                          color: theme === "dark" ? "#ef9a9a" : "#c62828",
                        }}
                        title={portfolioSanzuSellHint(p)}
                      >
                        {portfolioSanzuSellLabel(p)}
                        {p.jueceCrossLabels?.length ? ` (${p.jueceCrossLabels.join("/")})` : ""}
                      </span>
                    ) : p.midRedDetachUpperHit ? (
                      <span
                        style={{
                          fontSize: 12,
                          fontWeight: isDetachStreakHighlighted(p.midRedDetachConsecutiveDays) ? 800 : 700,
                          color: theme === "dark" ? "#f48fb1" : "#ad1457",
                          ...(isDetachStreakHighlighted(p.midRedDetachConsecutiveDays)
                            ? {
                                padding: "2px 6px",
                                borderRadius: 4,
                                background: theme === "dark" ? "rgba(244, 143, 177, 0.24)" : "#fce4ec",
                                border: theme === "dark" ? "1px solid #f48fb1" : "1px solid #e91e63",
                              }
                            : {}),
                        }}
                        title="中期方向线：红区脱离上轨（卖出参考）"
                      >
                        红区脱离上轨
                        {(p.midRedDetachConsecutiveDays ?? 0) > 0
                          ? `（第${p.midRedDetachConsecutiveDays}天${isDetachStreakHighlighted(p.midRedDetachConsecutiveDays) ? "★" : ""}）`
                          : ""}
                      </span>
                    ) : (
                      <span style={{ color: dim, fontSize: 12 }}>—</span>
                    )}
                  </td>
                  <td style={{ padding: "8px 4px", fontSize: 12, overflow: "hidden", wordBreak: "break-word" }}>
                    {p.scanError ? (
                      <span style={{ color: dim, fontSize: 11 }}>—</span>
                    ) : p.sellLo != null && p.sellHi != null ? (
                      <span>
                        <span style={{ display: "block", fontSize: 11, lineHeight: 1.45 }}>
                          {fmtResistanceSummary(p)}
                        </span>
                      </span>
                    ) : rowHydrating || ((portfolioLoading || sellScanLoading) && p.sellLo == null) ? (
                      <span style={{ color: dim, fontSize: 11 }}>…</span>
                    ) : (
                      <span style={{ color: "#888", fontSize: 11 }}>刷新后显示</span>
                    )}
                  </td>
                  <td style={{ padding: "8px 4px", verticalAlign: "top" }}>
                    {p.scanError && (
                      <span style={{ color: "crimson", fontSize: 12 }}>{p.scanError}</span>
                    )}
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 4, alignContent: "flex-start" }}>
                      {(p.signals ?? []).map((s) => (
                        <span
                          key={s.id}
                          title={s.id}
                          style={{
                            fontSize: 11,
                            padding: "2px 6px",
                            borderRadius: 4,
                            background:
                              s.stars >= 3 ? "#fde8e8" : s.stars >= 2 ? "#fff4e5" : "#f0f4ff",
                            border: "1px solid #ccc",
                          }}
                        >
                          {s.labelZh}
                          <span style={{ color: "#888", marginLeft: 4 }}>{"★".repeat(s.stars)}</span>
                        </span>
                      ))}
                    </div>
                  </td>
                  <td style={{ padding: "8px 4px", minWidth: 108, fontSize: 12 }}>
                    {p.scanError ? (
                      <span style={{ color: "crimson", fontSize: 11 }} title={p.scanError}>
                        —
                      </span>
                    ) : (
                      <span
                        style={{
                          display: "inline-block",
                          fontSize: 11,
                          padding: "2px 8px",
                          borderRadius: 4,
                          fontWeight: 600,
                          whiteSpace: "nowrap",
                          color: buyBadge.color,
                          background: buyBadge.background,
                          border: buyBadge.border,
                        }}
                        title={buySignalHint(p)}
                      >
                        {buyLabel}
                      </span>
                    )}
                  </td>
                  <td
                    style={{
                      padding: "8px 4px",
                      fontSize: 12,
                      overflow: "hidden",
                      wordBreak: "break-word",
                    }}
                  >
                    {p.scanError ? (
                      <span style={{ color: dim, fontSize: 11 }}>—</span>
                    ) : p.buyLo != null && p.buyHi != null ? (
                      <span>
                        <span
                          style={{
                            display: "inline-block",
                            fontSize: 11,
                            padding: "2px 8px",
                            borderRadius: 4,
                            color: theme === "dark" ? "#90caf9" : "#1565c0",
                            background: theme === "dark" ? "#1a2433" : "#e3f2fd",
                            border: theme === "dark" ? "1px solid #1976d2" : "1px solid #90caf9",
                          }}
                          title={fmtZoneBlock(p)}
                        >
                          {fmtSupportSummary(p)}
                        </span>
                      </span>
                    ) : rowHydrating ? (
                      <span style={{ color: dim, fontSize: 11 }}>…</span>
                    ) : (
                      <span style={{ color: dim, fontSize: 11 }}>—</span>
                    )}
                  </td>
                  <td style={{ padding: "8px 4px", fontSize: 12, minWidth: 120, verticalAlign: "top" }}>
                    {pfNoteEditId === p.id ? (
                      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                        <textarea
                          value={pfNoteDraft}
                          onChange={(e) => setPfNoteDraft(e.target.value)}
                          rows={3}
                          style={{
                            width: "100%",
                            minWidth: 140,
                            fontSize: 12,
                            fontFamily: "inherit",
                            resize: "vertical",
                          }}
                        />
                        <div style={{ display: "flex", gap: 6 }}>
                          <button type="button" onClick={() => void savePortfolioNote(p.id)} style={{ fontSize: 11 }}>
                            保存
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setPfNoteEditId(null);
                              setPfNoteDraft("");
                            }}
                            style={{ fontSize: 11 }}
                          >
                            取消
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div>
                        <div style={{ fontSize: 12, color: p.note ? undefined : dim, whiteSpace: "pre-wrap", wordBreak: "break-word" }}>
                          {p.note?.trim() ? p.note : "—"}
                        </div>
                        <button
                          type="button"
                          onClick={() => {
                            setPfNoteEditId(p.id);
                            setPfNoteDraft(p.note ?? "");
                          }}
                          style={{ marginTop: 4, fontSize: 11, padding: "1px 6px" }}
                        >
                          编辑
                        </button>
                      </div>
                    )}
                  </td>
                  <td style={{ padding: "8px 4px", fontSize: 12 }}>
                    {pos.text ? (
                      <div style={{ lineHeight: 1.45 }}>
                        <span>{pos.text}</span>
                        {pos.pnl != null && pos.pnlPct != null ? (
                          <div
                            style={{
                              fontSize: 11,
                              color: pos.pnl >= 0 ? (theme === "dark" ? "#a5d6a7" : "#2e7d32") : "#c62828",
                            }}
                          >
                            浮盈 {pos.pnl >= 0 ? "+" : ""}
                            {pos.pnl.toFixed(0)} ({pos.pnlPct >= 0 ? "+" : ""}
                            {pos.pnlPct.toFixed(1)}%)
                          </div>
                        ) : null}
                      </div>
                    ) : (
                      <span style={{ color: dim, fontSize: 11 }}>未填写</span>
                    )}
                    <button
                      type="button"
                      onClick={() => openPortfolioPositionEdit(p)}
                      style={{ display: "block", marginTop: 4, fontSize: 11, padding: "1px 6px" }}
                    >
                      编辑
                    </button>
                  </td>
                  <td style={{ padding: "8px 4px" }}>
                    <button
                      type="button"
                      onClick={() => gotoStockChart(p.symbol)}
                      style={{ fontSize: 11, padding: "2px 8px", marginRight: 6, cursor: "pointer" }}
                    >
                      K线
                    </button>
                    <button type="button" onClick={() => requestDeletePortfolio(p.id, p.symbol)}>
                      删除
                    </button>
                  </td>
                </tr>
                );
              })}
            </tbody>
          </table>
          </div>
          </div>
          <div
            ref={portfolioFootScrollRef}
            onScroll={() => syncPortfolioHorizontalScroll("foot")}
            style={{
              flexShrink: 0,
              overflowX: "auto",
              overflowY: "hidden",
              borderTop: theme === "dark" ? "1px solid #444" : "1px solid #ccc",
              background: headBg,
            }}
          >
          <table style={{ width: "100%", minWidth: 1320, tableLayout: "fixed", borderCollapse: "collapse", fontSize: 13 }}>
            <colgroup>
              <col style={{ width: "7%" }} />
              <col style={{ width: "6%" }} />
              <col style={{ width: "8%" }} />
              <col style={{ width: "9%" }} />
              <col style={{ width: "14%" }} />
              <col style={{ width: "18%" }} />
              <col style={{ width: "6%" }} />
              <col style={{ width: "16%" }} />
              <col style={{ width: "8%" }} />
              <col style={{ width: "8%" }} />
            </colgroup>
            <thead>
              <tr style={{ textAlign: "left", background: headBg }}>
                <th style={{ padding: "6px 4px", ...stickyColHead, background: headBg }}>代码</th>
                <th style={{ padding: "6px 4px", background: headBg }}>现价</th>
                <th style={{ padding: "6px 4px", background: headBg }} title="15 类卖出形态加权分，仅作次要参考，非麟龙三指标卖">
                  15类参考
                </th>
                <th style={{ padding: "6px 4px", background: headBg }}>麟龙三指标卖</th>
                <th style={{ padding: "6px 4px", background: headBg }}>参考卖出区间</th>
                <th style={{ padding: "6px 4px", background: headBg }}>15类信号</th>
                <th style={{ padding: "6px 4px", background: headBg }}>可否买入</th>
                <th style={{ padding: "6px 4px", background: headBg }}>买入参考价</th>
                <th style={{ padding: "6px 4px", background: headBg }}>股数/成本</th>
                <th style={{ padding: "6px 4px", background: headBg }} />
              </tr>
            </thead>
          </table>
          </div>
          </div>
          {!portfolio.length && !portfolioLoading && (
            <p style={{ color: "#888", fontSize: 13, padding: "8px 0" }}>暂无持仓，输入代码后点「添加持仓」。</p>
          )}
        </div>
        );
      })()}

      {tab === "watchlist" && (() => {
        const wlStickyHead: CSSProperties = {
          position: "sticky",
          top: 0,
          zIndex: 5,
          background: theme === "dark" ? "#121212" : "#fff",
          boxShadow: theme === "dark" ? "0 1px 0 #333" : "0 1px 0 #ddd",
        };
        return (
        <div>
          {msg && <p style={{ color: "crimson", fontSize: 13 }}>{msg}</p>}
          <p style={{ color: dim, fontSize: 12, marginBottom: 8, lineHeight: 1.55 }}>
            「刷新」会请求 <code>GET /api/watchlist/?enrich=true</code>（现价）并 <code>POST /api/watchlist/buy_scan</code>
            ，为每只自选计算三指标可否买入与日线支撑/阻力参考区间。
          </p>
          {buyScanAt ? (
            <p style={{ color: dim, fontSize: 12, marginBottom: 8 }}>
              最近买入扫描：<code>{buyScanAt}</code>
            </p>
          ) : null}
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", marginBottom: 12 }}>
            <input value={wlsym} onChange={(e) => setWlsym(e.target.value)} placeholder="代码如 MSFT" />
            <button type="button" onClick={addWl}>
              添加自选
            </button>
            <button type="button" onClick={() => void loadWatchlist(true)} disabled={wlLoading || buyScanLoading}>
              {wlLoading ? "加载行情…" : buyScanLoading ? "扫描信号…" : "刷新（信号+买入价）"}
            </button>
            <button type="button" onClick={exportWatchlistCsv} disabled={!wl.length}>
              下载 CSV
            </button>
            <label style={{ fontSize: 13, display: "flex", alignItems: "center", gap: 6 }}>
              排序字段
              <select
                value={wlSortField}
                onChange={(e) => setWlSortField((e.target.value || "") as "" | WlColumnSortKey)}
                style={{ fontSize: 12 }}
              >
                <option value="">无（拖拽顺序）</option>
                {(Object.keys(WL_SORT_FIELD_LABELS) as WlColumnSortKey[]).map((k) => (
                  <option key={k} value={k}>
                    {WL_SORT_FIELD_LABELS[k]}
                  </option>
                ))}
              </select>
            </label>
            <label style={{ fontSize: 13, display: "flex", alignItems: "center", gap: 6 }}>
              排序
              <select
                value={wlSortDir}
                onChange={(e) => setWlSortDir(e.target.value as "asc" | "desc")}
                disabled={!wlSortField}
                style={{ fontSize: 12 }}
              >
                <option value="asc">升序</option>
                <option value="desc">降序</option>
              </select>
            </label>
            {!wlSortField ? (
              <span style={{ fontSize: 12, color: dim }}>当前：自定义拖拽顺序（左侧 ☰）</span>
            ) : null}
          </div>
          {wl.length === 0 ? (
            <p style={{ color: muted, fontSize: 13 }}>暂无自选，可在上方添加或从扫描页「加入自选」。</p>
          ) : (
            <div style={{ width: "100%", overflowX: "auto" }}>
            <table
              style={{
                width: "100%",
                minWidth: 1080,
                fontSize: 13,
                borderCollapse: "collapse",
                background: theme === "dark" ? "#1a1a1a" : "#fff",
                tableLayout: "auto",
              }}
            >
              <colgroup>
                <col style={{ width: 36 }} />
                <col style={{ width: 88 }} />
                <col style={{ width: 72 }} />
                <col style={{ width: 100 }} />
                <col style={{ width: 120 }} />
                <col style={{ width: 96 }} />
                <col style={{ minWidth: 240 }} />
                <col style={{ width: 140 }} />
                <col style={{ minWidth: 200 }} />
                <col style={{ width: 128 }} />
              </colgroup>
              <thead>
                <tr style={{ borderBottom: theme === "dark" ? "1px solid #444" : "1px solid #ddd", textAlign: "left" }}>
                  <th style={{ padding: "6px 8px", ...wlStickyHead, width: 36 }} title="拖动调整顺序">
                    ⋮⋮
                  </th>
                  <th style={{ padding: "6px 8px", ...wlStickyHead }}>代码</th>
                  <th style={{ padding: "6px 8px", ...wlStickyHead }}>现价</th>
                  <th style={{ padding: "6px 8px", ...wlStickyHead }}>加入时间</th>
                  <th style={{ padding: "6px 8px", ...wlStickyHead }}>可否买入</th>
                  <th style={{ padding: "6px 8px", ...wlStickyHead }}>形态参考</th>
                  <th style={{ padding: "6px 8px", ...wlStickyHead }}>买入参考价</th>
                  <th style={{ padding: "6px 8px", ...wlStickyHead }}>标签</th>
                  <th style={{ padding: "6px 8px", ...wlStickyHead }}>备注</th>
                  <th style={{ padding: "6px 8px", ...wlStickyHead }}>操作</th>
                </tr>
              </thead>
              <tbody>
                {wlDisplay.map((w) => {
                  const buyBadge = buySignalBadgeStyle(w, theme);
                  const rowHydrating = watchlistHydrating.has(w.symbol.toUpperCase());
                  const buyLabel = w.buyScanError
                    ? "计算失败"
                    : w.buyLabelZh ?? (rowHydrating ? "…" : "—");
                  return (
                  <tr
                    key={w.id}
                    style={{
                      borderBottom: theme === "dark" ? "1px solid #333" : "1px solid #eee",
                      opacity: wlDragId === w.id ? 0.55 : 1,
                    }}
                    onDragOver={(e) => {
                      e.preventDefault();
                    }}
                    onDrop={(e) => {
                      e.preventDefault();
                      const fromId = e.dataTransfer.getData("text/plain");
                      void reorderWatchlistRows(fromId, w.id);
                      setWlDragId(null);
                    }}
                  >
                    <td style={{ padding: "8px", textAlign: "center", color: dim }}>
                      <span
                        draggable
                        onDragStart={(e) => {
                          e.dataTransfer.setData("text/plain", w.id);
                          e.dataTransfer.effectAllowed = "move";
                          setWlDragId(w.id);
                        }}
                        onDragEnd={() => setWlDragId(null)}
                        style={{ cursor: "grab", userSelect: "none", fontSize: 16, lineHeight: 1 }}
                        title="按住拖动调整顺序"
                        aria-label={`拖动 ${w.symbol}`}
                      >
                        ☰
                      </span>
                    </td>
                    <td style={{ padding: "8px", fontWeight: 600 }}>
                      {w.symbol}
                      {w.p != null ? (
                        <span style={{ marginLeft: 6, fontSize: 11, color: dim, fontWeight: 400 }}>P={w.p}</span>
                      ) : null}
                    </td>
                    <td style={{ padding: "8px", whiteSpace: "nowrap" }}>
                      {w.last != null ? (
                        <span>{w.last.toFixed(2)}</span>
                      ) : w.lastClose != null ? (
                        <span title="扫描时现价">{w.lastClose.toFixed(2)}</span>
                      ) : w.quoteError ? (
                        <span style={{ color: "#a50" }} title={w.quoteError}>
                          —
                        </span>
                      ) : (
                        <span style={{ color: "#888" }}>
                          {rowHydrating || (wlLoading && w.last == null) ? "…" : "—"}
                        </span>
                      )}
                    </td>
                    <td style={{ padding: "8px", color: dim, whiteSpace: "nowrap" }} title={w.created_at}>
                      {fmtWlJoinedAt(w.created_at)}
                    </td>
                    <td style={{ padding: "8px", fontSize: 12 }}>
                      <span
                        style={{
                          display: "inline-block",
                          fontSize: 11,
                          padding: "2px 8px",
                          borderRadius: 4,
                          fontWeight: 600,
                          whiteSpace: "nowrap",
                          color: buyBadge.color,
                          background: buyBadge.background,
                          border: buyBadge.border,
                        }}
                        title={w.buyScanError ?? buySignalHint(w)}
                      >
                        {buyLabel}
                      </span>
                      {w.jueceCrossLabels?.length ? (
                        <span style={{ marginLeft: 6, fontSize: 11, color: dim }}>
                          {w.jueceCrossLabels.join("/")}
                        </span>
                      ) : null}
                    </td>
                    <td
                      style={{
                        padding: "8px",
                        fontSize: 11,
                        color: w.chartTagsZh?.length
                          ? theme === "dark"
                            ? "#f0b27a"
                            : "#b45f06"
                          : dim,
                        whiteSpace: "nowrap",
                      }}
                      title={formatChartTagsTooltip(w)}
                    >
                      {formatChartTagsLabel(w.chartTagsZh)}
                    </td>
                    <td style={{ padding: "8px", fontSize: 12, minWidth: 240, whiteSpace: "nowrap", verticalAlign: "top" }}>
                      {w.buyScanError ? (
                        <span style={{ color: "crimson", fontSize: 11 }} title={w.buyScanError}>
                          {w.buyScanError}
                        </span>
                      ) : w.buyLo != null && w.buyHi != null ? (
                        <span
                          style={{
                            display: "inline-block",
                            fontSize: 11,
                            padding: "2px 8px",
                            borderRadius: 4,
                            color: theme === "dark" ? "#90caf9" : "#1565c0",
                            background: theme === "dark" ? "#1a2433" : "#e3f2fd",
                            border: theme === "dark" ? "1px solid #1976d2" : "1px solid #90caf9",
                            whiteSpace: "nowrap",
                          }}
                          title={fmtZoneBlock(w)}
                        >
                          {fmtSupportSummary(w)}
                        </span>
                      ) : rowHydrating || ((wlLoading || buyScanLoading) && w.buyLo == null) ? (
                        <span style={{ color: dim, fontSize: 11 }}>…</span>
                      ) : (
                        <span style={{ color: dim, fontSize: 11 }}>—</span>
                      )}
                    </td>
                    <td style={{ padding: "8px", fontSize: 12 }}>
                      <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                        {(w.tags || []).map((t) => (
                          <span
                            key={t}
                            style={{
                              fontSize: 10,
                              padding: "1px 6px",
                              borderRadius: 3,
                              background: theme === "dark" ? "#2a2a2a" : "#eee",
                              border: theme === "dark" ? "1px solid #555" : "1px solid #ccc",
                            }}
                          >
                            {t}
                          </span>
                        ))}
                        {!w.tags?.length ? "—" : null}
                      </div>
                    </td>
                    <td style={{ padding: "8px", fontSize: 12, minWidth: 240, verticalAlign: "top" }}>
                      {wlNoteEditId === w.id ? (
                        <div style={{ display: "flex", flexDirection: "column", gap: 6, alignItems: "stretch" }}>
                          <textarea
                            value={wlNoteDraft}
                            onChange={(e) => setWlNoteDraft(e.target.value)}
                            rows={4}
                            style={{
                              width: "100%",
                              minWidth: 220,
                              minHeight: 88,
                              fontSize: 12,
                              lineHeight: 1.45,
                              resize: "vertical",
                              boxSizing: "border-box",
                            }}
                            placeholder="备注"
                          />
                          <div style={{ display: "flex", gap: 6 }}>
                            <button type="button" onClick={() => void saveWatchlistNote(w.id)} style={{ fontSize: 11 }}>
                              保存
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setWlNoteEditId(null);
                                setWlNoteDraft("");
                              }}
                              style={{ fontSize: 11 }}
                            >
                              取消
                            </button>
                          </div>
                        </div>
                      ) : (
                        <span title={w.note?.trim() || undefined} style={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}>
                          {w.note?.trim() || "—"}{" "}
                          <button
                            type="button"
                            onClick={() => {
                              setWlNoteEditId(w.id);
                              setWlNoteDraft(w.note?.trim() ?? "");
                            }}
                            style={{ fontSize: 10, marginLeft: 4, verticalAlign: "top" }}
                          >
                            编辑
                          </button>
                        </span>
                      )}
                    </td>
                    <td style={{ padding: "8px", whiteSpace: "nowrap" }}>
                      <button
                        type="button"
                        onClick={() => gotoStockChart(w.symbol)}
                        style={{ fontSize: 12, marginRight: 6 }}
                      >
                        看 K线
                      </button>
                      <button type="button" onClick={() => requestDeleteWatchlist(w.id, w.symbol)} style={{ fontSize: 12 }}>
                        删除
                      </button>
                    </td>
                  </tr>
                  );
                })}
              </tbody>
            </table>
            </div>
          )}
        </div>
        );
      })()}

      {tab === "validate" ? (
        <>
          <div style={{ display: validateSub === "tracker" ? "block" : "none" }}>
            <SignalTrackerPage
              theme={theme}
              dim={dim}
              onGotoChart={gotoStockChart}
              refreshToken={trackerRefreshToken}
              onSymbolsChange={loadTrackerSyms}
            />
          </div>
          <div style={{ display: validateSub === "backtest" ? "block" : "none" }}>
            <BacktestPage theme={theme} dim={dim} />
          </div>
        </>
      ) : null}

      {tab === "pipeline" ? (
        <BuyPipelinePage
          theme={theme}
          dim={dim}
          muted={muted}
          onGotoSettings={() => setTab("settings")}
          onGotoChart={gotoStockChart}
          watchlistSyms={watchlistSyms}
          wlAddBusy={wlAddBusy}
          onAddWatchlist={(symbol, stageLabel, chartTags) => {
            void addWlSymbol(symbol, {
              note: `流水线·${stageLabel}`,
              tags: ["自动买点流水线"],
              chart_tags: chartTags,
              trustScanCache: true,
            }).then((res) => {
              if (res.ok && res.created) setMsg(`已添加 ${symbol} 到自选`);
              else if (res.ok) setMsg(`${symbol} 已在自选中`);
              else setMsg(res.reason);
            });
          }}
        />
      ) : null}

      {tab === "finviz" ? (
        <FinvizPage
          theme={theme}
          dim={dim}
          onImportToScan={(syms) => {
            importSymbolsToCsvPool(syms, "Finviz");
          }}
          onGotoScan={() => setTab("scan")}
        />
      ) : null}

      {tab === "chart" && (
        <div>
          <p style={{ color: muted, fontSize: 14 }}>
            OHLCV（<code>/api/stock/.../data</code>）+ 麟龙三指标（<code>/indicators</code> 中 <code>midDirection</code>、
            <code>saturation</code>、<code>decisionCurve</code>），Lightweight Charts；加载时并行请求{" "}
            <code>GET /api/earnings/&#123;symbol&#125;</code> 展示下次财报与近期披露摘要。
            <code>interval</code> 支持 <strong>1d</strong>、<strong>1wk</strong>、<strong>1mo</strong>、<strong>60m</strong>、<strong>5m</strong>（Yahoo 对分钟线 <code>range</code> 有上限，见下拉选项）。
            分钟线三指标为<strong>同周期参考</strong>，与 TV 日线 Pine 对表仍以 <code>1d</code> 为准。切换进本页会自动加载；修改<strong>代码</strong>后请点「加载」；修改<strong>历史长度</strong>或<strong>K 线周期</strong>会自动重新拉取。
            <strong>历史长度</strong>（<code>range</code>）表示<strong>向 Yahoo 一次请求多少日历跨度</strong>的数据与指标；在图上左右拖动只是在<strong>已下载到浏览器里的这一段</strong>里平移。若要看更早的年份，需把历史长度调大后点「加载」重新拉数（否则拖不到数据边界之外）。
          </p>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", marginBottom: 12 }}>
            <input value={chartSym} onChange={(e) => setChartSym(e.target.value)} placeholder="如 AAPL" />
            <label style={{ fontSize: 14, display: "flex", alignItems: "center", gap: 6 }}>
              K 线周期
              <select
                value={chartInterval}
                onChange={(e) => setChartInterval(e.target.value)}
                aria-label="Yahoo interval"
              >
                <option value="1d">1d 日线</option>
                <option value="1wk">1wk 周线</option>
                <option value="1mo">1mo 月线</option>
                <option value="60m">60m 小时线</option>
                <option value="5m">5m 五分钟</option>
              </select>
            </label>
            <label
              style={{ fontSize: 14, display: "flex", alignItems: "center", gap: 6 }}
              title={
                chartIntraday
                  ? "5m/60m 等分钟线：Yahoo 一次最多约 60 天；选项已按上限过滤"
                  : "对应 Yahoo range：一次从服务器拉取多长历史。图上平移只在已下载区间内；要看更早请调大后点「加载」。"
              }
            >
              历史长度
              <select value={chartRange} onChange={(e) => setChartRange(e.target.value)} aria-label="Yahoo range">
                {chartRangeOptions.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </label>
            <button type="button" onClick={() => void loadChart(undefined, true)}>
              加载 K 线 + 三指标
            </button>
          </div>
          {chartIntraday ? (
            <p style={{ fontSize: 12, color: dim, margin: "0 0 10px", lineHeight: 1.5 }}>
              当前 <strong>{chartInterval}</strong>：四图联动与成交量可用；麟龙指标按该周期 OHLCV 重算，仅供盘中参考，不等同于日线选股规则。
            </p>
          ) : chartInterval === "1mo" ? (
            <p style={{ fontSize: 12, color: dim, margin: "0 0 10px", lineHeight: 1.5 }}>
              当前 <strong>1mo 月线</strong>：适合看长期结构；三指标按月线重算，与日线扫描规则不同，仅供参考。
            </p>
          ) : null}
          {chartErr && <p style={{ color: "crimson", fontSize: 13 }}>{chartErr}</p>}
          {chartIndErr && (
            <p style={{ color: "#a50", fontSize: 13 }}>
              指标加载失败（K 线仍可能可用）：{chartIndErr}
            </p>
          )}
          {(chartEarningsLoading ||
            chartEarnings ||
            chartEarningsHttpError ||
            chartPriceZones?.valueNoteZh ||
            chartPriceZones?.zoneSummaryZh ||
            chartPriceZones?.pe != null ||
            chartPriceZones?.pb != null) ? (
            <ChartEarningsBanner
              theme={theme}
              dim={dim}
              loading={chartEarningsLoading}
              symbol={chartSym}
              data={chartEarnings}
              httpError={chartEarningsHttpError || undefined}
              valueNoteZh={chartPriceZones?.valueNoteZh}
              zoneSummaryZh={chartPriceZones?.zoneSummaryZh}
              pe={chartPriceZones?.pe}
              pb={chartPriceZones?.pb}
            />
          ) : null}
          <SyncedStockCharts
            candles={chartCandles}
            dividendDates={chartDividendDates}
            decisionSeries={chartDecisionSeries}
            midSeries={chartMidSeries}
            satSeries={chartSatSeries}
            referenceLines={chartDecisionRefLines}
            variant={theme}
            formulaText={chartJueceFormula}
            chartInterval={chartInterval}
            layoutMode="compact"
            priceZones={chartPriceZones}
            viewportSessionKey={`${chartSym.trim().toUpperCase()}:${chartInterval}:${chartRange}`}
          />
        </div>
      )}

      {tab === "settings" && (
        <div>
          <PipelineSettingsPanel theme={theme} dim={dim} />
          <p style={{ color: muted, fontSize: 14 }}>
            用户偏好存 SQLite <code>user_prefs</code>（<code>GET/PATCH /api/settings/</code>）。在 JSON 中加入{" "}
            <code>&quot;uiTheme&quot;: &quot;dark&quot;</code> 或 <code>&quot;light&quot;</code> 保存后全站生效；加入{" "}
            <code>&quot;maxPositionPct&quot;: 120</code> 可放宽 PE/PB 综合仓位上限（默认 100，范围 40–120）。
            下方勾选会写入 <code>sellSignalToggles</code>，关闭的信号不再计入持仓卖出扫描、扫描 SSE 与{" "}
            <code>/api/stock/.../indicators</code> 的紧迫度。
          </p>
          {sellCatalog.length > 0 && (
            <div
              style={{
                marginBottom: 12,
                maxHeight: 240,
                overflow: "auto",
                border: theme === "dark" ? "1px solid #444" : "1px solid #ccc",
                padding: 8,
                borderRadius: 4,
              }}
            >
              <div style={{ fontWeight: 600, marginBottom: 8, fontSize: 14 }}>卖出信号（15 类基线）</div>
              {sellCatalog.map((it) => (
                <label
                  key={it.id}
                  style={{ display: "flex", alignItems: "flex-start", gap: 8, fontSize: 13, marginBottom: 6 }}
                >
                  <input
                    type="checkbox"
                    checked={sellToggles[it.id] ?? true}
                    onChange={(e) => setSellToggles((p) => ({ ...p, [it.id]: e.target.checked }))}
                  />
                  <span title={it.id}>
                    {it.labelZh}{" "}
                    <span style={{ color: dim, fontSize: 11 }}>({it.id})</span>
                  </span>
                </label>
              ))}
            </div>
          )}
          {settingsMsg && <p style={{ color: "crimson", fontSize: 13 }}>{settingsMsg}</p>}
          <textarea
            value={settingsText}
            onChange={(e) => setSettingsText(e.target.value)}
            spellCheck={false}
            style={{
              width: "100%",
              minHeight: 200,
              fontFamily: "ui-monospace, monospace",
              fontSize: 12,
              marginBottom: 8,
              background: theme === "dark" ? "#1e1e1e" : undefined,
              color: theme === "dark" ? "#eaeaea" : undefined,
              border: theme === "dark" ? "1px solid #444" : undefined,
            }}
          />
          <button type="button" onClick={() => void loadSettings()}>
            重新加载
          </button>{" "}
          <button type="button" onClick={() => void saveSettings()}>
            保存（PATCH 合并）
          </button>
        </div>
      )}

      {trackerDraft ? (
        <div
          role="dialog"
          aria-modal="true"
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 1000,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            background: "rgba(0,0,0,0.45)",
          }}
          onClick={() => setTrackerDraft(null)}
        >
          <div
            style={{
              minWidth: 300,
              maxWidth: 440,
              padding: "18px 20px",
              borderRadius: 8,
              background: theme === "dark" ? "#1e1e1e" : "#fff",
              color: theme === "dark" ? "#eaeaea" : "#222",
              border: theme === "dark" ? "1px solid #555" : "1px solid #ccc",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div style={{ fontWeight: 700, fontSize: 15, marginBottom: 10 }}>加入信号追踪</div>
            <p style={{ fontSize: 12, margin: "0 0 10px", lineHeight: 1.5 }}>
              <strong>{trackerDraft.symbol}</strong>
              {trackerDraft.scan_date ? ` · 信号日 ${trackerDraft.scan_date}` : ""}
              {trackerDraft.scan_close_price != null ? ` · 信号日收盘 ${trackerDraft.scan_close_price.toFixed(2)}` : ""}
              {trackerDraft.chart_tags?.length ? (
                <span style={{ color: theme === "dark" ? "#f0b27a" : "#b45f06" }}>
                  {" "}
                  · 形态参考 {formatChartTagsLabel(trackerDraft.chart_tags)}
                </span>
              ) : null}
            </p>
            <label style={{ display: "block", fontSize: 12, marginBottom: 8 }}>
              买入日（选填，可填第三/四天；留空默认信号日下一交易日）
              <input
                type="date"
                value={trackerBuyDate}
                onChange={(e) => setTrackerBuyDate(e.target.value)}
                style={{ display: "block", width: "100%", marginTop: 4 }}
              />
            </label>
            <label style={{ display: "block", fontSize: 12, marginBottom: 8 }}>
              买入价（选填，留空则取买入日开盘价；买入日未填时取信号日次日开盘价）
              <input
                type="number"
                step="0.01"
                min="0"
                value={trackerBuyPrice}
                onChange={(e) => setTrackerBuyPrice(e.target.value)}
                style={{ display: "block", width: "100%", marginTop: 4 }}
                placeholder="留空 → 自动取开盘价"
              />
            </label>
            <label style={{ display: "block", fontSize: 12, marginBottom: 8 }}>
              Comment（选填）
              <input
                value={trackerComment}
                onChange={(e) => setTrackerComment(e.target.value)}
                style={{ display: "block", width: "100%", marginTop: 4 }}
              />
            </label>
            {trackerMsg ? <p style={{ color: "#c62828", fontSize: 12 }}>{trackerMsg}</p> : null}
            <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 12 }}>
              <button type="button" onClick={() => setTrackerDraft(null)}>
                取消
              </button>
              <button type="button" onClick={() => void submitTrackerDraft()}>
                确认加入
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {portfolioPositionEdit ? (
        <div
          role="dialog"
          aria-modal="true"
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 1000,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            background: "rgba(0,0,0,0.45)",
          }}
          onClick={() => setPortfolioPositionEdit(null)}
        >
          <div
            style={{
              minWidth: 300,
              maxWidth: 400,
              padding: "18px 20px",
              borderRadius: 8,
              background: theme === "dark" ? "#1e1e1e" : "#fff",
              color: theme === "dark" ? "#eaeaea" : "#222",
              border: theme === "dark" ? "1px solid #555" : "1px solid #ccc",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div style={{ fontWeight: 700, fontSize: 15, marginBottom: 10 }}>
              编辑仓位 · {portfolioPositionEdit.symbol}
            </div>
            <label style={{ display: "block", fontSize: 12, marginBottom: 8 }}>
              持股数量
              <input
                type="number"
                step="any"
                min="0"
                value={portfolioPositionEdit.shares}
                onChange={(e) =>
                  setPortfolioPositionEdit((prev) => (prev ? { ...prev, shares: e.target.value } : prev))
                }
                style={{ display: "block", width: "100%", marginTop: 4 }}
                placeholder="如 100"
              />
            </label>
            <label style={{ display: "block", fontSize: 12, marginBottom: 8 }}>
              成本价（每股）
              <input
                type="number"
                step="0.01"
                min="0"
                value={portfolioPositionEdit.cost_basis}
                onChange={(e) =>
                  setPortfolioPositionEdit((prev) => (prev ? { ...prev, cost_basis: e.target.value } : prev))
                }
                style={{ display: "block", width: "100%", marginTop: 4 }}
                placeholder="如 185.50"
              />
            </label>
            <p style={{ fontSize: 11, color: dim, margin: "0 0 8px", lineHeight: 1.45 }}>
              填写后可显示浮动盈亏（现价 − 成本）× 股数。仅填一项也可保存。
            </p>
            {portfolioPositionMsg ? <p style={{ color: "#c62828", fontSize: 12 }}>{portfolioPositionMsg}</p> : null}
            <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 12 }}>
              <button type="button" onClick={() => setPortfolioPositionEdit(null)}>
                取消
              </button>
              <button type="button" onClick={() => void savePortfolioPositionEdit()}>
                保存
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {pendingDelete ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="delete-confirm-title"
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 1000,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            background: "rgba(0,0,0,0.45)",
          }}
          onClick={() => setPendingDelete(null)}
        >
          <div
            style={{
              minWidth: 280,
              maxWidth: 420,
              padding: "18px 20px",
              borderRadius: 8,
              background: theme === "dark" ? "#1e1e1e" : "#fff",
              color: theme === "dark" ? "#eaeaea" : "#222",
              border: theme === "dark" ? "1px solid #555" : "1px solid #ccc",
              boxShadow: "0 8px 32px rgba(0,0,0,0.25)",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div id="delete-confirm-title" style={{ fontWeight: 700, fontSize: 15, marginBottom: 10 }}>
              确认删除
            </div>
            <p style={{ margin: "0 0 16px", fontSize: 13, lineHeight: 1.55 }}>
              确定从{pendingDelete.kind === "portfolio" ? "持仓" : "自选股"}中删除{" "}
              <strong>{pendingDelete.symbol}</strong> 吗？
            </p>
            <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
              <button type="button" onClick={() => setPendingDelete(null)}>
                取消
              </button>
              <button type="button" onClick={() => void confirmPendingDelete()}>
                确认删除
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
