import { useEffect, useState } from "react";

import type { ChartEarningsSummary } from "../chart/ChartEarningsBanner";
import type { UiTheme } from "../scan/types";

export type EarningsSnippetProps = {
  symbol: string;
  theme: UiTheme;
  dim: string;
  trend?: string | null;
  juece?: number | null;
  compact?: boolean;
  /** 持仓顶栏已展示完整分析时，行内仅显示日期 */
  dateOnly?: boolean;
};

export function EarningsSnippet({ symbol, theme, dim, trend, juece, compact, dateOnly }: EarningsSnippetProps) {
  const [data, setData] = useState<ChartEarningsSummary | null>(null);

  useEffect(() => {
    const sym = symbol.trim().toUpperCase();
    if (!sym) return;
    const qs = new URLSearchParams();
    if (trend) qs.set("trend", trend);
    if (juece != null && !Number.isNaN(juece)) qs.set("juece", String(juece));
    const url = qs.toString() ? `/api/earnings/${encodeURIComponent(sym)}?${qs}` : `/api/earnings/${encodeURIComponent(sym)}`;
    let cancelled = false;
    void fetch(url)
      .then((r) => (r.ok ? r.json() : null))
      .then((j: ChartEarningsSummary | null) => {
        if (!cancelled) setData(j);
      })
      .catch(() => {
        if (!cancelled) setData(null);
      });
    return () => {
      cancelled = true;
    };
  }, [symbol, trend, juece]);

  if (!data?.nextEarningsDate) return null;

  const days = data.daysUntilNext;
  const full =
    !dateOnly &&
    Boolean(data.showFullAnalysis ?? data.analysisWithin14d ?? (days != null && days >= 0 && days <= 14));
  const border = theme === "dark" ? "1px solid #37474f" : "1px solid #cfd8dc";
  const bg = theme === "dark" ? "#1a2228" : "#f5f5f5";
  const epsBlock = data.earningsCalendarEpsZh || data.earningsAnalysisZh;

  return (
    <div
      style={{
        marginTop: compact ? 4 : 8,
        padding: compact ? "4px 6px" : "6px 8px",
        borderRadius: 4,
        border,
        background: bg,
        fontSize: compact ? 10 : 11,
        lineHeight: 1.45,
      }}
    >
      <div>
        <strong>财报</strong> {data.nextEarningsDate}
        {days != null && days >= 0 ? (
          <span style={{ color: dim, marginLeft: 6 }}>{days === 0 ? "今日/即将" : `${days}天后`}</span>
        ) : null}
      </div>
      {full && epsBlock ? (
        <div style={{ marginTop: 4, whiteSpace: "pre-wrap" }}>
          {epsBlock.split("\n").map((line) => (
            <div key={line} style={{ marginBottom: 2 }}>
              {line.startsWith("综合参考") ? <strong>{line}</strong> : line}
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
