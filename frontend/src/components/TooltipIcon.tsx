import { useState } from "react";

export type TooltipIconProps = {
  text: string;
  theme?: "light" | "dark";
};

export function TooltipIcon({ text, theme = "light" }: TooltipIconProps) {
  const [open, setOpen] = useState(false);
  const color = theme === "dark" ? "#90caf9" : "#1565c0";
  const panelBg = theme === "dark" ? "#1e1e1e" : "#fff";
  const panelBorder = theme === "dark" ? "#555" : "#90caf9";

  return (
    <span
      style={{ position: "relative", display: "inline-flex", verticalAlign: "middle" }}
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
      onFocus={() => setOpen(true)}
      onBlur={() => setOpen(false)}
    >
      <span
        tabIndex={0}
        aria-label="说明"
        style={{
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          width: 16,
          height: 16,
          marginLeft: 4,
          borderRadius: "50%",
          border: `1px solid ${color}`,
          color,
          fontSize: 10,
          cursor: "help",
          fontWeight: 700,
        }}
      >
        ?
      </span>
      {open ? (
        <span
          role="tooltip"
          style={{
            position: "absolute",
            left: 20,
            top: -4,
            zIndex: 200,
            minWidth: 260,
            maxWidth: 380,
            padding: "8px 10px",
            fontSize: 11,
            lineHeight: 1.55,
            fontWeight: 400,
            color: theme === "dark" ? "#eee" : "#222",
            background: panelBg,
            border: `1px solid ${panelBorder}`,
            borderRadius: 6,
            boxShadow: "0 4px 12px rgba(0,0,0,0.15)",
            whiteSpace: "normal",
          }}
        >
          {text}
        </span>
      ) : null}
    </span>
  );
}
