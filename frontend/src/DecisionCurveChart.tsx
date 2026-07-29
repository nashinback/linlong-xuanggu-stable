import { ColorType, createChart } from "lightweight-charts";
import type { SeriesMarker, Time } from "lightweight-charts";
import { useEffect, useMemo, useRef, useState } from "react";
import { timeKeyFromCrosshair } from "./chartTime";

export { timeKeyFromCrosshair };

export type DecisionCurvePoint = {
  time: string;
  p?: number | null;
  juece?: number | null;
  jueceA?: number | null;
};

export type DecisionCurveRefLines = {
  B?: number;
  A?: number;
  S?: number;
  C?: number;
};

/** TradingView「决策曲线」hline 分位（Juece 与 (36+P)×1.36 同刻度） */
const TV_JUECE_LINES = { B: 36, A: 44, S: 56, C: 71 } as const;

/**
 * 旧版 API 曾用 85/78/72/65 作占位横线，与 Pine 分位不符；检测到 B≥50 时按 TV 分位回退。
 * 正常响应下直接使用 `meta.referenceLines`（36/44/56/71）。
 */
export function effectiveJueceRefLines(rl: DecisionCurveRefLines | null | undefined): typeof TV_JUECE_LINES {
  const b = rl?.B;
  if (typeof b === "number" && !Number.isNaN(b) && b >= 50) {
    return { B: TV_JUECE_LINES.B, A: TV_JUECE_LINES.A, S: TV_JUECE_LINES.S, C: TV_JUECE_LINES.C };
  }
  return {
    B: typeof b === "number" && !Number.isNaN(b) ? b : TV_JUECE_LINES.B,
    A: typeof rl?.A === "number" && !Number.isNaN(rl.A) ? rl.A : TV_JUECE_LINES.A,
    S: typeof rl?.S === "number" && !Number.isNaN(rl.S) ? rl.S : TV_JUECE_LINES.S,
    C: typeof rl?.C === "number" && !Number.isNaN(rl.C) ? rl.C : TV_JUECE_LINES.C,
  };
}

export function fmtNum(x: number | null | undefined, digits = 2): string {
  if (x == null || Number.isNaN(Number(x))) return "—";
  return Number(x).toFixed(digits);
}

/** 与分位横线、穿越点颜色一致（见 createPriceLine / plotchar） */
export type JueceRefLevels = { B: number; A: number; S: number; C: number };

/** TradingView 附图：顶区 ★→字母（S/C），底区 字母→★（B/A），锚在对应 K 线时间，不贴在曲线上 */
export type JueceTvSignalOverlay = {
  time: Time;
  band: "top" | "bottom";
  letter: "S" | "C" | "B" | "A";
  starColor: string;
  letterColor: string;
};

export function buildJueceTvSignalOverlays(
  jueceData: { time: Time; value: number }[],
  L: typeof TV_JUECE_LINES,
): JueceTvSignalOverlay[] {
  const out: JueceTvSignalOverlay[] = [];
  for (let i = 1; i < jueceData.length; i++) {
    const prev = jueceData[i - 1]!.value;
    const curr = jueceData[i]!.value;
    const t = jueceData[i]!.time;
    const crossB = prev <= L.B && curr > L.B;
    const crossA = prev <= L.A && curr > L.A;
    const crossS = prev >= L.S && curr < L.S;
    const crossC = prev >= L.C && curr < L.C;

    if (crossC) {
      out.push({ time: t, band: "top", letter: "C", starColor: "#9c27b0", letterColor: "#9c27b0" });
    } else if (crossS) {
      out.push({ time: t, band: "top", letter: "S", starColor: "#2962ff", letterColor: "#2962ff" });
    } else if (crossB) {
      out.push({ time: t, band: "bottom", letter: "B", starColor: "#ef5350", letterColor: "#ef5350" });
    } else if (crossA) {
      out.push({ time: t, band: "bottom", letter: "A", starColor: "#ff00ff", letterColor: "#ff00ff" });
    }
  }
  return out;
}

/** 与 lightweight-charts 决策图对齐：顶/底记号落在 scaleMargins 留白带内 */
export const JUECE_OVERLAY_SCALE_MARGINS = { top: 0.24, bottom: 0.2 } as const;

export type JueceOverlayMountOptions = {
  priceSeries?: { priceToCoordinate(price: number): number | null };
  refLines?: JueceRefLevels;
  scaleMargins?: { top: number; bottom: number };
};

type TvOverlayHost = {
  timeScale(): {
    timeToCoordinate(t: Time): number | null;
    subscribeVisibleTimeRangeChange(cb: () => void): void;
    unsubscribeVisibleTimeRangeChange(cb: () => void): void;
  };
  priceScale?(side: string): { width(): number };
};

function resolveJueceOverlayYAnchors(
  hostH: number,
  opts?: JueceOverlayMountOptions,
): { topY: number; bottomY: number } {
  const sm = opts?.scaleMargins ?? JUECE_OVERLAY_SCALE_MARGINS;
  const markerH = 34;
  const topLane = hostH * sm.top;
  const botLane = hostH * sm.bottom;
  let topY = topLane * 0.52;
  let bottomY = hostH - botLane * 0.52;

  if (opts?.priceSeries && opts.refLines) {
    const L = opts.refLines;
    const yC = opts.priceSeries.priceToCoordinate(L.C);
    const yS = opts.priceSeries.priceToCoordinate(L.S);
    const yB = opts.priceSeries.priceToCoordinate(L.B);
    const yA = opts.priceSeries.priceToCoordinate(L.A);
    if (yC != null && yS != null) {
      const yTopLine = Math.min(yC, yS);
      topY = Math.max(markerH * 0.5, Math.min(topLane - markerH * 0.35, yTopLine - markerH * 0.75));
    }
    if (yB != null && yA != null) {
      const yBotLine = Math.max(yB, yA);
      bottomY = Math.min(
        hostH - markerH * 0.5,
        Math.max(hostH - botLane + markerH * 0.35, yBotLine + markerH * 0.75),
      );
    }
  }

  topY = Math.max(markerH * 0.5 + 2, Math.min(topY, hostH * 0.22));
  bottomY = Math.min(hostH - markerH * 0.5 - 2, Math.max(bottomY, hostH * 0.78));
  return { topY, bottomY };
}

/** 在决策图容器上叠一层 DOM，随 timeScale 平移/缩放重绘 */
export function mountJueceTvSignalOverlayLayer(
  chart: TvOverlayHost,
  hostEl: HTMLElement,
  signals: JueceTvSignalOverlay[],
  variant: "light" | "dark",
  mountOpts?: JueceOverlayMountOptions,
): { overlay: HTMLElement; repaint: () => void; dispose: () => void } {
  const overlay = document.createElement("div");
  overlay.style.cssText =
    "position:absolute;inset:0;pointer-events:none;overflow:visible;z-index:4;font-family:system-ui,sans-serif";
  hostEl.style.overflow = "visible";
  if (hostEl.parentElement) hostEl.parentElement.style.overflow = "visible";

  const shadow = variant === "dark" ? "0 0 5px #000,0 0 2px #000" : "0 0 4px #fff,0 0 4px #fff";

  hostEl.appendChild(overlay);

  const repaint = () => {
    try {
      overlay.replaceChildren();
    } catch {
      return;
    }
    const hostH = hostEl.clientHeight;
    if (hostH <= 0) return;
    const { topY, bottomY } = resolveJueceOverlayYAnchors(hostH, mountOpts);
    let plotW = hostEl.clientWidth;
    try {
      const pw = chart.priceScale?.("right")?.width?.() ?? 0;
      if (Number.isFinite(pw) && pw > 0) plotW = Math.max(1, hostEl.clientWidth - pw);
    } catch {
      /* ignore */
    }
    for (const s of signals) {
      let x: number | null;
      try {
        x = chart.timeScale().timeToCoordinate(s.time as Time);
      } catch {
        continue;
      }
      if (x == null) continue;
      if (plotW <= 0) continue;
      const halfCol = 28;
      if (x < -halfCol || x > plotW + halfCol) continue;
      const cx =
        plotW <= halfCol * 2 ? plotW / 2 : Math.min(Math.max(x, halfCol), plotW - halfCol);
      const col = document.createElement("div");
      const anchorY = s.band === "top" ? topY : bottomY;
      col.style.cssText = `position:absolute;left:${cx}px;top:${anchorY}px;transform:translate(-50%,-50%);display:flex;flex-direction:column;align-items:center;`;
      if (s.band === "top") {
        const star = document.createElement("span");
        star.textContent = "★";
        star.style.cssText = `font-size:11px;line-height:1;color:${s.starColor};text-shadow:${shadow}`;
        const lab = document.createElement("span");
        lab.textContent = s.letter;
        lab.style.cssText = `font-size:13px;font-weight:800;line-height:1;color:${s.letterColor};text-shadow:${shadow};margin-top:2px`;
        col.append(star, lab);
      } else {
        const lab = document.createElement("span");
        lab.textContent = s.letter;
        lab.style.cssText = `font-size:13px;font-weight:800;line-height:1;color:${s.letterColor};text-shadow:${shadow}`;
        const star = document.createElement("span");
        star.textContent = "★";
        star.style.cssText = `font-size:11px;line-height:1;color:${s.starColor};text-shadow:${shadow};margin-top:2px`;
        col.append(lab, star);
      }
      overlay.appendChild(col);
    }
  };

  const onVis = () => repaint();
  try {
    chart.timeScale().subscribeVisibleTimeRangeChange(onVis);
  } catch {
    overlay.remove();
    return { overlay, repaint: () => {}, dispose: () => {} };
  }
  repaint();

  const dispose = () => {
    try {
      chart.timeScale().unsubscribeVisibleTimeRangeChange(onVis);
    } catch {
      /* chart 已销毁 */
    }
    overlay.remove();
  };

  return { overlay, repaint, dispose };
}

export type JuecePlotcharMarkersOptions = {
  /** false：穿越处仅色点（仍锚在曲线上）；K 线页推荐用 mountJueceTvSignalOverlayLayer 顶/底 ★+字母 */
  includeCrossoverText?: boolean;
};

/**
 * Pine 式 plotchar（与分位横线同一套价位）：
 * - `ta.crossover(Juece, n)`：上一根 Juece ≤ n、当根 > n → 柱下 B/A。
 * - `ta.crossunder(Juece, n)`：上一根 Juece ≥ n、当根 < n → 柱上 S/C（与 `crossover(n, Juece)` 等价）。
 */
export function juecePinePlotcharMarkers(
  jueceData: { time: string; value: number }[],
  L: typeof TV_JUECE_LINES,
  options?: JuecePlotcharMarkersOptions,
): SeriesMarker<Time>[] {
  const withText = options?.includeCrossoverText !== false;
  const out: SeriesMarker<Time>[] = [];
  for (let i = 1; i < jueceData.length; i++) {
    const prev = jueceData[i - 1]!.value;
    const curr = jueceData[i]!.value;
    const t = jueceData[i]!.time as Time;
    const crossB = prev <= L.B && curr > L.B;
    const crossA = prev <= L.A && curr > L.A;
    const crossS = prev >= L.S && curr < L.S;
    const crossC = prev >= L.C && curr < L.C;

    if (crossC) {
      out.push({
        time: t,
        position: "aboveBar",
        color: "#9c27b0",
        shape: "circle",
        size: withText ? 0 : 1,
        text: withText ? "C" : "",
      });
    } else if (crossS) {
      out.push({
        time: t,
        position: "aboveBar",
        color: "#2962ff",
        shape: "circle",
        size: withText ? 0 : 1,
        text: withText ? "S" : "",
      });
    } else if (crossB) {
      out.push({
        time: t,
        position: "belowBar",
        color: "#ef5350",
        shape: "circle",
        size: withText ? 0 : 1,
        text: withText ? "B" : "",
      });
    } else if (crossA) {
      out.push({
        time: t,
        position: "belowBar",
        color: "#ff00ff",
        shape: "circle",
        size: withText ? 0 : 1,
        text: withText ? "A" : "",
      });
    }
  }
  return out;
}

/**
 * 决策曲线副图：Juece / JueceA + 分位横线 B/A/S/C（与 Pine hline 及柱上/柱下穿越记号一致）。
 */
export function DecisionCurveChart({
  series,
  referenceLines,
  variant = "light",
  formulaText = "(36 + P) * 1.36",
}: {
  series: DecisionCurvePoint[];
  referenceLines?: DecisionCurveRefLines | null;
  variant?: "light" | "dark";
  /** 与 `/api/stock/.../indicators` → decisionCurve.meta.jueceFormula 一致 */
  formulaText?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const jueceSeriesRef = useRef<ReturnType<ReturnType<typeof createChart>["addLineSeries"]> | null>(null);
  const jueceASeriesRef = useRef<ReturnType<ReturnType<typeof createChart>["addLineSeries"]> | null>(null);

  const [hover, setHover] = useState<{
    time: string;
    p: number | null;
    juece: number | null;
    jueceA: number | null;
  } | null>(null);

  const byTime = useMemo(() => {
    const m = new Map<string, DecisionCurvePoint>();
    for (const r of series) {
      const k = String(r.time ?? "").slice(0, 10);
      if (k) m.set(k, r);
    }
    return m;
  }, [series]);

  const lastRow = useMemo(() => {
    for (let i = series.length - 1; i >= 0; i--) {
      const r = series[i];
      if (r && String(r.time ?? "").slice(0, 10)) return r;
    }
    return null;
  }, [series]);

  const display = hover
    ? hover
    : lastRow
      ? {
          time: String(lastRow.time ?? "").slice(0, 10),
          p: lastRow.p != null && !Number.isNaN(Number(lastRow.p)) ? Number(lastRow.p) : null,
          juece: lastRow.juece != null && !Number.isNaN(Number(lastRow.juece)) ? Number(lastRow.juece) : null,
          jueceA: lastRow.jueceA != null && !Number.isNaN(Number(lastRow.jueceA)) ? Number(lastRow.jueceA) : null,
        }
      : null;

  useEffect(() => {
    setHover(null);
  }, [series, referenceLines, variant]);

  useEffect(() => {
    const el = ref.current;
    if (!el || series.length === 0) return;

    el.style.position = "relative";

    const jueceData = series
      .map((r) => {
        const t = String(r.time ?? "").slice(0, 10);
        if (!t) return null;
        const v = r.juece;
        if (v == null || Number.isNaN(Number(v))) return null;
        return { time: t as string, value: Number(v) };
      })
      .filter((x): x is { time: string; value: number } => x !== null);

    const jueceAData = series
      .map((r) => {
        const t = String(r.time ?? "").slice(0, 10);
        if (!t) return null;
        const v = r.jueceA;
        if (v == null || Number.isNaN(Number(v))) return null;
        return { time: t as string, value: Number(v) };
      })
      .filter((x): x is { time: string; value: number } => x !== null);

    if (jueceData.length === 0 && jueceAData.length === 0) return;

    const isDark = variant === "dark";
    const eff = effectiveJueceRefLines(referenceLines);
    const refPrices = [eff.B, eff.A, eff.S, eff.C].filter((x): x is number => typeof x === "number" && !Number.isNaN(x));

    /** 在默认 autoscale 基础上纳入 JueceA 与 B/A/S/C，保证高参考线落在可视区内 */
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

    const chart = createChart(el, {
      width: el.clientWidth,
      height: 220,
      layout: {
        background: { type: ColorType.Solid, color: isDark ? "#161616" : "#f5f5f5" },
        textColor: isDark ? "#b0b0b0" : "#333",
        // 给右侧价格数字留出空隙，减少与图形的重叠感
        fontSize: 11,
      },
      grid: {
        vertLines: { color: isDark ? "#333" : "#ddd" },
        horzLines: { color: isDark ? "#333" : "#ddd" },
      },
      rightPriceScale: {
        borderVisible: true,
        scaleMargins: { ...JUECE_OVERLAY_SCALE_MARGINS },
        entireTextOnly: false,
      },
      timeScale: { borderVisible: false },
      crosshair: {
        vertLine: { width: 1, color: isDark ? "#666" : "#999", style: 2 },
        horzLine: { width: 1, color: isDark ? "#666" : "#999", style: 2 },
      },
    });

    jueceSeriesRef.current = null;
    jueceASeriesRef.current = null;

    let refHost: ReturnType<typeof chart.addLineSeries> | null = null;

    if (jueceData.length > 0) {
      const jueceSeries = chart.addLineSeries({
        color: isDark ? "#64b5f6" : "#1565c0",
        lineWidth: 2,
        title: "",
        lastValueVisible: false,
        priceLineVisible: false,
        autoscaleInfoProvider: mergeRefIntoAutoscale,
      });
      jueceSeries.setData(jueceData as never);
      refHost = jueceSeries;
      jueceSeriesRef.current = jueceSeries;
    }

    if (jueceAData.length > 0) {
      const jueceASeries = chart.addLineSeries({
        color: isDark ? "#ffb74d" : "#e65100",
        lineWidth: 1,
        title: "",
        lastValueVisible: false,
        priceLineVisible: false,
        autoscaleInfoProvider: jueceData.length > 0 ? undefined : mergeRefIntoAutoscale,
      });
      jueceASeries.setData(jueceAData as never);
      if (!refHost) refHost = jueceASeries;
      jueceASeriesRef.current = jueceASeries;
    }

    const addRef = (price: number | undefined, _title: string, color: string) => {
      if (refHost == null || price == null || Number.isNaN(price)) return;
      refHost.createPriceLine({
        price,
        title: "",
        color,
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: false,
      });
    };
    addRef(eff.B, "B", "#7b1fa2");
    addRef(eff.A, "A", "#5e35b1");
    addRef(eff.S, "S", "#3949ab");
    addRef(eff.C, "C", "#c62828");

    chart.timeScale().fitContent();

    let tvDispose: (() => void) | null = null;
    let tvRepaint: (() => void) | null = null;
    if (jueceData.length > 0) {
      const tv = mountJueceTvSignalOverlayLayer(
        chart,
        el,
        buildJueceTvSignalOverlays(jueceData, eff),
        isDark ? "dark" : "light",
        {
          priceSeries: jueceSeriesRef.current ?? undefined,
          refLines: eff,
          scaleMargins: { ...JUECE_OVERLAY_SCALE_MARGINS },
        },
      );
      tvDispose = tv.dispose;
      tvRepaint = tv.repaint;
    }

    const onCrosshairMove = (param: {
      time?: unknown;
      point?: { x: number; y: number } | undefined;
      seriesData?: Map<unknown, unknown>;
    }) => {
      if (!param.time) {
        setHover(null);
        return;
      }
      const tk = timeKeyFromCrosshair(param.time);
      if (!tk) {
        setHover(null);
        return;
      }
      const row = byTime.get(tk);
      const jueceS = jueceSeriesRef.current && param.seriesData?.get(jueceSeriesRef.current);
      const jueceAS = jueceASeriesRef.current && param.seriesData?.get(jueceASeriesRef.current);
      const jv =
        jueceS && typeof jueceS === "object" && jueceS !== null && "value" in jueceS
          ? Number((jueceS as { value?: number }).value)
          : row?.juece != null && !Number.isNaN(Number(row.juece))
            ? Number(row.juece)
            : null;
      const jAv =
        jueceAS && typeof jueceAS === "object" && jueceAS !== null && "value" in jueceAS
          ? Number((jueceAS as { value?: number }).value)
          : row?.jueceA != null && !Number.isNaN(Number(row.jueceA))
            ? Number(row.jueceA)
            : null;
      const pVal = row?.p != null && !Number.isNaN(Number(row.p)) ? Number(row.p) : null;
      setHover({ time: tk, p: pVal, juece: jv, jueceA: jAv });
    };

    chart.subscribeCrosshairMove(onCrosshairMove);

    const ro = new ResizeObserver(() => {
      chart.applyOptions({ width: el.clientWidth });
      tvRepaint?.();
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
      tvDispose?.();
      chart.remove();
      jueceSeriesRef.current = null;
      jueceASeriesRef.current = null;
    };
  }, [series, referenceLines, variant, byTime]);

  const lastP = lastRow?.p != null && !Number.isNaN(Number(lastRow.p)) ? Number(lastRow.p) : null;
  const effDisp = useMemo(() => effectiveJueceRefLines(referenceLines), [referenceLines]);
  const muted = variant === "dark" ? "#9a9a9a" : "#666";
  const jColor = variant === "dark" ? "#64b5f6" : "#1565c0";
  const jaColor = variant === "dark" ? "#ffb74d" : "#e65100";

  if (!series.length) {
    return (
      <p style={{ color: variant === "dark" ? "#9a9a9a" : "#888", fontSize: 13 }}>无决策曲线序列</p>
    );
  }

  return (
    <div>
      <p style={{ fontSize: 12, color: variant === "dark" ? "#aaa" : "#555", marginBottom: 4 }}>
        决策曲线：<code>Juece = {formulaText.replace(/\*/g, "×")}</code>（与指标 API 一致）。分位横线{" "}
        <strong>B / A / S / C</strong> 与 TradingView 一致为 <strong>36 / 44 / 56 / 71</strong>（与柱上、柱下穿越记号同一刻度）。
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
          lineHeight: 1.5,
          display: "flex",
          flexWrap: "wrap",
          alignItems: "baseline",
          gap: "10px 16px",
        }}
      >
        <span>
          <strong style={{ color: jColor }}>Juece</strong>（决策值）={display ? fmtNum(display.juece) : "—"}
        </span>
        <span>
          <strong style={{ color: jaColor }}>JueceA</strong>（平滑）={display ? fmtNum(display.jueceA) : "—"}
        </span>
        {display ? (
          <span style={{ color: muted, fontSize: 11 }}>
            {hover ? `十字光标：${display.time}` : `末根日期：${display.time}`}
            {display.p != null ? ` · P=${display.p}` : ""}
          </span>
        ) : null}
      </div>
      <div
        style={{
          fontSize: 10,
          color: muted,
          marginBottom: 6,
          lineHeight: 1.5,
        }}
      >
        <strong>分位线（与 TV 表一致）</strong>：B 线 {effDisp.B}（上穿→买入 B）；A 线 {effDisp.A}（上穿→强势 A）；S 线{" "}
        {effDisp.S}（下穿→卖出 S）；C 线 {effDisp.C}（下穿→弱势警示 C）。穿越记号为图**顶/底**的 ★ 与字母（与 TradingView 附图一致），不压在曲线上。
      </div>
      <div
        style={{
          fontSize: 11,
          color: muted,
          marginBottom: 4,
          display: "flex",
          flexWrap: "wrap",
          gap: 10,
          alignItems: "center",
        }}
      >
        <span style={{ marginRight: 4 }}>图例：</span>
        <span style={{ color: jColor }}>■ 决策值 Juece</span>
        <span style={{ color: jaColor }}>■ 平滑 JueceA</span>
        <span style={{ color: "#7b1fa2" }}>┅ B {effDisp.B}</span>
        <span style={{ color: "#5e35b1" }}>┅ A {effDisp.A}</span>
        <span style={{ color: "#3949ab" }}>┅ S {effDisp.S}</span>
        <span style={{ color: "#c62828" }}>┅ C {effDisp.C}</span>
      </div>
      <div style={{ position: "relative", width: "100%", minHeight: 220 }}>
        <div ref={ref} style={{ width: "100%", minHeight: 220 }} />
      </div>
    </div>
  );
}
