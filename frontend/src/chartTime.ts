import type { Time } from "lightweight-charts";

const DAILY_INTERVALS = new Set(["1d", "5d", "1wk", "1mo", "3mo"]);

/** Yahoo 日线及以上 vs 分钟/小时线 */
export function isIntradayInterval(interval?: string): boolean {
  const i = (interval || "1d").trim().toLowerCase();
  return i.length > 0 && !DAILY_INTERVALS.has(i);
}

/** 各 interval 允许的 range（与 Yahoo / yfinance 限制对齐） */
export const CHART_RANGE_OPTIONS: Record<string, { value: string; label: string }[]> = {
  "1d": [
    { value: "3mo", label: "3mo" },
    { value: "6mo", label: "6mo" },
    { value: "1y", label: "1y" },
    { value: "2y", label: "2y" },
    { value: "5y", label: "5y" },
    { value: "10y", label: "10y" },
    { value: "ytd", label: "ytd" },
    { value: "max", label: "max" },
  ],
  "1wk": [
    { value: "3mo", label: "3mo" },
    { value: "6mo", label: "6mo" },
    { value: "1y", label: "1y" },
    { value: "2y", label: "2y" },
    { value: "5y", label: "5y" },
    { value: "10y", label: "10y" },
    { value: "max", label: "max" },
  ],
  "60m": [
    { value: "5d", label: "5d" },
    { value: "1mo", label: "1mo" },
    { value: "3mo", label: "3mo" },
    { value: "6mo", label: "6mo" },
    { value: "1y", label: "1y" },
    { value: "2y", label: "2y（Yahoo 60m 上限）" },
  ],
  "5m": [
    { value: "5d", label: "5d" },
    { value: "1mo", label: "1mo" },
    { value: "3mo", label: "3mo" },
    { value: "60d", label: "60d（Yahoo 5m 上限）" },
  ],
  "1mo": [
    { value: "5y", label: "5y" },
    { value: "10y", label: "10y" },
    { value: "max", label: "max" },
  ],
};

export function chartRangeOptionsForInterval(interval: string): { value: string; label: string }[] {
  const key = interval.trim().toLowerCase();
  return CHART_RANGE_OPTIONS[key] ?? CHART_RANGE_OPTIONS["1d"]!;
}

export function defaultRangeForInterval(interval: string): string {
  const opts = chartRangeOptionsForInterval(interval);
  if (interval === "60m") return opts.some((o) => o.value === "3mo") ? "3mo" : (opts[0]?.value ?? "3mo");
  if (interval === "5m") return opts.some((o) => o.value === "1mo") ? "1mo" : (opts[0]?.value ?? "1mo");
  if (interval === "1mo") return opts.some((o) => o.value === "10y") ? "10y" : (opts[0]?.value ?? "10y");
  return opts.some((o) => o.value === "6mo") ? "6mo" : (opts[0]?.value ?? "6mo");
}

function unixSecFromRaw(raw: string | number): number | null {
  const s = String(raw ?? "").trim();
  if (!s) return null;
  if (/^\d{10,13}$/.test(s)) {
    const n = Number(s.length > 10 ? s.slice(0, 10) : s);
    return Number.isFinite(n) ? n : null;
  }
  return null;
}

/**
 * Map / 十字线对齐键。
 * - 分钟/小时（unix）：与 lightweight-charts `Time` 一致的秒级字符串，避免 UTC 格式化错位。
 * - 日/周：YYYY-MM-DD
 */
export function rawTimeToKey(raw: string | number | undefined | null): string {
  const sec = unixSecFromRaw(raw ?? "");
  if (sec != null) return String(sec);
  return String(raw ?? "").slice(0, 10);
}

/** lightweight-charts `time` 字段 */
export function rawTimeToLwTime(raw: string | number | undefined | null): Time | null {
  const sec = unixSecFromRaw(raw ?? "");
  if (sec != null) return sec as Time;
  const day = String(raw ?? "").slice(0, 10);
  return day.length >= 10 ? (day as Time) : null;
}

export function timeKeyFromCrosshair(t: unknown): string {
  if (typeof t === "number" && Number.isFinite(t)) {
    return String(Math.floor(t));
  }
  if (typeof t === "string") {
    if (/^\d{10,13}$/.test(t.trim())) return String(Number(t.length > 10 ? t.slice(0, 10) : t));
    return t.slice(0, 10);
  }
  if (t && typeof t === "object" && "year" in t && "month" in t && "day" in t) {
    const o = t as { year: number; month: number; day: number };
    const m = String(o.month).padStart(2, "0");
    const d = String(o.day).padStart(2, "0");
    return `${o.year}-${m}-${d}`;
  }
  return "";
}

function dateFromTimeKey(key: string): Date | null {
  const k = key.trim();
  if (!k) return null;
  if (/^\d{10,13}$/.test(k)) {
    const d = new Date(Number(k) * 1000);
    return Number.isNaN(d.getTime()) ? null : d;
  }
  if (k.length >= 10) {
    const d = new Date(`${k.slice(0, 10)}T12:00:00`);
    return Number.isNaN(d.getTime()) ? null : d;
  }
  return null;
}

/** 顶部 OHLC / 指标栏时间展示（与底部贯穿虚线同一套键） */
export function formatChartTimeLabel(key: string, intraday: boolean): string {
  const d = dateFromTimeKey(key);
  if (!d) return key.trim();
  if (intraday) {
    return d.toLocaleString(undefined, {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  }
  return d.toLocaleDateString(undefined, {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
}

/** 底部贯穿虚线日期胶囊 */
export function formatRulerTimeLabel(key: string, intraday: boolean): string {
  const d = dateFromTimeKey(key);
  if (!d) return key.trim();
  try {
    if (intraday) {
      return d.toLocaleString(undefined, {
        weekday: "short",
        year: "2-digit",
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
    }
    return d.toLocaleDateString(undefined, {
      weekday: "short",
      year: "2-digit",
      month: "short",
      day: "numeric",
    });
  } catch {
    return formatChartTimeLabel(key, intraday);
  }
}

/** 对齐键 → 毫秒 */
export function timeKeyToMs(key: string): number {
  const d = dateFromTimeKey(key);
  return d ? d.getTime() : NaN;
}

export function lwTimeToMs(t: Time): number {
  if (typeof t === "number") return t * 1000;
  return timeKeyToMs(String(t));
}

export function msToLwTime(ms: number, intraday: boolean): Time {
  if (intraday) return Math.floor(ms / 1000) as Time;
  const d = new Date(ms);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}` as Time;
}

/** 将 `coordinateToTime` 的插值时刻吸附到最近一根 K 线（与 Map 查找键一致） */
export function snapToNearestCandleTime(
  t: Time,
  candleTimes: Array<string | number | undefined | null>,
): Time {
  if (!candleTimes.length) return t;
  const targetMs = timeKeyToMs(timeKeyFromCrosshair(t));
  if (!Number.isFinite(targetMs)) return t;

  let bestLw: Time | null = null;
  let bestDist = Infinity;
  for (const raw of candleTimes) {
    const lw = rawTimeToLwTime(raw);
    if (lw == null) continue;
    const ms = timeKeyToMs(timeKeyFromCrosshair(lw));
    if (!Number.isFinite(ms)) continue;
    const d = Math.abs(ms - targetMs);
    if (d < bestDist) {
      bestDist = d;
      bestLw = lw;
    }
  }
  return bestLw ?? t;
}

/** 将分红日吸附到可见 K 线柱（仅保留落在 K 线时间窗内的日期） */
export function dividendMarkerTimes(
  dividendDates: string[],
  candleTimes: Array<string | number | undefined | null>,
): Time[] {
  if (!dividendDates.length || !candleTimes.length) return [];

  const firstKey = rawTimeToKey(candleTimes[0]);
  const lastKey = rawTimeToKey(candleTimes[candleTimes.length - 1]);
  const firstMs = timeKeyToMs(firstKey);
  const lastMs = timeKeyToMs(lastKey);
  if (!Number.isFinite(firstMs) || !Number.isFinite(lastMs)) return [];

  const markerTimes = new Map<string, Time>();
  const slackMs = 7 * 24 * 60 * 60 * 1000;

  for (const raw of dividendDates) {
    const day = String(raw ?? "").trim().slice(0, 10);
    if (day.length < 10) continue;
    const divMs = timeKeyToMs(day);
    if (!Number.isFinite(divMs)) continue;
    if (divMs < firstMs - slackMs || divMs > lastMs + slackMs) continue;

    const snapped = snapToNearestCandleTime(day as Time, candleTimes);
    const ts = rawTimeToLwTime(snapped);
    if (ts != null) markerTimes.set(String(ts), ts);
  }
  return [...markerTimes.values()];
}
