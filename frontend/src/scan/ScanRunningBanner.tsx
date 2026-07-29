import type { UiTheme } from "./types";

export function ScanRunningBanner({
  theme,
  mainLine,
  subLine,
  onStop,
}: {
  theme: UiTheme;
  mainLine: string;
  subLine?: string | null;
  onStop: () => void;
}) {
  return (
    <div
      style={{
        marginBottom: 12,
        padding: "10px 12px",
        borderRadius: 6,
        display: "flex",
        flexWrap: "wrap",
        alignItems: "center",
        gap: 10,
        background: theme === "dark" ? "#2a2410" : "#fff8e1",
        border: theme === "dark" ? "1px solid #5d4e1f" : "1px solid #ffe082",
      }}
    >
      <div style={{ flex: "1 1 240px", minWidth: 0 }}>
        <div style={{ fontSize: 13, color: theme === "dark" ? "#ffe082" : "#6d4c00", lineHeight: 1.5 }}>
          {mainLine}
        </div>
        {subLine ? (
          <div
            style={{
              fontSize: 11,
              color: theme === "dark" ? "#c9b87a" : "#8d6e00",
              marginTop: 4,
              lineHeight: 1.45,
              opacity: 0.92,
            }}
          >
            {subLine}
          </div>
        ) : null}
      </div>
      <button
        type="button"
        onClick={onStop}
        style={{
          fontSize: 12,
          padding: "4px 12px",
          cursor: "pointer",
          borderRadius: 4,
          border: "1px solid #c62828",
          background: theme === "dark" ? "#3e1a1a" : "#ffebee",
          color: theme === "dark" ? "#ffcdd2" : "#b71c1c",
          flexShrink: 0,
        }}
      >
        停止扫描
      </button>
    </div>
  );
}
