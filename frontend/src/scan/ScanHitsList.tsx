import type { ScanHitFilter, ScanHitRow, ScanLastMeta, UiTheme } from "./types";
import { SimpleVirtualList } from "../SimpleVirtualList";
import {
  exportBtnStyle,
  formatChartTagsLabel,
  formatChartTagsTooltip,
  collectChartTagsFromHit,
  formatJueceValue,
  formatScanDecisionLabel,
  formatSellRefSignalsTooltip,
  scanDecisionColor,
  SCAN_HIT_FILTER_LABELS,
} from "./scanFormat";
import { fmtSupportSummary } from "../buyTierFormat";

export type ScanHitsListProps = {
  theme: UiTheme;
  dim: string;
  scanHits: ScanHitRow[];
  totalCount: number;
  hitFilter: ScanHitFilter;
  onHitFilterChange: (f: ScanHitFilter) => void;
  lastScanMeta: ScanLastMeta;
  onExport: () => void;
  watchlistSyms?: Set<string>;
  onAddToWatchlist?: (h: ScanHitRow) => void;
  onAddToTracker?: (h: ScanHitRow) => void;
  wlAddBusy?: Set<string>;
  trackerAddBusy?: Set<string>;
  trackerSyms?: Set<string>;
  buyPzBySym?: Record<string, { buyLo?: number; buyHi?: number; supportNoteZh?: string }>;
};

export function ScanHitsList({
  theme,
  dim,
  scanHits,
  totalCount,
  hitFilter,
  onHitFilterChange,
  lastScanMeta,
  onExport,
  watchlistSyms,
  onAddToWatchlist,
  onAddToTracker,
  wlAddBusy,
  trackerAddBusy,
  trackerSyms,
  buyPzBySym,
}: ScanHitsListProps) {
  const filters = Object.keys(SCAN_HIT_FILTER_LABELS) as ScanHitFilter[];
  return (
    <>
      <div
        style={{
          marginTop: 16,
          display: "flex",
          flexWrap: "wrap",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 8,
        }}
      >
        <p style={{ margin: 0, fontWeight: 600, fontSize: 14 }} id="scan-hits">
          扫描命中（虚拟列表，共 {totalCount} 条
          {hitFilter !== "all" ? `，筛选后 ${scanHits.length} 条` : ""}）
          {lastScanMeta && !lastScanMeta.running ? (
            <span style={{ fontWeight: 400, fontSize: 12, color: dim }}>
              {" "}
              · 本次：{lastScanMeta.mode === "green_to_red_sat" ? "专项（绿转红+饱和）" : "默认/Juece 穿越"} ·{" "}
              {lastScanMeta.poolLabel}
            </span>
          ) : null}
        </p>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
          {filters.map((f) => (
            <button
              key={f}
              type="button"
              onClick={() => onHitFilterChange(f)}
              style={{
                ...exportBtnStyle(theme),
                fontWeight: hitFilter === f ? 700 : 400,
                borderColor: hitFilter === f ? (theme === "dark" ? "#7dcea0" : "#2e7d32") : undefined,
              }}
            >
              {SCAN_HIT_FILTER_LABELS[f]}
            </button>
          ))}
          <button
            type="button"
            onClick={onExport}
            disabled={!totalCount}
            style={exportBtnStyle(theme)}
            title={totalCount ? `导出全部 ${totalCount} 条` : "暂无命中"}
          >
            导出 CSV
          </button>
        </div>
      </div>
      <p style={{ margin: "0 0 8px", fontSize: 11, color: dim, lineHeight: 1.45 }}>
        列说明：<strong>决策 / 摘要</strong> = 麟龙买卖点（Juece 穿越、三指标买/卖）；<strong>形态参考</strong> =
        结构 / 动能标签（可多标签并存，不影响三指标判定）；<strong>参考</strong> = 15
        类卖出形态加权（悬停可看明细，非三指标卖）。
      </p>
      <SimpleVirtualList
        items={scanHits}
        rowHeight={hitFilter === "triBuy" ? 54 : 32}
        height={360}
        variant={theme}
        getKey={(h) => h.key}
        emptyHint={
          hitFilter === "all"
            ? "运行扫描后，命中股将逐行显示在此"
            : `当前筛选「${SCAN_HIT_FILTER_LABELS[hitFilter]}」无命中`
        }
        renderRow={(h) => {
          const sym = h.symbol.toUpperCase();
          const inWl = watchlistSyms?.has(sym);
          const adding = wlAddBusy?.has(sym);
          const tracking = trackerAddBusy?.has(sym);
          const inTracker = trackerSyms?.has(sym);
          const decisionLabel = formatScanDecisionLabel(h.scanDecision);
          const decisionColor = scanDecisionColor(h.scanDecision, theme);
          const jueceHint =
            h.juece != null
              ? `Juece ${formatJueceValue(h.juece)}`
              : "";
          const crossHint =
            h.jueceCrossLabels.length > 0
              ? `Juece 穿越：${h.jueceCrossLabels.join("、")}`
              : h.greenToRedSatHit
                ? "绿转红 + 饱和度 hot"
                : h.triBuyHit
                  ? "三指标买：红柱 + sat热 + Juece上穿36/44"
                  : h.triSellHit
                    ? "三指标卖：绿柱/MB<0 + sat中性 + Juece下穿56/71"
                    : "";
          const rowTitle = [jueceHint, crossHint].filter(Boolean).join(" · ");
          const chartTagsZh = collectChartTagsFromHit(h);
          const chartTagsLabel = formatChartTagsLabel(chartTagsZh);
          const chartTagsTip = formatChartTagsTooltip(h);
          const sellRefTip = formatSellRefSignalsTooltip(h.sellRefSignals);
          const summaryTitle = [rowTitle, chartTagsTip, sellRefTip].filter(Boolean).join("\n");
          const pz = buyPzBySym?.[sym];
          const showSupport = hitFilter === "triBuy" && h.triBuyHit && pz;
          return (
            <div
              style={{
                display: "flex",
                flexDirection: "column",
                gap: 2,
                width: "100%",
                overflow: "hidden",
                boxSizing: "border-box",
              }}
            >
              <div
                style={{
                  display: "flex",
                  gap: 8,
                  width: "100%",
                  alignItems: "center",
                  minHeight: 24,
                }}
              >
                <span style={{ width: 72, fontWeight: 600, flexShrink: 0 }}>{h.symbol}</span>
                <span style={{ width: 52, flexShrink: 0 }}>P={h.p ?? "—"}</span>
                <span style={{ width: 58, flexShrink: 0 }}>J={formatJueceValue(h.juece)}</span>
                <span
                  style={{ width: 56, flexShrink: 0, fontSize: 11, color: dim }}
                  title={sellRefTip}
                >
                  参考 {h.urgency_score}
                </span>
                <span
                  style={{ width: 88, flexShrink: 0, fontWeight: 600, color: decisionColor, fontSize: 11 }}
                  title={rowTitle}
                >
                  {decisionLabel}
                </span>
                <span
                  style={{
                    width: 108,
                    flexShrink: 0,
                    fontSize: 11,
                    color: chartTagsZh.length
                      ? theme === "dark"
                        ? "#f0b27a"
                        : "#b45f06"
                      : dim,
                  }}
                  title={chartTagsTip}
                >
                  {chartTagsLabel}
                </span>
                <span
                  style={{
                    flex: 1,
                    minWidth: 0,
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    whiteSpace: "nowrap",
                  }}
                  title={summaryTitle}
                >
                  {h.signalSummary}
                </span>
                {h.sellRefSignals?.length ? (
                  <span
                    style={{
                      fontSize: 10,
                      color: dim,
                      flexShrink: 0,
                      padding: "0 4px",
                      borderRadius: 3,
                      border: theme === "dark" ? "1px solid #444" : "1px solid #ddd",
                    }}
                    title={sellRefTip}
                  >
                    15类
                  </span>
                ) : null}
                {onAddToTracker ? (
                  <button
                    type="button"
                    onClick={() => onAddToTracker(h)}
                    disabled={tracking || inTracker}
                    style={{
                      fontSize: 11,
                      padding: "2px 6px",
                      flexShrink: 0,
                      opacity: tracking || inTracker ? 0.75 : 1,
                      color: inTracker ? (theme === "dark" ? "#90caf9" : "#1565c0") : undefined,
                    }}
                    title={inTracker ? "已在信号追踪器" : "加入信号追踪器"}
                  >
                    {tracking ? "加入中…" : inTracker ? "已在追踪" : "加入追踪"}
                  </button>
                ) : null}
                {onAddToWatchlist ? (
                  <button
                    type="button"
                    onClick={() => onAddToWatchlist(h)}
                    disabled={inWl || adding}
                    style={{ fontSize: 11, padding: "2px 6px", flexShrink: 0, opacity: inWl ? 0.7 : 1 }}
                    title={inWl ? "已在自选" : "加入自选"}
                  >
                    {adding ? "…" : inWl ? "已自选" : "自选"}
                  </button>
                ) : null}
              </div>
              {showSupport ? (
                <div
                  style={{
                    fontSize: 10,
                    color: dim,
                    lineHeight: 1.35,
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    whiteSpace: "nowrap",
                    paddingLeft: 0,
                  }}
                  title={fmtSupportSummary(pz)}
                >
                  {fmtSupportSummary(pz)}
                </div>
              ) : null}
            </div>
          );
        }}
      />
    </>
  );
}
