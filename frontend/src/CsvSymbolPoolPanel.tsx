import { useRef, type ChangeEvent } from "react";

import { buildCsv, downloadTextFile, timestampForFilename } from "./downloadExport";
import { SimpleVirtualList } from "./SimpleVirtualList";
import { exportBtnStyle } from "./scan/scanFormat";
import { mergeSymbolLists, parseSymbolCsvText } from "./symbolCsv";
import type { UiTheme } from "./scan/types";

export type CsvSymbolPoolPanelProps = {
  theme: UiTheme;
  dim: string;
  symbols: string[];
  importedAt?: number | null;
  onSymbolsChange: (next: string[], importedAt?: number | null) => void;
  msg: string;
  onMsgChange: (msg: string) => void;
};

function formatImportedAt(ts: number | null | undefined): string {
  if (ts == null || !Number.isFinite(ts) || ts <= 0) return "";
  try {
    return new Date(ts).toLocaleString("zh-CN", { hour12: false });
  } catch {
    return "";
  }
}

export function CsvSymbolPoolPanel(props: CsvSymbolPoolPanelProps) {
  const {
    theme,
    dim,
    symbols,
    importedAt,
    onSymbolsChange,
    msg,
    onMsgChange,
  } = props;
  const fileRef = useRef<HTMLInputElement>(null);

  const ingestText = (text: string, source: string) => {
    const { symbols: parsed, skipped, invalid } = parseSymbolCsvText(text);
    if (!parsed.length) {
      onMsgChange(
        invalid.length
          ? `未解析到有效代码（跳过 ${skipped} 行）。示例无效：${invalid.slice(0, 5).join("、")}`
          : "CSV 为空或仅有表头，请确认首列为美股代码（如 AAPL）",
      );
      return;
    }
    const merged = mergeSymbolLists(symbols, parsed);
    onSymbolsChange(merged, Date.now());
    const added = merged.length - symbols.length;
    const nowLabel = formatImportedAt(Date.now());
    onMsgChange(
      `已从${source}导入 ${parsed.length} 行，新增 ${added} 只，当前共 ${merged.length} 只` +
        (skipped ? `（跳过 ${skipped} 行）` : "") +
        ` · 导入时间 ${nowLabel}`,
    );
  };

  const onFile = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    try {
      const text = await file.text();
      ingestText(text, `「${file.name}」`);
    } catch (err) {
      onMsgChange(String(err));
    }
  };

  const exportCsv = () => {
    if (!symbols.length) {
      onMsgChange("列表为空，无法导出");
      return;
    }
    const csv = buildCsv(["symbol"], symbols.map((s) => [s]));
    downloadTextFile(`symbol-pool-${timestampForFilename()}.csv`, csv);
    onMsgChange(`已导出 ${symbols.length} 只`);
  };

  const clearAll = () => {
    onSymbolsChange([], null);
    onMsgChange("已清空股票池");
  };

  return (
    <div
      style={{
        marginBottom: 16,
        padding: 12,
        border: theme === "dark" ? "1px solid #444" : "1px solid #ccc",
        borderRadius: 6,
        background: theme === "dark" ? "#1a1a1a" : "#f9f9f9",
      }}
    >
      <div style={{ fontWeight: 600, marginBottom: 8 }}>CSV 股票池（自行从 Finviz 等导出）</div>
      {symbols.length > 0 ? (
        <p style={{ fontSize: 12, marginBottom: 8, lineHeight: 1.5 }}>
          <strong>导入时间：</strong>
          {importedAt ? (
            <span>{formatImportedAt(importedAt)}</span>
          ) : (
            <span style={{ color: dim }}>
              未记录（从 Finviz 点「导入扫描页股票池」，或本页选择/粘贴 CSV，导入后会自动保存并显示）
            </span>
          )}
        </p>
      ) : null}
      <p style={{ color: dim, fontSize: 12, marginBottom: 10, lineHeight: 1.55 }}>
        上传或粘贴仅含<strong>股票代码</strong>的 CSV（首列代码即可，可有表头行 Symbol/Ticker）。
        导入后可用于下方<strong>推荐扫描</strong>与<strong>专项扫描</strong>的分批扫描；列表会保存在本地设置中。
      </p>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center", marginBottom: 10 }}>
        <input ref={fileRef} type="file" accept=".csv,text/csv,text/plain" hidden onChange={onFile} />
        <button type="button" onClick={() => fileRef.current?.click()}>
          选择 CSV 文件
        </button>
        <button
          type="button"
          onClick={() => {
            const raw = window.prompt("粘贴 CSV 内容（每行一个代码或首列代码）");
            if (raw != null && raw.trim()) ingestText(raw, "粘贴");
          }}
        >
          粘贴 CSV
        </button>
        <button type="button" onClick={exportCsv} disabled={!symbols.length} style={exportBtnStyle(theme)}>
          导出 CSV
        </button>
        <button type="button" onClick={clearAll} disabled={!symbols.length}>
          清空
        </button>
        <span style={{ fontSize: 12, color: dim }}>当前 {symbols.length} 只</span>
      </div>
      {msg ? <p style={{ fontSize: 12, color: dim, marginBottom: 8 }}>{msg}</p> : null}
      <SimpleVirtualList
        items={symbols}
        rowHeight={22}
        height={Math.min(280, Math.max(88, symbols.length * 22 + 2))}
        getKey={(s) => s}
        variant={theme}
        emptyHint="导入的代码将显示在此"
        renderRow={(s) => <span style={{ fontFamily: "ui-monospace, monospace" }}>{s}</span>}
      />
    </div>
  );
}
