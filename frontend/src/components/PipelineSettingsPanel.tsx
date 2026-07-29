import { useCallback, useEffect, useState } from "react";

import type { UiTheme } from "../scan/types";

export type PipelineSettingsPanelProps = {
  theme: UiTheme;
  dim: string;
};

export function PipelineSettingsPanel({ theme, dim }: PipelineSettingsPanelProps) {
  const [priceMin, setPriceMin] = useState("");
  const [priceMax, setPriceMax] = useState("");
  const [autoStart, setAutoStart] = useState(false);
  const [filterCount, setFilterCount] = useState(0);
  const [msg, setMsg] = useState("");
  const [saving, setSaving] = useState(false);

  const border = theme === "dark" ? "#444" : "#ccc";

  const load = useCallback(async () => {
    try {
      const r = await fetch("/api/pipeline/status");
      if (!r.ok) return;
      const j = await r.json();
      const s = j.settings ?? {};
      setPriceMin(s.priceMin != null ? String(s.priceMin) : "");
      setPriceMax(s.priceMax != null ? String(s.priceMax) : "");
      setAutoStart(Boolean(s.autoStart));
      setFilterCount(Object.keys(s.finvizFilters ?? {}).length);
    } catch {
      /* ignore */
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const save = async () => {
    setSaving(true);
    setMsg("");
    try {
      const st = await fetch("/api/pipeline/status");
      const cur = st.ok ? await st.json() : {};
      const filters = cur.settings?.finvizFilters ?? {};
      const body = {
        finvizFilters: filters,
        priceMin: priceMin.trim() === "" ? null : Number(priceMin),
        priceMax: priceMax.trim() === "" ? null : Number(priceMax),
        autoStart,
      };
      const r = await fetch("/api/pipeline/settings", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!r.ok) {
        setMsg(await r.text());
        return;
      }
      setMsg("流水线设置已保存");
      void load();
    } catch (e) {
      setMsg(String(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      style={{
        marginBottom: 16,
        padding: 10,
        border: `1px solid ${border}`,
        borderRadius: 6,
      }}
    >
      <div style={{ fontWeight: 600, marginBottom: 8, fontSize: 14 }}>自动买点流水线</div>
      <p style={{ fontSize: 12, color: dim, lineHeight: 1.55, marginTop: 0 }}>
        在 <strong>Finviz 筛选</strong>页配置条件后，点「保存为流水线股票池」。此处设置价格区间与是否自动开跑（9:00 后进流水线 Tab
        时不再询问）。
      </p>
      <p style={{ fontSize: 12, marginBottom: 8 }}>
        当前 Finviz 筛选：<strong>{filterCount ? `${filterCount} 项` : "未配置"}</strong>
      </p>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 12, marginBottom: 8, fontSize: 12 }}>
        <label>
          价格下限 $
          <input
            value={priceMin}
            onChange={(e) => setPriceMin(e.target.value)}
            placeholder="不限"
            style={{ marginLeft: 6, width: 72 }}
          />
        </label>
        <label>
          价格上限 $
          <input
            value={priceMax}
            onChange={(e) => setPriceMax(e.target.value)}
            placeholder="不限"
            style={{ marginLeft: 6, width: 72 }}
          />
        </label>
        <label style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <input type="checkbox" checked={autoStart} onChange={(e) => setAutoStart(e.target.checked)} />
          9:00 后自动开始（不再询问）
        </label>
      </div>
      <button type="button" onClick={() => void save()} disabled={saving}>
        {saving ? "保存中…" : "保存流水线设置"}
      </button>
      {msg ? <p style={{ fontSize: 12, marginTop: 8, color: msg.includes("已保存") ? dim : "#c62828" }}>{msg}</p> : null}
    </div>
  );
}
