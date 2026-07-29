type BarItem = { label: string; value: number | null };

type PerformanceChartsProps = {
  theme: "light" | "dark";
  winRateBars: BarItem[];
  monthlyTrend: Array<{ month: string; winRate: number | null }>;
  title?: string;
};

export function PerformanceCharts({ theme, winRateBars, monthlyTrend, title }: PerformanceChartsProps) {
  const border = theme === "dark" ? "#444" : "#ddd";
  const bg = theme === "dark" ? "#1a1a1a" : "#fafafa";
  const maxBar = Math.max(100, ...winRateBars.map((b) => b.value ?? 0), 1);

  return (
    <div style={{ marginTop: 16 }}>
      {title ? <div style={{ fontWeight: 600, marginBottom: 8, fontSize: 13 }}>{title}</div> : null}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
        <div style={{ padding: 10, border: `1px solid ${border}`, borderRadius: 6, background: bg }}>
          <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 8 }}>各周期胜率</div>
          <div style={{ display: "flex", alignItems: "flex-end", gap: 8, height: 120 }}>
            {winRateBars.map((b) => (
              <div key={b.label} style={{ flex: 1, textAlign: "center" }}>
                <div
                  style={{
                    height: `${((b.value ?? 0) / maxBar) * 100}%`,
                    minHeight: 4,
                    background: theme === "dark" ? "#66bb6a" : "#2e7d32",
                    borderRadius: 2,
                  }}
                  title={b.value != null ? `${b.value}%` : "—"}
                />
                <div style={{ fontSize: 10, marginTop: 4 }}>{b.label}</div>
                <div style={{ fontSize: 10, opacity: 0.8 }}>{b.value != null ? `${b.value}%` : "—"}</div>
              </div>
            ))}
          </div>
        </div>
        <div style={{ padding: 10, border: `1px solid ${border}`, borderRadius: 6, background: bg }}>
          <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 8 }}>月度胜率趋势</div>
          <div style={{ fontSize: 11, maxHeight: 140, overflowY: "auto" }}>
            {monthlyTrend.length === 0 ? (
              <span style={{ opacity: 0.7 }}>暂无数据</span>
            ) : (
              monthlyTrend.map((m) => (
                <div key={m.month} style={{ display: "flex", justifyContent: "space-between", padding: "2px 0" }}>
                  <span>{m.month}</span>
                  <span>{m.winRate != null ? `${m.winRate}%` : "—"}</span>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
