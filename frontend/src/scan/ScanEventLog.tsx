import type { LogLine } from "./types";

export function ScanEventLog({ lines }: { lines: LogLine[] }) {
  return (
    <>
      <p style={{ marginTop: 16, fontWeight: 600, fontSize: 14 }}>事件日志（最近 150 条）</p>
      <pre
        style={{
          marginTop: 8,
          background: "#111",
          color: "#cfc",
          padding: 12,
          fontSize: 12,
          overflow: "auto",
          maxHeight: "28vh",
        }}
      >
        {lines.map((l, i) => (
          <div key={`${l.t}-${i}`}>{l.text}</div>
        ))}
      </pre>
    </>
  );
}
