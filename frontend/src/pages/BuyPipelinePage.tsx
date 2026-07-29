import { useCallback, useEffect, useRef, useState } from "react";

import type { UiTheme } from "../scan/types";

export type PipelineActiveRow = {
  symbol: string;
  stage: number;
  stage_label: string;
  stage_since: string;
  first_seen_at: string;
  updated_at: string;
  meta?: {
    barDate?: string;
    p?: number | null;
    chartTagsZh?: string[];
    midGreenDetachConsecutiveDays?: number;
  };
};

export type PipelineHistoryRow = {
  id: string;
  symbol: string;
  triggered_at: string;
  stage_since?: string | null;
  meta?: Record<string, unknown>;
};

export type PipelineStatus = {
  runDate: string;
  canStartNow: boolean;
  startHourCn: number;
  settingsHash: string;
  ranToday: boolean;
  needsRerun: boolean;
  settingsChangedSinceRun?: boolean;
  lastRun?: {
    status?: string;
    finished_at?: string;
    pool_count?: number;
    scanned_count?: number;
    error?: string | null;
    summary?: {
      stageCounts?: Record<string, number>;
      expectedTotal?: number;
      completedScan?: number;
      lastSymbol?: string;
      finvizPoolCount?: number;
    };
  } | null;
  settings?: {
    finvizFilters?: Record<string, string>;
    priceMin?: number | null;
    priceMax?: number | null;
    autoStart?: boolean;
  };
  activeByStage?: Record<string, PipelineActiveRow[]>;
  history?: PipelineHistoryRow[];
};

export const PIPELINE_STAGE_GUIDE: {
  key: string;
  title: string;
  short: string;
  description: string;
  highlight?: boolean;
}[] = [
  {
    key: "0",
    title: "Stage 0 · 底部收敛",
    short: "观察",
    description:
      "中期方向线 Upper / DIFF / Lower 均在 0 轴下方，且通道宽度处于近段低分位（波动挤压）。代表深度绿区里的「三线靠拢」，可能是阶段底部左侧信号，尚未确认反弹。",
  },
  {
    key: "1",
    title: "Alert 1 · 绿区脱离下轨",
    short: "左侧参考",
    description:
      "仍在绿区（DIFF<0），但 DIFF 从贴近 Lower 转为抬头，与下轨间距明显拉大。对应你图中黑圈后「绿区脱离」阶段，比 Stage 0 更接近拐点。",
  },
  {
    key: "2",
    title: "Alert 2 · 反弹确认",
    short: "动能转强",
    description:
      "MB≥0 且 DIFF 翻红并维持 ≥4 根。中期动能由空转多得到确认，可重点跟踪，但仍需等待三指标买或 Juece 买 B 再考虑建仓。",
  },
  {
    key: "history",
    title: "Alert 3 · 三指标买",
    short: "可考虑买入",
    highlight: true,
    description:
      "红柱 + 饱和度 hot + 末根 Juece 上穿 36/44 同时满足（triBuyHit）。触发后自动进入历史区并标注时间，这是流水线最终行动参考。",
  },
];

export type BuyPipelinePageProps = {
  theme: UiTheme;
  dim: string;
  muted: string;
  onGotoSettings?: () => void;
  onGotoChart?: (symbol: string) => void;
  onAddWatchlist?: (symbol: string, stageLabel: string, chartTags?: string[]) => void;
  watchlistSyms?: Set<string>;
  wlAddBusy?: Set<string>;
};

function SymbolActions({
  symbol,
  stageLabel,
  chartTags,
  inWl,
  adding,
  dim,
  onGotoChart,
  onAddWatchlist,
}: {
  symbol: string;
  stageLabel: string;
  chartTags?: string[];
  inWl: boolean;
  adding: boolean;
  dim: string;
  onGotoChart?: (symbol: string) => void;
  onAddWatchlist?: (symbol: string, stageLabel: string, chartTags?: string[]) => void;
}) {
  return (
    <span style={{ marginLeft: 8, fontSize: 11 }}>
      {onGotoChart ? (
        <button type="button" onClick={() => onGotoChart(symbol)} style={{ marginRight: 6, fontSize: 11 }}>
          K线
        </button>
      ) : null}
      {onAddWatchlist ? (
        <button
          type="button"
          disabled={adding || inWl}
          onClick={() => onAddWatchlist(symbol, stageLabel, chartTags)}
          style={{ fontSize: 11 }}
        >
          {adding ? "加入中…" : inWl ? "已在自选" : "加自选"}
        </button>
      ) : null}
    </span>
  );
}

export function BuyPipelinePage({
  theme,
  dim,
  muted,
  onGotoSettings,
  onGotoChart,
  onAddWatchlist,
  watchlistSyms,
  wlAddBusy,
}: BuyPipelinePageProps) {
  const [status, setStatus] = useState<PipelineStatus | null>(null);
  const [msg, setMsg] = useState("");
  const [msgOk, setMsgOk] = useState(false);
  const [loading, setLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [progress, setProgress] = useState({ phase: "", done: 0, total: 0, sym: "" });
  const [expanded, setExpanded] = useState<Record<string, boolean>>({
    "0": false,
    "1": false,
    "2": true,
    history: true,
  });
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const refreshRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const autoTriedRef = useRef(false);

  const border = theme === "dark" ? "#444" : "#ccc";

  const loadStatus = useCallback(async () => {
    setLoading(true);
    try {
      const r = await fetch("/api/pipeline/status");
      if (!r.ok) {
        setMsg(await r.text());
        setMsgOk(false);
        return;
      }
      const j = (await r.json()) as PipelineStatus;
      setStatus(j);
      return j;
    } catch (e) {
      setMsg(String(e));
      setMsgOk(false);
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  const pollTask = useCallback(
    (taskId: string) => {
      if (pollRef.current) clearInterval(pollRef.current);
      pollRef.current = setInterval(async () => {
        try {
          const r = await fetch(`/api/pipeline/run/status/${encodeURIComponent(taskId)}`);
          const j = await r.json();
          if (j.status === "running") {
            setProgress({
              phase: String(j.phase ?? "running"),
              done: Number(j.progress ?? 0),
              total: Number(j.total ?? 0),
              sym: String(j.currentSymbol ?? ""),
            });
          }
          if (j.status === "done") {
            if (pollRef.current) clearInterval(pollRef.current);
            pollRef.current = null;
            setRunning(false);
            setMsg("今日流水线已完成");
            setMsgOk(true);
            void loadStatus();
          }
          if (j.status === "error") {
            if (pollRef.current) clearInterval(pollRef.current);
            pollRef.current = null;
            setRunning(false);
            setMsg(String(j.error ?? "运行失败"));
            setMsgOk(false);
            void loadStatus();
          }
        } catch (e) {
          setMsg(String(e));
          setMsgOk(false);
        }
      }, 1200);
    },
    [loadStatus],
  );

  const startRun = useCallback(
    async (force = false) => {
      setMsg("");
      setMsgOk(false);
      setRunning(true);
      setProgress({ phase: "", done: 0, total: 0, sym: "" });
      try {
        const r = await fetch("/api/pipeline/run", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ force, async: true }),
        });
        const j = await r.json();
        if (!r.ok) {
          setRunning(false);
          setMsg(j.detail ?? (await r.text()));
          setMsgOk(false);
          return;
        }
        if (j.taskId) {
          pollTask(j.taskId);
        } else {
          setRunning(false);
          setMsg("流水线已完成");
          setMsgOk(true);
          void loadStatus();
        }
      } catch (e) {
        setRunning(false);
        setMsg(String(e));
        setMsgOk(false);
      }
    },
    [loadStatus, pollTask],
  );

  useEffect(() => {
    void loadStatus();
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
      if (refreshRef.current) clearInterval(refreshRef.current);
    };
  }, [loadStatus]);

  useEffect(() => {
    if (!running) {
      if (refreshRef.current) clearInterval(refreshRef.current);
      refreshRef.current = null;
      return;
    }
    refreshRef.current = setInterval(() => {
      void loadStatus();
    }, 5000);
    return () => {
      if (refreshRef.current) clearInterval(refreshRef.current);
    };
  }, [running, loadStatus]);

  useEffect(() => {
    if (!status || running || autoTriedRef.current) return;
    const filters = status.settings?.finvizFilters ?? {};
    if (!Object.keys(filters).length) return;
    if (!status.canStartNow) return;
    if (status.ranToday && !status.needsRerun) return;
    if (!status.settings?.autoStart) return;
    autoTriedRef.current = true;
    void startRun(status.needsRerun);
  }, [status, running, startRun]);

  const filterCount = Object.keys(status?.settings?.finvizFilters ?? {}).length;
  const canRun = Boolean(status?.canStartNow && filterCount > 0 && !running);
  const showConfirm =
    canRun && (!status?.ranToday || status?.needsRerun) && !status?.settings?.autoStart;

  const lastRun = status?.lastRun;
  const expectedTotal = lastRun?.summary?.expectedTotal ?? lastRun?.scanned_count;
  const completedScan = lastRun?.summary?.completedScan ?? lastRun?.scanned_count;
  const scanIncomplete =
    lastRun?.status === "error" ||
    (expectedTotal != null && completedScan != null && completedScan < expectedTotal);

  const progressLabel = (() => {
    if (!running) return "";
    const { phase, done, total, sym } = progress;
    if (phase === "finviz") {
      if (total > 0) return `正在抓取 Finviz… ${done}/${total} 页`;
      return sym || "正在连接 Finviz…";
    }
    if (phase === "quotes") {
      return total > 0 ? `价格过滤… ${done}/${total}` : "价格过滤…";
    }
    if (phase === "scan") {
      return `技术扫描… ${done}/${total || "?"}${sym ? ` · ${sym}` : ""}`;
    }
    return sym || "准备中…";
  })();

  const toggleSection = (key: string) => {
    setExpanded((p) => ({ ...p, [key]: !p[key] }));
  };

  const renderSymbolList = (rows: PipelineActiveRow[], stageLabel: string) => (
    <ul style={{ margin: 0, paddingLeft: 18, lineHeight: 1.9, fontSize: 13 }}>
      {rows.map((r) => {
        const sym = r.symbol.toUpperCase();
        return (
          <li key={r.symbol}>
            <strong>{sym}</strong>
            {r.meta?.p != null ? ` · P=${r.meta.p}` : ""}
            {r.meta?.chartTagsZh?.length ? (
              <span style={{ color: dim, fontSize: 11 }}> · {r.meta.chartTagsZh.join(" · ")}</span>
            ) : null}
            {r.meta?.midGreenDetachConsecutiveDays ? (
              <span style={{ color: dim }}> · 连续第 {r.meta.midGreenDetachConsecutiveDays} 天</span>
            ) : null}
            <span style={{ color: dim, fontSize: 11 }}> · 阶段自 {r.stage_since?.slice(0, 10) ?? "—"}</span>
            <SymbolActions
              symbol={sym}
              stageLabel={stageLabel}
              chartTags={r.meta?.chartTagsZh}
              inWl={Boolean(watchlistSyms?.has(sym))}
              adding={Boolean(wlAddBusy?.has(sym))}
              dim={dim}
              onGotoChart={onGotoChart}
              onAddWatchlist={onAddWatchlist}
            />
          </li>
        );
      })}
    </ul>
  );

  return (
    <div>
      <h2 style={{ fontSize: 16, marginBottom: 8 }}>自动买点流水线</h2>
      <p style={{ fontSize: 12, color: dim, lineHeight: 1.55, marginBottom: 12 }}>
        只读自动化：每日北京时间 <strong>{status?.startHourCn ?? 9}:00</strong> 后可运行。按 Finviz 池 +
        技术指标阶段推进；已在流水线中的股票粘性跟踪至 Alert 3 归档。
      </p>

      <div
        style={{
          marginBottom: 14,
          padding: 10,
          border: `1px solid ${border}`,
          borderRadius: 6,
          fontSize: 12,
          lineHeight: 1.65,
        }}
      >
        <div style={{ fontWeight: 600, marginBottom: 6 }}>阶段说明</div>
        {PIPELINE_STAGE_GUIDE.map((g) => (
          <div key={g.key} style={{ marginBottom: 8 }}>
            <div style={{ color: g.highlight ? (theme === "dark" ? "#7dcea0" : "#080") : undefined }}>
              <strong>{g.title}</strong>
              <span style={{ color: dim, fontWeight: 400 }}> — {g.short}</span>
            </div>
            <div style={{ color: dim, fontSize: 11 }}>{g.description}</div>
          </div>
        ))}
      </div>

      <div
        style={{
          padding: 10,
          marginBottom: 12,
          border: `1px solid ${border}`,
          borderRadius: 6,
          fontSize: 12,
          lineHeight: 1.6,
        }}
      >
        <div>
          今日（CN）：<strong>{status?.runDate ?? "—"}</strong>
          {status?.canStartNow ? (
            <span style={{ color: theme === "dark" ? "#7dcea0" : "#080" }}> · 可运行</span>
          ) : (
            <span style={{ color: dim }}> · 未到 {status?.startHourCn ?? 9}:00</span>
          )}
        </div>
        <div>
          Finviz 筛选项：{filterCount ? `${filterCount} 项已配置` : "未配置"}
          {onGotoSettings ? (
            <>
              {" "}
              <button type="button" onClick={onGotoSettings} style={{ fontSize: 11 }}>
                去设置
              </button>
            </>
          ) : null}
        </div>
        {lastRun?.finished_at ? (
          <div style={{ color: dim }}>
            上次：{lastRun.finished_at.slice(0, 19).replace("T", " ")} · 状态 {lastRun.status ?? "—"} · Finviz 池{" "}
            {lastRun.pool_count ?? "—"} 只 · 已扫 {completedScan ?? "—"}
            {expectedTotal != null ? ` / ${expectedTotal}` : ""} 只
            {lastRun.summary?.lastSymbol ? ` · 末位 ${lastRun.summary.lastSymbol}` : ""}
          </div>
        ) : null}
        {scanIncomplete ? (
          <p style={{ margin: "8px 0 0", color: "#c62828" }}>
            {lastRun?.status === "error"
              ? `上次扫描未完成：${lastRun.error ?? "未知错误"}`
              : `上次扫描可能未完成（${completedScan ?? "?"}/${expectedTotal ?? "?"}）。若列表只有 A/B 开头，请重新运行。`}
          </p>
        ) : null}
        {status?.needsRerun ? (
          <p style={{ margin: "8px 0 0", color: theme === "dark" ? "#f0b27a" : "#b45f06" }}>
            筛选条件已更新，建议重新运行今日流水线。
          </p>
        ) : null}
      </div>

      {showConfirm ? (
        <div style={{ marginBottom: 12, display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
          <button type="button" onClick={() => void startRun(status?.needsRerun)} disabled={!canRun}>
            {status?.needsRerun ? "用新条件重新运行" : "开始今日流水线"}
          </button>
          <span style={{ fontSize: 11, color: dim }}>Finviz 抓取 → 价格过滤 → 并行技术扫描（运行中列表每 5 秒刷新）</span>
        </div>
      ) : null}

      {status?.ranToday && !status?.needsRerun && !running && !scanIncomplete ? (
        <p style={{ fontSize: 12, color: dim, marginBottom: 12 }}>今日已完整运行。</p>
      ) : null}

      {running ? (
        <p style={{ fontSize: 12, color: dim, marginBottom: 12 }}>{progressLabel || "运行中…"}</p>
      ) : null}

      {msg ? (
        <p style={{ fontSize: 12, color: msgOk ? dim : "#c62828", marginBottom: 8 }}>{msg}</p>
      ) : null}
      {loading && !status ? <p style={{ fontSize: 12, color: dim }}>加载中…</p> : null}

      {PIPELINE_STAGE_GUIDE.filter((g) => g.key !== "history").map((g) => {
        const rows = status?.activeByStage?.[g.key] ?? [];
        const open = expanded[g.key] ?? false;
        return (
          <section key={g.key} style={{ marginBottom: 14 }}>
            <button
              type="button"
              onClick={() => toggleSection(g.key)}
              style={{
                display: "flex",
                alignItems: "center",
                gap: 8,
                width: "100%",
                textAlign: "left",
                padding: "6px 0",
                border: "none",
                background: "transparent",
                cursor: "pointer",
                fontSize: 14,
                fontWeight: 600,
                color: "inherit",
              }}
            >
              <span style={{ fontSize: 11, color: dim }}>{open ? "▼" : "▶"}</span>
              {g.title}
              <span style={{ fontWeight: 400, color: dim, fontSize: 11 }}>{rows.length} 只</span>
            </button>
            {open ? (
              rows.length === 0 ? (
                <p style={{ fontSize: 12, color: muted, margin: "0 0 0 18px" }}>暂无</p>
              ) : (
                renderSymbolList(rows, g.title)
              )
            ) : null}
          </section>
        );
      })}

      {(() => {
        const g = PIPELINE_STAGE_GUIDE.find((x) => x.key === "history")!;
        const rows = status?.history ?? [];
        const open = expanded.history ?? true;
        return (
          <section style={{ marginBottom: 16 }}>
            <button
              type="button"
              onClick={() => toggleSection("history")}
              style={{
                display: "flex",
                alignItems: "center",
                gap: 8,
                width: "100%",
                textAlign: "left",
                padding: "6px 0",
                border: "none",
                background: "transparent",
                cursor: "pointer",
                fontSize: 14,
                fontWeight: 600,
                color: theme === "dark" ? "#7dcea0" : "#080",
              }}
            >
              <span style={{ fontSize: 11, color: dim }}>{open ? "▼" : "▶"}</span>
              {g.title}（历史区）
              <span style={{ fontWeight: 400, color: dim, fontSize: 11 }}>{rows.length} 条</span>
            </button>
            {open ? (
              rows.length === 0 ? (
                <p style={{ fontSize: 12, color: muted, margin: "0 0 0 18px" }}>暂无</p>
              ) : (
                <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12, marginTop: 4 }}>
                  <thead>
                    <tr style={{ borderBottom: `1px solid ${border}` }}>
                      <th style={{ textAlign: "left", padding: "6px 8px" }}>代码</th>
                      <th style={{ textAlign: "left", padding: "6px 8px" }}>触发时间</th>
                      <th style={{ textAlign: "left", padding: "6px 8px" }}>P</th>
                      <th style={{ textAlign: "left", padding: "6px 8px" }}>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((h) => {
                      const sym = h.symbol.toUpperCase();
                      const tags = Array.isArray(h.meta?.chartTagsZh)
                        ? (h.meta?.chartTagsZh as string[])
                        : undefined;
                      return (
                        <tr key={h.id} style={{ borderBottom: `1px solid ${border}` }}>
                          <td style={{ padding: "6px 8px" }}>
                            <strong>{sym}</strong>
                          </td>
                          <td style={{ padding: "6px 8px", color: dim }}>
                            {h.triggered_at?.slice(0, 19).replace("T", " ") ?? "—"}
                          </td>
                          <td style={{ padding: "6px 8px" }}>
                            {typeof h.meta?.p === "number" ? h.meta.p : "—"}
                          </td>
                          <td style={{ padding: "6px 8px" }}>
                            <SymbolActions
                              symbol={sym}
                              stageLabel={g.title}
                              chartTags={tags}
                              inWl={Boolean(watchlistSyms?.has(sym))}
                              adding={Boolean(wlAddBusy?.has(sym))}
                              dim={dim}
                              onGotoChart={onGotoChart}
                              onAddWatchlist={onAddWatchlist}
                            />
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              )
            ) : null}
          </section>
        );
      })()}
    </div>
  );
}
