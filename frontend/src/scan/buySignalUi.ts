import type { UiTheme } from "./types";

export type BuySignalRow = {
  canBuy?: boolean;
  buyLabelZh?: string;
  buyScanError?: string;
  scanError?: string;
  triBuyHit?: boolean;
  p?: number | null;
  trend?: string;
  satSignal?: string;
  jueceCrossLabels?: string[];
};

export function buySignalHint(w: BuySignalRow & { buyReasonZh?: string | null }): string {
  if (w.buyReasonZh?.trim()) return w.buyReasonZh.trim();
  const parts: string[] = [];
  if (w.trend) parts.push(`中期=${w.trend}`);
  if (w.satSignal) parts.push(`sat=${w.satSignal}`);
  if (w.p != null) parts.push(`P=${w.p}`);
  if (w.jueceCrossLabels?.length) parts.push(`Juece ${w.jueceCrossLabels.join("/")}`);
  if (w.triBuyHit) parts.push("红柱 + sat热 + Juece上穿36/44");
  return parts.join(" · ") || "麟龙三指标末根快照";
}

export function buySignalBadgeStyle(
  w: BuySignalRow,
  theme: UiTheme,
): { color: string; background: string; border: string } {
  const err = w.buyScanError ?? w.scanError;
  if (err) {
    return {
      color: "crimson",
      background: theme === "dark" ? "#2a1515" : "#ffebee",
      border: theme === "dark" ? "1px solid #8d3a2f" : "1px solid #ef9a9a",
    };
  }
  if (w.triBuyHit) {
    return {
      color: theme === "dark" ? "#a5d6a7" : "#1b5e20",
      background: theme === "dark" ? "#1b2e1b" : "#e8f5e9",
      border: theme === "dark" ? "1px solid #388e3c" : "1px solid #81c784",
    };
  }
  if (w.canBuy) {
    return {
      color: theme === "dark" ? "#c5e1a5" : "#33691e",
      background: theme === "dark" ? "#1e2a18" : "#f1f8e9",
      border: theme === "dark" ? "1px solid #558b2f" : "1px solid #aed581",
    };
  }
  return {
    color: theme === "dark" ? "#9e9e9e" : "#616161",
    background: theme === "dark" ? "#252525" : "#f5f5f5",
    border: theme === "dark" ? "1px solid #444" : "1px solid #ccc",
  };
}
