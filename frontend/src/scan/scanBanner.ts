import type { ScanCacheStats } from "./types";

export type ScanInterval = "1d" | "1wk";

export type ScanSymbolProgress = {
  phase: "cache_check" | "scanning" | "indicators" | "idle";
  done?: number;
  total?: number;
};

export type ScanBannerContext = {
  interval: ScanInterval;
  pool: string;
  scanType: string;
  ruleName: string;
  mode: "single" | "batch";
  poolTotal?: number;
  batchSize?: number;
};

function ruleNameFromScanMode(scanMode: string): string {
  switch (scanMode) {
    case "default":
      return "三指标买";
    case "green_to_red_sat":
    case "green_to_red_sat_strict":
      return "绿转红 + 饱和度";
    case "mid_green_detach":
      return "绿区脱离下轨";
    case "mid_red_detach":
      return "红区脱离上轨";
    default:
      return scanMode || "自定义规则";
  }
}

export function resolveScanBannerContext(
  body: Record<string, unknown>,
  opts?: {
    interval?: ScanInterval;
    mode?: "single" | "batch";
    poolTotal?: number;
    csvPoolLength?: number;
    batchSize?: number;
  },
): ScanBannerContext {
  const iv: ScanInterval =
    opts?.interval ?? (String(body.interval ?? "1d") === "1wk" ? "1wk" : "1d");
  const scanMode = String(body.scan_mode ?? "default");
  const poolTotal = opts?.poolTotal;
  const u = String(body.universe ?? "SP500").toUpperCase();
  const isCsv =
    body.preferCsvPool === true ||
    u === "CUSTOM" ||
    (Array.isArray(body.symbols) && (body.symbols as unknown[]).length > 0);

  let pool: string;
  if (isCsv) {
    const n =
      poolTotal ??
      opts?.csvPoolLength ??
      (Array.isArray(body.symbols) ? (body.symbols as unknown[]).length : undefined);
    pool = n ? `CSV股票池（${n}只）` : "CSV股票池";
  } else if (u === "ALL_US") {
    pool = poolTotal ? `全市场（${poolTotal}只）` : "全市场";
  } else if (u === "SP500") {
    pool = poolTotal ? `SP500（${poolTotal}只）` : "SP500";
  } else if (u === "NASDAQ100") {
    pool = poolTotal ? `NASDAQ100（${poolTotal}只）` : "NASDAQ100";
  } else {
    pool = poolTotal ? `${u}（${poolTotal}只）` : u;
  }

  const scanType =
    scanMode === "default" || !scanMode
      ? "系统推荐"
      : ["green_to_red_sat", "green_to_red_sat_strict", "mid_green_detach", "mid_red_detach"].includes(
            scanMode,
          )
        ? "专项扫描"
        : "高级JSON";

  return {
    interval: iv,
    pool,
    scanType,
    ruleName: ruleNameFromScanMode(scanMode),
    mode: opts?.mode ?? "single",
    poolTotal,
    batchSize: opts?.batchSize,
  };
}

export function intervalScanLabel(iv: ScanInterval): string {
  return iv === "1wk" ? "周线扫描" : "日线扫描";
}

function formatProgressSegment(
  ctx: ScanBannerContext,
  batchProgress: { current: number; total: number } | null,
  symbolProgress: ScanSymbolProgress | null,
): string {
  const phase = symbolProgress?.phase ?? "idle";
  if (phase === "cache_check") return "检查缓存";
  if (phase === "indicators") return "并行计算指标";

  if (ctx.mode === "batch" && batchProgress) {
    const batchPart = `分批扫完 ${batchProgress.current}/${batchProgress.total} 批`;
    if (symbolProgress?.done != null && symbolProgress.total != null) {
      const globalTotal = ctx.poolTotal ?? symbolProgress.total;
      const batchSize = ctx.batchSize ?? symbolProgress.total;
      const globalDone = Math.min(
        globalTotal,
        (batchProgress.current - 1) * batchSize + symbolProgress.done,
      );
      return `${batchPart} · 已扫 ${globalDone}/${globalTotal}`;
    }
    return batchPart;
  }

  if (symbolProgress?.done != null && symbolProgress.total != null) {
    return `单批试跑 · 已扫 ${symbolProgress.done}/${symbolProgress.total}`;
  }
  return ctx.mode === "batch" ? "分批扫完" : "单批试跑";
}

export function formatBannerMainLine(
  ctx: ScanBannerContext,
  batchProgress: { current: number; total: number } | null,
  symbolProgress: ScanSymbolProgress | null,
): string {
  return [
    intervalScanLabel(ctx.interval),
    ctx.pool,
    ctx.scanType,
    ctx.ruleName,
    formatProgressSegment(ctx, batchProgress, symbolProgress),
  ].join(" · ");
}

export function formatBannerSubLine(
  cacheStats?: ScanCacheStats | null,
  scanParallel?: number | null,
): string | null {
  const parts: string[] = [];
  if (cacheStats?.total != null) {
    parts.push(
      `缓存就绪 ${cacheStats.cacheReady ?? 0}/${cacheStats.total}${cacheStats.postClose ? "（盘后）" : "（盘中刷新）"}`,
    );
    if (cacheStats.needFetch != null) {
      parts.push(`待拉 ${cacheStats.needFetch}`);
    }
  }
  if (scanParallel != null && scanParallel > 1) {
    parts.push(`并行 ${scanParallel} 线程`);
  }
  return parts.length ? parts.join(" · ") : null;
}
