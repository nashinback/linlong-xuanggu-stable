import { useCallback, useEffect, useRef, useState, type CSSProperties } from "react";

import { PerformanceCharts } from "../components/PerformanceCharts";
import { fmtNum } from "../DecisionCurveChart";
import { formatChartTagsLabel } from "../scan/scanFormat";
import type { UiTheme } from "../scan/types";

const TRACKER_CACHE_KEY = "us-stock-screener:tracker-cache:v1";
const TRACKER_CACHE_MS = 5 * 60 * 1000;

/** 表头标签 → return 字段；N = 买入日之后第 N 个交易日收盘价相对买入价的涨跌幅 */
const STATE_TRACKER_SIGNALS = new Set(["方向红柱", "sat热"]);

function trackerSignalTitle(sig: string): string | undefined {
  if (STATE_TRACKER_SIGNALS.has(sig)) {
    return "扫描日指标状态（非当日穿越事件）";
  }
  return "扫描日 Juece 穿越信号";
}

const TRACKER_RETURN_COLUMNS: { label: string; key: keyof TrackerRow }[] = [
  { label: "1天", key: "return_1d" },
  { label: "2天", key: "return_2d" },
  { label: "3天", key: "return_3d" },
  { label: "4天", key: "return_4d" },
  { label: "1周", key: "return_1w" },
  { label: "2周", key: "return_2w" },
  { label: "1月", key: "return_1m" },
];

/** 与表头/表体/表尾三张表共用，保证列宽一致 */
const TRACKER_COL_WIDTHS = [
  100,
  76,
  92,
  88,
  76,
  92,
  76,
  210,
  168,
  96,
  ...TRACKER_RETURN_COLUMNS.map(() => 68),
  108,
  128,
] as const;

const TRACKER_TABLE_MIN_WIDTH = TRACKER_COL_WIDTHS.reduce((a, b) => a + b, 0);

function bestReturnColumnKey(row: TrackerRow): keyof TrackerRow | null {
  let bestKey: keyof TrackerRow | null = null;
  let bestVal = -Infinity;
  let hasAny = false;
  for (const { key } of TRACKER_RETURN_COLUMNS) {
    const v = row[key];
    if (typeof v === "number" && Number.isFinite(v)) {
      hasAny = true;
      if (v > bestVal) {
        bestVal = v;
        bestKey = key;
      }
    }
  }
  return hasAny ? bestKey : null;
}

export type TrackerRow = {
  id: number;
  symbol: string;
  scan_date: string;
  buy_date?: string | null;
  scan_close_price?: number | null;
  buy_price?: number | null;
  buy_price_filled?: boolean;
  diff_value?: number | null;
  juece_value?: number | null;
  sat_value?: number | null;
  triggered_signals?: string[];
  return_1d?: number | null;
  return_2d?: number | null;
  return_3d?: number | null;
  return_4d?: number | null;
  return_5d?: number | null;
  return_1w?: number | null;
  return_2w?: number | null;
  return_1m?: number | null;
  forward_note?: string | null;
  sell_date?: string | null;
  sell_price?: number | null;
  comment?: string | null;
  quick_tags?: string[];
  chart_tags?: string[];
  followup_note?: string | null;
};

type TrackerSummary = {
  total?: number;
  winRate?: number | null;
  avgReturn?: number | null;
  bestPeriod?: string;
  periodStats?: Record<string, { winRate?: number | null; avgReturn?: number | null }>;
  monthlyTrend?: Array<{ month: string; winRate: number | null }>;
  excellentCombos?: string[];
  lossAttributionNote?: string | null;
  jueceCrossStats?: Array<{
    label: string;
    count: number;
    winRate: number | null;
    avgReturn: number | null;
  }>;
};

function loadTrackerCache(): { items: TrackerRow[]; summary: TrackerSummary | null; savedAt: number } | null {
  try {
    const raw = sessionStorage.getItem(TRACKER_CACHE_KEY);
    if (!raw) return null;
    const j = JSON.parse(raw) as { items?: TrackerRow[]; summary?: TrackerSummary; savedAt?: number };
    if (!j.savedAt || !Array.isArray(j.items)) return null;
    return { items: j.items, summary: j.summary ?? null, savedAt: j.savedAt };
  } catch {
    return null;
  }
}

export type SignalTrackerPageProps = {
  theme: UiTheme;
  dim: string;
  onGotoChart: (symbol: string) => void;
  refreshToken?: number;
  onSymbolsChange?: () => void;
};

function fmtRet(v: number | null | undefined): { text: string; color: string } {
  if (v == null || Number.isNaN(v)) return { text: "—", color: "#888" };
  const sign = v > 0 ? "+" : "";
  return {
    text: `${sign}${v.toFixed(2)}%`,
    color: v > 0 ? "#2e7d32" : v < 0 ? "#c62828" : "#888",
  };
}

export function SignalTrackerPage({ theme, dim, onGotoChart, refreshToken = 0, onSymbolsChange }: SignalTrackerPageProps) {
  const cached = loadTrackerCache();
  const [items, setItems] = useState<TrackerRow[]>(cached?.items ?? []);
  const [summary, setSummary] = useState<TrackerSummary | null>(cached?.summary ?? null);
  const [quickTags, setQuickTags] = useState<string[]>([]);
  const [period, setPeriod] = useState("1w");
  const [msg, setMsg] = useState("");
  const [loading, setLoading] = useState(false);
  const [signalRefreshBusy, setSignalRefreshBusy] = useState(false);
  const lastFetchAt = useRef(cached?.savedAt ?? 0);
  const [manualSym, setManualSym] = useState("");
  const [manualSignalDate, setManualSignalDate] = useState("");
  const [manualBuyDate, setManualBuyDate] = useState("");
  const [manualBuy, setManualBuy] = useState("");
  const [editId, setEditId] = useState<number | null>(null);
  const [editScanDate, setEditScanDate] = useState("");
  const [editBuy, setEditBuy] = useState("");
  const [editBuyDate, setEditBuyDate] = useState("");
  const [editComment, setEditComment] = useState("");
  const [editFollowup, setEditFollowup] = useState("");
  const [editSellDate, setEditSellDate] = useState("");
  const [editSellPrice, setEditSellPrice] = useState("");
  const [editTags, setEditTags] = useState<string[]>([]);
  const [editSaving, setEditSaving] = useState(false);
  const trackerHeadScrollRef = useRef<HTMLDivElement>(null);
  const trackerBodyHScrollRef = useRef<HTMLDivElement>(null);
  const trackerFootScrollRef = useRef<HTMLDivElement>(null);
  const trackerHScrollLock = useRef(false);

  const tableBg = theme === "dark" ? "#1a1a1a" : "#fff";
  const stickyDate: CSSProperties = {
    position: "sticky",
    left: 0,
    zIndex: 2,
    background: tableBg,
    width: TRACKER_COL_WIDTHS[0],
    minWidth: TRACKER_COL_WIDTHS[0],
    maxWidth: TRACKER_COL_WIDTHS[0],
    boxShadow: theme === "dark" ? "2px 0 6px rgba(0,0,0,0.35)" : "2px 0 6px rgba(0,0,0,0.06)",
  };
  const stickySym: CSSProperties = {
    position: "sticky",
    left: TRACKER_COL_WIDTHS[0],
    zIndex: 2,
    background: tableBg,
    width: TRACKER_COL_WIDTHS[1],
    minWidth: TRACKER_COL_WIDTHS[1],
    maxWidth: TRACKER_COL_WIDTHS[1],
    boxShadow: theme === "dark" ? "2px 0 6px rgba(0,0,0,0.35)" : "2px 0 6px rgba(0,0,0,0.06)",
  };

  const border = theme === "dark" ? "#444" : "#ccc";
  const trackerTableStyle = {
    width: TRACKER_TABLE_MIN_WIDTH,
    minWidth: TRACKER_TABLE_MIN_WIDTH,
    tableLayout: "fixed" as const,
    borderCollapse: "collapse" as const,
    fontSize: 12,
  };

  const syncTrackerHorizontalScroll = useCallback((from: "head" | "body" | "foot") => {
    const head = trackerHeadScrollRef.current;
    const body = trackerBodyHScrollRef.current;
    const foot = trackerFootScrollRef.current;
    if (!head || !body || trackerHScrollLock.current) return;
    trackerHScrollLock.current = true;
    const x =
      from === "head" ? head.scrollLeft : from === "foot" ? (foot?.scrollLeft ?? 0) : body.scrollLeft;
    if (head.scrollLeft !== x) head.scrollLeft = x;
    if (body.scrollLeft !== x) body.scrollLeft = x;
    if (foot && foot.scrollLeft !== x) foot.scrollLeft = x;
    trackerHScrollLock.current = false;
  }, []);

  const trackerHeaderCells: Array<{ label: string; sticky?: "date" | "sym" }> = [
    { label: "信号日", sticky: "date" },
    { label: "代码", sticky: "sym" },
    { label: "扫描收盘价" },
    { label: "买入日" },
    { label: "买入价" },
    { label: "卖出日" },
    { label: "卖出价" },
    { label: "三指标" },
    { label: "信号" },
    { label: "形态参考" },
    ...TRACKER_RETURN_COLUMNS.map((c) => ({ label: c.label })),
    { label: "Comment" },
    { label: "操作" },
  ];

  const renderTrackerColGroup = () => (
    <colgroup>
      {TRACKER_COL_WIDTHS.map((w, i) => (
        <col key={i} style={{ width: w }} />
      ))}
    </colgroup>
  );

  const renderTrackerHeaderRow = () => (
    <tr style={{ borderBottom: `1px solid ${border}` }}>
      {trackerHeaderCells.map(({ label, sticky }, idx) => (
        <th
          key={`${label}-${idx}`}
          style={{
            padding: "6px 4px",
            textAlign: "left",
            whiteSpace: "nowrap",
            overflow: "hidden",
            textOverflow: "ellipsis",
            background: tableBg,
            ...(sticky === "date" ? stickyDate : {}),
            ...(sticky === "sym" ? stickySym : {}),
          }}
        >
          {label}
        </th>
      ))}
    </tr>
  );

  const load = useCallback(async (force = false, withEnrich = false, silent = false) => {
    if (!force && Date.now() - lastFetchAt.current < TRACKER_CACHE_MS) {
      return;
    }
    if (!silent) setLoading(true);
    try {
      const qs = new URLSearchParams({ period });
      if (withEnrich) qs.set("enrich", "true");
      const r = await fetch(`/api/tracker/?${qs.toString()}`);
      const j = (await r.json()) as { items?: TrackerRow[]; summary?: TrackerSummary; quickTags?: string[] };
      if (!r.ok) throw new Error(JSON.stringify(j));
      setItems(j.items ?? []);
      setSummary(j.summary ?? null);
      setQuickTags(j.quickTags ?? []);
      lastFetchAt.current = Date.now();
      try {
        sessionStorage.setItem(
          TRACKER_CACHE_KEY,
          JSON.stringify({ items: j.items ?? [], summary: j.summary ?? null, savedAt: lastFetchAt.current }),
        );
      } catch {
        /* ignore */
      }
    } catch (e) {
      setMsg(String(e));
    } finally {
      if (!silent) setLoading(false);
    }
  }, [period]);

  useEffect(() => {
    lastFetchAt.current = 0;
    void load(true, false);
  }, [period, load]);

  useEffect(() => {
    if (refreshToken > 0) {
      lastFetchAt.current = 0;
      void load(true, false);
    }
  }, [refreshToken, load]);

  const refreshScanDaySignals = async () => {
    setMsg("");
    setSignalRefreshBusy(true);
    try {
      const r = await fetch("/api/tracker/refresh-signals", { method: "POST" });
      const j = (await r.json()) as { updated?: number; skipped?: number; detail?: string };
      if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : JSON.stringify(j));
      lastFetchAt.current = 0;
      await load(true, true);
      setMsg(`已按各条扫描日重算信号：更新 ${j.updated ?? 0} 条，跳过 ${j.skipped ?? 0} 条`);
    } catch (e) {
      setMsg(String(e));
    } finally {
      setSignalRefreshBusy(false);
    }
  };

  const manualAdd = async () => {
    setMsg("");
    const sym = manualSym.trim().toUpperCase();
    const signalDate = manualSignalDate.trim();
    const buyDay = manualBuyDate.trim();
    const buyPxRaw = manualBuy.trim();
    const buyPx = buyPxRaw ? Number(buyPxRaw) : undefined;
    if (!sym || !signalDate) {
      setMsg("请填写代码和信号日");
      return;
    }
    if (buyPxRaw && (!Number.isFinite(buyPx) || (buyPx ?? 0) <= 0)) {
      setMsg("买入价须为正数，或留空由系统取买入日开盘价");
      return;
    }
    const dup = items.find(
      (r) =>
        r.symbol.toUpperCase() === sym &&
        r.scan_date === signalDate &&
        (buyDay ? r.buy_date === buyDay : !r.buy_date) &&
        buyPx != null &&
        r.buy_price != null &&
        Math.abs(r.buy_price - buyPx) < 0.0001,
    );
    if (dup) {
      setMsg(`重复添加：${sym} 信号日 ${signalDate} 已在列表中`);
      return;
    }
    const payload: Record<string, unknown> = {
      symbol: sym,
      scan_date: signalDate,
    };
    if (buyDay) payload.buy_date = buyDay;
    if (buyPx != null) payload.buy_price = buyPx;
    const r = await fetch("/api/tracker/manual", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const t = await r.text();
    if (!r.ok) {
      try {
        const j = JSON.parse(t) as { detail?: string };
        setMsg(j.detail ?? t);
      } catch {
        setMsg(t);
      }
      return;
    }
    let row: TrackerRow | null = null;
    try {
      row = JSON.parse(t) as TrackerRow;
    } catch {
      row = null;
    }
    if (row?.id) {
      setItems((prev) => [row!, ...prev.filter((x) => x.id !== row!.id)]);
    }
    setManualSym("");
    setManualSignalDate("");
    setManualBuyDate("");
    setManualBuy("");
    lastFetchAt.current = 0;
    onSymbolsChange?.();
    void load(true, false);
    void load(true, true, true);
  };

  const saveEdit = async () => {
    if (editId == null || editSaving) return;
    setEditSaving(true);
    setMsg("");
    try {
      const r = await fetch(`/api/tracker/${editId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          scan_date: editScanDate.trim() || undefined,
          buy_price: editBuy.trim() ? Number(editBuy) : undefined,
          buy_date: editBuyDate.trim() || null,
          comment: editComment,
          followup_note: editFollowup,
          sell_date: editSellDate.trim() || null,
          sell_price: editSellPrice.trim() ? Number(editSellPrice) : null,
          quick_tags: editTags,
        }),
      });
      const raw = await r.text();
      if (!r.ok) {
        setMsg(raw);
        return;
      }
      const updated = JSON.parse(raw) as TrackerRow;
      setItems((prev) => prev.map((row) => (row.id === editId ? { ...row, ...updated } : row)));
      setEditId(null);
      lastFetchAt.current = 0;
      onSymbolsChange?.();
      void load(true, false, true);
    } catch (e) {
      setMsg(String(e));
    } finally {
      setEditSaving(false);
    }
  };

  const del = async (id: number) => {
    if (!window.confirm("确定删除这条追踪记录？")) return;
    const r = await fetch(`/api/tracker/${id}`, { method: "DELETE" });
    if (!r.ok) {
      setMsg(await r.text());
      return;
    }
    setItems((prev) => {
      const next = prev.filter((row) => row.id !== id);
      try {
        sessionStorage.setItem(
          TRACKER_CACHE_KEY,
          JSON.stringify({ items: next, summary, savedAt: Date.now() }),
        );
      } catch {
        /* ignore */
      }
      return next;
    });
    setSummary((prev) => (prev ? { ...prev, total: Math.max(0, (prev.total ?? 1) - 1) } : prev));
    lastFetchAt.current = 0;
    onSymbolsChange?.();
    void load(true, false);
  };

  const ps = summary?.periodStats ?? {};

  return (
    <div>
      <h2 style={{ fontSize: 16, marginBottom: 8 }}>信号追踪器</h2>
      <p style={{ fontSize: 12, color: dim, lineHeight: 1.55, marginBottom: 12 }}>
        记录你认可的股票与买入价，自动跟踪后续涨跌幅，用于验证选股胜率。
      </p>
      <p style={{ fontSize: 11, color: dim, lineHeight: 1.55, marginBottom: 12, padding: "8px 10px", border: `1px solid ${border}`, borderRadius: 6 }}>
        <strong>列含义：</strong>「信号日」= 买入侧 B/A 穿越发生日（重算信号、胜率统计均用此日；卖出 S/C 请看持仓页）。
        「买入日」= 你实际下单的交易日（可晚于信号日，如大盘暴跌暂缓、第三四天再买）。
        「1天 / 2天 …」= 买入日之后第 N 个交易日收盘价相对<strong>买入价</strong>的涨跌幅（%）；买入价未填时不显示涨跌。
        未填买入日/买入价时，可先只记信号日（周末研究周五收盘时常用）；买入价列显示「待填入」。
        自动补买入价须本地日线<strong>已有下一交易日 K 线</strong>（取该日开盘价，非实时报价）：北京周一早晨往往仍无美东周一 bar，通常需<strong>美东周一盘中/收盘后</strong>再点刷新（周二北京早晨看到补全属正常）。
        「三指标」= 信号日 DIFF(D) / Juece(J) / 饱和度(S)，与 K 线<strong>同一信号日</strong>、默认<strong>6 个月</strong>（<code>CHART_OHLCV_RANGE</code>）对齐。
        扫描可用 <code>SCAN_OHLCV_RANGE=5y</code>，但追踪三指标<strong>不受其影响</strong>。点「重算扫描日信号」可刷新。
        点击「刷新」后从本地日线缓存更新各列。
      </p>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(120px, 1fr))",
          gap: 8,
          marginBottom: 12,
          padding: 10,
          border: `1px solid ${border}`,
          borderRadius: 6,
        }}
      >
        <div>
          <div style={{ fontSize: 11, color: dim }}>总追踪</div>
          <div style={{ fontWeight: 700 }}>{summary?.total ?? 0}</div>
          <div style={{ fontSize: 10, color: dim, marginTop: 2 }}>列表中的记录条数</div>
        </div>
        <div>
          <div style={{ fontSize: 11, color: dim }}>
            胜率
            <select
              value={period}
              onChange={(e) => setPeriod(e.target.value)}
              style={{ marginLeft: 4, fontSize: 11 }}
              title="按所选持有周期统计：收益>0 的笔数 ÷ 已有该周期数据的笔数"
            >
              <option value="1d">1天</option>
              <option value="2d">2天</option>
              <option value="3d">3天</option>
              <option value="4d">4天</option>
              <option value="1w">1周</option>
              <option value="2w">2周</option>
              <option value="1m">1月</option>
            </select>
          </div>
          <div style={{ fontWeight: 700 }}>{summary?.winRate != null ? `${summary.winRate}%` : "—"}</div>
          <div style={{ fontSize: 10, color: dim, marginTop: 2 }}>
            买入后第 N 个交易日收盘相对买入价的涨跌幅 &gt; 0 的比例
          </div>
        </div>
        <div>
          <div style={{ fontSize: 11, color: dim }}>平均收益</div>
          <div style={{ fontWeight: 700 }}>
            {summary?.avgReturn != null ? `${summary.avgReturn}%` : "—"}
          </div>
          <div style={{ fontSize: 10, color: dim, marginTop: 2 }}>与上方「胜率」同一持有周期</div>
        </div>
        <div>
          <div style={{ fontSize: 11, color: dim }}>最佳周期</div>
          <div style={{ fontWeight: 700 }}>{summary?.bestPeriod ?? "—"}</div>
          <div style={{ fontSize: 10, color: dim, marginTop: 2 }}>
            在 1天/2天/1周/2周/1月 中胜率最高的周期（样本不足时可能为 —）
          </div>
        </div>
      </div>
      <p style={{ fontSize: 11, color: dim, lineHeight: 1.55, margin: "0 0 12px" }}>
        持有周期说明：自<strong>买入日</strong>起第 1/2/5/10/21 个<strong>交易日</strong>收盘价，对比您填写的<strong>实际买入价</strong>计算涨跌幅。
        若买入日太近或 Yahoo 数据未拉到，对应格会显示 —；编辑时可填写卖出日与卖出价记录实际平仓。
      </p>

      <div style={{ marginBottom: 12, padding: 10, border: `1px solid ${border}`, borderRadius: 6 }}>
        <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 8 }}>
          Juece 买入信号胜率（B/A · 与上方「胜率」持有周期一致）
        </div>
        <table style={{ width: "100%", fontSize: 12, borderCollapse: "collapse" }}>
          <thead>
            <tr style={{ borderBottom: `1px solid ${border}` }}>
              <th style={{ textAlign: "left", padding: 4 }}>信号</th>
              <th style={{ textAlign: "left", padding: 4 }}>笔数</th>
              <th style={{ textAlign: "left", padding: 4 }}>胜率</th>
              <th style={{ textAlign: "left", padding: 4 }}>均收益</th>
            </tr>
          </thead>
          <tbody>
            {(
              summary?.jueceCrossStats ?? [
                { label: "买入B", count: 0, winRate: null, avgReturn: null },
                { label: "加仓A", count: 0, winRate: null, avgReturn: null },
              ]
            ).map((row) => (
              <tr key={row.label} style={{ borderBottom: `1px solid ${border}` }}>
                <td style={{ padding: 4 }}>{row.label}</td>
                <td style={{ padding: 4 }}>{row.count}</td>
                <td style={{ padding: 4 }}>{row.winRate != null ? `${row.winRate}%` : "—"}</td>
                <td style={{ padding: 4 }}>{row.avgReturn != null ? `${row.avgReturn}%` : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p style={{ fontSize: 10, color: dim, margin: "8px 0 0", lineHeight: 1.5 }}>
          位置：在上方四格汇总（总追踪/胜率/均收益/最佳周期）与「手动添加」之间。
          仅统计<strong>信号日</strong>的买入穿越（买入B/加仓A）；收益按<strong>买入日</strong>起算。卖出侧请看持仓/扫描。若笔数全为 0：请点「重算扫描日信号」。
        </p>
      </div>

      {(summary?.excellentCombos ?? []).map((line) => (
        <p key={line} style={{ fontSize: 12, color: "#2e7d32", marginBottom: 8 }}>
          ✓ {line} — 该信号组合历史表现优秀
        </p>
      ))}
      {summary?.lossAttributionNote ? (
        <p style={{ fontSize: 12, color: dim, marginBottom: 8 }}>{summary.lossAttributionNote}</p>
      ) : null}

      <div style={{ marginBottom: 12, padding: 10, border: `1px solid ${border}`, borderRadius: 6 }}>
        <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 8 }}>手动添加</div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
          <input placeholder="代码" value={manualSym} onChange={(e) => setManualSym(e.target.value)} style={{ width: 72 }} />
          <label style={{ fontSize: 12, display: "flex", alignItems: "center", gap: 4 }}>
            信号日
            <input type="date" value={manualSignalDate} onChange={(e) => setManualSignalDate(e.target.value)} />
          </label>
          <label style={{ fontSize: 12, display: "flex", alignItems: "center", gap: 4 }}>
            买入日
            <input
              type="date"
              value={manualBuyDate}
              onChange={(e) => setManualBuyDate(e.target.value)}
              title="选填；留空则默认信号日下一交易日"
            />
          </label>
          <input
            placeholder="买入价（选填）"
            value={manualBuy}
            onChange={(e) => setManualBuy(e.target.value)}
            style={{ width: 100 }}
          />
          <button type="button" onClick={() => void manualAdd()}>
            添加
          </button>
          <button type="button" onClick={() => void load(true, true)} disabled={loading}>
            {loading ? "刷新中…" : "刷新涨跌"}
          </button>
          <button
            type="button"
            onClick={() => void refreshScanDaySignals()}
            disabled={loading || signalRefreshBusy}
            title="按每条记录的扫描日，从本地日线重算 Juece 穿越与三指标"
          >
            {signalRefreshBusy ? "重算信号…" : "重算扫描日信号"}
          </button>
          <button
            type="button"
            onClick={() => void load(true, false)}
            style={{ fontSize: 11, marginLeft: 4 }}
            title="仅重载列表，不拉取远端涨跌"
          >
            快速重载
          </button>
        </div>
      </div>

      {msg ? <p style={{ color: "#c62828", fontSize: 12 }}>{msg}</p> : null}

      <style>{`.tracker-body-h-scroll{scrollbar-width:none;-ms-overflow-style:none}.tracker-body-h-scroll::-webkit-scrollbar{display:none;height:0}`}</style>
      <div style={{ marginTop: 8, borderTop: theme === "dark" ? "1px solid #333" : "1px solid #ddd" }}>
        <div
          ref={trackerHeadScrollRef}
          onScroll={() => syncTrackerHorizontalScroll("head")}
          style={{
            flexShrink: 0,
            overflowX: "auto",
            overflowY: "hidden",
            borderBottom: border,
            background: tableBg,
          }}
        >
          <table style={trackerTableStyle}>
            {renderTrackerColGroup()}
            <thead>{renderTrackerHeaderRow()}</thead>
          </table>
        </div>
        <div
          ref={trackerBodyHScrollRef}
          className="tracker-body-h-scroll"
          onScroll={() => syncTrackerHorizontalScroll("body")}
          style={{ overflowX: "auto", overflowY: "visible" }}
        >
          <table style={trackerTableStyle}>
            {renderTrackerColGroup()}
            <tbody>
            {items.map((row) => {
              const sigs = row.triggered_signals ?? [];
              const chartTags = row.chart_tags ?? [];
              const chartTagsLabel = formatChartTagsLabel(chartTags);
              const comment = row.comment ?? "";
              const bestReturnKey = bestReturnColumnKey(row);
              return (
                <tr key={row.id} style={{ borderBottom: `1px solid ${border}` }}>
                  <td style={{ padding: "6px 4px", ...stickyDate, overflow: "hidden", textOverflow: "ellipsis" }}>{row.scan_date}</td>
                  <td style={{ padding: "6px 4px", ...stickySym, overflow: "hidden" }}>
                    <strong>{row.symbol}</strong>
                  </td>
                  <td style={{ padding: "6px 4px", color: dim, fontSize: 11, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }} title={`扫描日 ${row.scan_date} 收盘价`}>
                    {row.scan_close_price?.toFixed(2) ?? "—"}
                  </td>
                  <td style={{ padding: "6px 4px", fontSize: 11, whiteSpace: "nowrap" }} title="实际买入交易日（默认信号日下一交易日）">
                    {row.buy_date || "—"}
                  </td>
                  <td style={{ padding: "6px 4px" }}>
                    {row.buy_price_filled && row.buy_price != null ? (
                      row.buy_price.toFixed(2)
                    ) : (
                      <span style={{ color: "#e65100" }}>待填入</span>
                    )}
                  </td>
                  <td style={{ padding: "6px 4px", fontSize: 11 }}>{row.sell_date || "—"}</td>
                  <td style={{ padding: "6px 4px", fontSize: 11 }}>
                    {row.sell_price != null ? row.sell_price.toFixed(2) : "—"}
                  </td>
                  <td
                    style={{ padding: "6px 4px", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}
                    title={`信号日 ${row.scan_date} 收盘 · D=DIFF · J=Juece（非 JueceA）`}
                  >
                    <span style={{ color: dim, fontSize: 10 }}>{row.scan_date} </span>
                    D={fmtNum(row.diff_value, 2)} / J={fmtNum(row.juece_value, 2)} / S=
                    {fmtNum(row.sat_value, 2)}
                  </td>
                  <td style={{ padding: "6px 4px", overflow: "hidden" }}>
                    {sigs.map((s) => (
                      <span
                        key={s}
                        title={trackerSignalTitle(s)}
                        style={{
                          display: "inline-block",
                          marginRight: 4,
                          marginBottom: 2,
                          padding: "1px 6px",
                          borderRadius: 10,
                          fontSize: 10,
                          background: STATE_TRACKER_SIGNALS.has(s)
                            ? theme === "dark"
                              ? "#2a2a2a"
                              : "#f5f5f5"
                            : theme === "dark"
                              ? "#333"
                              : "#eee",
                          border: STATE_TRACKER_SIGNALS.has(s)
                            ? `1px dashed ${theme === "dark" ? "#666" : "#bbb"}`
                            : undefined,
                        }}
                      >
                        {s}
                      </span>
                    ))}
                  </td>
                  <td
                    style={{
                      padding: "6px 4px",
                      fontSize: 11,
                      color: chartTags.length
                        ? theme === "dark"
                          ? "#f0b27a"
                          : "#b45f06"
                        : dim,
                      whiteSpace: "nowrap",
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                    }}
                    title="加入追踪时保存的形态参考（结构 / 动能标签，可多标签并存）"
                  >
                    {chartTagsLabel}
                  </td>
                  {TRACKER_RETURN_COLUMNS.map(({ key }) => {
                    const f = fmtRet(row[key] as number | null | undefined);
                    const tip = row[key] == null && row.forward_note ? row.forward_note : undefined;
                    const isBest = bestReturnKey === key && row[key] != null;
                    return (
                      <td
                        key={key}
                        style={{
                          padding: "6px 4px",
                          color: isBest ? "#c62828" : f.color,
                          fontWeight: isBest ? 700 : undefined,
                        }}
                        title={tip}
                      >
                        {f.text}
                      </td>
                    );
                  })}
                  <td
                    style={{ padding: "6px 4px", maxWidth: 120 }}
                    title={[comment, row.forward_note].filter(Boolean).join("\n") || undefined}
                  >
                    {comment.length > 20 ? `${comment.slice(0, 20)}…` : comment || (row.forward_note ? "⚠" : "—")}
                  </td>
                  <td style={{ padding: "6px 4px", whiteSpace: "nowrap" }}>
                    <button
                      type="button"
                      onClick={() => onGotoChart(row.symbol)}
                      style={{ marginRight: 4, fontSize: 11 }}
                    >
                      看K线
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setEditId(row.id);
                        setEditScanDate(row.scan_date ?? "");
                        setEditBuy(row.buy_price != null ? String(row.buy_price) : "");
                        setEditBuyDate(row.buy_date ?? "");
                        setEditComment(comment);
                        setEditFollowup(row.followup_note ?? "");
                        setEditSellDate(row.sell_date ?? "");
                        setEditSellPrice(row.sell_price != null ? String(row.sell_price) : "");
                        setEditTags(row.quick_tags ?? []);
                      }}
                      style={{ marginRight: 4, fontSize: 11 }}
                    >
                      编辑
                    </button>
                    <button type="button" onClick={() => void del(row.id)} style={{ fontSize: 11 }}>
                      删除
                    </button>
                  </td>
                </tr>
              );
            })}
            </tbody>
          </table>
        </div>
        <div
          ref={trackerFootScrollRef}
          onScroll={() => syncTrackerHorizontalScroll("foot")}
          style={{
            flexShrink: 0,
            overflowX: "auto",
            overflowY: "hidden",
            borderTop: border,
            background: tableBg,
          }}
        >
          <table style={trackerTableStyle}>
            {renderTrackerColGroup()}
            <thead>{renderTrackerHeaderRow()}</thead>
          </table>
        </div>
      </div>

      {editId != null ? (
        <div
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(0,0,0,0.45)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 50,
          }}
        >
          <div
            style={{
              background: theme === "dark" ? "#222" : "#fff",
              padding: 16,
              borderRadius: 8,
              minWidth: 320,
              maxWidth: 480,
            }}
          >
            <h3 style={{ marginTop: 0 }}>编辑追踪 #{editId}</h3>
            <label style={{ display: "block", fontSize: 12, marginBottom: 8 }}>
              信号日
              <input
                type="date"
                value={editScanDate}
                onChange={(e) => setEditScanDate(e.target.value)}
                style={{ display: "block", width: "100%", marginTop: 4 }}
              />
            </label>
            <label style={{ display: "block", fontSize: 12, marginBottom: 8 }}>
              买入日
              <input
                type="date"
                value={editBuyDate}
                onChange={(e) => setEditBuyDate(e.target.value)}
                style={{ display: "block", width: "100%", marginTop: 4 }}
              />
            </label>
            <label style={{ display: "block", fontSize: 12, marginBottom: 8 }}>
              实际买入价
              <input
                value={editBuy}
                onChange={(e) => setEditBuy(e.target.value)}
                style={{ display: "block", width: "100%", marginTop: 4 }}
              />
            </label>
            <div style={{ display: "flex", gap: 8, marginBottom: 8, flexWrap: "wrap" }}>
              <label style={{ fontSize: 12, flex: 1, minWidth: 140 }}>
                卖出日期
                <input
                  type="date"
                  value={editSellDate}
                  onChange={(e) => setEditSellDate(e.target.value)}
                  style={{ display: "block", width: "100%", marginTop: 4 }}
                />
              </label>
              <label style={{ fontSize: 12, flex: 1, minWidth: 120 }}>
                卖出价
                <input
                  value={editSellPrice}
                  onChange={(e) => setEditSellPrice(e.target.value)}
                  placeholder="实际平仓价"
                  style={{ display: "block", width: "100%", marginTop: 4 }}
                />
              </label>
            </div>
            <label style={{ display: "block", fontSize: 12, marginBottom: 8 }}>
              Comment
              <textarea
                value={editComment}
                onChange={(e) => setEditComment(e.target.value)}
                rows={3}
                style={{ display: "block", width: "100%", marginTop: 4 }}
              />
            </label>
            <div style={{ fontSize: 12, marginBottom: 8 }}>
              快捷标签
              <div style={{ display: "flex", flexWrap: "wrap", gap: 4, marginTop: 4 }}>
                {quickTags.map((t) => (
                  <button
                    key={t}
                    type="button"
                    onClick={() =>
                      setEditTags((prev) => (prev.includes(t) ? prev.filter((x) => x !== t) : [...prev, t]))
                    }
                    style={{
                      fontSize: 11,
                      padding: "2px 8px",
                      background: editTags.includes(t) ? "#c8e6c9" : undefined,
                    }}
                  >
                    {t}
                  </button>
                ))}
              </div>
            </div>
            <label style={{ display: "block", fontSize: 12, marginBottom: 12 }}>
              复盘（事后填写）
              <textarea
                value={editFollowup}
                onChange={(e) => setEditFollowup(e.target.value)}
                rows={2}
                style={{ display: "block", width: "100%", marginTop: 4 }}
              />
            </label>
            <button type="button" onClick={() => void saveEdit()} disabled={editSaving} style={{ marginRight: 8 }}>
              {editSaving ? "保存中…" : "保存"}
            </button>
            <button type="button" onClick={() => setEditId(null)} disabled={editSaving}>
              取消
            </button>
          </div>
        </div>
      ) : null}

      <PerformanceCharts
        theme={theme}
        winRateBars={TRACKER_RETURN_COLUMNS.map((c) => ({
          label: c.label,
          value: ps[c.key.replace("return_", "")]?.winRate ?? null,
        }))}
        monthlyTrend={summary?.monthlyTrend ?? []}
      />
    </div>
  );
}
