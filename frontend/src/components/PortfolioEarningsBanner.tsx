import { useEffect, useMemo, useState } from "react";

import type { ChartEarningsSummary } from "../chart/ChartEarningsBanner";
import type { UiTheme } from "../scan/types";

export type PortfolioEarningsInput = {
  symbol: string;
  trend?: string | null;
  juece?: number | null;
};

type EarningsRow = ChartEarningsSummary & { symbol: string };

export type PortfolioEarningsBannerProps = {
  theme: UiTheme;
  dim: string;
  items: PortfolioEarningsInput[];
  onGotoChart: (symbol: string) => void;
};

function extractVerdictLine(data: EarningsRow): string | null {
  if (data.earningsVerdictZh?.trim()) return data.earningsVerdictZh.trim();
  const block = data.earningsCalendarEpsZh || data.earningsAnalysisZh;
  if (!block) return null;
  const line = block.split("\n").find((l) => l.startsWith("综合参考"));
  return line ? line.replace(/^综合参考：?/, "").trim() : null;
}

function historyOneLiner(data: EarningsRow): string | null {
  const block = data.earningsCalendarEpsZh || data.earningsAnalysisZh;
  if (!block) return null;
  const line = block.split("\n").find((l) => l.startsWith("历史表现"));
  return line ?? null;
}

export function PortfolioEarningsBanner({ theme, dim, items, onGotoChart }: PortfolioEarningsBannerProps) {
  const [rows, setRows] = useState<EarningsRow[]>([]);
  const [loading, setLoading] = useState(false);

  const fetchKey = useMemo(
    () =>
      items
        .map((it) => `${it.symbol}:${it.trend ?? ""}:${it.juece ?? ""}`)
        .sort()
        .join("|"),
    [items],
  );

  useEffect(() => {
    if (!items.length) {
      setRows([]);
      return;
    }
    let cancelled = false;
    setLoading(true);
    void Promise.all(
      items.map(async (it) => {
        const sym = it.symbol.trim().toUpperCase();
        if (!sym) return null;
        const qs = new URLSearchParams();
        if (it.trend) qs.set("trend", it.trend);
        if (it.juece != null && !Number.isNaN(it.juece)) qs.set("juece", String(it.juece));
        const url = qs.toString()
          ? `/api/earnings/${encodeURIComponent(sym)}?${qs}`
          : `/api/earnings/${encodeURIComponent(sym)}`;
        try {
          const r = await fetch(url);
          if (!r.ok) return null;
          const j = (await r.json()) as ChartEarningsSummary;
          const days = j.daysUntilNext;
          const within =
            j.showFullAnalysis ??
            j.analysisWithin14d ??
            (days != null && days >= 0 && days <= 14);
          if (!within || days == null || days < 0 || days > 14) return null;
          return { symbol: sym, ...j };
        } catch {
          return null;
        }
      }),
    ).then((results) => {
      if (cancelled) return;
      const ok = results.filter((x): x is EarningsRow => x != null);
      ok.sort((a, b) => {
        const da = a.daysUntilNext ?? 999;
        const db = b.daysUntilNext ?? 999;
        if (da !== db) return da - db;
        return a.symbol.localeCompare(b.symbol);
      });
      setRows(ok);
      setLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, [fetchKey, items]);

  if (loading && !rows.length) {
    return (
      <div
        style={{
          marginBottom: 14,
          padding: 12,
          borderRadius: 6,
          border: theme === "dark" ? "1px solid #37474f" : "1px solid #b0bec5",
          background: theme === "dark" ? "#1a2228" : "#eceff1",
          fontSize: 12,
          color: dim,
        }}
      >
        财报提醒加载中…
      </div>
    );
  }

  if (!rows.length) return null;

  const border = theme === "dark" ? "1px solid #37474f" : "1px solid #90a4ae";
  const bg = theme === "dark" ? "#1a2228" : "#eceff1";

  return (
    <div
      style={{
        marginBottom: 14,
        padding: 12,
        borderRadius: 6,
        border,
        background: bg,
        fontSize: 12,
        lineHeight: 1.55,
      }}
    >
      <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 8, color: theme === "dark" ? "#b0bec5" : "#37474f" }}>
        财报提醒（{rows.length} 只持仓 · 14 天内）
      </div>
      <p style={{ margin: "0 0 10px", fontSize: 11, color: dim }}>
        以下为规则引擎统计参考，与麟龙三指标买卖信号独立，不构成买卖建议。
      </p>
      <ul style={{ margin: 0, paddingLeft: 18, listStyle: "disc" }}>
        {rows.map((row) => {
          const days = row.daysUntilNext;
          const hist = historyOneLiner(row);
          const verdict = extractVerdictLine(row);
          return (
            <li key={row.symbol} style={{ marginBottom: 10 }}>
              <strong>{row.symbol}</strong>
              <span style={{ color: dim, marginLeft: 8 }}>
                {row.nextEarningsDate}
                {days != null ? (days === 0 ? " · 今日/即将" : ` · ${days}天后`) : ""}
              </span>
              {hist ? <div style={{ color: dim, fontSize: 11, marginTop: 2 }}>{hist}</div> : null}
              {verdict ? (
                <div style={{ marginTop: 2 }}>
                  <strong>综合参考：</strong>
                  {verdict}
                </div>
              ) : null}
              <button
                type="button"
                onClick={() => onGotoChart(row.symbol)}
                style={{ marginTop: 4, fontSize: 11, padding: "2px 8px" }}
              >
                K线
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
