import { Fragment, useCallback, useEffect, useRef, useState } from "react";

import { PerformanceCharts } from "../components/PerformanceCharts";
import { TooltipIcon } from "../components/TooltipIcon";
import type { UiTheme } from "../scan/types";

type BacktestSummary = {
  totalTrades?: number;
  winRate?: number | null;
  avgReturn?: number | null;
  avgHoldDays?: number | null;
  maxWin?: number | null;
  maxLoss?: number | null;
  maxLossStreak?: number;
  stopLossRate?: number | null;
  zeroResultHintZh?: string | null;
  diagnostics?: {
    symbolsAttempted?: number;
    symbolsWithData?: number;
    symbolsWithoutData?: number;
    buySignalBars?: number;
  };
  bySymbol?: Array<{
    symbol: string;
    count: number;
    winRate: number;
    avgReturn: number;
    avgHoldDays?: number;
    best?: number;
    worst?: number;
    trades: Array<Record<string, unknown>>;
  }>;
  monthly?: Array<{ month: string; winRate: number | null }>;
  cumulativeCurve?: Array<{ date: string; equity: number }>;
  signalComboStats?: Array<{ combo: string; count: number; winRate: number }>;
};

export type BacktestPageProps = {
  theme: UiTheme;
  dim: string;
};

const BUY_KEYS = [
  ["tri_indicator_buy", "三指标买（红柱 + sat热 + Juece上穿36/44）"],
  ["mid_red", "中期方向线为红（DIFF > 0）"],
  ["sat_hot", "饱和度饱和（SAT>100，sat_signal=hot）"],
  ["juece_cross_b", "决策曲线上穿 36（B信号）"],
  ["juece_cross_a", "决策曲线上穿 44（A信号）"],
  ["diff_golden_cross", "方向线金叉（DIFF上穿0轴）"],
  ["juece_44_71", "决策曲线在44-71之间"],
] as const;

const SELL_KEYS = [
  ["tri_indicator_sell", "三指标卖（绿柱/MB<0 + sat中性 + Juece下穿56/71）"],
  ["mid_green", "方向线转绿（S-MD-01）"],
  ["juece_cross_s", "Juece 下穿56（S-DC-01）"],
  ["red_divergence", "红柱顶背离（S-MD-03）"],
  ["upper_below_zero", "超买线跌穿零轴（S-MD-02）"],
  ["juece_cross_c", "Juece 下穿71（S-DC-02）"],
] as const;

const BACKTEST_TASK_KEY = "us-stock-screener:backtest-task:v1";
const BACKTEST_FORM_KEY = "us-stock-screener:backtest-form:v1";
const BACKTEST_HISTORY_KEY = "us-stock-screener:backtest-history:v1";
const BACKTEST_LAST_RESULT_KEY = "us-stock-screener:backtest-last-result:v1";
const BACKTEST_HISTORY_MAX = 500;
const BACKTEST_HISTORY_TOP = 3;

type BacktestHistoryEntry = {
  id: string;
  createdAt: number;
  form: BacktestFormState;
  summary: BacktestSummary;
  disclaimer?: string;
};

type BacktestFormState = {
  pool: string;
  symbol: string;
  customSymbols: string;
  rangePreset: string;
  buyLogic: string;
  buy: Record<string, boolean>;
  sell: Record<string, boolean>;
  maxHold: number;
  maxLoss: number;
  maxGain: number | "";
};

const DEFAULT_BUY: Record<string, boolean> = {
  mid_red: true,
  sat_hot: true,
  juece_cross_b: true,
};

const DEFAULT_SELL: Record<string, boolean> = {
  mid_green: true,
  juece_cross_s: true,
};

const ALL_BUY_OFF = Object.fromEntries(BUY_KEYS.map(([k]) => [k, false])) as Record<string, boolean>;
const ALL_SELL_OFF = Object.fromEntries(SELL_KEYS.map(([k]) => [k, false])) as Record<string, boolean>;

const TRI_BUY_PRESET: Record<string, boolean> = {
  ...ALL_BUY_OFF,
  tri_indicator_buy: true,
};

const TRI_SELL_PRESET: Record<string, boolean> = {
  ...ALL_SELL_OFF,
  tri_indicator_sell: true,
};

function loadBacktestForm(): BacktestFormState | null {
  try {
    const raw = localStorage.getItem(BACKTEST_FORM_KEY);
    if (!raw) return null;
    const j = JSON.parse(raw) as BacktestFormState;
    if (!j || typeof j !== "object") return null;
    return j;
  } catch {
    return null;
  }
}

function saveBacktestForm(form: BacktestFormState) {
  try {
    localStorage.setItem(BACKTEST_FORM_KEY, JSON.stringify(form));
  } catch {
    /* ignore */
  }
}

function loadBacktestHistory(): BacktestHistoryEntry[] {
  try {
    const raw = localStorage.getItem(BACKTEST_HISTORY_KEY);
    if (!raw) return [];
    const j = JSON.parse(raw) as BacktestHistoryEntry[];
    return Array.isArray(j) ? j : [];
  } catch {
    return [];
  }
}

function saveBacktestHistoryEntry(entry: BacktestHistoryEntry) {
  try {
    const prev = loadBacktestHistory();
    const next = [entry, ...prev.filter((e) => e.id !== entry.id)].slice(0, BACKTEST_HISTORY_MAX);
    localStorage.setItem(BACKTEST_HISTORY_KEY, JSON.stringify(next));
    void persistHistoryEntryRemote(entry);
    return next;
  } catch {
    return loadBacktestHistory();
  }
}

function deleteBacktestHistoryEntry(id: string): BacktestHistoryEntry[] {
  try {
    const next = loadBacktestHistory().filter((e) => e.id !== id);
    localStorage.setItem(BACKTEST_HISTORY_KEY, JSON.stringify(next));
    return next;
  } catch {
    return loadBacktestHistory();
  }
}

async function persistHistoryEntryToServer(entry: BacktestHistoryEntry): Promise<void> {
  try {
    await fetch("/api/backtest/history", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(entry),
    });
  } catch {
    /* ignore — localStorage 仍保留 */
  }
}

async function deleteHistoryEntryOnServer(id: string): Promise<void> {
  try {
    await fetch(`/api/backtest/history/${encodeURIComponent(id)}`, { method: "DELETE" });
  } catch {
    /* ignore */
  }
}

async function persistLastResultToServer(
  summary: BacktestSummary,
  disclaimer: string,
  form: BacktestFormState,
): Promise<void> {
  try {
    await fetch("/api/backtest/history/last", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ summary, disclaimer, form }),
    });
  } catch {
    /* ignore */
  }
}

async function loadBacktestStateFromServer(): Promise<{
  history: BacktestHistoryEntry[];
  last: { summary: BacktestSummary; disclaimer: string; form: BacktestFormState } | null;
}> {
  try {
    const [hr, lr] = await Promise.all([
      fetch("/api/backtest/history"),
      fetch("/api/backtest/history/last"),
    ]);
    const hj = (await hr.json()) as { items?: BacktestHistoryEntry[] };
    const lj = (await lr.json()) as {
      item?: { summary?: BacktestSummary; disclaimer?: string; form?: BacktestFormState };
    };
    const serverHistory = hr.ok && Array.isArray(hj.items) ? hj.items : [];
    const serverLast =
      lr.ok && lj.item?.summary
        ? {
            summary: lj.item.summary,
            disclaimer: lj.item.disclaimer ?? "",
            form: lj.item.form ?? {
              pool: "SP500",
              symbol: "",
              customSymbols: "",
              rangePreset: "1y",
              buyLogic: "AND",
              buy: DEFAULT_BUY,
              sell: DEFAULT_SELL,
              maxHold: 30,
              maxLoss: 10,
              maxGain: "",
            },
          }
        : null;
    return { history: serverHistory, last: serverLast };
  } catch {
    return { history: [], last: null };
  }
}

async function persistHistoryEntryRemote(entry: BacktestHistoryEntry): Promise<void> {
  try {
    await fetch("/api/backtest/history", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(entry),
    });
  } catch {
    /* 离线时仅保留本机缓存 */
  }
}

async function persistLastResultRemote(
  summary: BacktestSummary,
  disclaimer: string,
  form: BacktestFormState,
): Promise<void> {
  try {
    await fetch("/api/backtest/history/last", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ summary, disclaimer, form }),
    });
  } catch {
    /* ignore */
  }
}

async function deleteHistoryEntryRemote(id: string): Promise<void> {
  try {
    await fetch(`/api/backtest/history/${encodeURIComponent(id)}`, { method: "DELETE" });
  } catch {
    /* ignore */
  }
}

function saveLastBacktestResult(summary: BacktestSummary, disclaimer: string, form: BacktestFormState) {
  const capTrades = (s: BacktestSummary): BacktestSummary => ({
    ...s,
    bySymbol: (s.bySymbol ?? []).map((row) => ({
      ...row,
      trades: (row.trades ?? []).slice(0, 120),
    })),
    cumulativeCurve: (s.cumulativeCurve ?? []).slice(-240),
  });
  const payload = { summary: capTrades(summary), disclaimer, form, savedAt: Date.now() };
  try {
    localStorage.setItem(BACKTEST_LAST_RESULT_KEY, JSON.stringify(payload));
    return;
  } catch {
    /* full payload too large — save further trimmed summary */
  }
  try {
    const trimmed: BacktestSummary = {
      ...capTrades(summary),
      bySymbol: (summary.bySymbol ?? []).map((row) => ({
        ...row,
        trades: (row.trades ?? []).slice(0, 40),
      })),
      cumulativeCurve: (summary.cumulativeCurve ?? []).slice(-120),
    };
    localStorage.setItem(
      BACKTEST_LAST_RESULT_KEY,
      JSON.stringify({ summary: trimmed, disclaimer, form, savedAt: Date.now(), trimmed: true }),
    );
  } catch {
    /* ignore */
  }
}

function loadLastBacktestResult(): {
  summary: BacktestSummary;
  disclaimer: string;
  form: BacktestFormState;
} | null {
  try {
    const raw = localStorage.getItem(BACKTEST_LAST_RESULT_KEY);
    if (!raw) return null;
    const j = JSON.parse(raw) as {
      summary?: BacktestSummary;
      disclaimer?: string;
      form?: BacktestFormState;
    };
    if (!j.summary) return null;
    return {
      summary: j.summary,
      disclaimer: j.disclaimer ?? "",
      form: j.form ?? {
        pool: "SP500",
        symbol: "",
        customSymbols: "",
        rangePreset: "1y",
        buyLogic: "AND",
        buy: DEFAULT_BUY,
        sell: DEFAULT_SELL,
        maxHold: 30,
        maxLoss: 10,
        maxGain: "",
      },
    };
  } catch {
    return null;
  }
}

function historyWinRate(h: BacktestHistoryEntry): number {
  const w = h.summary.winRate;
  return w != null && Number.isFinite(w) ? w : -1;
}

const POOL_LABELS: Record<string, string> = {
  single: "单只",
  SP500: "S&P500",
  NASDAQ100: "NASDAQ100",
  custom: "自定义",
  watchlist: "自选",
  tracker: "追踪器",
};

const RANGE_LABELS: Record<string, string> = {
  "6mo": "6个月",
  "1y": "1年",
  "2y": "2年",
  "3y": "3年",
};

function activeCondLabels(keys: readonly (readonly [string, string])[], on: Record<string, boolean>) {
  return keys.filter(([k]) => on[k]).map(([, label]) => label);
}

function formatHistoryForm(form: BacktestFormState): string {
  const poolLabel =
    form.pool === "single" && form.symbol.trim()
      ? `单只 ${form.symbol.trim().toUpperCase()}`
      : POOL_LABELS[form.pool] ?? form.pool;
  const buyL = activeCondLabels(BUY_KEYS, form.buy).join("、") || "—";
  const sellL = activeCondLabels(SELL_KEYS, form.sell).join("、") || "—";
  const risk = [
    form.maxHold > 0 ? `持有≤${form.maxHold}天` : "持有不限",
    form.maxLoss > 0 ? `止损${form.maxLoss}%` : "止损不限",
    form.maxGain !== "" && form.maxGain > 0 ? `止盈${form.maxGain}%` : "止盈不限",
  ].join(" · ");
  return `${poolLabel} · ${RANGE_LABELS[form.rangePreset] ?? form.rangePreset} · 买(${form.buyLogic}) ${buyL} · 卖 ${sellL} · ${risk}`;
}

export function BacktestPage({ theme, dim }: BacktestPageProps) {
  const [tooltips, setTooltips] = useState<{
    buy?: Record<string, string>;
    sell?: Record<string, string>;
    risk?: Record<string, string>;
    disclaimer?: string;
  }>({});
  const savedForm = loadBacktestForm();
  const savedLast = loadLastBacktestResult();
  const [pool, setPool] = useState(savedForm?.pool ?? savedLast?.form.pool ?? "SP500");
  const [symbol, setSymbol] = useState(savedForm?.symbol ?? "");
  const [customSymbols, setCustomSymbols] = useState(savedForm?.customSymbols ?? "");
  const [rangePreset, setRangePreset] = useState(savedForm?.rangePreset ?? "1y");
  const [buyLogic, setBuyLogic] = useState(savedForm?.buyLogic ?? "AND");
  const [buy, setBuy] = useState<Record<string, boolean>>(savedForm?.buy ?? DEFAULT_BUY);
  const [sell, setSell] = useState<Record<string, boolean>>(savedForm?.sell ?? DEFAULT_SELL);
  const [maxHold, setMaxHold] = useState(savedForm?.maxHold ?? 30);
  const [maxLoss, setMaxLoss] = useState(savedForm?.maxLoss ?? 10);
  const [maxGain, setMaxGain] = useState<number | "">(savedForm?.maxGain ?? "");
  const [running, setRunning] = useState(false);
  const [summary, setSummary] = useState<BacktestSummary | null>(savedLast?.summary ?? null);
  const [disclaimer, setDisclaimer] = useState(savedLast?.disclaimer ?? "");
  const [msg, setMsg] = useState("");
  const [expanded, setExpanded] = useState<string | null>(null);
  const [taskId, setTaskId] = useState<string | null>(null);
  const [progress, setProgress] = useState<{ done: number; total: number; sym: string } | null>(null);
  const [liveDiag, setLiveDiag] = useState<BacktestSummary["diagnostics"] | null>(null);
  const [history, setHistory] = useState<BacktestHistoryEntry[]>(() => loadBacktestHistory());
  const [historyComboExpand, setHistoryComboExpand] = useState<Record<string, boolean>>({});
  const [historyListExpand, setHistoryListExpand] = useState(false);
  const formRef = useRef<BacktestFormState>({
    pool: savedForm?.pool ?? "SP500",
    symbol: savedForm?.symbol ?? "",
    customSymbols: savedForm?.customSymbols ?? "",
    rangePreset: savedForm?.rangePreset ?? "1y",
    buyLogic: savedForm?.buyLogic ?? "AND",
    buy: savedForm?.buy ?? DEFAULT_BUY,
    sell: savedForm?.sell ?? DEFAULT_SELL,
    maxHold: savedForm?.maxHold ?? 30,
    maxLoss: savedForm?.maxLoss ?? 10,
    maxGain: savedForm?.maxGain ?? "",
  });

  useEffect(() => {
    formRef.current = {
      pool,
      symbol,
      customSymbols,
      rangePreset,
      buyLogic,
      buy,
      sell,
      maxHold,
      maxLoss,
      maxGain,
    };
  }, [pool, symbol, customSymbols, rangePreset, buyLogic, buy, sell, maxHold, maxLoss, maxGain]);

  useEffect(() => {
    saveBacktestForm({
      pool,
      symbol,
      customSymbols,
      rangePreset,
      buyLogic,
      buy,
      sell,
      maxHold,
      maxLoss,
      maxGain,
    });
  }, [pool, symbol, customSymbols, rangePreset, buyLogic, buy, sell, maxHold, maxLoss, maxGain]);

  useEffect(() => {
    void (async () => {
      const localHistory = loadBacktestHistory();
      const localLast = loadLastBacktestResult();
      const { history: serverHistory, last: serverLast } = await loadBacktestStateFromServer();

      if (serverHistory.length > 0) {
        setHistory(serverHistory);
        try {
          localStorage.setItem(BACKTEST_HISTORY_KEY, JSON.stringify(serverHistory));
        } catch {
          /* ignore */
        }
      } else if (localHistory.length > 0) {
        setHistory(localHistory);
        for (const e of localHistory) {
          await persistHistoryEntryToServer(e);
        }
      }

      const last = serverLast ?? localLast;
      if (last?.summary) {
        setSummary((prev) => prev ?? last.summary);
        setDisclaimer((prev) => prev || last.disclaimer);
        if (serverLast) {
          saveLastBacktestResult(last.summary, last.disclaimer, last.form);
        }
      }
    })();
  }, []);

  const pollTask = useCallback(async (id: string) => {
    const r = await fetch(`/api/backtest/status/${encodeURIComponent(id)}`);
    const j = await r.json();
    if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : JSON.stringify(j));
    if (j.status === "running" || j.status === "queued") {
      setProgress({
        done: Number(j.progress ?? 0),
        total: Number(j.total ?? 0),
        sym: String(j.currentSymbol ?? ""),
      });
      if (j.diagnostics) setLiveDiag(j.diagnostics);
      return false;
    }
    if (j.status === "error") {
      throw new Error(j.error || "回测失败");
    }
    if (j.status === "cancelled") {
      setSummary(j.summary ?? null);
      setDisclaimer(j.disclaimerZh ?? "");
      setProgress(null);
      setLiveDiag(j.diagnostics ?? j.summary?.diagnostics ?? null);
      setTaskId(null);
      try {
        localStorage.removeItem(BACKTEST_TASK_KEY);
      } catch {
        /* ignore */
      }
      setMsg(j.error || "回测已停止");
      return true;
    }
    setSummary(j.summary ?? null);
    setDisclaimer(j.disclaimerZh ?? "");
    setProgress(null);
    setLiveDiag(j.diagnostics ?? j.summary?.diagnostics ?? null);
    setTaskId(null);
    if (j.status === "done" && j.summary) {
      const entry: BacktestHistoryEntry = {
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        createdAt: Date.now(),
        form: { ...formRef.current },
        summary: j.summary as BacktestSummary,
        disclaimer: j.disclaimerZh ?? "",
      };
      setHistory(saveBacktestHistoryEntry(entry));
      saveLastBacktestResult(j.summary as BacktestSummary, j.disclaimerZh ?? "", formRef.current);
      void persistHistoryEntryToServer(entry);
      void persistLastResultToServer(
        j.summary as BacktestSummary,
        j.disclaimerZh ?? "",
        formRef.current,
      );
    }
    try {
      localStorage.removeItem(BACKTEST_TASK_KEY);
    } catch {
      /* ignore */
    }
    const n = j.summary?.totalTrades ?? 0;
    if (n === 0) {
      setMsg(
        j.summary?.zeroResultHintZh ??
          "回测完成，但未找到符合条件的交易。请确认：① 本机能否拉取 Yahoo OHLCV（代理/.env）；② 买入/卖出条件是否过严；③ 股票池在回测区间内是否有足够历史。",
      );
    } else {
      setMsg(`回测完成：共 ${n} 笔交易。`);
    }
    return true;
  }, []);

  useEffect(() => {
    let id: string | null = null;
    try {
      id = localStorage.getItem(BACKTEST_TASK_KEY);
    } catch {
      id = null;
    }
    if (id) {
      setTaskId(id);
      setRunning(true);
      setMsg("检测到未完成的回测任务，正在恢复进度…");
    }
  }, []);

  useEffect(() => {
    if (!taskId || !running) return;
    let cancelled = false;
    const tick = async () => {
      try {
        const done = await pollTask(taskId);
        if (done && !cancelled) setRunning(false);
      } catch (e) {
        if (!cancelled) {
          setMsg(String(e));
          setRunning(false);
          setTaskId(null);
          setProgress(null);
        }
      }
    };
    void tick();
    const t = window.setInterval(() => void tick(), 2500);
    return () => {
      cancelled = true;
      window.clearInterval(t);
    };
  }, [taskId, running, pollTask]);

  useEffect(() => {
    void fetch("/api/backtest/tooltips")
      .then((r) => r.json())
      .then((j) => setTooltips({ buy: j.buy ?? {}, sell: j.sell ?? {}, risk: j.risk ?? {}, disclaimer: j.disclaimerZh }))
      .catch(() => {});
  }, []);

  const run = useCallback(async () => {
    setRunning(true);
    setMsg("");
    setProgress(null);
    setLiveDiag(null);
    try {
      const symbols =
        pool === "custom"
          ? customSymbols
              .split(/[\n,;\s]+/)
              .map((s) => s.trim().toUpperCase())
              .filter(Boolean)
          : [];
      const body = {
        pool: pool === "SP500" || pool === "NASDAQ100" ? pool : pool,
        symbol: pool === "single" ? symbol.trim().toUpperCase() : undefined,
        symbols,
        range_preset: rangePreset,
        buy_conditions: buy,
        buy_logic: buyLogic,
        sell_conditions: sell,
        max_hold_days: maxHold || null,
        max_loss_pct: maxLoss || null,
        max_gain_pct: maxGain === "" ? null : maxGain,
      };
      const r = await fetch("/api/backtest/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const j = await r.json();
      if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : JSON.stringify(j));
      if (j.taskId) {
        setTaskId(String(j.taskId));
        try {
          localStorage.setItem(BACKTEST_TASK_KEY, String(j.taskId));
        } catch {
          /* ignore */
        }
        const n = Number(j.symbolCount ?? 0);
        setMsg(
          `回测已在后台运行（共 ${n || "?"} 只股票）。可切换页面，稍后回到本页查看进度；需要时可点「停止回测」。`,
        );
        setProgress({ done: 0, total: n, sym: "" });
        return;
      }
      throw new Error("未收到 taskId，请重试");
    } catch (e) {
      setMsg(String(e));
      setRunning(false);
    }
  }, [buy, buyLogic, customSymbols, maxGain, maxHold, maxLoss, pool, rangePreset, sell, symbol]);

  const removeHistoryEntry = useCallback((id: string) => {
    setHistory(deleteBacktestHistoryEntry(id));
    void deleteHistoryEntryOnServer(id);
  }, []);

  const stopBacktest = useCallback(async () => {
    if (!taskId) return;
    try {
      await fetch(`/api/backtest/cancel/${encodeURIComponent(taskId)}`, { method: "POST" });
      setMsg("正在停止回测…");
    } catch (e) {
      setMsg(String(e));
    }
  }, [taskId]);

  const border = theme === "dark" ? "#444" : "#ccc";
  const formLocked = running;

  return (
    <div>
      <h2 style={{ fontSize: 16, marginBottom: 8 }}>回测工具</h2>
      <p style={{ fontSize: 12, color: dim, lineHeight: 1.55, marginBottom: 12 }}>
        在历史数据上模拟买入/卖出规则，统计胜率与收益。买入价为信号次日开盘价，卖出价为信号日收盘价。
      </p>

      <div style={{ padding: 12, border: `1px solid ${border}`, borderRadius: 6, marginBottom: 12 }}>
        <fieldset disabled={formLocked} style={{ border: "none", margin: 0, padding: 0, opacity: formLocked ? 0.72 : 1 }}>
        <div style={{ fontWeight: 600, marginBottom: 8 }}>股票池</div>
        <select value={pool} onChange={(e) => setPool(e.target.value)} style={{ marginBottom: 8 }} disabled={formLocked}>
          <option value="single">单只股票</option>
          <option value="SP500">S&P 500</option>
          <option value="NASDAQ100">NASDAQ 100</option>
          <option value="custom">自定义组合</option>
          <option value="watchlist">我的 Watchlist</option>
          <option value="tracker">信号追踪器中的股票</option>
        </select>
        {pool === "single" ? (
          <input placeholder="代码" value={symbol} onChange={(e) => setSymbol(e.target.value)} style={{ marginLeft: 8 }} />
        ) : null}
        {pool === "custom" ? (
          <textarea
            placeholder="每行一个代码"
            value={customSymbols}
            onChange={(e) => setCustomSymbols(e.target.value)}
            rows={4}
            style={{ display: "block", width: "100%", marginTop: 8 }}
          />
        ) : null}

        <div style={{ fontWeight: 600, margin: "12px 0 8px" }}>回测时间</div>
        <select value={rangePreset} onChange={(e) => setRangePreset(e.target.value)}>
          <option value="6mo">最近 6 个月</option>
          <option value="1y">最近 1 年</option>
          <option value="2y">最近 2 年</option>
          <option value="3y">最近 3 年</option>
        </select>

        <div style={{ fontWeight: 600, margin: "12px 0 8px" }}>
          买入条件
          <select value={buyLogic} onChange={(e) => setBuyLogic(e.target.value)} style={{ marginLeft: 8, fontSize: 12 }}>
            <option value="AND">AND</option>
            <option value="OR">OR</option>
          </select>
        </div>
        <div style={{ marginBottom: 8, display: "flex", flexWrap: "wrap", gap: 8 }}>
          <button
            type="button"
            onClick={() => {
              setBuyLogic("AND");
              setBuy(TRI_BUY_PRESET);
            }}
            style={{ fontSize: 12, padding: "4px 10px" }}
          >
            一键：三指标买
          </button>
          <button
            type="button"
            onClick={() => setSell(TRI_SELL_PRESET)}
            style={{ fontSize: 12, padding: "4px 10px" }}
          >
            一键：三指标卖
          </button>
          <span style={{ fontSize: 11, color: dim, alignSelf: "center" }}>
            与扫描页 triBuyHit / triSellHit 规则一致（见 SANZU_SCAN_RULES）
          </span>
        </div>
        <p style={{ fontSize: 11, color: dim, margin: "4px 0 8px" }}>
          {tooltips.risk?.buy_price_note ?? "买入价格：触发信号当天的下一个交易日开盘价。"}
        </p>
        {BUY_KEYS.map(([k, label]) => (
          <label key={k} style={{ display: "block", fontSize: 12, marginBottom: 4 }}>
            <input
              type="checkbox"
              checked={!!buy[k]}
              onChange={(e) => setBuy((prev) => ({ ...prev, [k]: e.target.checked }))}
            />{" "}
            {label}
            <TooltipIcon text={tooltips.buy?.[k] ?? label} theme={theme} />
          </label>
        ))}

        <div style={{ fontWeight: 600, margin: "12px 0 8px" }}>卖出条件（满足任一即卖）</div>
        {SELL_KEYS.map(([k, label]) => (
          <label key={k} style={{ display: "block", fontSize: 12, marginBottom: 4 }}>
            <input
              type="checkbox"
              checked={!!sell[k]}
              onChange={(e) => setSell((prev) => ({ ...prev, [k]: e.target.checked }))}
            />{" "}
            {label}
            <TooltipIcon text={tooltips.sell?.[k] ?? label} theme={theme} />
          </label>
        ))}
        <p style={{ fontSize: 11, color: dim, margin: "8px 0" }}>
          {tooltips.risk?.sell_price_note ?? "卖出价格：触发卖出信号当天的收盘价。"}
        </p>

        <div style={{ fontWeight: 600, margin: "12px 0 8px" }}>止损 / 止盈</div>
        <label style={{ fontSize: 12, marginRight: 12, display: "inline-flex", alignItems: "center" }}>
          最长持有
          <select value={maxHold} onChange={(e) => setMaxHold(Number(e.target.value))} style={{ marginLeft: 4 }}>
            {[10, 15, 20, 30, 45, 60, 0].map((n) => (
              <option key={n} value={n}>
                {n === 0 ? "不设限" : `${n}天`}
              </option>
            ))}
          </select>
          <TooltipIcon text={tooltips.risk?.max_hold ?? ""} theme={theme} />
        </label>
        <label style={{ fontSize: 12, marginRight: 12, display: "inline-flex", alignItems: "center" }}>
          最大亏损%
          <select value={maxLoss} onChange={(e) => setMaxLoss(Number(e.target.value))} style={{ marginLeft: 4 }}>
            {[5, 8, 10, 15, 20, 0].map((n) => (
              <option key={n} value={n}>
                {n === 0 ? "不设限" : `${n}%`}
              </option>
            ))}
          </select>
          <TooltipIcon text={tooltips.risk?.max_loss ?? ""} theme={theme} />
        </label>
        <label style={{ fontSize: 12, display: "inline-flex", alignItems: "center" }}>
          最大盈利%
          <select
            value={maxGain === "" ? "" : maxGain}
            onChange={(e) => setMaxGain(e.target.value === "" ? "" : Number(e.target.value))}
            style={{ marginLeft: 4 }}
          >
            <option value="">不设限</option>
            {[10, 15, 20, 30, 50].map((n) => (
              <option key={n} value={n}>
                {n}%
              </option>
            ))}
          </select>
          <TooltipIcon text={tooltips.risk?.max_gain ?? ""} theme={theme} />
        </label>

        </fieldset>
        <div style={{ marginTop: 12 }}>
          <button type="button" onClick={() => void run()} disabled={running}>
            {running ? "回测进行中…" : "开始回测"}
          </button>
          {running && taskId ? (
            <button type="button" onClick={() => void stopBacktest()} style={{ marginLeft: 8 }}>
              停止回测
            </button>
          ) : running ? (
            <button type="button" disabled style={{ marginLeft: 8, opacity: 0.6 }}>
              停止回测
            </button>
          ) : null}
          {progress ? (
            <span style={{ marginLeft: 12, fontSize: 12, color: dim }}>
              进度 {progress.done}/{progress.total}
              {progress.sym ? ` · 当前 ${progress.sym}` : ""}
            </span>
          ) : null}
        </div>
        {formLocked ? (
          <p style={{ fontSize: 11, color: dim, margin: "8px 0 0" }}>
            回测进行中：条件已锁定。如需修改请先点「停止回测」。
          </p>
        ) : null}
      </div>

      {msg ? <p style={{ color: "#c62828", fontSize: 12, lineHeight: 1.55 }}>{msg}</p> : null}

      {(running || summary || liveDiag) ? (
        <>
          {running ? (
            <p style={{ fontSize: 12, color: dim, marginBottom: 8, lineHeight: 1.55 }}>
              回测进行中：完成后将显示总交易、胜率、平均收益、按代码汇总、月度胜率与信号组合统计。
              {liveDiag ? (
                <>
                  {" "}
                  实时：已尝试 {liveDiag.symbolsAttempted ?? 0} 只 · 有日线 {liveDiag.symbolsWithData ?? 0} 只 ·
                  买入信号日 {liveDiag.buySignalBars ?? 0} 个
                </>
              ) : null}
            </p>
          ) : null}
          {(summary?.diagnostics ?? liveDiag) && (summary?.totalTrades ?? 0) === 0 && !running ? (
            <p style={{ fontSize: 11, color: dim, marginTop: -6, marginBottom: 12 }}>
              数据诊断：已尝试 {(summary?.diagnostics ?? liveDiag)?.symbolsAttempted ?? 0} 只 · 有日线{" "}
              {(summary?.diagnostics ?? liveDiag)?.symbolsWithData ?? 0} 只 · 买入信号日{" "}
              {(summary?.diagnostics ?? liveDiag)?.buySignalBars ?? 0} 个
            </p>
          ) : null}

      {summary ? (
        <>
          {running ? (
            <p style={{ fontSize: 12, color: dim, marginBottom: 8, lineHeight: 1.55 }}>
              新回测进行中，下方为上次结果；完成后将自动刷新为本轮数据。
            </p>
          ) : null}
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(100px, 1fr))",
              gap: 8,
              marginBottom: 12,
              padding: 10,
              border: `1px solid ${border}`,
              borderRadius: 6,
              opacity: running ? 0.82 : 1,
            }}
          >
            {[
              ["总交易", summary.totalTrades, "符合条件的完整买卖回合数"],
              ["胜率", summary.winRate != null ? `${summary.winRate}%` : "—", "收益>0 的笔数 ÷ 总笔数（按每笔交易统计，非按股票）"],
              ["平均收益", summary.avgReturn != null ? `${summary.avgReturn}%` : "—", "所有交易涨跌幅的算术平均"],
              ["平均持有（天）", summary.avgHoldDays, "每笔持有交易日数的平均"],
              ["最大盈利", summary.maxWin != null ? `${summary.maxWin}%` : "—", "单笔交易最高收益率"],
              ["最大亏损", summary.maxLoss != null ? `${summary.maxLoss}%` : "—", "单笔交易最低收益率（多为负）"],
              ["连亏次数", summary.maxLossStreak, "按时间顺序统计的最长连续亏损笔数（跨所有股票）"],
              ["止损占比", summary.stopLossRate != null ? `${summary.stopLossRate}%` : "—", "因止损规则平仓的笔数占比"],
            ].map(([k, v, tip]) => (
              <div key={String(k)} title={String(tip)}>
                <div style={{ fontSize: 11, color: dim }}>{k}</div>
                <div style={{ fontWeight: 700 }}>{v ?? "—"}</div>
              </div>
            ))}
          </div>
          <p style={{ fontSize: 11, color: dim, lineHeight: 1.55, margin: "0 0 12px" }}>
            说明：胜率 = 盈利笔数 ÷ 总笔数；「最佳/最差」为单只股票在回测期内各笔交易的最高/最低收益率，不是胜率计算依据。
            下方「按代码」表格中的胜率、均收益为该股票全部回合的汇总。明细中「信号日」为条件成立日，「买入日」为次日开盘价成交日（与扫描页一致）。
          </p>

          <table style={{ width: "100%", fontSize: 12, borderCollapse: "collapse", marginBottom: 12 }}>
            <thead>
              <tr style={{ borderBottom: `1px solid ${border}` }}>
                {[
                  ["代码", ""],
                  ["次数", ""],
                  ["胜率", ""],
                  ["均收益", ""],
                  ["均持有(天)", ""],
                  ["最佳", "该股票单笔最高收益%"],
                  ["最差", "该股票单笔最低收益%"],
                  ["", ""],
                ].map(([h, tip]) => (
                  <th key={h || "act"} style={{ textAlign: "left", padding: 4 }} title={tip || undefined}>
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(summary.bySymbol ?? []).map((row) => (
                <Fragment key={row.symbol}>
                  <tr style={{ borderBottom: `1px solid ${border}` }}>
                    <td style={{ padding: 4 }}>{row.symbol}</td>
                    <td>{row.count}</td>
                    <td>{row.winRate}%</td>
                    <td>{row.avgReturn}%</td>
                    <td>{row.avgHoldDays}</td>
                    <td>{row.best}%</td>
                    <td>{row.worst}%</td>
                    <td>
                      <button type="button" onClick={() => setExpanded(expanded === row.symbol ? null : row.symbol)}>
                        {expanded === row.symbol ? "收起" : "明细"}
                      </button>
                    </td>
                  </tr>
                  {expanded === row.symbol ? (
                    <tr>
                      <td colSpan={8} style={{ padding: 8, fontSize: 11 }}>
                        {(row.trades ?? []).map((t, i) => (
                          <div key={i}>
                            {String(t.signal_date ?? t.entry_date)} 信号 → {String(t.entry_date)} 买入 →{" "}
                            {String(t.exit_signal_date ?? t.exit_date)} 卖出 · {String(t.return_pct)}% ·{" "}
                            {String(t.exit_reason)}
                          </div>
                        ))}
                      </td>
                    </tr>
                  ) : null}
                </Fragment>
              ))}
            </tbody>
          </table>

          <PerformanceCharts
            theme={theme}
            title="信号组合胜率（按出现次数）"
            winRateBars={(summary.signalComboStats ?? []).slice(0, 5).map((c) => ({
              label: c.combo.slice(0, 12),
              value: c.winRate,
            }))}
            monthlyTrend={summary.monthly ?? []}
          />

          {(() => {
            const combos = [...(summary.signalComboStats ?? [])].sort(
              (a, b) => (b.winRate ?? -1) - (a.winRate ?? -1),
            );
            const top3 = combos.slice(0, 3);
            const showAll = historyComboExpand.__current__;
            const visible = showAll ? combos : top3;
            if (!combos.length) return null;
            return (
              <div style={{ marginBottom: 12, padding: 10, border: `1px solid ${border}`, borderRadius: 6 }}>
                <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 8 }}>买入信号组合 · 按胜率排序</div>
                <table style={{ width: "100%", fontSize: 12, borderCollapse: "collapse" }}>
                  <thead>
                    <tr style={{ borderBottom: `1px solid ${border}` }}>
                      {["组合", "笔数", "胜率", "均收益"].map((h) => (
                        <th key={h} style={{ textAlign: "left", padding: 4 }}>
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {visible.map((c) => (
                      <tr key={c.combo} style={{ borderBottom: `1px solid ${border}` }}>
                        <td style={{ padding: 4 }}>{c.combo}</td>
                        <td>{c.count}</td>
                        <td>{c.winRate}%</td>
                        <td style={{ fontWeight: 600 }}>{c.avgReturn}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {combos.length > 3 ? (
                  <button
                    type="button"
                    style={{ marginTop: 8, fontSize: 12 }}
                    onClick={() =>
                      setHistoryComboExpand((prev) => ({ ...prev, __current__: !prev.__current__ }))
                    }
                  >
                    {showAll ? "收起组合" : `展开全部 ${combos.length} 个组合`}
                  </button>
                ) : null}
              </div>
            );
          })()}

          <p style={{ fontSize: 11, color: dim, marginTop: 16, fontStyle: "italic" }}>
            {disclaimer || tooltips.disclaimer || "历史回测结果不代表未来表现，仅供参考。"}
          </p>
        </>
      ) : running ? (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(100px, 1fr))",
            gap: 8,
            marginBottom: 12,
            padding: 10,
            border: `1px solid ${border}`,
            borderRadius: 6,
            opacity: 0.75,
          }}
        >
          {["总交易", "胜率", "平均收益", "平均持有", "最大盈利", "最大亏损"].map((k) => (
            <div key={k}>
              <div style={{ fontSize: 11, color: dim }}>{k}</div>
              <div style={{ fontWeight: 700 }}>—</div>
            </div>
          ))}
        </div>
      ) : null}
        </>
      ) : null}

      <div style={{ marginBottom: 16, marginTop: 16, padding: 10, border: `1px solid ${border}`, borderRadius: 6 }}>
        <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 8 }}>回测历史（保存在本机数据库，重启后仍可见）</div>
        {history.length === 0 ? (
          <p style={{ fontSize: 12, color: dim, margin: 0 }}>完成回测后会自动记录条件与汇总结果；最多保留 500 次。</p>
        ) : (
          <>
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              {[...history]
                .sort((a, b) => historyWinRate(b) - historyWinRate(a))
                .slice(0, historyListExpand ? history.length : BACKTEST_HISTORY_TOP)
                .map((h) => {
                  const combos = [...(h.summary.signalComboStats ?? [])].sort(
                    (a, b) => (b.winRate ?? -1) - (a.winRate ?? -1),
                  );
                  const showAll = historyComboExpand[h.id];
                  const visible = showAll ? combos : combos.slice(0, 3);
                  return (
                    <div
                      key={h.id}
                      style={{
                        padding: 8,
                        borderRadius: 4,
                        background: theme === "dark" ? "#1a1a1a" : "#fafafa",
                        border: `1px solid ${border}`,
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 8 }}>
                        <div style={{ fontSize: 11, color: dim, marginBottom: 4 }}>
                          {new Date(h.createdAt).toLocaleString()}
                        </div>
                        <button
                          type="button"
                          onClick={() => removeHistoryEntry(h.id)}
                          style={{ fontSize: 11, flexShrink: 0 }}
                        >
                          删除
                        </button>
                      </div>
                      <div style={{ fontSize: 12, lineHeight: 1.5, marginBottom: 6 }}>{formatHistoryForm(h.form)}</div>
                      <div style={{ fontSize: 12, display: "flex", flexWrap: "wrap", gap: 12 }}>
                        <span>交易 {h.summary.totalTrades ?? 0}</span>
                        <span>胜率 {h.summary.winRate != null ? `${h.summary.winRate}%` : "—"}</span>
                        <span>均收益 {h.summary.avgReturn != null ? `${h.summary.avgReturn}%` : "—"}</span>
                        <span>均持有 {h.summary.avgHoldDays ?? "—"}天</span>
                        <button
                          type="button"
                          style={{ fontSize: 11, padding: 0, border: "none", background: "none", color: theme === "dark" ? "#90caf9" : "#1565c0", cursor: "pointer" }}
                          onClick={() => {
                            setSummary(h.summary);
                            setDisclaimer(h.disclaimer ?? "");
                            setExpanded(null);
                            setMsg("已加载该次历史回测结果到上方汇总区（含交易明细）。");
                          }}
                        >
                          查看汇总
                        </button>
                      </div>
                      {combos.length > 0 ? (
                        <table style={{ width: "100%", fontSize: 11, borderCollapse: "collapse", marginTop: 8 }}>
                          <thead>
                            <tr>
                              <th style={{ textAlign: "left", padding: 2 }}>盈利组合 TOP</th>
                              <th style={{ textAlign: "left", padding: 2 }}>笔数</th>
                              <th style={{ textAlign: "left", padding: 2 }}>胜率</th>
                              <th style={{ textAlign: "left", padding: 2 }}>均收益</th>
                            </tr>
                          </thead>
                          <tbody>
                            {visible.map((c) => (
                              <tr key={c.combo}>
                                <td style={{ padding: 2 }}>{c.combo}</td>
                                <td style={{ padding: 2 }}>{c.count}</td>
                                <td style={{ padding: 2 }}>{c.winRate}%</td>
                                <td style={{ padding: 2 }}>{c.avgReturn}%</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      ) : null}
                      {combos.length > 3 ? (
                        <button
                          type="button"
                          style={{ marginTop: 6, fontSize: 11 }}
                          onClick={() =>
                            setHistoryComboExpand((prev) => ({ ...prev, [h.id]: !prev[h.id] }))
                          }
                        >
                          {showAll ? "收起" : `展开全部 ${combos.length} 个组合`}
                        </button>
                      ) : null}
                    </div>
                  );
                })}
            </div>
            {history.length > BACKTEST_HISTORY_TOP ? (
              <button
                type="button"
                style={{ marginTop: 10, fontSize: 12 }}
                onClick={() => setHistoryListExpand((v) => !v)}
              >
                {historyListExpand
                  ? "收起历史"
                  : `展开全部 ${history.length} 次回测（按胜率排序，当前显示 TOP ${BACKTEST_HISTORY_TOP}）`}
              </button>
            ) : null}
          </>
        )}
      </div>
    </div>
  );
}
