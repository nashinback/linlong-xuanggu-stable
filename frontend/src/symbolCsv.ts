/** 从 CSV 文本解析美股代码（首列或整行；忽略表头行）。 */

const SYMBOL_RE = /^[A-Z0-9][A-Z0-9.\-]{0,10}[A-Z0-9]$|^[A-Z0-9]$/;

const HEADER_HINTS = new Set([
  "SYMBOL",
  "TICKER",
  "CODE",
  "股票",
  "代码",
  "NO",
  "NO.",
  "#",
  "序号",
]);

function normalizeToken(raw: string): string {
  return raw
    .trim()
    .toUpperCase()
    .replace(/^\uFEFF/, "")
    .replace(/[''`\u2019\u2018]/g, "");
}

function firstCell(line: string): string {
  const trimmed = line.trim();
  if (!trimmed) return "";
  if (trimmed.includes(",")) {
    const cell = trimmed.split(",")[0]?.trim() ?? "";
    return cell.replace(/^["']|["']$/g, "");
  }
  if (trimmed.includes(";")) {
    const cell = trimmed.split(";")[0]?.trim() ?? "";
    return cell.replace(/^["']|["']$/g, "");
  }
  if (trimmed.includes("\t")) {
    return trimmed.split("\t")[0]?.trim() ?? "";
  }
  return trimmed.replace(/^["']|["']$/g, "");
}

function isHeaderLine(sym: string): boolean {
  const u = sym.toUpperCase();
  return HEADER_HINTS.has(u) || u.startsWith("SYMBOL") || u === "TICKER";
}

export type ParseSymbolCsvResult = {
  symbols: string[];
  skipped: number;
  invalid: string[];
};

export function parseSymbolCsvText(text: string, max = 7000): ParseSymbolCsvResult {
  const lines = text.split(/\r?\n/);
  const out: string[] = [];
  const seen = new Set<string>();
  let skipped = 0;
  const invalid: string[] = [];

  for (const line of lines) {
    const cell = normalizeToken(firstCell(line));
    if (!cell) continue;
    if (isHeaderLine(cell)) {
      skipped += 1;
      continue;
    }
    if (!SYMBOL_RE.test(cell)) {
      if (cell.length <= 16) invalid.push(cell);
      skipped += 1;
      continue;
    }
    if (seen.has(cell)) {
      skipped += 1;
      continue;
    }
    seen.add(cell);
    out.push(cell);
    if (out.length >= max) break;
  }

  return { symbols: out, skipped, invalid };
}

export function mergeSymbolLists(base: string[], extra: string[]): string[] {
  const seen = new Set(base.map((s) => s.toUpperCase()));
  const merged = [...base];
  for (const raw of extra) {
    const s = normalizeToken(raw);
    if (!s || !SYMBOL_RE.test(s) || seen.has(s)) continue;
    seen.add(s);
    merged.push(s);
  }
  return merged;
}
