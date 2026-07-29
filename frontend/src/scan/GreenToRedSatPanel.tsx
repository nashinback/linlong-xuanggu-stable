import {
  detachStreakHighlightLiStyle,
  detachStreakHighlightTextStyle,
  exportBtnStyle,
  isDetachStreakHighlighted,
} from "./scanFormat";
import type { GrsPartialRow, ScanHitRow, ScanLastMeta, UiTheme } from "./types";

export type GreenToRedSatPanelProps = {
  theme: UiTheme;
  dim: string;
  muted: string;
  running: boolean;
  batchProgress: { current: number; total: number } | null;
  scanBatchSize: number;
  onScanBatchSizeChange: (n: number) => void;
  csvPoolCount: number;
  onRunCsvSingle: () => void;
  onRunCsvBatched: () => void;
  onRunCsvBatchedStrict?: () => void;
  greenSatUniverse: string;
  onGreenSatUniverseChange: (v: string) => void;
  onRunUniverseBatched: () => void;
  greenToRedSatHits: ScanHitRow[];
  grsPartialRows: GrsPartialRow[];
  grsGreenToRedList: GrsPartialRow[];
  grsSatHotList: GrsPartialRow[];
  grsSatAppearedList: GrsPartialRow[];
  lastScanMeta: ScanLastMeta;
  interval?: "1d" | "1wk";
  onExportHits: () => void;
  onExportPartial: () => void;
  onGotoChart: (symbol: string) => void;
  onAddToWatchlist?: (symbol: string) => void;
  wlAddBusy?: Set<string>;
  watchlistSyms?: Set<string>;
  midGreenDetachHits?: ScanHitRow[];
  onRunMidGreenDetachCsvSingle?: () => void;
  onRunMidGreenDetachCsvBatched?: () => void;
  onRunMidGreenDetachUniverseBatched?: () => void;
  onExportMidGreenDetachHits?: () => void;
  onAddMidGreenDetachToWatchlist?: (symbol: string) => void;
  midRedDetachHits?: ScanHitRow[];
  onRunMidRedDetachCsvSingle?: () => void;
  onRunMidRedDetachCsvBatched?: () => void;
  onRunMidRedDetachUniverseBatched?: () => void;
  onExportMidRedDetachHits?: () => void;
  onAddMidRedDetachToWatchlist?: (symbol: string) => void;
  onAddMidRedDetachToPortfolio?: (symbol: string) => void;
  pfAddBusy?: Set<string>;
};

export function GreenToRedSatPanel(props: GreenToRedSatPanelProps) {
  const {
    theme,
    dim,
    muted,
    running,
    batchProgress,
    scanBatchSize,
    onScanBatchSizeChange,
    csvPoolCount,
    onRunCsvSingle,
    onRunCsvBatched,
    onRunCsvBatchedStrict,
    greenSatUniverse,
    onGreenSatUniverseChange,
    onRunUniverseBatched,
    greenToRedSatHits,
    grsPartialRows,
    grsGreenToRedList,
    grsSatHotList,
    grsSatAppearedList,
    lastScanMeta,
    interval = "1d",
    onExportHits,
    onExportPartial,
    onGotoChart,
    onAddToWatchlist,
    wlAddBusy,
    watchlistSyms,
    midGreenDetachHits = [],
    onRunMidGreenDetachCsvSingle,
    onRunMidGreenDetachCsvBatched,
    onRunMidGreenDetachUniverseBatched,
    onExportMidGreenDetachHits,
    onAddMidGreenDetachToWatchlist,
    midRedDetachHits = [],
    onRunMidRedDetachCsvSingle,
    onRunMidRedDetachCsvBatched,
    onRunMidRedDetachUniverseBatched,
    onExportMidRedDetachHits,
    onAddMidRedDetachToWatchlist,
    onAddMidRedDetachToPortfolio,
    pfAddBusy,
  } = props;

  const ivLabel = interval === "1wk" ? "周线" : "日线";
  const sectionStyle = {
    marginBottom: 16,
    padding: 12,
    border: theme === "dark" ? "1px solid #1565c0" : "1px solid #90caf9",
    borderRadius: 6,
    background: theme === "dark" ? "#0d1a2a" : "#e3f2fd",
  } as const;

  return (
    <div style={{ marginBottom: 16 }}>
      <div style={sectionStyle}>
        <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 6, color: theme === "dark" ? "#90caf9" : "#0d47a1" }}>
          {ivLabel}专项扫描 ·「绿转红 + 饱和度」
        </div>
        <p style={{ fontSize: 12, color: dim, marginBottom: 10, lineHeight: 1.55 }}>
          按<strong>{ivLabel}</strong>末根 K 线：中期方向 <strong>绿→红</strong>（DIFF 由 ≤0 转为 &gt;0）<strong>且</strong>饱和度
          <strong> hot</strong>（sat=1）。下方<strong>分解列表</strong>分别列出「绿转红」「sat 热」「sat 刚出现 1」。
          <strong>「命中」</strong>须同时满足绿转红 + sat 热；分解里「仅绿转红」不算专项命中（例如只有 DIFF 翻正但 sat 未热）。
        </p>
        <div style={{ fontSize: 12, color: dim, marginBottom: 10 }}>
          <strong>CSV 股票池</strong>（{csvPoolCount} 只；请先在上方导入 CSV）
        </div>
        <button type="button" onClick={(e) => { e.preventDefault(); onRunCsvSingle(); }} disabled={running || csvPoolCount === 0}>
          {running && !batchProgress ? "扫描中…" : "单批扫描（本批最多一批）"}
        </button>
        <button type="button" onClick={(e) => { e.preventDefault(); onRunCsvBatched(); }} disabled={running || csvPoolCount === 0} style={{ marginLeft: 8 }}>
          {batchProgress ? `分批扫完中 ${batchProgress.current}/${batchProgress.total}…` : "分批扫完 CSV 池"}
        </button>
        <button
          type="button"
          onClick={(e) => {
            e.preventDefault();
            onRunCsvBatchedStrict?.();
          }}
          disabled={running || csvPoolCount === 0 || !onRunCsvBatchedStrict}
          style={{ marginLeft: 8 }}
          title="要求饱和度 sat 必须由 0→1（极严，命中更少）"
        >
          分批扫完（严格 sat 0→1）
        </button>
        <span style={{ marginLeft: 10, fontSize: 12, color: dim }}>
          每批
          <input
            type="number"
            min={1}
            max={200}
            value={scanBatchSize}
            onChange={(e) => onScanBatchSizeChange(Math.min(200, Math.max(1, Number(e.target.value) || 50)))}
            style={{ width: 52, margin: "0 4px" }}
            disabled={running}
          />
          只（1–200）
        </span>
        <div style={{ marginTop: 14, fontSize: 12, color: dim }}>
          <strong>内置股票池</strong>
        </div>
        <div style={{ marginTop: 8, display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
          <label style={{ fontSize: 12, color: dim }}>
            股票池
            <select value={greenSatUniverse} onChange={(e) => onGreenSatUniverseChange(e.target.value)} disabled={running} style={{ marginLeft: 6, fontSize: 12 }}>
              <option value="ALL_US">ALL_US</option>
              <option value="SP500">SP500</option>
              <option value="NASDAQ100">NASDAQ100</option>
              <option value="RUSSELL2000">RUSSELL2000</option>
            </select>
          </label>
          <button type="button" onClick={(e) => { e.preventDefault(); onRunUniverseBatched(); }} disabled={running}>
            {batchProgress ? `全市场分批扫 ${batchProgress.current}/${batchProgress.total}…` : "分批扫完全市场（绿转红+饱和）"}
          </button>
        </div>
        <div style={{ marginTop: 12, padding: "10px 12px", borderRadius: 6, background: theme === "dark" ? "#0a1520" : "#fff", border: theme === "dark" ? "1px solid #2a5080" : "1px solid #bbdefb" }}>
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: 8, marginBottom: 6 }}>
            <div style={{ fontWeight: 600, fontSize: 13, color: theme === "dark" ? "#90caf9" : "#1565c0" }}>
              绿转红+饱和 结果
              {lastScanMeta?.mode === "green_to_red_sat"
                ? lastScanMeta.running ? "（扫描中…）" : `（共 ${greenToRedSatHits.length} 只命中）`
                : greenToRedSatHits.length > 0 ? `（共 ${greenToRedSatHits.length} 只命中）` : "（尚未运行）"}
            </div>
            <button type="button" onClick={onExportHits} disabled={!greenToRedSatHits.length} style={exportBtnStyle(theme)}>导出 CSV</button>
          </div>
          {lastScanMeta?.mode === "green_to_red_sat" && lastScanMeta.poolLabel ? (
            <p style={{ fontSize: 11, color: dim, margin: "0 0 8px" }}>股票池：{lastScanMeta.poolLabel}{lastScanMeta.symbolCount != null ? ` · 已扫 ${lastScanMeta.symbolCount} 只` : ""}</p>
          ) : null}
          {greenToRedSatHits.length > 0 ? (
            <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13, lineHeight: 1.85 }}>
              {greenToRedSatHits.map((h) => (
                <li key={h.key}>
                  <strong>{h.symbol}</strong>
                  <span style={{ color: dim, fontSize: 12 }}> · P={h.p ?? "—"}</span>{" "}
                  <button type="button" onClick={() => onGotoChart(h.symbol)} style={{ marginLeft: 6, fontSize: 11, padding: "1px 6px" }}>看 K 线</button>
                  {onAddToWatchlist ? (
                    <button
                      type="button"
                      onClick={() => onAddToWatchlist(h.symbol)}
                      disabled={wlAddBusy?.has(h.symbol) || watchlistSyms?.has(h.symbol)}
                      style={{ marginLeft: 6, fontSize: 11, padding: "1px 6px" }}
                      title="加入自选并标记「专项扫描」"
                    >
                      {watchlistSyms?.has(h.symbol) ? "已在自选" : wlAddBusy?.has(h.symbol) ? "添加中…" : "加入自选"}
                    </button>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : null}
          {(grsPartialRows.length > 0 || (lastScanMeta?.mode === "green_to_red_sat" && !lastScanMeta.running)) && (
            <div style={{ marginTop: 12, paddingTop: 10, borderTop: theme === "dark" ? "1px solid #2a5080" : "1px solid #bbdefb" }}>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 8, marginBottom: 8 }}>
                <div style={{ fontWeight: 600, fontSize: 12 }}>专项分解（末根单项条件）{grsPartialRows.length ? ` · ${grsPartialRows.length} 只` : ""}</div>
                <button type="button" onClick={onExportPartial} disabled={!grsPartialRows.length} style={exportBtnStyle(theme)}>导出分解 CSV</button>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 10, fontSize: 12 }}>
                {[
                  { title: `绿转红（${grsGreenToRedList.length}）`, rows: grsGreenToRedList },
                  { title: `sat 热（${grsSatHotList.length}）`, rows: grsSatHotList },
                  { title: `sat 刚出现 1（${grsSatAppearedList.length}）`, rows: grsSatAppearedList },
                ].map((col) => (
                  <div key={col.title} style={{ padding: "8px 10px", borderRadius: 4, background: theme === "dark" ? "#0a1520" : "#f5f9ff", maxHeight: 220, overflowY: "auto" }}>
                    <div style={{ fontWeight: 600, marginBottom: 6 }}>{col.title}</div>
                    {col.rows.length === 0 ? <span style={{ color: muted }}>—</span> : (
                      <ul style={{ margin: 0, paddingLeft: 16, lineHeight: 1.7 }}>
                        {col.rows.map((r) => (
                          <li key={r.symbol}>
                            <strong>{r.symbol}</strong>
                            <button type="button" onClick={() => onGotoChart(r.symbol)} style={{ marginLeft: 4, fontSize: 10 }}>K线</button>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      <div
        style={{
          ...sectionStyle,
          border: theme === "dark" ? "1px solid #2e7d32" : "1px solid #a5d6a7",
          background: theme === "dark" ? "#0d1f14" : "#e8f5e9",
        }}
      >
        <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 6, color: theme === "dark" ? "#a5d6a7" : "#1b5e20" }}>
          {ivLabel}专项扫描 ·「绿区脱离下轨」
        </div>
        <p style={{ fontSize: 12, color: dim, marginBottom: 10, lineHeight: 1.55 }}>
          绿柱（DIFF&lt;0）下行时往往贴近 LOWER（MB−1.96×stdev）；末根 DIFF 开始回升、与下轨间距拉大，常对应阶段低点参考。连续第 3 天及以上会标亮 ★。
        </p>
        <button
          type="button"
          onClick={(e) => { e.preventDefault(); onRunMidGreenDetachCsvSingle?.(); }}
          disabled={running || csvPoolCount === 0 || !onRunMidGreenDetachCsvSingle}
        >
          {running && !batchProgress ? "扫描中…" : "单批扫描 CSV 池"}
        </button>
        <button
          type="button"
          onClick={(e) => { e.preventDefault(); onRunMidGreenDetachCsvBatched?.(); }}
          disabled={running || csvPoolCount === 0 || !onRunMidGreenDetachCsvBatched}
          style={{ marginLeft: 8 }}
        >
          {batchProgress ? `分批扫完中 ${batchProgress.current}/${batchProgress.total}…` : "分批扫完 CSV 池"}
        </button>
        <div style={{ marginTop: 10, display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
          <label style={{ fontSize: 12, color: dim }}>
            股票池
            <select value={greenSatUniverse} onChange={(e) => onGreenSatUniverseChange(e.target.value)} disabled={running} style={{ marginLeft: 6, fontSize: 12 }}>
              <option value="ALL_US">ALL_US</option>
              <option value="SP500">SP500</option>
              <option value="NASDAQ100">NASDAQ100</option>
              <option value="RUSSELL2000">RUSSELL2000</option>
            </select>
          </label>
          <button
            type="button"
            onClick={(e) => { e.preventDefault(); onRunMidGreenDetachUniverseBatched?.(); }}
            disabled={running || !onRunMidGreenDetachUniverseBatched}
          >
            {batchProgress ? `全市场分批扫 ${batchProgress.current}/${batchProgress.total}…` : "分批扫完全市场（绿区脱离下轨）"}
          </button>
        </div>
        <div style={{ marginTop: 12, padding: "10px 12px", borderRadius: 6, background: theme === "dark" ? "#0a1520" : "#fff", border: theme === "dark" ? "1px solid #2e5a3a" : "1px solid #c8e6c9" }}>
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: 8, marginBottom: 6 }}>
            <div style={{ fontWeight: 600, fontSize: 13, color: theme === "dark" ? "#a5d6a7" : "#2e7d32" }}>
              绿区脱离下轨 结果
              {lastScanMeta?.mode === "mid_green_detach"
                ? lastScanMeta.running ? "（扫描中…）" : `（共 ${midGreenDetachHits.length} 只命中）`
                : midGreenDetachHits.length > 0 ? `（共 ${midGreenDetachHits.length} 只命中）` : "（尚未运行）"}
            </div>
            <button type="button" onClick={() => onExportMidGreenDetachHits?.()} disabled={!midGreenDetachHits.length} style={exportBtnStyle(theme)}>导出 CSV</button>
          </div>
          {lastScanMeta?.mode === "mid_green_detach" && lastScanMeta.poolLabel ? (
            <p style={{ fontSize: 11, color: dim, margin: "0 0 8px" }}>股票池：{lastScanMeta.poolLabel}{lastScanMeta.symbolCount != null ? ` · 已扫 ${lastScanMeta.symbolCount} 只` : ""}</p>
          ) : null}
          {midGreenDetachHits.length > 0 ? (
            <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13, lineHeight: 1.85 }}>
              {midGreenDetachHits.map((h) => (
                <li
                  key={h.key}
                  style={detachStreakHighlightLiStyle(theme, "green", h.midGreenDetachConsecutiveDays)}
                >
                  <strong
                    style={
                      isDetachStreakHighlighted(h.midGreenDetachConsecutiveDays)
                        ? { color: theme === "dark" ? "#c8e6c9" : "#1b5e20" }
                        : undefined
                    }
                  >
                    {h.symbol}
                  </strong>
                  <span style={{ color: dim, fontSize: 12 }}>
                    {" "}
                    · DIFF={h.diff ?? "—"}
                    {(h.midGreenDetachConsecutiveDays ?? 0) > 0 ? (
                      <span style={detachStreakHighlightTextStyle(theme, "green", h.midGreenDetachConsecutiveDays)}>
                        {` · 连续第 ${h.midGreenDetachConsecutiveDays} 天`}
                        {isDetachStreakHighlighted(h.midGreenDetachConsecutiveDays) ? " ★" : ""}
                      </span>
                    ) : null}
                  </span>{" "}
                  <button type="button" onClick={() => onGotoChart(h.symbol)} style={{ marginLeft: 6, fontSize: 11, padding: "1px 6px" }}>看 K 线</button>
                  {onAddMidGreenDetachToWatchlist ? (
                    <button
                      type="button"
                      onClick={() => onAddMidGreenDetachToWatchlist(h.symbol)}
                      disabled={wlAddBusy?.has(h.symbol) || watchlistSyms?.has(h.symbol)}
                      style={{ marginLeft: 6, fontSize: 11, padding: "1px 6px" }}
                    >
                      {watchlistSyms?.has(h.symbol) ? "已在自选" : wlAddBusy?.has(h.symbol) ? "添加中…" : "加入自选"}
                    </button>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            <p style={{ fontSize: 12, color: muted, margin: 0 }}>运行扫描后，处于「绿区刚脱离下轨」形态的股票会列在这里。</p>
          )}
        </div>
      </div>

      <div
        style={{
          marginTop: 16,
          padding: 12,
          borderRadius: 6,
          border: theme === "dark" ? "1px solid #8e3a5a" : "1px solid #f8bbd0",
          background: theme === "dark" ? "#1a1018" : "#fce4ec",
        }}
      >
        <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 6, color: theme === "dark" ? "#f48fb1" : "#880e4f" }}>
          {ivLabel}专项扫描 ·「红区脱离上轨」
        </div>
        <p style={{ fontSize: 12, color: dim, marginBottom: 10, lineHeight: 1.55 }}>
          与绿区对称：红柱贴上轨后回落、间距明显拉大（贴轨 6 根 + 1.35 脱离）。连续第 3 天及以上会标亮 ★。
        </p>
        <button
          type="button"
          onClick={(e) => { e.preventDefault(); onRunMidRedDetachCsvSingle?.(); }}
          disabled={running || csvPoolCount === 0 || !onRunMidRedDetachCsvSingle}
        >
          {running && !batchProgress ? "扫描中…" : "单批扫描 CSV 池"}
        </button>
        <button
          type="button"
          onClick={(e) => { e.preventDefault(); onRunMidRedDetachCsvBatched?.(); }}
          disabled={running || csvPoolCount === 0 || !onRunMidRedDetachCsvBatched}
          style={{ marginLeft: 8 }}
        >
          {batchProgress ? `分批扫完中 ${batchProgress.current}/${batchProgress.total}…` : "分批扫完 CSV 池"}
        </button>
        <div style={{ marginTop: 10, display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
          <label style={{ fontSize: 12, color: dim }}>
            股票池
            <select value={greenSatUniverse} onChange={(e) => onGreenSatUniverseChange(e.target.value)} disabled={running} style={{ marginLeft: 6, fontSize: 12 }}>
              <option value="ALL_US">ALL_US</option>
              <option value="SP500">SP500</option>
              <option value="NASDAQ100">NASDAQ100</option>
              <option value="RUSSELL2000">RUSSELL2000</option>
            </select>
          </label>
          <button
            type="button"
            onClick={(e) => { e.preventDefault(); onRunMidRedDetachUniverseBatched?.(); }}
            disabled={running || !onRunMidRedDetachUniverseBatched}
          >
            {batchProgress ? `全市场分批扫 ${batchProgress.current}/${batchProgress.total}…` : "分批扫完全市场（红区脱离上轨）"}
          </button>
        </div>
        <div style={{ marginTop: 12, padding: "10px 12px", borderRadius: 6, background: theme === "dark" ? "#120a10" : "#fff", border: theme === "dark" ? "1px solid #5a2a3a" : "1px solid #f8bbd0" }}>
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: 8, marginBottom: 6 }}>
            <div style={{ fontWeight: 600, fontSize: 13, color: theme === "dark" ? "#f48fb1" : "#ad1457" }}>
              红区脱离上轨 结果
              {lastScanMeta?.mode === "mid_red_detach"
                ? lastScanMeta.running ? "（扫描中…）" : `（共 ${midRedDetachHits.length} 只命中）`
                : midRedDetachHits.length > 0 ? `（共 ${midRedDetachHits.length} 只命中）` : "（尚未运行）"}
            </div>
            <button type="button" onClick={() => onExportMidRedDetachHits?.()} disabled={!midRedDetachHits.length} style={exportBtnStyle(theme)}>导出 CSV</button>
          </div>
          {lastScanMeta?.mode === "mid_red_detach" && lastScanMeta.poolLabel ? (
            <p style={{ fontSize: 11, color: dim, margin: "0 0 8px" }}>股票池：{lastScanMeta.poolLabel}{lastScanMeta.symbolCount != null ? ` · 已扫 ${lastScanMeta.symbolCount} 只` : ""}</p>
          ) : null}
          {midRedDetachHits.length > 0 ? (
            <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13, lineHeight: 1.85 }}>
              {midRedDetachHits.map((h) => (
                <li
                  key={h.key}
                  style={detachStreakHighlightLiStyle(theme, "red", h.midRedDetachConsecutiveDays)}
                >
                  <strong
                    style={
                      isDetachStreakHighlighted(h.midRedDetachConsecutiveDays)
                        ? { color: theme === "dark" ? "#f8bbd0" : "#880e4f" }
                        : undefined
                    }
                  >
                    {h.symbol}
                  </strong>
                  <span style={{ color: dim, fontSize: 12 }}>
                    {" "}
                    · DIFF={h.diff ?? "—"}
                    {(h.midRedDetachConsecutiveDays ?? 0) > 0 ? (
                      <span style={detachStreakHighlightTextStyle(theme, "red", h.midRedDetachConsecutiveDays)}>
                        {` · 连续第 ${h.midRedDetachConsecutiveDays} 天`}
                        {isDetachStreakHighlighted(h.midRedDetachConsecutiveDays) ? " ★" : ""}
                      </span>
                    ) : null}
                  </span>{" "}
                  <button type="button" onClick={() => onGotoChart(h.symbol)} style={{ marginLeft: 6, fontSize: 11, padding: "1px 6px" }}>看 K 线</button>
                  {onAddMidRedDetachToPortfolio ? (
                    <button
                      type="button"
                      onClick={() => onAddMidRedDetachToPortfolio(h.symbol)}
                      disabled={pfAddBusy?.has(h.symbol)}
                      style={{ marginLeft: 6, fontSize: 11, padding: "1px 6px" }}
                    >
                      {pfAddBusy?.has(h.symbol) ? "添加中…" : "加入持仓"}
                    </button>
                  ) : null}
                  {onAddMidRedDetachToWatchlist ? (
                    <button
                      type="button"
                      onClick={() => onAddMidRedDetachToWatchlist(h.symbol)}
                      disabled={wlAddBusy?.has(h.symbol) || watchlistSyms?.has(h.symbol)}
                      style={{ marginLeft: 6, fontSize: 11, padding: "1px 6px" }}
                    >
                      {watchlistSyms?.has(h.symbol) ? "已在自选" : wlAddBusy?.has(h.symbol) ? "添加中…" : "加入自选"}
                    </button>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            <p style={{ fontSize: 12, color: muted, margin: 0 }}>运行扫描后，处于「红区刚脱离上轨」形态的股票会列在这里。</p>
          )}
        </div>
      </div>
    </div>
  );
}
