import type { UiTheme } from "../scan/types";
import { ValueNoteBlock } from "../ValueNoteBlock";

export type ChartEarningsSummary = {
  summaryZh?: string;
  nextEarningsDate?: string | null;
  daysUntilNext?: number | null;
  upcoming?: Array<{
    date?: string;
    type?: string;
    labelZh?: string;
    epsEstimate?: number;
    reportedEps?: number;
    surprisePct?: number;
  }>;
  recentPast?: Array<{
    date?: string;
    reportedEps?: number;
    surprisePct?: number;
  }>;
  fromCache?: boolean;
  noteZh?: string;
  error?: string;
  earningsCalendarEpsZh?: string | null;
  earningsAnalysisZh?: string | null;
  earningsVerdictZh?: string | null;
  showFullAnalysis?: boolean;
  analysisWithin14d?: boolean;
};

export type ChartEarningsBannerProps = {
  theme: UiTheme;
  dim: string;
  loading: boolean;
  symbol: string;
  data: ChartEarningsSummary | null;
  httpError?: string;
  valueNoteZh?: string | null;
  zoneSummaryZh?: string | null;
  pe?: number | null;
  pb?: number | null;
};

function fmtEps(x: number | undefined): string {
  if (x == null || Number.isNaN(x)) return "";
  return x.toFixed(2);
}

export function ChartEarningsBanner({
  theme,
  dim,
  loading,
  symbol,
  data,
  httpError,
  valueNoteZh,
  zoneSummaryZh,
  pe,
  pb,
}: ChartEarningsBannerProps) {
  if (!symbol.trim()) return null;

  const border = theme === "dark" ? "1px solid #37474f" : "1px solid #b0bec5";
  const bg = theme === "dark" ? "#1a2228" : "#eceff1";
  const titleColor = theme === "dark" ? "#b0bec5" : "#455a64";
  const hasValueNote = Boolean(valueNoteZh?.trim());
  const hasZone = Boolean(zoneSummaryZh?.trim());
  const hasPePb = pe != null || pb != null;
  const pePbLine = [
    pe != null && !Number.isNaN(pe) ? `PE ${pe.toFixed(1)}` : null,
    pb != null && !Number.isNaN(pb) ? `PB ${pb.toFixed(2)}` : null,
  ]
    .filter(Boolean)
    .join(" · ");
  const epsCalendar = data?.earningsCalendarEpsZh || data?.earningsAnalysisZh;

  if (loading) {
    return (
      <div
        style={{
          marginBottom: 10,
          padding: "8px 12px",
          borderRadius: 6,
          border,
          background: bg,
          fontSize: 12,
          color: dim,
        }}
      >
        财报日历加载中…
      </div>
    );
  }

  if (httpError) {
    return (
      <div
        style={{
          marginBottom: 10,
          padding: "8px 12px",
          borderRadius: 6,
          border: theme === "dark" ? "1px solid #5d4037" : "1px solid #ffccbc",
          background: theme === "dark" ? "#1a1410" : "#fff8f0",
          fontSize: 12,
          color: "#a50",
        }}
      >
        财报请求失败：{httpError}
        {hasZone || hasValueNote || hasPePb ? (
          <div style={{ marginTop: 8, color: dim }}>
            {hasPePb ? (
              <div style={{ marginBottom: 4, fontWeight: 600, color: titleColor }}>当前估值：{pePbLine}</div>
            ) : null}
            {hasZone ? <span style={{ display: "block", marginBottom: 4 }}>{zoneSummaryZh}</span> : null}
            {hasValueNote ? <ValueNoteBlock text={valueNoteZh!} theme={theme} dim={dim} /> : null}
          </div>
        ) : null}
      </div>
    );
  }

  if (!data && !hasZone && !hasValueNote && !hasPePb) return null;

  const next = data?.nextEarningsDate;
  const days = data?.daysUntilNext;
  const upcoming = data?.upcoming ?? [];
  const past = data?.recentPast ?? [];

  return (
    <div
      style={{
        marginBottom: 10,
        padding: "10px 12px",
        borderRadius: 6,
        border,
        background: bg,
        fontSize: 12,
        lineHeight: 1.55,
      }}
    >
      <div style={{ fontWeight: 700, fontSize: 13, marginBottom: 6, color: titleColor }}>
        财报日历
        {data?.fromCache ? (
          <span style={{ marginLeft: 8, fontWeight: 400, fontSize: 11, color: dim }}>（缓存）</span>
        ) : null}
      </div>
      {data?.error ? (
        <p style={{ margin: 0, color: "crimson" }}>{data.error}</p>
      ) : next ? (
        <p style={{ margin: "0 0 6px" }}>
          <strong>下次财报：</strong>
          <code>{next}</code>
          {days != null ? (
            <span style={{ marginLeft: 8, color: dim }}>
              {days === 0 ? "今日或即将公布" : days > 0 ? `约 ${days} 天后` : "已过"}
            </span>
          ) : null}
          {upcoming[0]?.epsEstimate != null ? (
            <span style={{ marginLeft: 8 }}>EPS 预期 {fmtEps(upcoming[0].epsEstimate)}</span>
          ) : null}
        </p>
      ) : (
        <p style={{ margin: "0 0 6px", color: dim }}>{data?.summaryZh ?? "Yahoo 未返回下次财报日期"}</p>
      )}
      {epsCalendar ? (
        <div
          style={{
            marginTop: 6,
            padding: "8px 10px",
            borderRadius: 4,
            background: theme === "dark" ? "#1a2830" : "#e8f5e9",
            border: theme === "dark" ? "1px solid #2e4d32" : "1px solid #c8e6c9",
            fontSize: 12,
            lineHeight: 1.6,
            whiteSpace: "pre-wrap",
          }}
        >
          {epsCalendar.split("\n").map((line) => (
            <p key={line} style={{ margin: line.startsWith("综合参考") ? "8px 0 0" : "0 0 4px" }}>
              {line.startsWith("综合参考") ? <strong>{line}</strong> : line}
            </p>
          ))}
          <p style={{ margin: "8px 0 0", fontSize: 10, color: dim }}>
            以上为规则引擎统计参考，不构成买卖建议；与三指标买卖信号独立。
            「高于预期」指实际 EPS 超过分析师一致预期（surprise%&gt;0）；负数为低于预期。
            {data?.analysisWithin14d
              ? "（仅对财报日前 14 天有效）"
              : "（技术面与综合参考标注「仅在财报日前14天内有效」时，表示超出窗口期仅供参考）"}
          </p>
        </div>
      ) : null}
      {past.length > 0 ? (
        <p style={{ margin: epsCalendar ? "8px 0 0" : 0, color: dim }}>
          <strong style={{ color: titleColor }}>近期披露：</strong>
          {past
            .slice(0, 4)
            .map((e) => {
              const bits = [e.date ?? ""];
              if (e.reportedEps != null) bits.push(`EPS ${fmtEps(e.reportedEps)}`);
              if (e.surprisePct != null) {
                const sp = e.surprisePct;
                bits.push(sp >= 0 ? `高于预期 +${sp.toFixed(1)}%` : `低于预期 ${sp.toFixed(1)}%`);
              }
              return bits.filter(Boolean).join(" ");
            })
            .join(" · ")}
        </p>
      ) : null}
      {data?.noteZh ? (
        <p style={{ margin: "6px 0 0", fontSize: 11, color: dim }}>{data.noteZh}</p>
      ) : null}
      {hasZone ? (
        <p style={{ margin: "8px 0 0", fontSize: 11, color: dim, lineHeight: 1.5 }}>{zoneSummaryZh}</p>
      ) : null}
      {hasPePb && !hasValueNote ? (
        <p style={{ margin: "8px 0 0", fontSize: 12, color: titleColor }}>
          当前估值：<strong>{pePbLine}</strong>
        </p>
      ) : null}
      {hasValueNote ? (
        <div style={{ marginTop: 6 }}>
          <div style={{ fontWeight: 600, fontSize: 11, color: titleColor, marginBottom: 2 }}>价值参考（PE/PB 仓位）</div>
          <ValueNoteBlock text={valueNoteZh!} theme={theme} dim={dim} />
          <p style={{ margin: "4px 0 0", fontSize: 10, color: dim }}>
            5 年中位数来自 Yahoo 季报；科技/通信/医疗忽略 PB，亏损股忽略 PE。综合仓位取较低值，仅作仓位参考。
          </p>
        </div>
      ) : null}
      <p style={{ margin: "6px 0 0", fontSize: 11, color: dim }}>
        数据来源 Yahoo Finance；仅供日程参考，以交易所/公司公告为准。
      </p>
    </div>
  );
}
