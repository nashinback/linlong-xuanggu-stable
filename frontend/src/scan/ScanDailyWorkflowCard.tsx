import type { ScanLastMeta, UiTheme, WarmupStatus } from "./types";

export type ScanDailyWorkflowCardProps = {
  theme: UiTheme;
  dim: string;
  running: boolean;
  warmupStatus: WarmupStatus | null;
  scanHitCount: number;
  triBuyCount: number;
  csvPoolCount: number;
  trackerCount: number;
  lastScanMeta: ScanLastMeta;
  interval?: "1d" | "1wk";
  onRunLesson: (target: "SP500" | "CSV") => void;
  onStartWarmup: () => void;
  onGotoTracker: () => void;
};

function warmupFreshness(status: WarmupStatus | null): "ok" | "stale" | "running" | "unknown" {
  if (!status) return "unknown";
  if (status.running) return "running";
  const finished = status.finishedAt;
  if (finished != null && finished > 0) {
    const ageH = (Date.now() - finished) / 3600000;
    if (ageH <= 36) return "ok";
    return "stale";
  }
  if ((status.ok ?? 0) > 500) return "ok";
  return "stale";
}

function stepBadge(
  state: "done" | "active" | "pending" | "warn",
  theme: UiTheme,
): { bg: string; color: string; label: string } {
  if (state === "done") {
    return {
      bg: theme === "dark" ? "#1b3d1f" : "#e8f5e9",
      color: theme === "dark" ? "#a5d6a7" : "#2e7d32",
      label: "✓",
    };
  }
  if (state === "active") {
    return {
      bg: theme === "dark" ? "#1a2a4a" : "#e3f2fd",
      color: theme === "dark" ? "#90caf9" : "#1565c0",
      label: "…",
    };
  }
  if (state === "warn") {
    return {
      bg: theme === "dark" ? "#3d2a10" : "#fff3e0",
      color: theme === "dark" ? "#ffcc80" : "#e65100",
      label: "!",
    };
  }
  return {
    bg: theme === "dark" ? "#2a2a2a" : "#f5f5f5",
    color: theme === "dark" ? "#aaa" : "#666",
    label: "○",
  };
}

export function ScanDailyWorkflowCard({
  theme,
  dim,
  running,
  warmupStatus,
  scanHitCount,
  triBuyCount,
  csvPoolCount,
  trackerCount,
  lastScanMeta,
  interval = "1d",
  onRunLesson,
  onStartWarmup,
  onGotoTracker,
}: ScanDailyWorkflowCardProps) {
  const warm = warmupFreshness(warmupStatus);
  const ivLabel = interval === "1wk" ? "周线" : "日线";
  const scanFinished =
    Boolean(lastScanMeta?.scanFinished) ||
    (lastScanMeta?.symbolCount != null && lastScanMeta.symbolCount > 0 && !lastScanMeta.running);
  const scanDone = !running && !lastScanMeta?.running && (scanHitCount > 0 || scanFinished);
  const border = theme === "dark" ? "1px solid #1565c0" : "1px solid #64b5f6";
  const bg = theme === "dark" ? "#0d1a2a" : "#e8f4fd";

  const steps: Array<{
    title: string;
    detail: string;
    state: "done" | "active" | "pending" | "warn";
  }> = [
    {
      title: "① 收盘预热（可选但推荐）",
      detail:
        warm === "running"
          ? `预热进行中 ${warmupStatus?.done ?? 0}/${warmupStatus?.total ?? "?"}`
          : warm === "ok"
            ? `缓存较新（成功 ${warmupStatus?.ok ?? "?"} 只）`
            : "建议先预热 SP500/全市场，白天扫描更快",
      state: warm === "running" ? "active" : warm === "ok" ? "done" : "warn",
    },
    {
      title: `② ${ivLabel}系统推荐扫描`,
      detail: running
        ? `扫描中…${lastScanMeta?.poolLabel ? ` · ${lastScanMeta.poolLabel}` : ""}`
        : scanDone
          ? triBuyCount > 0
            ? `已完成 · 命中 ${scanHitCount} · 三指标买入 ${triBuyCount}`
            : `已完成 · 命中 ${scanHitCount} · 今日无三指标买（0 只也属正常）`
          : `点下方「日课 · SP500」或「日课 · CSV 池」（${ivLabel}）`,
      state: running ? "active" : scanDone ? "done" : "pending",
    },
    {
      title: "③ 浏览命中并加追踪",
      detail: scanDone
        ? "在下方命中表点「追踪」；绿色「系统推荐 · 买入侧」优先"
        : "扫描完成后再挑选标的",
      state: scanDone ? (trackerCount > 0 ? "done" : "active") : "pending",
    },
    {
      title: "④ 验证 · 信号追踪器",
      detail:
        trackerCount > 0
          ? `已追踪 ${trackerCount} 只 · 可查看 B/A 买入胜率`
          : "加入追踪后切到「验证 → 信号追踪器」",
      state: trackerCount > 0 ? "done" : "pending",
    },
  ];

  return (
    <div
      style={{
        marginBottom: 16,
        padding: 12,
        borderRadius: 6,
        border,
        background: bg,
      }}
    >
      <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 6, color: theme === "dark" ? "#90caf9" : "#0d47a1" }}>
        {interval === "1wk" ? "周线扫描日课" : "扫描日课（每日固定流程）"}
      </div>
      <p style={{ fontSize: 11, color: dim, marginBottom: 10, lineHeight: 1.55 }}>
        美东收盘后或次日开盘前：预热缓存 → {ivLabel}系统推荐扫描 → 命中加追踪 → 在验证页看胜率。
        无需改 JSON；扫描按末根 {ivLabel} K 线日期自动增量拉数。
      </p>
      <ol style={{ margin: "0 0 12px", paddingLeft: 18, fontSize: 12, lineHeight: 1.65 }}>
        {steps.map((s) => {
          const b = stepBadge(s.state, theme);
          return (
            <li key={s.title} style={{ marginBottom: 6 }}>
              <span
                style={{
                  display: "inline-block",
                  minWidth: 18,
                  textAlign: "center",
                  marginRight: 6,
                  padding: "0 4px",
                  borderRadius: 4,
                  fontSize: 11,
                  fontWeight: 700,
                  background: b.bg,
                  color: b.color,
                }}
              >
                {b.label}
              </span>
              <strong>{s.title.replace(/^[①②③④]\s*/, "")}</strong>
              <div style={{ color: dim, fontSize: 11, marginTop: 2, marginLeft: 24 }}>{s.detail}</div>
            </li>
          );
        })}
      </ol>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
        <button type="button" disabled={running} onClick={() => onRunLesson("SP500")} style={{ fontWeight: 700 }}>
          日课 · SP500 分批扫
        </button>
        <button
          type="button"
          disabled={running || csvPoolCount <= 0}
          onClick={() => onRunLesson("CSV")}
          title={csvPoolCount <= 0 ? "请先在 CSV 股票池或 Finviz 导入代码" : undefined}
        >
          日课 · CSV 池（{csvPoolCount} 只）
        </button>
        <button type="button" onClick={onStartWarmup} disabled={Boolean(warmupStatus?.running)} style={{ fontSize: 12 }}>
          {warmupStatus?.running ? "预热中…" : "仅预热"}
        </button>
        <button type="button" onClick={onGotoTracker} style={{ fontSize: 12 }}>
          打开信号追踪器
        </button>
      </div>
    </div>
  );
}
