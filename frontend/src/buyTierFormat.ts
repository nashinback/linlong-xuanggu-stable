export function fmtUsd2(x: number | null | undefined): string {
  if (x == null || Number.isNaN(Number(x))) return "—";
  return Number(x).toFixed(2);
}

export function fmtSupportSummary(z: {
  buyLo?: number | null;
  buyHi?: number | null;
  supportNoteZh?: string | null;
}): string {
  if (z.buyLo == null || z.buyHi == null) return "";
  const range = `${fmtUsd2(z.buyLo)}~${fmtUsd2(z.buyHi)}`;
  return z.supportNoteZh ? `支撑 ${range}（${z.supportNoteZh}）` : `支撑 ${range}`;
}

export function fmtResistanceSummary(z: {
  sellLo?: number | null;
  sellHi?: number | null;
  resistanceNoteZh?: string | null;
}): string {
  if (z.sellLo == null || z.sellHi == null) return "";
  const range = `${fmtUsd2(z.sellLo)}~${fmtUsd2(z.sellHi)}`;
  return z.resistanceNoteZh ? `阻力 ${range}（${z.resistanceNoteZh}）` : `阻力 ${range}`;
}

/** @deprecated 使用 fmtSupportSummary */
export function fmtBuyTierSummary(z: {
  buyLo?: number | null;
  buyHi?: number | null;
  supportNoteZh?: string | null;
  buyIdealLo?: number;
  buyIdealHi?: number;
  buyAcceptLo?: number;
  buyAcceptHi?: number;
  buyAbandonAbove?: number;
}): string {
  return fmtSupportSummary(z);
}

/** @deprecated 使用 fmtResistanceSummary */
export function fmtSellTierSummary(z: {
  sellLo?: number | null;
  sellHi?: number | null;
  resistanceNoteZh?: string | null;
  sellIdealLo?: number;
  sellIdealHi?: number;
  sellAcceptLo?: number;
  sellAcceptHi?: number;
  sellAbandonBelow?: number;
}): string {
  return fmtResistanceSummary(z);
}

export function fmtZoneBlock(z: {
  currentPrice?: number | null;
  lastClose?: number | null;
  zoneSummaryZh?: string | null;
  buyLo?: number | null;
  buyHi?: number | null;
  sellLo?: number | null;
  sellHi?: number | null;
  supportNoteZh?: string | null;
  resistanceNoteZh?: string | null;
}): string {
  if (z.zoneSummaryZh) return z.zoneSummaryZh;
  const cur = z.currentPrice ?? z.lastClose;
  const lines: string[] = [];
  if (cur != null) lines.push(`当前价 $${fmtUsd2(cur)}`);
  const sup = fmtSupportSummary(z);
  const res = fmtResistanceSummary(z);
  if (sup) lines.push(`日线${sup}`);
  if (res) lines.push(`日线${res}`);
  return lines.join("\n");
}
