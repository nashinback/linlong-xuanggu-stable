/**
 * K 线 + 决策曲线：TradingView 式联动
 * A) 时间轴同步 + 十字线同步（竖线贯穿两图）
 * B) K 线处显示 OHLC；决策曲线显示 Juece / JueceA；中期/饱和度文字栏与十字光标时刻一致（无该日数据则标「—」）
 * C) 主图区：**纵向滚轮**同步缩放四图 X；**横向触控板滑动**（或 `deltaX` 占优的滚轮）同步**左右平移**；**左键按住主图区左右拖**同步平移四图时间窗（与 TV 拖图类似）
 * D) 右侧价格轴区域滚轮：缩放 Y；双击该区域恢复自动 Y
 */

import { ColorType, CrosshairMode, createChart } from "lightweight-charts";
import type { MouseEventParams, Time } from "lightweight-charts";
import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent as ReactMouseEvent } from "react";
import type { Candle } from "./MiniChart";
import type { DecisionCurvePoint, DecisionCurveRefLines } from "./DecisionCurveChart";
import {
  buildJueceTvSignalOverlays,
  effectiveJueceRefLines,
  fmtNum,
  JUECE_OVERLAY_SCALE_MARGINS,
  mountJueceTvSignalOverlayLayer,
} from "./DecisionCurveChart";
import {
  formatChartTimeLabel,
  formatRulerTimeLabel,
  isIntradayInterval,
  dividendMarkerTimes,
  rawTimeToKey,
  rawTimeToLwTime,
  snapToNearestCandleTime,
  timeKeyFromCrosshair,
  lwTimeToMs,
  msToLwTime,
  timeKeyToMs,
} from "./chartTime";
import type { MidDirectionApiPoint, SaturationApiPoint } from "./MidSatSubCharts";

type LWChart = ReturnType<typeof createChart>;
type CandleSeriesApi = ReturnType<LWChart["addCandlestickSeries"]>;
type HistogramSeriesApi = ReturnType<LWChart["addHistogramSeries"]>;
type LineSeriesApi = ReturnType<LWChart["addLineSeries"]>;
type BaselineSeriesApi = ReturnType<LWChart["addBaselineSeries"]>;

/** 贯穿虚线底部日期条：限制在视口内，避免贴边被裁 */
function clampRulerViewportCenterX(v: number): number {
  const margin = 14;
  if (typeof window === "undefined" || !Number.isFinite(v)) return v;
  return Math.min(Math.max(v, margin), window.innerWidth - margin);
}

/** lightweight-charts 坐标相对绘图区左缘，须加上左侧价轴宽才对齐 canvas 十字线圆点 */
function chartLeftPlotInset(chart: LWChart): number {
  const w = chart.priceScale("left").width();
  return Number.isFinite(w) && w > 0 ? w : 0;
}

function chartPlotWidth(chart: LWChart): number {
  const el = chart.chartElement();
  const leftW = chartLeftPlotInset(chart);
  const rightRaw = chart.priceScale("right").width();
  const rightW = Number.isFinite(rightRaw) ? rightRaw : 0;
  return Math.max(1, el.clientWidth - leftW - rightW);
}

function crosshairVertOpts(isDark: boolean) {
  return {
    visible: false,
    labelVisible: false,
    width: 1 as const,
    style: 2 as const,
    color: isDark ? "rgba(210,210,210,0.88)" : "rgba(55,55,55,0.72)",
  };
}

function stackPxFromChartPlotX(chart: LWChart, plotX: number, stack: HTMLElement): number | null {
  if (!Number.isFinite(plotX)) return null;
  const cr = chart.chartElement().getBoundingClientRect();
  const sr = stack.getBoundingClientRect();
  const px = cr.left - sr.left + chartLeftPlotInset(chart) + plotX;
  return Number.isFinite(px) ? px : null;
}


function formatPriceZonesOhlcText(zones: ChartPriceZonesFlat): string | null {
  const parts: string[] = [];
  if (zones.pe != null && !Number.isNaN(zones.pe)) {
    parts.push(`PE ${zones.pe.toFixed(1)}`);
  }
  if (zones.pb != null && !Number.isNaN(zones.pb)) {
    parts.push(`PB ${zones.pb.toFixed(2)}`);
  }
  if (zones.sellLo != null && zones.sellHi != null && !Number.isNaN(zones.sellLo) && !Number.isNaN(zones.sellHi)) {
    parts.push(`阻力 ${fmtNum(zones.sellLo, 2)}~${fmtNum(zones.sellHi, 2)}`);
  }
  if (zones.buyLo != null && zones.buyHi != null && !Number.isNaN(zones.buyLo) && !Number.isNaN(zones.buyHi)) {
    parts.push(`支撑 ${fmtNum(zones.buyLo, 2)}~${fmtNum(zones.buyHi, 2)}`);
  }
  return parts.length ? parts.join(" · ") : null;
}

type OhlcBarState = {
  time: string;
  o: number;
  h: number;
  l: number;
  c: number;
  v?: number;
};

function candleToOhlcBar(c: Candle, timeKey: string): OhlcBarState {
  return {
    time: timeKey,
    o: c.open,
    h: c.high,
    l: c.low,
    c: c.close,
    v: c.volume,
  };
}

function fmtVolWan(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  if (Math.abs(v) >= 10000) return `${(v / 10000).toFixed(2)}万股`;
  return `${Math.round(v).toLocaleString()}股`;
}

const EMPTY_MID: MidDirectionApiPoint[] = [];
const EMPTY_SAT: SaturationApiPoint[] = [];

function useCandleByTime(candles: Candle[]) {
  return useMemo(() => {
    const m = new Map<string, Candle>();
    for (const c of candles) {
      const k = rawTimeToKey(c.time);
      if (k) m.set(k, c);
    }
    return m;
  }, [candles]);
}

function useDecisionByTime(series: DecisionCurvePoint[]) {
  return useMemo(() => {
    const m = new Map<string, DecisionCurvePoint>();
    for (const r of series) {
      const k = rawTimeToKey(r.time);
      if (k) m.set(k, r);
    }
    return m;
  }, [series]);
}

function useMidByTime(series: MidDirectionApiPoint[]) {
  return useMemo(() => {
    const m = new Map<string, MidDirectionApiPoint>();
    for (const r of series) {
      const k = rawTimeToKey(r.time);
      if (k) m.set(k, r);
    }
    return m;
  }, [series]);
}

function useSatByTime(series: SaturationApiPoint[]) {
  return useMemo(() => {
    const m = new Map<string, SaturationApiPoint>();
    for (const r of series) {
      const k = rawTimeToKey(r.time);
      if (k) m.set(k, r);
    }
    return m;
  }, [series]);
}

export type ChartLayoutMode = "stack" | "compact" | "grid";

export type ChartPriceZonesFlat = {
  buyLo?: number;
  buyHi?: number;
  sellLo?: number;
  sellHi?: number;
  currentPrice?: number;
  zoneSummaryZh?: string;
  valueNoteZh?: string;
  pe?: number;
  pb?: number;
};

const CHART_PANEL_HEIGHTS: Record<ChartLayoutMode, { candle: number; decision: number; mid: number; sat: number }> = {
  stack: { candle: 400, decision: 220, mid: 220, sat: 160 },
  compact: { candle: 260, decision: 160, mid: 160, sat: 120 },
  grid: { candle: 200, decision: 150, mid: 150, sat: 110 },
};

function panelGap(mode: ChartLayoutMode): number {
  return mode === "stack" ? 16 : 6;
}

const CHART_HEIGHTS_KEY = "us-stock-screener:chart-heights:v2";
const MIN_PANE_H = 60;
const MAX_PANE_H = 560;

type PanelHeights = { candle: number; decision: number; mid: number; sat: number };

function clampPaneH(n: number): number {
  return Math.min(MAX_PANE_H, Math.max(MIN_PANE_H, Math.round(n)));
}

function ChartHeightResizer({
  variant,
  onDragDelta,
  onDragEnd,
}: {
  variant: "light" | "dark";
  onDragDelta: (dy: number) => void;
  onDragEnd: () => void;
}) {
  const onMouseDown = (e: ReactMouseEvent) => {
    e.preventDefault();
    let lastY = e.clientY;
    const onMove = (ev: MouseEvent) => {
      const dy = ev.clientY - lastY;
      lastY = ev.clientY;
      if (dy !== 0) onDragDelta(dy);
    };
    const onUp = () => {
      document.removeEventListener("mousemove", onMove);
      document.removeEventListener("mouseup", onUp);
      onDragEnd();
    };
    document.addEventListener("mousemove", onMove);
    document.addEventListener("mouseup", onUp);
  };
  return (
    <div
      role="separator"
      aria-label="拖动调整上下子图高度"
      title="拖动调整子图高度（TradingView 式分隔条）"
      onMouseDown={onMouseDown}
      style={{
        height: 3,
        margin: "2px 0",
        cursor: "row-resize",
        borderRadius: 2,
        background: variant === "dark" ? "rgba(25, 118, 210, 0.55)" : "rgba(66, 165, 245, 0.5)",
        opacity: 0.85,
        flexShrink: 0,
        boxShadow: variant === "dark" ? "0 0 0 0.5px rgba(13, 71, 161, 0.6)" : "0 0 0 0.5px rgba(144, 202, 249, 0.8)",
      }}
    />
  );
}

export type ChartPanelSettings = {
  candle?: { visible?: boolean; height?: number };
  decision?: { visible?: boolean; height?: number };
  mid?: { visible?: boolean; height?: number };
  sat?: { visible?: boolean; height?: number };
};

export function SyncedStockCharts({
  candles,
  dividendDates,
  decisionSeries,
  midSeries,
  satSeries,
  referenceLines,
  variant = "light",
  formulaText = "(36 + P) * 1.36",
  chartInterval = "1d",
  layoutMode = "compact",
  priceZones,
  viewportSessionKey,
}: {
  candles: Candle[];
  dividendDates?: string[];
  decisionSeries: DecisionCurvePoint[];
  midSeries?: MidDirectionApiPoint[];
  satSeries?: SaturationApiPoint[];
  referenceLines?: DecisionCurveRefLines | null;
  formulaText?: string;
  variant?: "light" | "dark";
  chartInterval?: string;
  layoutMode?: ChartLayoutMode;
  priceZones?: ChartPriceZonesFlat | null;
  /** 同一代码+周期内自动刷新时保留时间窗位置（不传则每次 fitContent） */
  viewportSessionKey?: string;
}) {
  const intraday = isIntradayInterval(chartInterval);
  const savedViewportRef = useRef<{ key: string; lr: { from: number; to: number } } | null>(null);
  const baseHeights = CHART_PANEL_HEIGHTS[layoutMode] ?? CHART_PANEL_HEIGHTS.compact;
  const [heights, setHeights] = useState<PanelHeights>(() => {
    try {
      const raw = localStorage.getItem(CHART_HEIGHTS_KEY);
      if (raw) {
        const p = JSON.parse(raw) as Partial<PanelHeights>;
        return {
          candle: clampPaneH(p.candle ?? baseHeights.candle),
          decision: clampPaneH(p.decision ?? baseHeights.decision),
          mid: clampPaneH(p.mid ?? baseHeights.mid),
          sat: clampPaneH(p.sat ?? baseHeights.sat),
        };
      }
    } catch {
      /* ignore */
    }
    return { ...baseHeights };
  });
  const heightsRef = useRef(heights);
  heightsRef.current = heights;
  const chartsLiveRef = useRef<{ c?: LWChart; d?: LWChart; m?: LWChart; s?: LWChart }>({});
  const panelHeights = heights;
  const sectionGap = panelGap(layoutMode);
  const midData = midSeries ?? EMPTY_MID;
  const satData = satSeries ?? EMPTY_SAT;
  const candleElRef = useRef<HTMLDivElement>(null);
  const decisionElRef = useRef<HTMLDivElement>(null);
  const midElRef = useRef<HTMLDivElement>(null);
  const satElRef = useRef<HTMLDivElement>(null);
  /** 四图纵向叠放容器：用于画「同一时间点」贯穿虚线 */
  const chartsStackRef = useRef<HTMLDivElement>(null);

  const candleByTime = useCandleByTime(candles);
  const decisionByTime = useDecisionByTime(decisionSeries);
  const midByTime = useMidByTime(midData);
  const satByTime = useSatByTime(satData);
  const priceZonesOhlcText = useMemo(
    () => (priceZones ? formatPriceZonesOhlcText(priceZones) : null),
    [priceZones],
  );

  const [ohlcBar, setOhlcBar] = useState<OhlcBarState | null>(null);
  const [jueceHover, setJueceHover] = useState<{
    time: string;
    p: number | null;
    juece: number | null;
    jueceA: number | null;
  } | null>(null);
  /** 贯穿虚线锚定日：叠在整列最下端，长页滚到副图时仍能读当前十字线日期（TV 式） */
  const [sharedRulerTimeLabel, setSharedRulerTimeLabel] = useState<string | null>(null);
  /** 视口坐标：用于 `position:fixed` 日期胶囊（随页面滚动与虚线对齐） */
  const [sharedRulerViewportCenterX, setSharedRulerViewportCenterX] = useState<number | null>(null);
  /** 贯穿四图的纵向虚线（相对 chartsStack 左缘像素） */
  const [sharedStackVertX, setSharedStackVertX] = useState<number | null>(null);
  /** 逻辑索引 → 视口 X，供 scroll/resize 时重算日期胶囊（避免闭包陈旧） */
  const sharedRulerLogicalRef = useRef<number | null>(null);

  const applyPaneHeights = useCallback((next: PanelHeights, persist = false) => {
    heightsRef.current = next;
    chartsLiveRef.current.c?.applyOptions({ height: next.candle });
    chartsLiveRef.current.d?.applyOptions({ height: next.decision });
    chartsLiveRef.current.m?.applyOptions({ height: next.mid });
    chartsLiveRef.current.s?.applyOptions({ height: next.sat });
    if (candleElRef.current) candleElRef.current.style.minHeight = `${next.candle}px`;
    if (decisionElRef.current) decisionElRef.current.style.minHeight = `${next.decision}px`;
    if (midElRef.current) midElRef.current.style.minHeight = `${next.mid}px`;
    if (satElRef.current) satElRef.current.style.minHeight = `${next.sat}px`;
    if (persist) {
      setHeights(next);
      try {
        localStorage.setItem(CHART_HEIGHTS_KEY, JSON.stringify(next));
      } catch {
        /* ignore */
      }
    }
  }, []);

  useEffect(() => {
    const base = CHART_PANEL_HEIGHTS[layoutMode] ?? CHART_PANEL_HEIGHTS.compact;
    applyPaneHeights(
      {
        candle: clampPaneH(base.candle),
        decision: clampPaneH(base.decision),
        mid: clampPaneH(base.mid),
        sat: clampPaneH(base.sat),
      },
      true,
    );
  }, [layoutMode, applyPaneHeights]);

  const dragPaneOnly = useCallback(
    (pane: keyof PanelHeights, dy: number) => {
      const h = heightsRef.current;
      const nextH = clampPaneH(h[pane] + dy);
      if (nextH === h[pane]) return;
      applyPaneHeights({ ...h, [pane]: nextH }, false);
    },
    [applyPaneHeights],
  );

  const lastDecisionRow = useMemo(() => {
    for (let i = decisionSeries.length - 1; i >= 0; i--) {
      const r = decisionSeries[i];
      if (r && rawTimeToKey(r.time)) return r;
    }
    return null;
  }, [decisionSeries]);

  const lastMid = useMemo(() => {
    for (let i = midData.length - 1; i >= 0; i--) {
      const r = midData[i];
      if (r && rawTimeToKey(r.time)) return r;
    }
    return null;
  }, [midData]);

  const lastSat = useMemo(() => {
    for (let i = satData.length - 1; i >= 0; i--) {
      const r = satData[i];
      if (r && rawTimeToKey(r.time)) return r;
    }
    return null;
  }, [satData]);

  const lastCandleBar = useMemo(() => {
    for (let i = candles.length - 1; i >= 0; i--) {
      const c = candles[i];
      if (!c) continue;
      const tk = rawTimeToKey(c.time);
      if (!tk) continue;
      return candleToOhlcBar(c, tk);
    }
    return null;
  }, [candles]);

  /** 十字线激活时勿回落到末根，避免 OHLC 日期与底部虚线标签不一致 */
  const displayOhlc = ohlcBar ?? (jueceHover ? null : lastCandleBar);

  const displayChgPct = useMemo(() => {
    if (!displayOhlc) return null as number | null;
    let prevClose: number | null = null;
    for (let i = 0; i < candles.length; i++) {
      const c = candles[i];
      if (!c) continue;
      const tk = rawTimeToKey(c.time);
      if (tk !== displayOhlc.time) continue;
      if (i > 0) prevClose = candles[i - 1]?.close ?? null;
      break;
    }
    if (prevClose == null || !prevClose || !displayOhlc.c) return null;
    return ((displayOhlc.c - prevClose) / prevClose) * 100;
  }, [candles, displayOhlc]);

  const effDisp = useMemo(() => effectiveJueceRefLines(referenceLines), [referenceLines]);
  const lastP =
    lastDecisionRow?.p != null && !Number.isNaN(Number(lastDecisionRow.p))
      ? Number(lastDecisionRow.p)
      : null;

  useEffect(() => {
    setOhlcBar(null);
    setJueceHover(null);
  }, [candles, decisionSeries, midData, satData, referenceLines, variant]);

  useEffect(() => {
    const elC = candleElRef.current;
    const elD = decisionElRef.current;
    if (!elC || !elD || candles.length === 0) return;

    const isDark = variant === "dark";
    let syncDepth = 0;
    const beginSync = () => {
      syncDepth++;
    };
    const endSync = () => {
      syncDepth--;
    };
    const isSyncing = () => syncDepth > 0;

    let chartMid: LWChart | null = null;
    let chartSat: LWChart | null = null;

    /** 防止 K 线 ↔ 决策 十字线互设时递归 */
    let xhDepth = 0;

    type DragPanMode = "pending" | "time" | "candleY";
    type DragPanState = {
      lastClientX: number;
      lastClientY: number;
      startClientX: number;
      startClientY: number;
      mode: DragPanMode;
      plotChart: LWChart;
      onCandleChart: boolean;
    };
    let dragPanState: DragPanState | null = null;

    const candlePriceOverride = { current: null as { minValue: number; maxValue: number } | null };

    const sanitizePriceRange = (
      r: { minValue: number; maxValue: number } | null,
    ): { minValue: number; maxValue: number } | null => {
      if (!r) return null;
      let mn = r.minValue;
      let mx = r.maxValue;
      if (!Number.isFinite(mn) || !Number.isFinite(mx)) return null;
      if (mx <= mn) mx = mn + Math.max(Math.abs(mn) * 1e-6, 1e-6);
      return { minValue: mn, maxValue: mx };
    };

    const decisionPriceOverride = { current: null as { minValue: number; maxValue: number } | null };

    const candleData = candles
      .map((c) => {
        const ts = rawTimeToLwTime(c.time);
        if (ts == null) return null;
        return {
          time: ts,
          open: c.open,
          high: c.high,
          low: c.low,
          close: c.close,
          volume: c.volume,
        };
      })
      .filter(
        (x): x is { time: Time; open: number; high: number; low: number; close: number; volume?: number } =>
          x !== null,
      );
    if (candleData.length === 0) return;

    /** 四图共用 K 线时间轴：不可见锚点序列（须先于各指标 series 挂载） */
    const candleTimelineAnchorPts = candleData.map((c) => ({ time: c.time, value: 0 }));

    const candleTimesForSnap = candles.map((c) => c.time);
    const candleIndexByKey = new Map<string, number>();
    for (let i = 0; i < candleData.length; i++) {
      const k = timeKeyFromCrosshair(candleData[i]!.time);
      if (k) candleIndexByKey.set(k, i);
    }

    /** 吸附到 K 线柱：用主图逻辑索引，避免 coordinateToTime 插值与 Time 类型不一致（周/日/60m） */
    const snapToBarTime = (t: Time): Time => {
      const idx = candleIndexByKey.get(timeKeyFromCrosshair(t));
      if (idx != null && candleData[idx]) return candleData[idx]!.time as Time;
      return snapToNearestCandleTime(t, candleTimesForSnap);
    };

    const volumeData = candleData
      .map((c) => {
        const vol = c.volume;
        if (vol == null || Number.isNaN(Number(vol)) || Number(vol) <= 0) return null;
        const up = c.close >= c.open;
        return {
          time: c.time,
          value: Number(vol),
          color: up ? "#ef5350" : "#26a69a",
        };
      })
      .filter((x): x is { time: Time; value: number; color: string } => x !== null);

    const stackPaneInit = chartsStackRef.current;
    if (stackPaneInit) {
      stackPaneInit.tabIndex = 0;
      stackPaneInit.style.outline = "none";
    }

    // 去掉上一张图残留的 canvas（含 React StrictMode：effect 清理后再建图），避免部分环境下 createChart 失败或「一闪后空白」
    elC.replaceChildren();
    elD.replaceChildren();
    elC.style.position = "relative";
    elD.style.position = "relative";
    const elM = midElRef.current;
    const elS = satElRef.current;
    if (elM) {
      elM.replaceChildren();
      elM.style.position = "relative";
    }
    if (elS) {
      elS.replaceChildren();
      elS.style.position = "relative";
    }

    const stackWrap = chartsStackRef.current;
    const layoutW = Math.max(
      200,
      Math.round(
        (stackWrap?.getBoundingClientRect().width ||
          elC.getBoundingClientRect().width ||
          elC.clientWidth ||
          0) as number,
      ),
    );
    const chartW = layoutW;
    const chartDW = layoutW;

    const chartC = createChart(elC, {
      width: chartW,
      height: panelHeights.candle,
      layout: {
        background: { type: ColorType.Solid, color: isDark ? "#1e1e1e" : "#fafafa" },
        textColor: isDark ? "#c4c4c4" : "#333",
      },
      grid: {
        vertLines: { color: isDark ? "#333" : "#e8e8e8" },
        horzLines: { color: isDark ? "#333" : "#e8e8e8" },
      },
      rightPriceScale: { borderVisible: true },
      leftPriceScale: { visible: false, borderVisible: false },
      timeScale: { visible: true, borderVisible: true, fixLeftEdge: false, fixRightEdge: false },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: crosshairVertOpts(isDark),
        horzLine: { width: 1, color: isDark ? "#888" : "#666", style: 2, labelVisible: true },
      },
      handleScale: { axisPressedMouseMove: { time: false, price: true }, mouseWheel: false, pinch: true },
      handleScroll: { mouseWheel: false, pressedMouseMove: false, horzTouchDrag: false, vertTouchDrag: false },
    });

    const subChartTimeScale = {
      visible: true,
      borderVisible: true,
      fixLeftEdge: false,
      fixRightEdge: false,
      timeVisible: true,
      secondsVisible: intraday,
    };

    const chartD = createChart(elD, {
      width: chartDW,
      height: panelHeights.decision,
      layout: {
        background: { type: ColorType.Solid, color: isDark ? "#161616" : "#f5f5f5" },
        textColor: isDark ? "#b0b0b0" : "#333",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: isDark ? "#333" : "#ddd" },
        horzLines: { color: isDark ? "#333" : "#ddd" },
      },
      rightPriceScale: { borderVisible: true, scaleMargins: { ...JUECE_OVERLAY_SCALE_MARGINS } },
      leftPriceScale: { visible: false },
      timeScale: subChartTimeScale,
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: crosshairVertOpts(isDark),
        horzLine: { width: 1, color: isDark ? "#888" : "#666", style: 2, labelVisible: true },
      },
      handleScale: { axisPressedMouseMove: { time: false, price: true }, mouseWheel: false, pinch: true },
      handleScroll: { mouseWheel: false, pressedMouseMove: false, horzTouchDrag: false, vertTouchDrag: false },
    });

    const candleLogicalRangeBounds = (): { i0: number; i1: number } | null => {
      const lr = chartC.timeScale().getVisibleLogicalRange();
      if (lr == null || !Number.isFinite(lr.from) || !Number.isFinite(lr.to)) return null;
      const i0 = Math.max(0, Math.floor(lr.from));
      const i1 = Math.min(candleData.length - 1, Math.ceil(lr.to));
      if (i1 < i0) return null;
      return { i0, i1 };
    };

    const priceRangeFromLogicalIndices = (
      i0: number,
      i1: number,
      padRatio = 0.05,
    ): { minValue: number; maxValue: number } | null => {
      let minP = Infinity;
      let maxP = -Infinity;
      for (let i = i0; i <= i1; i++) {
        const c = candleData[i]!;
        const bodyHi = Math.max(c.open, c.close);
        const bodyLo = Math.min(c.open, c.close);
        const bodySpan = Math.max(bodyHi - bodyLo, bodyHi * 0.008, 1e-6);
        const wickHi = Math.min(c.high, bodyHi + bodySpan * 2.5);
        const wickLo = Math.max(c.low, bodyLo - bodySpan * 2.5);
        minP = Math.min(minP, wickLo);
        maxP = Math.max(maxP, wickHi);
      }
      if (!Number.isFinite(minP) || !Number.isFinite(maxP)) return null;
      const span = maxP - minP;
      const ref = Math.max(Math.abs(maxP), Math.abs(minP), 1);
      const pad = Math.max(span * padRatio, ref * 0.004, 1e-6);
      return { minValue: minP - pad, maxValue: maxP + pad };
    };

    /** 可见窗内若存在历史尖峰（AMC 2021），用右侧近期 K 线价位作为 Y 操作/自动缩放基准 */
    const smartVisibleCandlePriceRange = (): { minValue: number; maxValue: number } | null => {
      const bounds = candleLogicalRangeBounds();
      if (!bounds) return null;
      const full = priceRangeFromLogicalIndices(bounds.i0, bounds.i1);
      if (!full) return null;
      const visLen = bounds.i1 - bounds.i0 + 1;
      const tailBars = Math.max(12, Math.min(visLen, Math.ceil(visLen * 0.4)));
      const tailI0 = Math.max(bounds.i0, bounds.i1 - tailBars + 1);
      const tail = priceRangeFromLogicalIndices(tailI0, bounds.i1, 0.1);
      if (!tail) return full;
      const fullSpan = full.maxValue - full.minValue;
      const tailSpan = tail.maxValue - tail.minValue;
      if (fullSpan > tailSpan * 2.2 && tailSpan > 0) return tail;
      return full;
    };

    const isSquashedCandlePriceView = (): boolean => {
      const bounds = candleLogicalRangeBounds();
      if (!bounds) return false;
      const full = priceRangeFromLogicalIndices(bounds.i0, bounds.i1);
      const visLen = bounds.i1 - bounds.i0 + 1;
      const tailBars = Math.max(12, Math.min(visLen, Math.ceil(visLen * 0.4)));
      const tailI0 = Math.max(bounds.i0, bounds.i1 - tailBars + 1);
      const tail = priceRangeFromLogicalIndices(tailI0, bounds.i1, 0.1);
      if (!full || !tail) return false;
      return full.maxValue - full.minValue > (tail.maxValue - tail.minValue) * 2.2;
    };

    const effectiveCandlePriceSpan = (): number | null => {
      const bounds = candleLogicalRangeBounds();
      if (!bounds) return null;
      let minP = Infinity;
      let maxP = -Infinity;
      for (let i = bounds.i0; i <= bounds.i1; i++) {
        const c = candleData[i]!;
        const bodyHi = Math.max(c.open, c.close);
        const bodyLo = Math.min(c.open, c.close);
        minP = Math.min(minP, bodyLo);
        maxP = Math.max(maxP, bodyHi);
      }
      if (!Number.isFinite(minP) || !Number.isFinite(maxP)) return null;
      return Math.max(maxP - minP, 1e-6);
    };

    const displayedCandlePriceSpan = (): number | null => {
      if (candlePriceOverride.current) {
        return candlePriceOverride.current.maxValue - candlePriceOverride.current.minValue;
      }
      const smart = smartVisibleCandlePriceRange();
      if (smart) return smart.maxValue - smart.minValue;
      const bounds = candleLogicalRangeBounds();
      if (!bounds) return null;
      const vis = priceRangeFromLogicalIndices(bounds.i0, bounds.i1);
      return vis ? vis.maxValue - vis.minValue : null;
    };

    /** Y 轴显示范围远大于当前可见 K 线真实波动（附图 -2~10 压扁近期） */
    const isLooseCandleYView = (): boolean => {
      const dataSpan = effectiveCandlePriceSpan();
      const dispSpan = displayedCandlePriceSpan();
      if (dataSpan == null || dispSpan == null) return false;
      return dispSpan > dataSpan * 1.65;
    };

    const tightVisibleCandlePriceRange = (): { minValue: number; maxValue: number } | null => {
      const bounds = candleLogicalRangeBounds();
      if (!bounds) return null;
      return priceRangeFromLogicalIndices(bounds.i0, bounds.i1, 0.08);
    };

    const lastVisibleClose = (): number | null => {
      const lc = candleData[candleData.length - 1]?.close;
      return lc != null && Number.isFinite(lc) ? lc : null;
    };

    const rangeContainsPrice = (
      r: { minValue: number; maxValue: number },
      px: number,
      slackRatio = 0.001,
    ) => {
      const slack = Math.max(Math.abs(px) * slackRatio, 1e-6);
      return px >= r.minValue - slack && px <= r.maxValue + slack;
    };

    /** 价轴范围与当前收盘价脱节（如 ARTC ~9.9 却显示 -2~8） */
    const isCandleYOutOfBand = (): boolean => {
      const lc = lastVisibleClose();
      if (lc == null) return false;
      if (candlePriceOverride.current) {
        return !rangeContainsPrice(candlePriceOverride.current, lc, 0.002);
      }
      const tight = tightVisibleCandlePriceRange();
      if (!tight) return false;
      return !rangeContainsPrice(tight, lc, 0.02);
    };

    const mountCandleTimeAnchor = (chart: LWChart): LineSeriesApi => {
      const anchorScaleId = "candle-time-anchor";
      try {
        chart.priceScale(anchorScaleId).applyOptions({
          visible: false,
          autoScale: false,
          scaleMargins: { top: 0, bottom: 0 },
        });
      } catch {
        /* chart 已 remove */
      }
      const anchor = chart.addLineSeries({
        color: "rgba(0,0,0,0)",
        lineWidth: 0,
        lineVisible: false,
        lastValueVisible: false,
        priceLineVisible: false,
        crosshairMarkerVisible: false,
        priceScaleId: anchorScaleId,
      });
      anchor.setData(candleTimelineAnchorPts as never);
      return anchor;
    };

    /** 与副图一致：先挂全量 K 线时间锚点，保证四图 logical index 对齐 */
    mountCandleTimeAnchor(chartC);

    const candleAutoscaleInfoProvider = (
      original: () => { priceRange: { minValue: number; maxValue: number } } | null,
    ) => {
      const lc = lastVisibleClose();
      const pickTight = () => sanitizePriceRange(tightVisibleCandlePriceRange());

      if (candlePriceOverride.current) {
        const o = candlePriceOverride.current;
        if (lc != null && !rangeContainsPrice(o, lc, 0.002)) {
          const tight = pickTight();
          if (tight) {
            candlePriceOverride.current = tight;
            return { priceRange: tight };
          }
        }
        return { priceRange: { minValue: o.minValue, maxValue: o.maxValue } };
      }
      const orig = original();
      const smart = smartVisibleCandlePriceRange();
      const tight = pickTight();
      if (lc != null && orig && tight && !rangeContainsPrice(orig.priceRange, lc, 0.002)) {
        return { priceRange: tight };
      }
      if (smart) {
        if (orig) {
          const os = orig.priceRange.maxValue - orig.priceRange.minValue;
          const ss = smart.maxValue - smart.minValue;
          if (os > ss * 2.2) return { priceRange: smart };
        } else {
          return { priceRange: smart };
        }
      }
      if (tight && lc != null && orig && !rangeContainsPrice(orig.priceRange, lc, 0.02)) {
        return { priceRange: tight };
      }
      return orig ?? (tight ? { priceRange: tight } : original());
    };

    const candleSeries: CandleSeriesApi = chartC.addCandlestickSeries({
      upColor: "#26a69a",
      downColor: "#ef5350",
      borderVisible: false,
      wickUpColor: "#26a69a",
      wickDownColor: "#ef5350",
      autoscaleInfoProvider: candleAutoscaleInfoProvider,
    });
    candleSeries.setData(candleData as never);
    if (dividendDates?.length) {
      const markers = dividendMarkerTimes(dividendDates, candleTimesForSnap).map((time) => ({
        time,
        position: "aboveBar" as const,
        color: "#c62828",
        shape: "circle" as const,
        text: "红",
      }));
      candleSeries.setMarkers(markers);
    } else {
      candleSeries.setMarkers([]);
    }
    candleSeries.priceScale().applyOptions({
      scaleMargins: { top: 0.06, bottom: 0.26 },
    });
    if (priceZones) {
      const addCandleZoneLine = (price: number | undefined, color: string, title: string) => {
        if (price == null || Number.isNaN(price)) return;
        candleSeries.createPriceLine({
          price,
          title,
          color,
          lineWidth: 1,
          lineStyle: 2,
          axisLabelVisible: false,
        });
      };
      addCandleZoneLine(priceZones.buyLo, "#2e7d32", "支撑下");
      addCandleZoneLine(priceZones.buyHi, "#43a047", "支撑上");
      addCandleZoneLine(priceZones.sellLo, "#ef6c00", "阻力下");
      addCandleZoneLine(priceZones.sellHi, "#e65100", "阻力上");
    }

    /** 强制重算 K 线右价轴 */
    const refreshCandlePriceScale = () => {
      try {
        candleSeries.applyOptions({ autoscaleInfoProvider: candleAutoscaleInfoProvider });
        const ps = chartC.priceScale("right");
        ps.applyOptions({ autoScale: false });
        ps.applyOptions({ autoScale: true, scaleMargins: { top: 0.06, bottom: 0.26 } });
      } catch {
        /* chart 已 remove */
      }
    };

    const ensureCandleYOverrideForInteraction = () => {
      const tight = sanitizePriceRange(tightVisibleCandlePriceRange());
      const smart = sanitizePriceRange(smartVisibleCandlePriceRange());
      const seed = smart ?? tight;
      if (!seed) return;
      if (!candlePriceOverride.current) {
        candlePriceOverride.current = seed;
        return;
      }
      if (isLooseCandleYView()) {
        candlePriceOverride.current = tight ?? seed;
      }
    };

    const syncCandleYToVisible = () => {
      if (!isSquashedCandlePriceView() && !isLooseCandleYView() && !isCandleYOutOfBand()) return;
      const tight = sanitizePriceRange(tightVisibleCandlePriceRange());
      if (!tight) return;
      candlePriceOverride.current = tight;
      refreshCandlePriceScale();
    };

    /** 左右平移后可见窗变化，旧的 Y override 可能仍锁在过宽价位带 */
    const maybeRefreshCandleYAfterTimePan = () => {
      if (!isSquashedCandlePriceView() && !isLooseCandleYView() && !isCandleYOutOfBand()) return;
      ensureCandleYOverrideForInteraction();
      if (isCandleYOutOfBand()) {
        const tight = sanitizePriceRange(tightVisibleCandlePriceRange());
        if (tight) candlePriceOverride.current = tight;
      }
      refreshCandlePriceScale();
    };

    let leftGutterPx = 0;
    let volumeSeries: HistogramSeriesApi | null = null;
    if (volumeData.length > 0) {
      volumeSeries = chartC.addHistogramSeries({
        priceFormat: {
          type: "custom",
          formatter: (v: number) => {
            if (!Number.isFinite(v)) return "";
            if (Math.abs(v) >= 10000) return `${(v / 10000).toFixed(2)}万`;
            return String(Math.round(v));
          },
        },
        priceScaleId: "left",
      });
      chartC.priceScale("left").applyOptions({
        scaleMargins: { top: 0.78, bottom: 0 },
        entireTextOnly: true,
        visible: false,
      });
      volumeSeries.setData(volumeData as never);
      leftGutterPx = 56;
    }

    const applyLeftPriceGutter = (gutter: number) => {
      const charts = [chartC, chartD, chartMid, chartSat].filter((c): c is LWChart => c != null);
      for (const ch of charts) {
        try {
          ch.priceScale("left").applyOptions({
            visible: false,
            minimumWidth: gutter,
          });
        } catch {
          /* ignore */
        }
      }
    };
    // applyLeftPriceGutter 在 mid/sat 图创建后再调用

    const jueceData = decisionSeries
      .map((r) => {
        const t = rawTimeToLwTime(r.time);
        if (t == null) return null;
        const v = r.juece;
        if (v == null || Number.isNaN(Number(v))) return null;
        return { time: t, value: Number(v) };
      })
      .filter((x): x is { time: Time; value: number } => x !== null);

    const jueceAData = decisionSeries
      .map((r) => {
        const t = rawTimeToLwTime(r.time);
        if (t == null) return null;
        const v = r.jueceA;
        if (v == null || Number.isNaN(Number(v))) return null;
        return { time: t, value: Number(v) };
      })
      .filter((x): x is { time: Time; value: number } => x !== null);

    const eff = effectiveJueceRefLines(referenceLines);
    const refPrices = [eff.B, eff.A, eff.S, eff.C].filter((x): x is number => typeof x === "number" && !Number.isNaN(x));

    const mergeRefIntoAutoscale = (
      original: () => { priceRange: { minValue: number; maxValue: number } } | null,
    ) => {
      const res = original();
      if (!res) return null;
      let mn = res.priceRange.minValue;
      let mx = res.priceRange.maxValue;
      for (const d of jueceAData) {
        mn = Math.min(mn, d.value);
        mx = Math.max(mx, d.value);
      }
      for (const p of refPrices) {
        mn = Math.min(mn, p);
        mx = Math.max(mx, p);
      }
      const pad = Math.max((mx - mn) * 0.05, 0.5);
      return { priceRange: { minValue: mn - pad, maxValue: mx + pad } };
    };

    const decisionTimeAnchor = mountCandleTimeAnchor(chartD);

    let jueceSeries: LineSeriesApi | null = null;
    let jueceASeries: LineSeriesApi | null = null;
    let refHost: LineSeriesApi | null = null;

    if (jueceData.length > 0) {
      jueceSeries = chartD.addLineSeries({
        color: isDark ? "#64b5f6" : "#1565c0",
        lineWidth: 2,
        lastValueVisible: false,
        priceLineVisible: false,
        autoscaleInfoProvider: (original) => {
          if (decisionPriceOverride.current) {
            return { priceRange: decisionPriceOverride.current };
          }
          return mergeRefIntoAutoscale(original);
        },
      });
      jueceSeries.setData(jueceData as never);
      refHost = jueceSeries;
    }

    if (jueceAData.length > 0) {
      jueceASeries = chartD.addLineSeries({
        color: isDark ? "#ffb74d" : "#e65100",
        lineWidth: 1,
        lastValueVisible: false,
        priceLineVisible: false,
        autoscaleInfoProvider:
          jueceData.length > 0
            ? undefined
            : (original) => {
                if (decisionPriceOverride.current) {
                  return { priceRange: decisionPriceOverride.current };
                }
                return mergeRefIntoAutoscale(original);
              },
      });
      jueceASeries.setData(jueceAData as never);
      if (!refHost) refHost = jueceASeries;
    }

    // 决策图无任何 series 时，部分 lightweight-charts 版本在 fitContent/setVisibleRange 上会抛错导致 React 白屏
    if (!jueceSeries && !jueceASeries) {
      const placeholder = chartD.addLineSeries({
        color: isDark ? "#3a3a3a" : "#e8e8e8",
        lineWidth: 1,
        lastValueVisible: false,
        priceLineVisible: false,
        autoscaleInfoProvider: (original) => {
          if (decisionPriceOverride.current) {
            return { priceRange: decisionPriceOverride.current };
          }
          return original();
        },
      });
      const flat = candleData.map((bar) => ({ time: bar.time as string, value: 48 }));
      placeholder.setData(flat as never);
      refHost = placeholder;
    }

    const addRef = (price: number | undefined, color: string, title = "") => {
      if (refHost == null || price == null || Number.isNaN(price)) return;
      refHost.createPriceLine({
        price,
        title,
        color,
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: Boolean(title),
      });
    };
    addRef(eff.B, "#7b1fa2");
    addRef(eff.A, "#5e35b1");
    addRef(eff.S, "#3949ab");
    addRef(eff.C, "#c62828");

    const applyInitialViewport = () => {
      const saved =
        viewportSessionKey && savedViewportRef.current?.key === viewportSessionKey
          ? savedViewportRef.current.lr
          : null;
      if (saved && Number.isFinite(saved.from) && Number.isFinite(saved.to)) {
        try {
          chartC.timeScale().setVisibleLogicalRange(saved);
        } catch {
          chartC.timeScale().fitContent();
        }
      } else {
        chartC.timeScale().fitContent();
      }
      requestAnimationFrame(() => {
        syncCandleYToVisible();
      });
    };
    applyInitialViewport();
    /** 与主图对齐须用 **逻辑窗**（可超出首尾柱留白）；`setVisibleRange` 会按各图数据裁剪，副图会卡在末根日贴边 */
    const lrInitial = chartC.timeScale().getVisibleLogicalRange();
    const tr0 = chartC.timeScale().getVisibleRange();
    if (lrInitial) {
      try {
        chartD.timeScale().setVisibleLogicalRange(lrInitial);
      } catch {
        chartD.timeScale().fitContent();
      }
    } else if (tr0) {
      try {
        chartD.timeScale().setVisibleRange(tr0);
      } catch {
        chartD.timeScale().fitContent();
      }
    } else {
      chartD.timeScale().fitContent();
    }

    let tvDispose: (() => void) | null = null;
    let tvRepaint: (() => void) | null = null;
    let rafTvOverlay: number | null = null;
    if (jueceData.length > 0) {
      rafTvOverlay = requestAnimationFrame(() => {
        try {
          if (!elD.isConnected) return;
          const tv = mountJueceTvSignalOverlayLayer(
            chartD,
            elD,
            buildJueceTvSignalOverlays(jueceData, eff),
            isDark ? "dark" : "light",
            {
              priceSeries: jueceSeries ?? undefined,
              refLines: eff,
              scaleMargins: { ...JUECE_OVERLAY_SCALE_MARGINS },
            },
          );
          tvDispose = tv.dispose;
          tvRepaint = tv.repaint;
        } catch (e) {
          console.warn("juece overlay mount failed", e);
        }
      });
    }

    const midRowsForChart =
      midData.length > 0
        ? midData
            .map((r) => {
              const t = rawTimeToLwTime(r.time);
              if (t == null) return null;
              return { t, r };
            })
            .filter((x): x is { t: Time; r: MidDirectionApiPoint } => x !== null)
        : [];

    const diffPtsForMid = midRowsForChart
      .map(({ t, r }) => {
        const v = r.diff;
        if (v == null || Number.isNaN(Number(v))) return null;
        return { time: t, value: Number(v) };
      })
      .filter((x): x is { time: Time; value: number } => x !== null);

    const upperPtsForMid = midRowsForChart
      .map(({ t, r }) => {
        const v = r.upper;
        if (v == null || Number.isNaN(Number(v))) return null;
        return { time: t, value: Number(v) };
      })
      .filter((x): x is { time: Time; value: number } => x !== null);

    const lowerPtsForMid = midRowsForChart
      .map(({ t, r }) => {
        const v = r.lower;
        if (v == null || Number.isNaN(Number(v))) return null;
        return { time: t, value: Number(v) };
      })
      .filter((x): x is { time: Time; value: number } => x !== null);

    const satPtsForChart = satData.length
      ? satData
          .map((r) => {
            const t = rawTimeToLwTime(r.time);
            if (t == null) return null;
            const v = r.sat;
            if (v == null || Number.isNaN(Number(v))) return null;
            return { time: t as Time, value: Number(v) };
          })
          .filter((x): x is { time: Time; value: number } => x !== null)
      : [];

    const midByTime = new Map<string, MidDirectionApiPoint>();
    for (const r of midData) {
      const k = rawTimeToKey(r.time);
      if (k) midByTime.set(k, r);
    }
    const satByTime = new Map<string, SaturationApiPoint>();
    for (const r of satData) {
      const k = rawTimeToKey(r.time);
      if (k) satByTime.set(k, r);
    }

    let midSeriesForCross: BaselineSeriesApi | LineSeriesApi | null = null;
    let midTimeAnchor: LineSeriesApi | null = null;
    let satSeriesForCross: LineSeriesApi | null = null;
    let satTimeAnchor: LineSeriesApi | null = null;

    if (
      elM &&
      midData.length > 0 &&
      (diffPtsForMid.length > 0 || upperPtsForMid.length > 0 || lowerPtsForMid.length > 0)
    ) {
      chartMid = createChart(elM, {
        width: layoutW,
        height: panelHeights.mid,
        layout: {
          background: { type: ColorType.Solid, color: isDark ? "#161616" : "#f7f7f7" },
          textColor: isDark ? "#b0b0b0" : "#333",
          fontSize: 11,
        },
        grid: {
          vertLines: { color: isDark ? "#333" : "#e0e0e0" },
          horzLines: { color: isDark ? "#333" : "#e0e0e0" },
        },
        rightPriceScale: { borderVisible: true },
        leftPriceScale: { visible: false },
        timeScale: subChartTimeScale,
        crosshair: {
          mode: CrosshairMode.Normal,
          vertLine: crosshairVertOpts(isDark),
          horzLine: { width: 1, color: isDark ? "#888" : "#666", style: 2, labelVisible: true },
        },
        handleScale: { axisPressedMouseMove: { time: false, price: true }, mouseWheel: false, pinch: true },
        handleScroll: { mouseWheel: false, pressedMouseMove: false, horzTouchDrag: false, vertTouchDrag: false },
      });

      midTimeAnchor = mountCandleTimeAnchor(chartMid);

      // Pine v4 作者脚本：plot(EMADIFF, area 红绿)；plot(UPPER, 橙)；plot(LOWER, 蓝)。不单独 plot(MB)。
      if (diffPtsForMid.length > 0) {
        const bl = chartMid.addBaselineSeries({
          baseValue: { type: "price", price: 0 },
          lineWidth: 2,
          /** 零轴上实心艳红、下实心艳绿（与 Pine 范围图观感一致，非半透明渐变） */
          topLineColor: "#f44336",
          bottomLineColor: "#43a047",
          topFillColor1: "rgba(244, 67, 54, 0.88)",
          topFillColor2: "rgba(244, 67, 54, 0.88)",
          bottomFillColor1: "rgba(67, 160, 71, 0.88)",
          bottomFillColor2: "rgba(67, 160, 71, 0.88)",
          lastValueVisible: true,
          priceLineVisible: false,
          priceFormat: { type: "price", precision: 2, minMove: 0.01 },
        });
        bl.setData(diffPtsForMid as never);
        midSeriesForCross = bl;
      }

      if (upperPtsForMid.length > 0) {
        const upLine = chartMid.addLineSeries({
          color: isDark ? "#ffb74d" : "#e65100",
          lineWidth: 2,
          lineStyle: 0,
          lastValueVisible: true,
          priceLineVisible: false,
          priceFormat: { type: "price", precision: 2, minMove: 0.01 },
        });
        upLine.setData(upperPtsForMid as never);
        if (!midSeriesForCross) midSeriesForCross = upLine;
      }

      if (lowerPtsForMid.length > 0) {
        const loLine = chartMid.addLineSeries({
          color: "#2962ff",
          lineWidth: 2,
          lastValueVisible: true,
          priceLineVisible: false,
          priceFormat: { type: "price", precision: 2, minMove: 0.01 },
        });
        loLine.setData(lowerPtsForMid as never);
        if (!midSeriesForCross) midSeriesForCross = loLine;
      }

      if (lrInitial) {
        try {
          chartMid.timeScale().setVisibleLogicalRange(lrInitial);
        } catch {
          if (tr0) {
            try {
              chartMid.timeScale().setVisibleRange(tr0);
            } catch {
              chartMid.timeScale().fitContent();
            }
          } else {
            chartMid.timeScale().fitContent();
          }
        }
      } else if (tr0) {
        try {
          chartMid.timeScale().setVisibleRange(tr0);
        } catch {
          chartMid.timeScale().fitContent();
        }
      } else {
        chartMid.timeScale().fitContent();
      }
    }

    if (elS && satPtsForChart.length > 0) {
      chartSat = createChart(elS, {
        width: layoutW,
        height: panelHeights.sat,
        layout: {
          background: { type: ColorType.Solid, color: isDark ? "#141414" : "#f5f5f5" },
          textColor: isDark ? "#aaa" : "#333",
          fontSize: 11,
        },
        grid: {
          vertLines: { color: isDark ? "#333" : "#ddd" },
          horzLines: { color: isDark ? "#333" : "#ddd" },
        },
        rightPriceScale: { borderVisible: true, scaleMargins: { top: 0.1, bottom: 0.15 } },
        leftPriceScale: { visible: false },
        timeScale: subChartTimeScale,
        crosshair: {
          mode: CrosshairMode.Normal,
          vertLine: crosshairVertOpts(isDark),
          horzLine: { width: 1, color: isDark ? "#888" : "#666", style: 2, labelVisible: true },
        },
        handleScale: { axisPressedMouseMove: { time: false, price: true }, mouseWheel: false, pinch: true },
        handleScroll: { mouseWheel: false, pressedMouseMove: false, horzTouchDrag: false, vertTouchDrag: false },
      });

      satTimeAnchor = mountCandleTimeAnchor(chartSat);

      const satLine = chartSat.addLineSeries({
        color: isDark ? "#ffb74d" : "#e65100",
        lineWidth: 2,
        lastValueVisible: true,
        priceLineVisible: false,
      });
      satLine.setData(satPtsForChart as never);
      satSeriesForCross = satLine;

      if (lrInitial) {
        try {
          chartSat.timeScale().setVisibleLogicalRange(lrInitial);
        } catch {
          if (tr0) {
            try {
              chartSat.timeScale().setVisibleRange(tr0);
            } catch {
              chartSat.timeScale().fitContent();
            }
          } else {
            chartSat.timeScale().fitContent();
          }
        }
      } else if (tr0) {
        try {
          chartSat.timeScale().setVisibleRange(tr0);
        } catch {
          chartSat.timeScale().fitContent();
        }
      } else {
        chartSat.timeScale().fitContent();
      }
    }

    applyLeftPriceGutter(leftGutterPx);

    /** 副图与主图 X 轴刻度对齐 */
    const syncTimeScaleMetricsFromC = () => {
      try {
        const o = chartC.timeScale().options();
        const patch = {
          rightOffset: o.rightOffset,
          barSpacing: o.barSpacing,
          fixLeftEdge: o.fixLeftEdge,
          fixRightEdge: o.fixRightEdge,
          lockVisibleTimeRangeOnResize: o.lockVisibleTimeRangeOnResize,
          minBarSpacing: o.minBarSpacing,
          maxBarSpacing: o.maxBarSpacing,
        };
        chartD.timeScale().applyOptions(patch);
        chartMid?.timeScale()?.applyOptions(patch);
        chartSat?.timeScale()?.applyOptions(patch);
      } catch {
        /* ignore */
      }
    };

    /**
     * 主图 **绘图区左右像素** 对应的时间（含逻辑留白）。`getVisibleRange()` 不外推，与 **决策图 `setVisibleLogicalRange`** 同屏时
     * 若仍用 `getVisibleRange` 去推中期/饱和度，时间窗会偏一截 → 竖格与 K/决策对不齐。
     */
    const getChartCPlotEdgeTimeRange = (): { from: Time; to: Time } | null => {
      try {
        const plotW = chartPlotWidth(chartC);
        const xR = Math.max(0, plotW - 1e-3);
        const tL = chartC.timeScale().coordinateToTime(0);
        const tR = chartC.timeScale().coordinateToTime(xR);
        if (tL == null || tR == null) return chartC.timeScale().getVisibleRange();
        const kL = timeKeyFromCrosshair(tL);
        const kR = timeKeyFromCrosshair(tR);
        if (!kL || !kR) return chartC.timeScale().getVisibleRange();
        if (kL <= kR) return { from: tL as Time, to: tR as Time };
        return { from: tR as Time, to: tL as Time };
      } catch {
        return chartC.timeScale().getVisibleRange();
      }
    };

    const visibleRangesEqual = (a: { from: Time; to: Time }, b: { from: Time; to: Time }) =>
      timeKeyFromCrosshair(a.from) === timeKeyFromCrosshair(b.from) &&
      timeKeyFromCrosshair(a.to) === timeKeyFromCrosshair(b.to);

    const logicalRangesCloseEnough = (
      a: { from: number; to: number } | null,
      b: { from: number; to: number } | null,
    ): boolean => {
      if (!a || !b) return false;
      return Math.abs(a.from - b.from) < 1e-4 && Math.abs(a.to - b.to) < 1e-4;
    };

    const followerCharts = (): LWChart[] => [chartD, chartMid, chartSat].filter((c): c is LWChart => c != null);

    /**
     * 以 chartC **已生效** 的 logical + scrollPosition 推副图。
     * 末根 K 线滚出右侧后，仅 setVisibleLogicalRange 会被副图「右缘钉住」；须配合 scrollToPosition（相对最后一根 bar）。
     */
    const syncFollowersViewportFromChartC = (opts?: { allowTimeFallback?: boolean }) => {
      syncTimeScaleMetricsFromC();
      let scrollPos: number | undefined;
      try {
        const sp = chartC.timeScale().scrollPosition();
        if (Number.isFinite(sp)) scrollPos = sp;
      } catch {
        /* ignore */
      }

      const lr = chartC.timeScale().getVisibleLogicalRange();
      const hasLr = lr != null && Number.isFinite(lr.from) && Number.isFinite(lr.to);

      if (!hasLr) {
        if (!opts?.allowTimeFallback) return false;
        const tr = chartC.timeScale().getVisibleRange();
        const trEdge = getChartCPlotEdgeTimeRange() ?? tr;
        if (!trEdge) return false;
        beginSync();
        try {
          for (const ch of followerCharts()) {
            try {
              ch.timeScale().setVisibleRange(trEdge);
            } catch {
              /* ignore */
            }
          }
        } finally {
          endSync();
        }
        return true;
      }

      beginSync();
      try {
        for (const ch of followerCharts()) {
          if (scrollPos !== undefined) {
            try {
              ch.timeScale().scrollToPosition(scrollPos, false);
            } catch {
              /* ignore */
            }
          }
          try {
            ch.timeScale().setVisibleLogicalRange({ from: lr.from, to: lr.to });
          } catch {
            /* ignore */
          }
          if (scrollPos !== undefined) {
            try {
              ch.timeScale().scrollToPosition(scrollPos, false);
            } catch {
              /* ignore */
            }
          }
        }
      } finally {
        endSync();
      }
      return true;
    };

    /** 四图平移/缩放：先写主图，再按主图实际 logical + scroll 同步副图 */
    const applyVisibleLogicalRangeToAllCharts = (next: { from: number; to: number }) => {
      if (!Number.isFinite(next.from) || !Number.isFinite(next.to) || !(next.to > next.from)) return;
      syncTimeScaleMetricsFromC();
      beginSync();
      try {
        chartC.timeScale().setVisibleLogicalRange(next);
      } catch {
        /* ignore */
      }
      endSync();
      syncFollowersViewportFromChartC();
      tvRepaint?.();
      scheduleSharedRulerRefresh();
    };

    const pushFollowersViewportFromC = () => {
      syncFollowersViewportFromChartC({ allowTimeFallback: true });
    };
    syncTimeScaleMetricsFromC();
    pushFollowersViewportFromC();

    /** 库内部 `merge` 偶发未把 `pressedMouseMove` 关死；`handleScroll: false` 在 4.2 会展开为四项全关（见 `chart-api.ts` `migrateHandleScaleScrollOptions`） */
    try {
      for (const ch of [chartC, chartD, chartMid, chartSat].filter((c): c is LWChart => c != null)) {
        ch.applyOptions({ handleScroll: false } as never);
      }
    } catch {
      /* ignore */
    }

    const midChart = chartMid;
    const satChart = chartSat;

    const lastCrosshairTimeRef = { current: null as Time | null };
    const lastCrosshairLogicalRef = { current: null as number | null };
    let rulerRafId = 0;
    const ensureFollowersAligned = () => {
      if (isSyncing()) return;
      const lrC = chartC.timeScale().getVisibleLogicalRange();
      if (!lrC || !Number.isFinite(lrC.from) || !Number.isFinite(lrC.to)) return;
      const followers: LWChart[] = [chartD, chartMid, chartSat].filter((c): c is LWChart => c != null);
      for (const ch of followers) {
        const lr = ch.timeScale().getVisibleLogicalRange();
        if (!logicalRangesCloseEnough(lr, lrC)) {
          syncTimeScaleMetricsFromC();
          pushFollowersViewportFromC();
          return;
        }
      }
    };

    const plotLogicalToStackPx = (logicalIdx: number): number | null => {
      const stack = chartsStackRef.current;
      if (!stack || !Number.isFinite(logicalIdx)) return null;
      try {
        const plotX = chartC.timeScale().logicalToCoordinate(logicalIdx);
        if (plotX == null || !Number.isFinite(plotX)) return null;
        return stackPxFromChartPlotX(chartC, plotX, stack);
      } catch {
        return null;
      }
    };

    const syncRulerTimeLabel = (t: unknown, logicalIdx?: number | null) => {
      if (t == null || t === undefined) {
        lastCrosshairTimeRef.current = null;
        lastCrosshairLogicalRef.current = null;
        sharedRulerLogicalRef.current = null;
        setSharedRulerTimeLabel(null);
        setSharedRulerViewportCenterX(null);
        setSharedStackVertX(null);
        return;
      }
      lastCrosshairTimeRef.current = t as Time;
      let li: number | null =
        logicalIdx != null && Number.isFinite(logicalIdx) ? logicalIdx : null;
      if (li == null) {
        const tk0 = timeKeyFromCrosshair(t);
        li = candleIndexByKey.get(tk0) ?? null;
      }
      lastCrosshairLogicalRef.current = li;
      sharedRulerLogicalRef.current = li;
      const tk = timeKeyFromCrosshair(t);
      setSharedRulerTimeLabel(tk ? formatRulerTimeLabel(tk, intraday) : null);
      const stack = chartsStackRef.current;
      if (!stack || li == null) {
        setSharedRulerViewportCenterX(null);
        setSharedStackVertX(null);
        return;
      }
      const spx = plotLogicalToStackPx(li);
      if (spx == null) {
        setSharedRulerViewportCenterX(null);
        setSharedStackVertX(null);
        return;
      }
      setSharedStackVertX(spx);
      const vx = stack.getBoundingClientRect().left + spx;
      setSharedRulerViewportCenterX(Number.isFinite(vx) ? clampRulerViewportCenterX(vx) : null);
    };

    const scheduleSharedRulerRefresh = () => {
      if (lastCrosshairTimeRef.current == null) return;
      if (rulerRafId) return;
      rulerRafId = requestAnimationFrame(() => {
        rulerRafId = 0;
        ensureFollowersAligned();
        syncRulerTimeLabel(lastCrosshairTimeRef.current, lastCrosshairLogicalRef.current);
      });
    };

    let settleVisibleRaf = 0;
    const scheduleSettleVisibleToChartC = () => {
      if (settleVisibleRaf) cancelAnimationFrame(settleVisibleRaf);
      let busyWaits = 0;
      const runSettle = () => {
        settleVisibleRaf = 0;
        /** 与 `setVisibleLogicalRange` 同帧嵌套时 `syncDepth` 可能仍 >0；若直接 return 会**永久**漏推副图 */
        if (isSyncing()) {
          if (++busyWaits > 240) return;
          settleVisibleRaf = requestAnimationFrame(runSettle);
          return;
        }
        const lrC = chartC.timeScale().getVisibleLogicalRange();
        const trC = chartC.timeScale().getVisibleRange();
        const followers: LWChart[] = [chartD, chartMid, chartSat].filter((c): c is LWChart => c != null);
        if (followers.length === 0) return;
        if (!trC && (!lrC || !Number.isFinite(lrC.from))) return;

        let needs = false;
        if (lrC != null && Number.isFinite(lrC.from) && Number.isFinite(lrC.to)) {
          for (const ch of followers) {
            const lr = ch.timeScale().getVisibleLogicalRange();
            if (!logicalRangesCloseEnough(lr, lrC)) {
              needs = true;
              break;
            }
          }
        } else {
          const trD = chartD.timeScale().getVisibleRange();
          if (!trC || !trD || !visibleRangesEqual(trD, trC)) needs = true;
          if (chartMid) {
            const trM = chartMid.timeScale().getVisibleRange();
            if (!trC || !trM || !visibleRangesEqual(trM, trC)) needs = true;
          }
          if (chartSat) {
            const trS = chartSat.timeScale().getVisibleRange();
            if (!trC || !trS || !visibleRangesEqual(trS, trC)) needs = true;
          }
        }

        if (!needs) {
          syncTimeScaleMetricsFromC();
          pushFollowersViewportFromC();
          tvRepaint?.();
          scheduleSharedRulerRefresh();
          return;
        }
        syncTimeScaleMetricsFromC();
        pushFollowersViewportFromC();
        tvRepaint?.();
        scheduleSharedRulerRefresh();
      };
      settleVisibleRaf = requestAnimationFrame(runSettle);
    };

    /**
     * 仅主图订阅 `subscribeVisibleTimeRangeChange` 时由此把 **chartC 的可见窗** 推到副图。
     * 见 **`pushFollowersViewportFromC`**（**逻辑窗**；中/饱和依赖 **蜡烛锚点序列**）。
     */
    const propagateVisibleFromChartC = () => {
      syncTimeScaleMetricsFromC();
      pushFollowersViewportFromC();
      scheduleSharedRulerRefresh();
      scheduleSettleVisibleToChartC();
    };

    const onVisibleTimeRangeC = () => {
      if (isSyncing()) return;
      if (dragPanState) {
        syncTimeScaleMetricsFromC();
        pushFollowersViewportFromC();
        scheduleSharedRulerRefresh();
        return;
      }
      propagateVisibleFromChartC();
    };

    /** 滚轮缩放走逻辑窗时未必触发 timeRange 回调；补一条 logical 订阅推副图 */
    const onVisibleLogicalRangeC = () => {
      if (isSyncing() || dragPanState) return;
      syncTimeScaleMetricsFromC();
      pushFollowersViewportFromC();
      scheduleSharedRulerRefresh();
    };

    chartC.timeScale().subscribeVisibleTimeRangeChange(onVisibleTimeRangeC);
    chartC.timeScale().subscribeVisibleLogicalRangeChange(onVisibleLogicalRangeC);

    const dayKeyToMs = (k: string): number => timeKeyToMs(k);
    const msToDayKey = (ms: number): Time => msToLwTime(ms, intraday);
    const dataMinMs = lwTimeToMs(candleData[0]!.time);
    const dataMaxMs = lwTimeToMs(candleData[candleData.length - 1]!.time);
    const minSpanMs = intraday ? 3600000 : 86400000;

    const zoomTimeRangeFromWheel = (
      tr: { from: Time; to: Time },
      deltaY: number,
    ): { from: Time; to: Time } | null => {
      if (deltaY === 0 || !Number.isFinite(dataMinMs) || !Number.isFinite(dataMaxMs)) return null;
      const a = timeKeyFromCrosshair(tr.from);
      const b = timeKeyFromCrosshair(tr.to);
      if (!a || !b) return null;
      let lo = dayKeyToMs(a);
      let hi = dayKeyToMs(b);
      if (!Number.isFinite(lo) || !Number.isFinite(hi)) return null;
      if (lo > hi) [lo, hi] = [hi, lo];
      let span = hi - lo;
      if (span < minSpanMs) span = minSpanMs;
      const center = (lo + hi) / 2;
      const factor = deltaY > 0 ? 1.12 : 0.88;
      let newSpan = span * factor;
      const maxSpan = Math.max(dataMaxMs - dataMinMs, minSpanMs);
      newSpan = Math.min(Math.max(newSpan, minSpanMs), maxSpan);
      let nf = center - newSpan / 2;
      let nt = center + newSpan / 2;
      if (nf < dataMinMs) {
        nt += dataMinMs - nf;
        nf = dataMinMs;
      }
      if (nt > dataMaxMs) {
        nf -= nt - dataMaxMs;
        nt = dataMaxMs;
      }
      if (nf < dataMinMs) nf = dataMinMs;
      if (nt > dataMaxMs) nt = dataMaxMs;
      if (nf >= nt) return null;
      return { from: msToDayKey(nf) as Time, to: msToDayKey(nt) as Time };
    };

    const zoomLogicalRangeFromWheel = (
      lr: { from: number; to: number },
      deltaY: number,
    ): { from: number; to: number } | null => {
      if (deltaY === 0 || !Number.isFinite(lr.from) || !Number.isFinite(lr.to)) return null;
      const span = lr.to - lr.from;
      if (!(span > 0)) return null;
      const center = (lr.from + lr.to) / 2;
      const factor = deltaY > 0 ? 1.12 : 0.88;
      let newSpan = span * factor;
      const minSpan = 3;
      const rightOff = Math.max(0, Number(chartC.timeScale().options().rightOffset) || 0);
      const lastIdx = Math.max(0, candleData.length - 1);
      const maxSpan = Math.max(lastIdx + rightOff + 1, minSpan);
      newSpan = Math.min(Math.max(newSpan, minSpan), maxSpan);
      let nf = center - newSpan / 2;
      let nt = center + newSpan / 2;
      const minFrom = -rightOff - 0.5;
      const maxTo = lastIdx + rightOff + 0.5;
      if (nf < minFrom) {
        nt += minFrom - nf;
        nf = minFrom;
      }
      if (nt > maxTo) {
        nf -= nt - maxTo;
        nt = maxTo;
      }
      if (nf < minFrom) nf = minFrom;
      if (nt > maxTo) nt = maxTo;
      if (!(nt > nf)) return null;
      return { from: nf, to: nt };
    };

    const applySyncedTimeWheel = (_source: LWChart, e: WheelEvent) => {
      if (e.deltaY === 0) return;
      const lr = chartC.timeScale().getVisibleLogicalRange();
      if (lr != null && Number.isFinite(lr.from) && Number.isFinite(lr.to)) {
        const next = zoomLogicalRangeFromWheel(lr, e.deltaY);
        if (next) {
          applyVisibleLogicalRangeToAllCharts(next);
          scheduleSettleVisibleToChartC();
          return;
        }
      }
      const tr = chartC.timeScale().getVisibleRange();
      if (!tr) return;
      const next = zoomTimeRangeFromWheel(tr, e.deltaY);
      if (!next) return;
      beginSync();
      try {
        chartC.timeScale().setVisibleRange(next);
      } catch {
        /* ignore */
      }
      endSync();
      scheduleSettleVisibleToChartC();
      syncFollowersViewportFromChartC({ allowTimeFallback: true });
    };

    /**
     * 横向平移：优先主图 **逻辑索引**；若无逻辑窗则回退 **按日 ms**（写主图后再读逻辑窗推副图）。
     */
    const applySyncedTimeDomainPanMs = (shiftMs: number) => {
      if (shiftMs === 0 || !Number.isFinite(shiftMs) || !Number.isFinite(dataMinMs) || !Number.isFinite(dataMaxMs)) return;
      const tr = chartC.timeScale().getVisibleRange();
      if (!tr) return;
      const a = timeKeyFromCrosshair(tr.from);
      const b = timeKeyFromCrosshair(tr.to);
      if (!a || !b) return;
      let lo = dayKeyToMs(a);
      let hi = dayKeyToMs(b);
      if (!Number.isFinite(lo) || !Number.isFinite(hi)) return;
      if (lo > hi) [lo, hi] = [hi, lo];
      let nf = lo + shiftMs;
      let nt = hi + shiftMs;
      if (nf < dataMinMs) {
        nt += dataMinMs - nf;
        nf = dataMinMs;
      }
      if (nt > dataMaxMs) {
        nf -= nt - dataMaxMs;
        nt = dataMaxMs;
      }
      if (nf < dataMinMs) nf = dataMinMs;
      if (nt > dataMaxMs) nt = dataMaxMs;
      if (nf >= nt) return;
      const next = { from: msToDayKey(nf) as Time, to: msToDayKey(nt) as Time };
      beginSync();
      try {
        chartC.timeScale().setVisibleRange(next);
      } catch {
        /* ignore */
      }
      endSync();
      scheduleSettleVisibleToChartC();
      syncFollowersViewportFromChartC({ allowTimeFallback: true });
      tvRepaint?.();
    };

    const applySyncedLogicalPan = (deltaLogical: number) => {
      if (deltaLogical === 0 || !Number.isFinite(deltaLogical)) return;
      const lr = chartC.timeScale().getVisibleLogicalRange();
      if (!lr || !Number.isFinite(lr.from) || !Number.isFinite(lr.to)) {
        return;
      }
      const span = lr.to - lr.from;
      if (!(span > 0)) return;
      applyVisibleLogicalRangeToAllCharts({
        from: lr.from + deltaLogical,
        to: lr.to + deltaLogical,
      });
      scheduleSettleVisibleToChartC();
    };

    /** 正值 panMag：与触控板横滑一致，略向「更新」一侧（原 `panTimeRangeFromWheel` 与 ArrowRight 注释同号） */
    const applySyncedTimePan = (_source: LWChart, panMag: number) => {
      if (panMag === 0 || !Number.isFinite(panMag)) return;
      const lr = chartC.timeScale().getVisibleLogicalRange();
      if (lr && Number.isFinite(lr.from) && Number.isFinite(lr.to)) {
        const span = lr.to - lr.from;
        if (span > 0) {
          const frac = Math.max(-0.42, Math.min(0.42, (panMag / 100) * 0.12));
          applySyncedLogicalPan(span * frac);
          return;
        }
      }
      const tr = chartC.timeScale().getVisibleRange();
      if (!tr) return;
      const a = timeKeyFromCrosshair(tr.from);
      const b = timeKeyFromCrosshair(tr.to);
      if (!a || !b) return;
      let lo = dayKeyToMs(a);
      let hi = dayKeyToMs(b);
      if (!Number.isFinite(lo) || !Number.isFinite(hi)) return;
      if (lo > hi) [lo, hi] = [hi, lo];
      let span = hi - lo;
      if (span < minSpanMs) span = minSpanMs;
      const frac = Math.max(-0.42, Math.min(0.42, (panMag / 100) * 0.12));
      applySyncedTimeDomainPanMs(span * frac);
    };

    /** 左键/手指按住主图区左右拖：`plotChart` 仅用于取绘图区宽度 */
    const applySyncedDragPanPixels = (dx: number, plotChart: LWChart) => {
      if (dx === 0 || !Number.isFinite(dx)) return;
      let plotW = 1;
      try {
        plotW = chartPlotWidth(plotChart);
      } catch {
        return;
      }
      const lr = chartC.timeScale().getVisibleLogicalRange();
      if (lr && Number.isFinite(lr.from) && Number.isFinite(lr.to)) {
        const span = lr.to - lr.from;
        if (span > 0) {
          applySyncedLogicalPan((-dx / plotW) * span);
          return;
        }
      }
      if (!Number.isFinite(dataMinMs) || !Number.isFinite(dataMaxMs)) return;
      const tr = chartC.timeScale().getVisibleRange();
      if (!tr) return;
      const a = timeKeyFromCrosshair(tr.from);
      const b = timeKeyFromCrosshair(tr.to);
      if (!a || !b) return;
      let lo = dayKeyToMs(a);
      let hi = dayKeyToMs(b);
      if (!Number.isFinite(lo) || !Number.isFinite(hi)) return;
      if (lo > hi) [lo, hi] = [hi, lo];
      const span = Math.max(hi - lo, minSpanMs);
      applySyncedTimeDomainPanMs((-dx / plotW) * span);
    };

    /**
     * 每张图 **host 顶层的透明输入层**（见 `mountChartInputLayers`）在 **capture** 阶段拦截 `mousedown`，`document` 上跟踪 `mousemove`/`mouseup`；
     * **`plotChart`** 仅用于取绘图区宽度。不再依赖 `e.buttons & 1`（部分环境副图拖时恒为 0 会误结束拖拽）。
     */
    const docMouseMoveDragOpts: AddEventListenerOptions = { capture: true, passive: true };

    const endDragPanListeners = () => {
      if (!dragPanState) return;
      const endMode = dragPanState.mode;
      document.removeEventListener("mousemove", onDocMouseMoveForDragPan, docMouseMoveDragOpts);
      document.removeEventListener("mouseup", onDocMouseUpForDragPan, true);
      document.removeEventListener("pointerup", onDocPointerUpForDragPan, true);
      document.removeEventListener("pointercancel", onDocPointerUpForDragPan, true);
      window.removeEventListener("blur", onWinBlurEndDragPan, true);
      dragPanState = null;
      if (endMode !== "candleY") {
        maybeRefreshCandleYAfterTimePan();
        syncTimeScaleMetricsFromC();
        syncFollowersViewportFromChartC();
        scheduleSettleVisibleToChartC();
        scheduleSharedRulerRefresh();
        requestAnimationFrame(() => {
          syncFollowersViewportFromChartC();
          scheduleSharedRulerRefresh();
        });
      }
    };

    const applyCandleYDragPixels = (dy: number) => {
      if (dy === 0 || !Number.isFinite(dy)) return;
      ensureCandleYOverrideForInteraction();
      const cur = sanitizePriceRange(candlePriceOverride.current);
      if (!cur) return;
      candlePriceOverride.current = cur;
      let plotH = 220;
      try {
        const elH = chartC.chartElement().clientHeight;
        const tsH = chartC.timeScale().height();
        plotH = Math.max(1, elH - (Number.isFinite(tsH) ? tsH : 28));
      } catch {
        return;
      }
      const span = cur.maxValue - cur.minValue;
      const shift = (dy / plotH) * span;
      candlePriceOverride.current = sanitizePriceRange({
        minValue: cur.minValue + shift,
        maxValue: cur.maxValue + shift,
      });
      if (!candlePriceOverride.current) return;
      refreshCandlePriceScale();
    };

    const applyDragDeltaClient = (clientX: number, clientY: number) => {
      if (!dragPanState) return;
      const dx = clientX - dragPanState.lastClientX;
      const dy = clientY - dragPanState.lastClientY;

      if (dragPanState.mode === "pending") {
        const totalDx = clientX - dragPanState.startClientX;
        const totalDy = clientY - dragPanState.startClientY;
        const thresh = 5;
        if (Math.abs(totalDx) < thresh && Math.abs(totalDy) < thresh) return;
        if (dragPanState.onCandleChart) {
          const yBias = isSquashedCandlePriceView() || isLooseCandleYView() || isCandleYOutOfBand();
          const adx = Math.abs(totalDx);
          const ady = Math.abs(totalDy);
          if (ady >= thresh && (ady > adx || (yBias && ady >= adx * 0.42))) {
            dragPanState.mode = "candleY";
          } else if (adx >= thresh && adx >= ady) {
            dragPanState.mode = "time";
          } else return;
        } else {
          dragPanState.mode = "time";
        }
      }

      if (dragPanState.mode === "candleY") {
        applyCandleYDragPixels(dy);
        dragPanState.lastClientX = clientX;
        dragPanState.lastClientY = clientY;
        return;
      }

      dragPanState.lastClientX = clientX;
      dragPanState.lastClientY = clientY;
      applySyncedDragPanPixels(dx, dragPanState.plotChart);
    };
    const onDocMouseMoveForDragPan = (e: MouseEvent) => {
      if (!dragPanState) return;
      applyDragDeltaClient(e.clientX, e.clientY);
    };
    const onDocMouseUpForDragPan = (e: MouseEvent) => {
      if (!dragPanState) return;
      if (e.button === 0) endDragPanListeners();
    };
    const onDocPointerUpForDragPan = (e: PointerEvent) => {
      if (!dragPanState) return;
      if (e.button === 0) endDragPanListeners();
    };
    const onWinBlurEndDragPan = () => {
      endDragPanListeners();
    };
    const beginDragPanFromChart = (
      chart: LWChart,
      clientX: number,
      clientY: number,
      onCandleChart = false,
    ) => {
      if (dragPanState) endDragPanListeners();
      if (isOverRightPriceStrip(chart, clientX, clientY)) return;
      dragPanState = {
        lastClientX: clientX,
        lastClientY: clientY,
        startClientX: clientX,
        startClientY: clientY,
        mode: "pending",
        plotChart: chart,
        onCandleChart,
      };
      document.addEventListener("mousemove", onDocMouseMoveForDragPan, docMouseMoveDragOpts);
      document.addEventListener("mouseup", onDocMouseUpForDragPan, true);
      document.addEventListener("pointerup", onDocPointerUpForDragPan, true);
      document.addEventListener("pointercancel", onDocPointerUpForDragPan, true);
      window.addEventListener("blur", onWinBlurEndDragPan, true);
    };

    const applyCandleYWheel = (deltaY: number) => {
      if (deltaY === 0 || !Number.isFinite(deltaY)) return;
      ensureCandleYOverrideForInteraction();
      const cur = sanitizePriceRange(candlePriceOverride.current);
      if (!cur) return;
      candlePriceOverride.current = sanitizePriceRange(zoomRange(cur, deltaY));
      if (!candlePriceOverride.current) return;
      refreshCandlePriceScale();
    };

    const onWheelCaptureC = (e: WheelEvent) => {
      if (isOverRightPriceStrip(chartC, e.clientX, e.clientY)) {
        e.preventDefault();
        e.stopPropagation();
        applyCandleYWheel(e.deltaY);
        return;
      }
      e.preventDefault();
      e.stopPropagation();
      const ax = Math.abs(e.deltaX);
      const ay = Math.abs(e.deltaY);
      if (ax > ay && e.deltaX !== 0) {
        applySyncedTimePan(chartC, e.deltaX);
        return;
      }
      if (e.deltaY !== 0) applySyncedTimeWheel(chartC, e);
    };

    const onWheelCaptureD = (e: WheelEvent) => {
      if (isOverRightPriceStrip(chartD, e.clientX, e.clientY)) return;
      e.preventDefault();
      e.stopPropagation();
      const ax = Math.abs(e.deltaX);
      const ay = Math.abs(e.deltaY);
      if (ax > ay && e.deltaX !== 0) {
        applySyncedTimePan(chartD, e.deltaX);
        return;
      }
      if (e.deltaY !== 0) applySyncedTimeWheel(chartD, e);
    };

    const onWheelCaptureMid = (e: WheelEvent) => {
      if (!chartMid) return;
      if (isOverRightPriceStrip(chartMid, e.clientX, e.clientY)) return;
      e.preventDefault();
      e.stopPropagation();
      const ax = Math.abs(e.deltaX);
      const ay = Math.abs(e.deltaY);
      if (ax > ay && e.deltaX !== 0) {
        applySyncedTimePan(chartMid, e.deltaX);
        return;
      }
      if (e.deltaY !== 0) applySyncedTimeWheel(chartMid, e);
    };

    const onWheelCaptureSat = (e: WheelEvent) => {
      if (!chartSat) return;
      if (isOverRightPriceStrip(chartSat, e.clientX, e.clientY)) return;
      e.preventDefault();
      e.stopPropagation();
      const ax = Math.abs(e.deltaX);
      const ay = Math.abs(e.deltaY);
      if (ax > ay && e.deltaX !== 0) {
        applySyncedTimePan(chartSat, e.deltaX);
        return;
      }
      if (e.deltaY !== 0) applySyncedTimeWheel(chartSat, e);
    };

    const readCandleAtTime = (t: unknown): Candle | null => {
      const tk = timeKeyFromCrosshair(t);
      if (!tk) return null;
      return candleByTime.get(tk) ?? null;
    };

    const readDecisionAtTime = (t: unknown): DecisionCurvePoint | null => {
      const tk = timeKeyFromCrosshair(t);
      if (!tk) return null;
      return decisionByTime.get(tk) ?? null;
    };

    const horzByChart: { c?: number; d?: number; m?: number; s?: number } = {};
    const lastHorzByChart: { c?: number; d?: number; m?: number; s?: number } = {};
    const pickHorz = (key: "c" | "d" | "m" | "s"): number | undefined => {
      if (horzByChart[key] != null && Number.isFinite(horzByChart[key])) {
        lastHorzByChart[key] = horzByChart[key];
      }
      return lastHorzByChart[key];
    };

    const syncCandleCrosshairAtTime = (t: unknown) => {
      if (t == null || t === undefined) {
        chartC.clearCrosshairPosition();
        return;
      }
      const c = readCandleAtTime(t);
      const price = pickHorz("c");
      if (price != null) {
        chartC.setCrosshairPosition(price, t as Time, candleSeries);
      } else if (c) {
        chartC.setCrosshairPosition(c.close, t as Time, candleSeries);
      } else {
        chartC.clearCrosshairPosition();
      }
    };

    const syncDecisionCrosshairAtTime = (t: unknown) => {
      if (t == null || t === undefined) {
        chartD.clearCrosshairPosition();
        return;
      }
      const price = pickHorz("d");
      if (price != null && jueceSeries) {
        chartD.setCrosshairPosition(price, t as Time, jueceSeries);
      } else if (price != null && jueceASeries) {
        chartD.setCrosshairPosition(price, t as Time, jueceASeries);
      } else {
        chartD.setCrosshairPosition(0, t as Time, decisionTimeAnchor);
      }
    };

    const syncMidCrosshairAtTime = (t: unknown) => {
      if (!chartMid) return;
      if (t == null || t === undefined) {
        chartMid.clearCrosshairPosition();
        return;
      }
      const price = pickHorz("m");
      const series = midSeriesForCross ?? midTimeAnchor;
      if (series && price != null) {
        chartMid.setCrosshairPosition(price, t as Time, series);
      } else if (midTimeAnchor) {
        chartMid.setCrosshairPosition(0, t as Time, midTimeAnchor);
      } else {
        chartMid.clearCrosshairPosition();
      }
    };

    const syncSatCrosshairAtTime = (t: unknown) => {
      if (!chartSat) return;
      if (t == null || t === undefined) {
        chartSat.clearCrosshairPosition();
        return;
      }
      const price = pickHorz("s");
      if (price != null && satSeriesForCross) {
        chartSat.setCrosshairPosition(price, t as Time, satSeriesForCross);
      } else if (satTimeAnchor) {
        chartSat.setCrosshairPosition(0, t as Time, satTimeAnchor);
      } else {
        chartSat.clearCrosshairPosition();
      }
    };

    const onCrossC = (param: MouseEventParams<Time>) => {
      if (xhDepth) return;
      if (!param.time || !param.point) {
        applyCrosshairFromTime(null);
        return;
      }
      applyCrosshairFromParam(param, chartC, "c", () => candleSeries);
    };

    const onCrossD = (param: MouseEventParams<Time>) => {
      if (xhDepth) return;
      if (!param.time || !param.point) {
        applyCrosshairFromTime(null);
        return;
      }
      applyCrosshairFromParam(param, chartD, "d", () => jueceSeries ?? jueceASeries);
    };

    const onCrossM = (param: MouseEventParams<Time>) => {
      if (!chartMid) return;
      if (xhDepth) return;
      if (!param.time || !param.point) {
        applyCrosshairFromTime(null);
        return;
      }
      applyCrosshairFromParam(param, chartMid, "m", () => midSeriesForCross ?? midTimeAnchor);
    };

    const onCrossS = (param: MouseEventParams<Time>) => {
      if (!chartSat) return;
      if (xhDepth) return;
      if (!param.time || !param.point) {
        applyCrosshairFromTime(null);
        return;
      }
      applyCrosshairFromParam(param, chartSat, "s", () => satSeriesForCross ?? satTimeAnchor);
    };

    /**
     * 透明输入层上 `mousemove` 改由 **时间** 驱动四图十字线；水平位置各图独立记忆。
     */
    const plotXFromClientX = (clientX: number, chart: LWChart): number | null => {
      const rect = chart.chartElement().getBoundingClientRect();
      const x = clientX - rect.left;
      if (x < 0 || x > rect.width) return null;
      const leftPwRaw = chart.priceScale("left").width();
      const rightPwRaw = chart.priceScale("right").width();
      const leftW = Number.isFinite(leftPwRaw) && leftPwRaw > 0 ? leftPwRaw : 0;
      const rightW = Number.isFinite(rightPwRaw) ? rightPwRaw : 0;
      const plotW = Math.max(1, rect.width - leftW - rightW);
      const lx = x - leftW;
      if (lx < 0 || lx > plotW) return null;
      return Math.min(Math.max(0, lx), plotW - 1e-4);
    };

    type BarSnap = { t: Time; logical: number };

    const barSnapFromPlotX = (chart: LWChart, plotX: number): BarSnap | null => {
      if (!Number.isFinite(plotX)) return null;
      try {
        const ts = chart.timeScale();
        const logical = ts.coordinateToLogical(plotX);
        if (logical != null && Number.isFinite(logical)) {
          const idx = Math.max(0, Math.min(candleData.length - 1, Math.round(logical)));
          const bar = candleData[idx];
          if (bar) return { t: bar.time as Time, logical: idx };
        }
        let bestIdx = 0;
        let bestDist = Infinity;
        for (let i = 0; i < candleData.length; i++) {
          const cx = ts.logicalToCoordinate(i);
          if (cx == null || !Number.isFinite(cx)) continue;
          const d = Math.abs(cx - plotX);
          if (d < bestDist) {
            bestDist = d;
            bestIdx = i;
          }
        }
        const bar = candleData[bestIdx];
        if (!bar) return null;
        return { t: bar.time as Time, logical: bestIdx };
      } catch {
        return null;
      }
    };

    /** 在**当前悬停图**绘图区内吸附 K 线柱；贯穿虚线仍用主图 chartC 坐标 */
    const barSnapAtClientX = (clientX: number, chart: LWChart): BarSnap | null => {
      const lx = plotXFromClientX(clientX, chart);
      if (lx == null) return null;
      return barSnapFromPlotX(chart, lx);
    };

    const applyCrosshairFromTime = (t: Time | null, logicalIdx?: number | null) => {
      if (xhDepth) return;
      xhDepth++;
      try {
        if (t == null) {
          setOhlcBar(null);
          setJueceHover(null);
          chartC.clearCrosshairPosition();
          chartD.clearCrosshairPosition();
          chartMid?.clearCrosshairPosition();
          chartSat?.clearCrosshairPosition();
          syncRulerTimeLabel(null);
          return;
        }
        ensureFollowersAligned();
        let li: number | null =
          logicalIdx != null && Number.isFinite(logicalIdx) ? logicalIdx : null;
        if (li == null) {
          const tk0 = timeKeyFromCrosshair(t);
          li = candleIndexByKey.get(tk0) ?? null;
        }
        if (li != null && candleData[li]) {
          t = candleData[li]!.time as Time;
        } else {
          t = snapToBarTime(t);
          const tk1 = timeKeyFromCrosshair(t);
          li = candleIndexByKey.get(tk1) ?? li;
        }
        syncCandleCrosshairAtTime(t);
        syncDecisionCrosshairAtTime(t);
        syncMidCrosshairAtTime(t);
        syncSatCrosshairAtTime(t);
        const c = readCandleAtTime(t);
        if (c) {
          setOhlcBar(candleToOhlcBar(c, timeKeyFromCrosshair(t)));
        } else {
          setOhlcBar(null);
        }
        const row = readDecisionAtTime(t);
        const pVal = row?.p != null && !Number.isNaN(Number(row.p)) ? Number(row.p) : null;
        const jv = row?.juece != null && !Number.isNaN(Number(row.juece)) ? Number(row.juece) : null;
        const jAv = row?.jueceA != null && !Number.isNaN(Number(row.jueceA)) ? Number(row.jueceA) : null;
        setJueceHover({
          time: timeKeyFromCrosshair(t),
          p: pVal,
          juece: jv,
          jueceA: jAv,
        });
        syncRulerTimeLabel(t, li);
      } finally {
        xhDepth--;
      }
    };

    const applyCrosshairFromSnap = (snap: BarSnap | null) => {
      if (!snap) return;
      applyCrosshairFromTime(snap.t, snap.logical);
    };

    const applyCrosshairFromParam = (
      param: MouseEventParams<Time>,
      chart: LWChart,
      horzKey?: "c" | "d" | "m" | "s",
      horzSeries?: () => { coordinateToPrice: (y: number) => number | null } | null,
    ) => {
      if (!param.point) {
        applyCrosshairFromTime(null);
        return;
      }
      if (horzKey && horzSeries) {
        const series = horzSeries();
        if (series) {
          try {
            const p = series.coordinateToPrice(param.point.y);
            if (p != null && Number.isFinite(Number(p))) {
              horzByChart[horzKey] = Number(p);
              lastHorzByChart[horzKey] = Number(p);
            }
          } catch {
            /* ignore */
          }
        }
      }
      const snap = barSnapFromPlotX(chart, param.point.x);
      applyCrosshairFromSnap(snap);
    };

    chartC.subscribeCrosshairMove(onCrossC);
    chartD.subscribeCrosshairMove(onCrossD);
    if (chartMid) chartMid.subscribeCrosshairMove(onCrossM);
    if (chartSat) chartSat.subscribeCrosshairMove(onCrossS);

    chartsLiveRef.current = {
      c: chartC,
      d: chartD,
      m: chartMid ?? undefined,
      s: chartSat ?? undefined,
    };

    const visibleCandlePriceRange = (): { minValue: number; maxValue: number } | null => {
      const bounds = candleLogicalRangeBounds();
      if (bounds) {
        const r = priceRangeFromLogicalIndices(bounds.i0, bounds.i1);
        if (r) return r;
      }
      const vr = chartC.timeScale().getVisibleRange();
      if (!vr) return null;
      const t0 = timeKeyFromCrosshair(vr.from);
      const t1 = timeKeyFromCrosshair(vr.to);
      if (!t0 || !t1) return null;
      const lo = t0 <= t1 ? t0 : t1;
      const hi = t0 <= t1 ? t1 : t0;
      let minP = Infinity;
      let maxP = -Infinity;
      for (const c of candles) {
        const k = rawTimeToKey(c.time);
        if (k >= lo && k <= hi) {
          minP = Math.min(minP, c.low);
          maxP = Math.max(maxP, c.high);
        }
      }
      if (!Number.isFinite(minP)) return null;
      const pad = Math.max((maxP - minP) * 0.05, 1e-6);
      return { minValue: minP - pad, maxValue: maxP + pad };
    };

    const visibleDecisionPriceRange = (): { minValue: number; maxValue: number } | null => {
      const vr = chartD.timeScale().getVisibleRange();
      if (!vr) return null;
      const t0 = timeKeyFromCrosshair(vr.from);
      const t1 = timeKeyFromCrosshair(vr.to);
      if (!t0 || !t1) return null;
      const lo = t0 <= t1 ? t0 : t1;
      const hi = t0 <= t1 ? t1 : t0;
      let minP = Infinity;
      let maxP = -Infinity;
      for (const r of decisionSeries) {
        const k = rawTimeToKey(r.time);
        if (!k || k < lo || k > hi) continue;
        for (const v of [r.juece, r.jueceA]) {
          if (v == null || Number.isNaN(Number(v))) continue;
          const n = Number(v);
          minP = Math.min(minP, n);
          maxP = Math.max(maxP, n);
        }
      }
      for (const p of refPrices) {
        minP = Math.min(minP, p);
        maxP = Math.max(maxP, p);
      }
      if (!Number.isFinite(minP)) return null;
      const pad = Math.max((maxP - minP) * 0.05, 0.5);
      return { minValue: minP - pad, maxValue: maxP + pad };
    };

    const isOverRightPriceStrip = (chart: LWChart, clientX: number, clientY: number) => {
      const el = chart.chartElement();
      const rect = el.getBoundingClientRect();
      if (clientX < rect.left || clientX > rect.right || clientY < rect.top || clientY > rect.bottom) {
        return false;
      }
      let pw = 0;
      try {
        pw = chart.priceScale("right").width();
      } catch {
        return false;
      }
      if (!Number.isFinite(pw) || pw <= 0) pw = 56;
      const localX = clientX - rect.left;
      /** `minimumWidth` 对齐后偶发 `width()` 接近整宽 → 原 `rect.width - pw - 4` 会把**整块**判成价轴条，拖拽命中恒为 null */
      const stripW = Math.max(52, Math.min(Math.max(12, pw + 6), Math.max(24, rect.width * 0.42)));
      return localX >= rect.width - stripW;
    };

    const zoomRange = (r: { minValue: number; maxValue: number }, deltaY: number) => {
      const mid = (r.minValue + r.maxValue) / 2;
      const half = (r.maxValue - r.minValue) / 2;
      const factor = deltaY > 0 ? 1.12 : 0.88;
      const nh = Math.max(half * factor, 1e-6);
      return { minValue: mid - nh, maxValue: mid + nh };
    };

    const onWheelD = (e: WheelEvent) => {
      if (!isOverRightPriceStrip(chartD, e.clientX, e.clientY)) return;
      e.preventDefault();
      if (!decisionPriceOverride.current) {
        decisionPriceOverride.current = visibleDecisionPriceRange();
      }
      if (!decisionPriceOverride.current) return;
      decisionPriceOverride.current = zoomRange(decisionPriceOverride.current, e.deltaY);
      if (jueceSeries) jueceSeries.applyOptions({});
      if (jueceASeries) jueceASeries.applyOptions({});
      if (!jueceSeries && !jueceASeries && refHost) refHost.applyOptions({});
    };

    const resetCandleY = (e: MouseEvent) => {
      if (e.button !== 0) return;
      if (!isOverRightPriceStrip(chartC, e.clientX, e.clientY)) return;
      candlePriceOverride.current = null;
      refreshCandlePriceScale();
    };

    const resetDecisionY = (e: MouseEvent) => {
      if (e.button !== 0) return;
      if (!isOverRightPriceStrip(chartD, e.clientX, e.clientY)) return;
      decisionPriceOverride.current = null;
      if (jueceSeries) jueceSeries.applyOptions({});
      if (jueceASeries) jueceASeries.applyOptions({});
      if (!jueceSeries && !jueceASeries && refHost) refHost.applyOptions({});
    };

    /**
     * **根本**：在每张图的 **host 最上层** 叠透明 `div`（高于内部 canvas），统一收 **mousedown / wheel / mousemove**，
     * 避免与 lightweight-charts 绑在 canvas 上的 `mousedown` 顺序冲突导致副图拖不动。
     */
    let disposeInputLayers: (() => void) | undefined;
    let rafInputLayers1: number | null = null;
    let rafInputLayers2: number | null = null;

    const mountChartInputLayers = (): (() => void) => {
      const cleanupFns: Array<() => void> = [];

      const attach = (
        host: HTMLElement,
        chart: LWChart,
        wheelCap: (e: WheelEvent) => void,
        opts?: {
          bubbleWheel?: (e: WheelEvent) => void;
          onDblClick?: (e: MouseEvent) => void;
          candleYDrag?: boolean;
          horzKey?: "c" | "d" | "m" | "s";
          horzSeries?: () => { coordinateToPrice: (y: number) => number | null } | null;
        },
      ) => {
        const layer = document.createElement("div");
        layer.dataset.syncedChartInput = "";
        layer.style.cssText =
          "position:absolute;left:0;top:0;right:0;bottom:0;z-index:60;background:transparent;touch-action:none;cursor:crosshair";
        host.appendChild(layer);

        const onCapDown = (ev: Event) => {
          const e = ev as MouseEvent;
          if (e.button !== 0) return;
          if (dragPanState) endDragPanListeners();
          if (isOverRightPriceStrip(chart, e.clientX, e.clientY)) return;
          beginDragPanFromChart(chart, e.clientX, e.clientY, opts?.candleYDrag ?? false);
          e.preventDefault();
          e.stopImmediatePropagation();
        };
        layer.addEventListener("mousedown", onCapDown, true);

        const onCapWheel = (ev: Event) => wheelCap(ev as WheelEvent);
        layer.addEventListener("wheel", onCapWheel, { capture: true, passive: false });

        const bubbleWheel = opts?.bubbleWheel;
        if (bubbleWheel) {
          layer.addEventListener("wheel", bubbleWheel, { passive: false });
        }

        const onDbl = opts?.onDblClick;
        if (onDbl) {
          layer.addEventListener("dblclick", onDbl);
        }

        const onMove = (ev: Event) => {
          const e = ev as MouseEvent;
          if (dragPanState) return;
          const el = chart.chartElement();
          const rect = el.getBoundingClientRect();
          const x = e.clientX - rect.left;
          const y = e.clientY - rect.top;
          if (x < 0 || y < 0 || x > rect.width || y > rect.height) return;
          if (isOverRightPriceStrip(chart, e.clientX, e.clientY)) return;
          const snap = barSnapAtClientX(e.clientX, chart);
          if (!snap) return;
          const horzKey = opts?.horzKey;
          const horzSeries = opts?.horzSeries?.();
          if (horzKey && horzSeries) {
            try {
              const p = horzSeries.coordinateToPrice(y);
              if (p != null && Number.isFinite(Number(p))) {
                horzByChart[horzKey] = Number(p);
                lastHorzByChart[horzKey] = Number(p);
              }
            } catch {
              /* coordinateToPrice 偶发越界 */
            }
          }
          applyCrosshairFromTime(snap.t, snap.logical);
        };
        const onLeave = () => {
          if (dragPanState) return;
          applyCrosshairFromTime(null);
        };
        layer.addEventListener("mousemove", onMove);
        layer.addEventListener("mouseleave", onLeave);

        cleanupFns.push(() => {
          layer.removeEventListener("mousedown", onCapDown, true);
          layer.removeEventListener("wheel", onCapWheel, { capture: true } as AddEventListenerOptions);
          if (bubbleWheel) layer.removeEventListener("wheel", bubbleWheel);
          if (onDbl) layer.removeEventListener("dblclick", onDbl);
          layer.removeEventListener("mousemove", onMove);
          layer.removeEventListener("mouseleave", onLeave);
          layer.remove();
        });
      };

      attach(elC, chartC, onWheelCaptureC, {
        onDblClick: resetCandleY,
        candleYDrag: true,
        horzKey: "c",
        horzSeries: () => candleSeries,
      });
      attach(elD, chartD, onWheelCaptureD, {
        bubbleWheel: onWheelD,
        onDblClick: resetDecisionY,
        horzKey: "d",
        horzSeries: () => jueceSeries ?? jueceASeries,
      });
      if (chartMid && elM) {
        attach(elM, chartMid, onWheelCaptureMid, {
          horzKey: "m",
          horzSeries: () => midSeriesForCross ?? midTimeAnchor,
        });
      }
      if (chartSat && elS) {
        attach(elS, chartSat, onWheelCaptureSat, {
          horzKey: "s",
          horzSeries: () => satSeriesForCross ?? satTimeAnchor,
        });
      }

      return () => {
        for (let i = cleanupFns.length - 1; i >= 0; i--) cleanupFns[i]!();
      };
    };

    const syncRulerViewportFromStackRef = () => {
      const li = sharedRulerLogicalRef.current;
      if (li == null || !Number.isFinite(li)) {
        setSharedRulerViewportCenterX(null);
        setSharedStackVertX(null);
        return;
      }
      const spx = plotLogicalToStackPx(li);
      const stack = chartsStackRef.current;
      if (!stack || spx == null || !Number.isFinite(spx)) {
        setSharedRulerViewportCenterX(null);
        setSharedStackVertX(null);
        return;
      }
      setSharedStackVertX(spx);
      const vx = stack.getBoundingClientRect().left + spx;
      setSharedRulerViewportCenterX(Number.isFinite(vx) ? clampRulerViewportCenterX(vx) : null);
    };
    window.addEventListener("scroll", syncRulerViewportFromStackRef, true);
    window.addEventListener("resize", syncRulerViewportFromStackRef);

    const syncAllChartWidths = () => {
      const st = chartsStackRef.current;
      const w = Math.max(
        200,
        Math.round(
          (st?.getBoundingClientRect().width || elC.getBoundingClientRect().width || elC.clientWidth || 0) as number,
        ),
      );
      try {
        chartC.applyOptions({ width: w });
        chartD.applyOptions({ width: w });
        chartMid?.applyOptions({ width: w });
        chartSat?.applyOptions({ width: w });
        tvRepaint?.();
      } catch {
        /* chart 已 remove */
      }
      scheduleSharedRulerRefresh();
      requestAnimationFrame(() => {
        try {
          const charts = [chartC, chartD, chartMid, chartSat].filter((c): c is LWChart => c != null);
          let maxRight = 0;
          let maxLeft = 0;
          for (const ch of charts) {
            const pwR = ch.priceScale("right").width();
            const pwL = ch.priceScale("left").width();
            if (Number.isFinite(pwR)) maxRight = Math.max(maxRight, pwR);
            if (Number.isFinite(pwL)) maxLeft = Math.max(maxLeft, pwL);
          }
          const minRight = Math.max(56, Math.ceil(maxRight));
          const minLeft = Math.max(0, Math.ceil(maxLeft));
          for (const ch of charts) {
            ch.priceScale("right").applyOptions({ minimumWidth: minRight });
            ch.priceScale("left").applyOptions({
              visible: false,
              minimumWidth: Math.max(leftGutterPx, minLeft),
            });
          }
          applyLeftPriceGutter(Math.max(leftGutterPx, minLeft));
        } catch {
          /* chart 已 remove */
        }
        scheduleSharedRulerRefresh();
        scheduleSettleVisibleToChartC();
        syncTimeScaleMetricsFromC();
        pushFollowersViewportFromC();
      });
    };

    let chartWidthRo: ResizeObserver | null = null;
    if (chartsStackRef.current != null) {
      chartWidthRo = new ResizeObserver(() => {
        syncAllChartWidths();
      });
      chartWidthRo.observe(chartsStackRef.current);
    } else {
      chartWidthRo = new ResizeObserver(() => {
        syncAllChartWidths();
      });
      chartWidthRo.observe(elC);
    }
    syncAllChartWidths();

    rafInputLayers1 = requestAnimationFrame(() => {
      rafInputLayers2 = requestAnimationFrame(() => {
        rafInputLayers2 = null;
        disposeInputLayers = mountChartInputLayers();
      });
    });

    return () => {
      if (viewportSessionKey) {
        try {
          const lr = chartC.timeScale().getVisibleLogicalRange();
          if (lr && Number.isFinite(lr.from) && Number.isFinite(lr.to)) {
            savedViewportRef.current = { key: viewportSessionKey, lr: { from: lr.from, to: lr.to } };
          }
        } catch {
          /* chart tearing down */
        }
      }
      if (dragPanState) endDragPanListeners();
      if (rafInputLayers1 != null) {
        cancelAnimationFrame(rafInputLayers1);
        rafInputLayers1 = null;
      }
      if (rafInputLayers2 != null) {
        cancelAnimationFrame(rafInputLayers2);
        rafInputLayers2 = null;
      }
      disposeInputLayers?.();
      if (rulerRafId) cancelAnimationFrame(rulerRafId);
      if (settleVisibleRaf) cancelAnimationFrame(settleVisibleRaf);
      lastCrosshairTimeRef.current = null;
      sharedRulerLogicalRef.current = null;
      setSharedRulerTimeLabel(null);
      setSharedRulerViewportCenterX(null);
      setSharedStackVertX(null);
      if (rafTvOverlay != null) cancelAnimationFrame(rafTvOverlay);
      chartWidthRo?.disconnect();
      window.removeEventListener("scroll", syncRulerViewportFromStackRef, true);
      window.removeEventListener("resize", syncRulerViewportFromStackRef);
      chartC.timeScale().unsubscribeVisibleTimeRangeChange(onVisibleTimeRangeC);
      chartC.timeScale().unsubscribeVisibleLogicalRangeChange(onVisibleLogicalRangeC);
      chartC.unsubscribeCrosshairMove(onCrossC);
      chartD.unsubscribeCrosshairMove(onCrossD);
      chartMid?.unsubscribeCrosshairMove(onCrossM);
      chartSat?.unsubscribeCrosshairMove(onCrossS);
      tvDispose?.();
      chartMid?.remove();
      chartSat?.remove();
      chartC.remove();
      chartD.remove();
    };
    // 仅依赖原始序列；勿把 candleByTime/decisionByTime 放入 deps（Map 引用易与 StrictMode/异步更新叠加导致多余 teardown 进而空白）。`formulaText` 仅用于 JSX 展示，勿放入 deps，否则与指标同批更新会多跑一次整图 teardown。
  }, [candles, dividendDates, decisionSeries, midData, satData, referenceLines, variant, chartInterval, intraday, layoutMode, heights, priceZones, viewportSessionKey]);

  const muted = variant === "dark" ? "#9a9a9a" : "#666";
  const jColor = variant === "dark" ? "#64b5f6" : "#1565c0";
  const jaColor = variant === "dark" ? "#ffb74d" : "#e65100";

  const jDisplay =
    jueceHover ??
    (lastDecisionRow
      ? {
          time: rawTimeToKey(lastDecisionRow.time),
          p: lastDecisionRow.p != null && !Number.isNaN(Number(lastDecisionRow.p)) ? Number(lastDecisionRow.p) : null,
          juece:
            lastDecisionRow.juece != null && !Number.isNaN(Number(lastDecisionRow.juece))
              ? Number(lastDecisionRow.juece)
              : null,
          jueceA:
            lastDecisionRow.jueceA != null && !Number.isNaN(Number(lastDecisionRow.jueceA))
              ? Number(lastDecisionRow.jueceA)
              : null,
        }
      : null);

  /** 文字栏：十字线日优先，否则末根（与 K/决策一致） */
  const midLegendRow = useMemo(() => {
    if (jueceHover?.time) {
      return midByTime.get(jueceHover.time) ?? null;
    }
    return lastMid;
  }, [jueceHover, lastMid, midByTime]);

  const satLegendRow = useMemo(() => {
    if (jueceHover?.time) {
      return satByTime.get(jueceHover.time) ?? null;
    }
    return lastSat;
  }, [jueceHover, lastSat, satByTime]);

  const midTr = midLegendRow?.trend ?? "—";
  const satSig = satLegendRow?.satSignal ?? "—";
  const satV =
    satLegendRow?.sat != null && !Number.isNaN(Number(satLegendRow.sat)) ? Number(satLegendRow.sat) : null;

  if (!candles.length) {
    return <p style={{ color: variant === "dark" ? "#9a9a9a" : "#888", fontSize: 13 }}>无 K 线数据</p>;
  }

  return (
    <div>
      <p style={{ fontSize: 11, color: muted, marginBottom: 8, lineHeight: 1.45 }}>
        <strong>联动说明</strong>：K 线、决策曲线、中期方向、饱和度<strong>四图时间轴与十字线同步</strong>；各图均有<strong>竖直虚线</strong>（与主图同一 K 线柱对齐）。在<strong>任一副图主区</strong>纵向滚轮可<strong>同步缩放四图 X 轴</strong>；横向滑动（或滚轮 <code>deltaX</code> 占优）也可平移时间窗；<strong>左键按住主图区左右拖动</strong>四图同步平移时间；<strong>K 线主图上下拖动</strong>可平移 Y 轴价位（适合 AMC 等历史尖峰后看近期）；右侧价轴滚轮缩放 Y、双击恢复自动。十字线日期标签贴在<strong>当前浏览器视口底部</strong>。
      </p>

      {intraday ? (
        <p style={{ fontSize: 11, color: muted, marginBottom: 8, lineHeight: 1.5 }}>
          当前为<strong>分钟/小时 K 线</strong>：麟龙三指标按同周期 OHLCV 计算，供盘中参考；与 TradingView <strong>日线 Pine</strong>{" "}
          对表仍以 <code>1d</code> 为准。
        </p>
      ) : null}
      <div
        style={{
          fontSize: 12,
          color: variant === "dark" ? "#ccc" : "#333",
          marginBottom: 6,
          lineHeight: 1.5,
          display: "flex",
          flexWrap: "wrap",
          gap: "10px 16px",
          alignItems: "baseline",
        }}
      >
        {displayOhlc ? (
          <span>
            <strong>K 线</strong> {formatChartTimeLabel(displayOhlc.time, intraday)} · O {fmtNum(displayOhlc.o, 2)} · H{" "}
            {fmtNum(displayOhlc.h, 2)} · L {fmtNum(displayOhlc.l, 2)} · C {fmtNum(displayOhlc.c, 2)}
            {displayChgPct != null ? (
              <>
                {" · "}
                <span
                  style={{
                    color:
                      displayChgPct > 0 ? "#2e7d32" : displayChgPct < 0 ? "#c62828" : muted,
                    fontWeight: 600,
                  }}
                >
                  涨跌 {displayChgPct > 0 ? "+" : ""}
                  {displayChgPct.toFixed(2)}%
                </span>
              </>
            ) : null}
            {" · Vol "}
            {fmtVolWan(displayOhlc.v)}
            {priceZonesOhlcText ? (
              <>
                {" · "}
                <span style={{ color: muted }}>{priceZonesOhlcText}</span>
              </>
            ) : null}
          </span>
        ) : (
          <span style={{ color: muted }}>
            K 线：移动十字光标显示 OHLC / 成交量
            {priceZonesOhlcText ? (
              <>
                {" · "}
                <span>{priceZonesOhlcText}</span>
              </>
            ) : null}
          </span>
        )}
      </div>
      <div
        ref={chartsStackRef}
        style={{
          position: "relative",
          width: "100%",
          isolation: "isolate",
          overflow: "visible",
          ...(layoutMode === "grid"
            ? {
                display: "grid",
                gridTemplateColumns: "1fr 1fr",
                gap: sectionGap,
                alignItems: "start",
              }
            : {}),
        }}
      >
        {sharedStackVertX != null && Number.isFinite(sharedStackVertX) ? (
          <div
            aria-hidden
            style={{
              position: "absolute",
              left: sharedStackVertX,
              top: 0,
              bottom: 0,
              width: 0,
              borderLeft: `1px dashed ${variant === "dark" ? "rgba(210,210,210,0.75)" : "rgba(55,55,55,0.55)"}`,
              pointerEvents: "none",
              zIndex: 55,
            }}
          />
        ) : null}
        <div
          ref={candleElRef}
          style={{
            width: "100%",
            minHeight: panelHeights.candle,
            ...(layoutMode === "grid" ? { gridColumn: "1", gridRow: "1" } : {}),
          }}
        />

        {layoutMode !== "grid" ? (
        <ChartHeightResizer
          variant={variant}
          onDragDelta={(dy) => dragPaneOnly("candle", dy)}
          onDragEnd={() => applyPaneHeights(heightsRef.current, true)}
        />
        ) : null}

      <div
        style={{
          marginTop: layoutMode === "grid" ? 0 : 0,
          ...(layoutMode === "grid" ? { gridColumn: "2", gridRow: "1" } : {}),
        }}
      >
        <p style={{ fontSize: 12, color: variant === "dark" ? "#aaa" : "#555", marginBottom: 4 }}>
          决策曲线：<code>Juece = {formulaText.replace(/\*/g, "×")}</code>（与指标 API 一致）。分位横线{" "}
          <strong>B / A / S / C</strong> 为 <strong>36 / 44 / 56 / 71</strong>。
          {lastP != null ? (
            <>
              {" "}
              · 末根 <code>P</code>={String(lastP)}
            </>
          ) : null}
        </p>
        <div
          style={{
            fontSize: 12,
            color: variant === "dark" ? "#ccc" : "#333",
            marginBottom: 6,
            display: "flex",
            flexWrap: "wrap",
            gap: "10px 16px",
            alignItems: "baseline",
          }}
        >
          <span>
            <strong style={{ color: jColor }}>Juece</strong>={jDisplay ? fmtNum(jDisplay.juece) : "—"}
          </span>
          <span>
            <strong style={{ color: jaColor }}>JueceA</strong>={jDisplay ? fmtNum(jDisplay.jueceA) : "—"}
          </span>
          {jDisplay ? (
            <span style={{ color: muted, fontSize: 11 }}>
              {jueceHover
                ? `十字光标：${formatChartTimeLabel(jDisplay.time, intraday)}`
                : `${intraday ? "末根时刻" : "末根日期"}：${formatChartTimeLabel(jDisplay.time, intraday)}`}
              {jDisplay.p != null ? ` · P=${jDisplay.p}` : ""}
            </span>
          ) : null}
        </div>
        <div style={{ fontSize: 10, color: muted, marginBottom: 4, lineHeight: 1.5 }}>
          <strong>分位线</strong>：B {effDisp.B}；A {effDisp.A}；S {effDisp.S}；C {effDisp.C}。穿越记号：图顶 ★+S/C、图底 A/B+★（对齐 K 线日期，不压曲线）。图例：{" "}
          <span style={{ color: jColor }}>■ Juece</span> <span style={{ color: jaColor }}>■ JueceA</span>{" "}
          <span style={{ color: "#7b1fa2" }}>┅ B</span> <span style={{ color: "#5e35b1" }}>┅ A</span>{" "}
          <span style={{ color: "#3949ab" }}>┅ S</span> <span style={{ color: "#c62828" }}>┅ C</span>
        </div>
        <div
          style={{
            position: "relative",
            width: "100%",
            minHeight: panelHeights.decision,
            overflow: "visible",
            paddingTop: 2,
            paddingBottom: 4,
          }}
        >
          <div ref={decisionElRef} style={{ width: "100%", minHeight: panelHeights.decision, overflow: "visible" }} />
        </div>
      </div>

        {layoutMode !== "grid" ? (
        <ChartHeightResizer
          variant={variant}
          onDragDelta={(dy) => dragPaneOnly("decision", dy)}
          onDragEnd={() => applyPaneHeights(heightsRef.current, true)}
        />
        ) : null}

      <div
        style={{
          marginTop: layoutMode === "grid" ? 0 : 0,
          ...(layoutMode === "grid" ? { gridColumn: "1", gridRow: "2" } : {}),
        }}
      >
        <p style={{ fontSize: 12, color: variant === "dark" ? "#ccc" : "#333", marginBottom: 6, fontWeight: 600 }}>
          中期方向线
        </p>
        <p style={{ fontSize: 11, color: muted, marginBottom: 6, lineHeight: 1.5 }}>
          与 TradingView Pine「中期方向线」一致：<strong>DIFF</strong>（EMA12−EMA50）<strong>范围图</strong>相对<strong>零轴</strong>红上绿下；<strong style={{ color: variant === "dark" ? "#ffb74d" : "#e65100" }}>橙实线 UPPER</strong>（MB+1.96×stdev）；<strong style={{ color: "#2962ff" }}>蓝实线 LOWER</strong>（MB−1.96×stdev）。作者脚本不单独 plot MB；<code>mb</code> 仅用于上下轨。
          {midData.length > 0 && (midLegendRow || jueceHover || lastMid) ? (
            <>
              {" "}
              <span style={{ color: muted, fontSize: 11 }}>
                {jueceHover
                  ? `十字光标：${formatChartTimeLabel(jueceHover.time, intraday)}${!midLegendRow ? " · 该时刻无中期数据" : ""}`
                  : lastMid
                    ? `${intraday ? "末根时刻" : "末根日期"}：${formatChartTimeLabel(rawTimeToKey(lastMid.time), intraday)}`
                    : ""}
                {jueceHover || lastMid ? " · " : ""}
              </span>
              <strong>trend</strong>=
              <span
                style={{
                  color:
                    midTr === "up"
                      ? "#c62828"
                      : midTr === "down"
                        ? "#2e7d32"
                        : muted,
                  fontWeight: 600,
                }}
                title={
                  midTr === "up"
                    ? "DIFF>0 红柱（做多一侧）"
                    : midTr === "down"
                      ? "DIFF<0 绿柱（偏空）"
                      : "DIFF≈0"
                }
              >
                {midTr}
              </span>
              {" · "}
              <span
                style={{
                  color:
                    midLegendRow?.diff == null
                      ? muted
                      : Number(midLegendRow.diff) >= 0
                        ? "#f44336"
                        : "#43a047",
                }}
              >
                DIFF {fmtNum(midLegendRow?.diff != null ? Number(midLegendRow.diff) : null, 2)}
              </span>
              {" · "}
              <span style={{ color: variant === "dark" ? "#ffb74d" : "#e65100" }}>
                UPPER {fmtNum(midLegendRow?.upper != null ? Number(midLegendRow.upper) : null, 2)}
              </span>
              {" · "}
              <span style={{ color: "#2962ff" }}>
                LOWER {fmtNum(midLegendRow?.lower != null ? Number(midLegendRow.lower) : null, 2)}
              </span>
              <span style={{ color: muted }}>
                {" "}
                · MB {fmtNum(midLegendRow?.mb != null ? Number(midLegendRow.mb) : null, 2)}（校准：EMA12{" "}
                {fmtNum(midLegendRow?.exp12 != null ? Number(midLegendRow.exp12) : null, 2)} · EMA50{" "}
                {fmtNum(midLegendRow?.exp50 != null ? Number(midLegendRow.exp50) : null, 2)}）
              </span>
            </>
          ) : null}
        </p>
        {!midData.length ? (
          <p style={{ color: muted, fontSize: 13 }}>无中期方向数据</p>
        ) : (
          <div ref={midElRef} style={{ width: "100%", minHeight: panelHeights.mid }} />
        )}
      </div>

        {layoutMode !== "grid" ? (
        <ChartHeightResizer
          variant={variant}
          onDragDelta={(dy) => dragPaneOnly("mid", dy)}
          onDragEnd={() => applyPaneHeights(heightsRef.current, true)}
        />
        ) : null}

      <div
        style={{
          marginTop: layoutMode === "grid" ? 0 : 0,
          ...(layoutMode === "grid" ? { gridColumn: "2", gridRow: "2" } : {}),
        }}
      >
        <p style={{ fontSize: 12, color: variant === "dark" ? "#ccc" : "#333", marginBottom: 6, fontWeight: 600 }}>
          饱和度
        </p>
        <p style={{ fontSize: 11, color: muted, marginBottom: 6, lineHeight: 1.5 }}>
          橙线 <strong>sat</strong>。
          {satData.length > 0 && (satLegendRow || jueceHover || lastSat) ? (
            <>
              {" "}
              <span style={{ color: muted, fontSize: 11 }}>
                {jueceHover
                  ? `十字光标：${formatChartTimeLabel(jueceHover.time, intraday)}${!satLegendRow ? " · 该时刻无饱和度数据" : ""}`
                  : lastSat
                    ? `${intraday ? "末根时刻" : "末根日期"}：${formatChartTimeLabel(rawTimeToKey(lastSat.time), intraday)}`
                    : ""}
                {jueceHover || lastSat ? " · " : ""}
              </span>
              <strong>satSignal</strong>={satSig}
              {` · sat=${fmtNum(satV, 2)}`}
            </>
          ) : null}
        </p>
        {!satData.length ? (
          <p style={{ color: muted, fontSize: 13 }}>无饱和度数据</p>
        ) : (
          <div ref={satElRef} style={{ width: "100%", minHeight: panelHeights.sat }} />
        )}
        {layoutMode !== "grid" ? (
        <ChartHeightResizer
          variant={variant}
          onDragDelta={(dy) => dragPaneOnly("sat", dy)}
          onDragEnd={() => applyPaneHeights(heightsRef.current, true)}
        />
        ) : null}
      </div>
      </div>
      {sharedRulerViewportCenterX != null &&
        Number.isFinite(sharedRulerViewportCenterX) &&
        sharedRulerTimeLabel != null &&
        sharedRulerTimeLabel.length > 0 && (
          <div
            aria-hidden
            style={{
              position: "fixed",
              left: sharedRulerViewportCenterX,
              bottom: 14,
              transform: "translateX(-50%)",
              zIndex: 10050,
              pointerEvents: "none",
              padding: "5px 10px",
              borderRadius: 3,
              background: variant === "dark" ? "rgba(0,0,0,0.88)" : "rgba(0,0,0,0.82)",
              color: "#fff",
              fontSize: 12,
              fontWeight: 600,
              lineHeight: 1.2,
              whiteSpace: "nowrap",
              boxShadow: "0 1px 4px rgba(0,0,0,0.35)",
              fontFamily: "system-ui,sans-serif",
            }}
          >
            {sharedRulerTimeLabel}
          </div>
        )}
    </div>
  );
}
