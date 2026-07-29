import { exportBtnStyle } from "./scanFormat";
import type { UiTheme, WarmupConfig, WarmupStatus } from "./types";

export type WarmupCardProps = {
  theme: UiTheme;
  dim: string;
  warmupStatus: WarmupStatus | null;
  warmupConfig: WarmupConfig | null;
  warmupMsg: string;
  greenSatUniverse: string;
  onStart: () => void;
  onCancel: () => void;
  onRefresh: () => void;
};

export function WarmupCard({
  theme,
  dim,
  warmupStatus,
  warmupConfig,
  warmupMsg,
  greenSatUniverse,
  onStart,
  onCancel,
  onRefresh,
}: WarmupCardProps) {
  return (
    <div
      style={{
        marginBottom: 16,
        padding: 12,
        borderRadius: 6,
        border: theme === "dark" ? "1px solid #6a1b9a" : "1px solid #ce93d8",
        background: theme === "dark" ? "#1a1220" : "#f3e5f5",
      }}
    >
      <div
        style={{
          fontWeight: 700,
          fontSize: 14,
          marginBottom: 6,
          color: theme === "dark" ? "#e1bee7" : "#6a1b9a",
        }}
      >
        收盘预热 · 全网 OHLCV 本地缓存
      </div>
      <p style={{ fontSize: 11, color: dim, marginBottom: 10, lineHeight: 1.55 }}>
        <strong>操作</strong>：停止后请点 <strong>「立即预热」</strong> 重新开始；<strong>「刷新状态」</strong>{" "}
        只查询进度、不会启动任务。进度也会写入下方<strong>事件日志</strong>（带 <code>[预热]</code> 前缀）。
        {warmupConfig?.noteZh ??
          "收盘后自动把股票池日线写入本地数据库；白天再做全网/专项扫描时读缓存，速度远快于每次向 Yahoo 拉网。"}
        {warmupConfig?.enabled && warmupConfig.scheduleEtZh ? (
          <>
            {" "}
            <strong>自动：</strong>
            {warmupConfig.scheduleEtZh}，池 <code>{warmupConfig.universe ?? "ALL_US"}</code>，并行{" "}
            {warmupConfig.parallel ?? 16}。
          </>
        ) : null}
      </p>
      {warmupStatus ? (
        <div style={{ fontSize: 12, marginBottom: 10, lineHeight: 1.6 }}>
          <div>
            <strong>状态：</strong>
            {warmupStatus.messageZh ?? "—"}
          </div>
          {warmupStatus.total != null && warmupStatus.total > 0 ? (
            <div style={{ marginTop: 4 }}>
              进度 {warmupStatus.done ?? 0}/{warmupStatus.total}
              {warmupStatus.ok != null ? ` · 成功 ${warmupStatus.ok}` : ""}
              {warmupStatus.failed != null ? ` · 失败 ${warmupStatus.failed}` : ""}
              {(warmupStatus.missSkipped ?? 0) > 0
                ? ` · 无数据跳过 ${warmupStatus.missSkipped}`
                : ""}
              {warmupStatus.cacheHits != null && warmupStatus.cacheHits > 0
                ? ` · 缓存命中 ${warmupStatus.cacheHits}`
                : ""}
              {(warmupStatus.done ?? 0) > 0 ? (
                <span style={{ color: dim, fontSize: 11 }}>
                  {" "}
                  （合计{" "}
                  {(warmupStatus.ok ?? 0) +
                    (warmupStatus.failed ?? 0) +
                    (warmupStatus.missSkipped ?? 0)}
                  ）
                </span>
              ) : null}
              {warmupStatus.running && warmupStatus.total > 0 ? (
                <div
                  style={{
                    marginTop: 6,
                    height: 6,
                    borderRadius: 3,
                    background: theme === "dark" ? "#333" : "#e1bee7",
                    overflow: "hidden",
                  }}
                >
                  <div
                    style={{
                      height: "100%",
                      width: `${Math.min(100, Math.round(((warmupStatus.done ?? 0) / warmupStatus.total) * 100))}%`,
                      background: theme === "dark" ? "#ab47bc" : "#8e24aa",
                    }}
                  />
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
        <button type="button" onClick={onStart} disabled={Boolean(warmupStatus?.running)}>
          {warmupStatus?.running ? "预热进行中…" : `立即预热（${warmupConfig?.universe ?? greenSatUniverse}）`}
        </button>
        <button
          type="button"
          onClick={onCancel}
          disabled={!warmupStatus?.running}
          style={exportBtnStyle(theme)}
        >
          停止预热
        </button>
        <button type="button" onClick={onRefresh} style={exportBtnStyle(theme)}>
          刷新状态
        </button>
        {warmupConfig?.warmupCacheTtlHours != null ? (
          <span style={{ fontSize: 11, color: dim }}>
            预热缓存 {warmupConfig.warmupCacheTtlHours}h · 扫描缓存 {warmupConfig.ohlcvCacheTtlHours ?? "?"}h
          </span>
        ) : null}
      </div>
      {warmupMsg ? <p style={{ fontSize: 11, color: dim, marginTop: 8, marginBottom: 0 }}>{warmupMsg}</p> : null}
    </div>
  );
}
