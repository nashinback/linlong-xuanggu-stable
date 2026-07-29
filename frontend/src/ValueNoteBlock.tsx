import type { UiTheme } from "./scan/types";

const LINE_COLORS: Record<string, string> = {
  "极度偏低": "#1b5e20",
  "偏低": "#2e7d32",
  "破净": "#1b5e20",
  "正常": "#888",
  "略偏高": "#f57f17",
  "明显偏高": "#ef6c00",
  "极度偏高": "#c62828",
  "PE 无效": "#9e9e9e",
  "PB 参考性弱": "#9e9e9e",
  "PE 参考性弱": "#9e9e9e",
};

function lineColor(line: string, theme: UiTheme): string {
  for (const [k, c] of Object.entries(LINE_COLORS)) {
    if (line.includes(k)) return theme === "dark" && c === "#888" ? "#bbb" : c;
  }
  if (line.startsWith("综合仓位")) return theme === "dark" ? "#ffcc80" : "#e65100";
  return theme === "dark" ? "#9a9a9a" : "#666";
}

export function ValueNoteBlock({
  text,
  theme,
  dim,
}: {
  text: string;
  theme: UiTheme;
  dim: string;
}) {
  const lines = text.split("\n").filter(Boolean);
  if (!lines.length) return null;
  return (
    <span style={{ display: "block", marginTop: 4, fontSize: 10, lineHeight: 1.45 }}>
      {lines.map((line) => (
        <span
          key={line}
          style={{
            display: "block",
            color: line.includes("价值参考") && line.includes("不可用") ? dim : lineColor(line, theme),
          }}
        >
          {line}
        </span>
      ))}
    </span>
  );
}
