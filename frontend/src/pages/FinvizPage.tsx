import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { buildCsv, downloadTextFile, timestampForFilename } from "../downloadExport";
import type { UiTheme } from "../scan/types";

type FilterMap = Record<string, Record<string, string>>;

type FinvizScrapeResult = {
  tickers?: string[];
  count?: number;
  csv?: string;
  complete?: boolean;
  pagesDone?: number;
  pagesTotal?: number;
  error?: string | null;
  status?: string;
};

const FINVIZ_TASK_KEY = "us-stock-screener:finviz-task:v1";
const FINVIZ_RESULT_KEY = "us-stock-screener:finviz-result:v1";

function isBrokenFinvizTickerList(tickers: string[]): boolean {
  if (tickers.length < 8 || tickers.length > 80) return false;
  const singles = tickers.filter((t) => t.length === 1);
  return singles.length >= tickers.length * 0.8;
}

function loadFinvizResult(): FinvizScrapeResult | null {
  try {
    const raw = localStorage.getItem(FINVIZ_RESULT_KEY);
    if (!raw) return null;
    const j = JSON.parse(raw) as FinvizScrapeResult;
    const tickers = j?.tickers ?? [];
    if (!tickers.length) return null;
    if (isBrokenFinvizTickerList(tickers)) {
      localStorage.removeItem(FINVIZ_RESULT_KEY);
      return null;
    }
    return j;
  } catch {
    return null;
  }
}

function saveFinvizResult(result: FinvizScrapeResult) {
  try {
    localStorage.setItem(FINVIZ_RESULT_KEY, JSON.stringify(result));
  } catch {
    /* ignore */
  }
}

export type FinvizPageProps = {
  theme: UiTheme;
  dim: string;
  onImportToScan: (symbols: string[]) => void;
  onGotoScan?: () => void;
};

export function FinvizPage({ theme, dim, onImportToScan, onGotoScan }: FinvizPageProps) {
  const [filters, setFilters] = useState<FilterMap>({});
  const [groups, setGroups] = useState<Record<string, string[]>>({});
  const [otherNames, setOtherNames] = useState<string[]>([]);
  const [signals, setSignals] = useState<Array<{ label: string; value: string }>>([]);
  const [signal, setSignal] = useState("");
  const [selected, setSelected] = useState<Record<string, string>>({});
  const [activeGroup, setActiveGroup] = useState("");
  const [loadingFilters, setLoadingFilters] = useState(false);
  const [scraping, setScraping] = useState(false);
  const [taskId, setTaskId] = useState<string | null>(null);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const [result, setResult] = useState<FinvizScrapeResult | null>(() => loadFinvizResult());
  const [msg, setMsg] = useState("");
  const [forceUsaHq, setForceUsaHq] = useState(false);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const border = theme === "dark" ? "#444" : "#ccc";

  const loadMeta = useCallback(async () => {
    setLoadingFilters(true);
    setMsg("");
    try {
      const [fr, sr] = await Promise.all([
        fetch("/api/finviz/filters"),
        fetch("/api/finviz/signals"),
      ]);
      const fj = (await fr.json()) as {
        filters?: FilterMap;
        groups?: Record<string, string[]>;
        other?: string[];
        detail?: string;
      };
      const sj = (await sr.json()) as { signals?: Array<{ label: string; value: string }> };
      if (!fr.ok) throw new Error(fj.detail ?? JSON.stringify(fj));
      setFilters(fj.filters ?? {});
      setGroups(fj.groups ?? {});
      setOtherNames(fj.other ?? []);
      setSignals(sj.signals ?? []);
      const firstGroup = Object.keys(fj.groups ?? {})[0] ?? "其他";
      setActiveGroup(firstGroup);
    } catch (e) {
      setMsg(String(e));
    } finally {
      setLoadingFilters(false);
    }
  }, []);

  useEffect(() => {
    void loadMeta();
  }, [loadMeta]);

  const applyTaskResult = useCallback((j: FinvizScrapeResult & { status?: string }) => {
    const next: FinvizScrapeResult = {
      tickers: j.tickers ?? [],
      count: j.count ?? j.tickers?.length ?? 0,
      csv: j.csv ?? "",
      complete: j.complete,
      pagesDone: j.pagesDone,
      pagesTotal: j.pagesTotal,
      error: j.error,
      status: j.status,
    };
    if ((next.tickers?.length ?? 0) > 0) {
      if (isBrokenFinvizTickerList(next.tickers ?? [])) {
        setMsg("抓取结果异常（疑似 Finviz 页面解析错误），请更新后端后重试");
        return;
      }
      setResult(next);
      saveFinvizResult(next);
    }
    if (j.status === "done" || j.complete) {
      setMsg(`抓取完成：共 ${next.count ?? 0} 只股票`);
    } else if (j.status === "partial") {
      setMsg(
        `部分完成：${next.count ?? 0} 只（${next.pagesDone ?? 0}/${next.pagesTotal ?? 0} 页）${j.error ? ` · ${j.error}` : ""}`,
      );
    } else if (j.status === "error") {
      setMsg(j.error ?? "抓取失败");
    }
  }, []);

  const pollTask = useCallback(
    async (id: string) => {
      const r = await fetch(`/api/finviz/scrape/status/${encodeURIComponent(id)}`);
      const j = (await r.json()) as FinvizScrapeResult & { status?: string; detail?: string };
      if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : JSON.stringify(j));
      const st = String(j.status ?? "");
      if (st === "queued" || st === "running") {
        setProgress({
          done: Number(j.pagesDone ?? j.progress ?? 0),
          total: Number(j.pagesTotal ?? j.total ?? 0),
        });
        return false;
      }
      setScraping(false);
      setTaskId(null);
      setProgress(null);
      try {
        localStorage.removeItem(FINVIZ_TASK_KEY);
      } catch {
        /* ignore */
      }
      if (st === "error") {
        throw new Error(j.error || "抓取失败");
      }
      applyTaskResult(j);
      return true;
    },
    [applyTaskResult],
  );

  useEffect(() => {
    let id: string | null = null;
    try {
      id = localStorage.getItem(FINVIZ_TASK_KEY);
    } catch {
      id = null;
    }
    if (id) {
      setTaskId(id);
      setScraping(true);
      setMsg("检测到进行中的 Finviz 抓取，正在恢复进度…");
    }
  }, []);

  useEffect(() => {
    if (!taskId || !scraping) return;
    let cancelled = false;
    const tick = async () => {
      try {
        const done = await pollTask(taskId);
        if (done && !cancelled) {
          /* scraping cleared in pollTask */
        }
      } catch (e) {
        if (!cancelled) {
          setMsg(String(e));
          setScraping(false);
          setTaskId(null);
          setProgress(null);
          try {
            localStorage.removeItem(FINVIZ_TASK_KEY);
          } catch {
            /* ignore */
          }
        }
      }
    };
    void tick();
    const t = window.setInterval(() => void tick(), 2000);
    pollRef.current = t;
    return () => {
      cancelled = true;
      window.clearInterval(t);
      pollRef.current = null;
    };
  }, [taskId, scraping, pollTask]);

  const groupNames = useMemo(() => [...Object.keys(groups), ...(otherNames.length ? ["其他"] : [])], [groups, otherNames]);

  const activeFilterNames = useMemo(() => {
    if (activeGroup === "其他") return otherNames.filter((n) => n in filters);
    return (groups[activeGroup] ?? []).filter((n) => n in filters);
  }, [activeGroup, filters, groups, otherNames]);

  const runScrape = async () => {
    setScraping(true);
    setMsg("");
    setProgress(null);
    try {
      const r = await fetch("/api/finviz/scrape/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ selected_filters: selected, signal, force_usa: forceUsaHq }),
      });
      const j = (await r.json()) as { taskId?: string; detail?: string };
      if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : JSON.stringify(j));
      if (!j.taskId) throw new Error("未收到 taskId");
      setTaskId(j.taskId);
      try {
        localStorage.setItem(FINVIZ_TASK_KEY, j.taskId);
      } catch {
        /* ignore */
      }
      setMsg("抓取已在后台运行，可切换页面；完成后回到本页即可下载 CSV 或导入股票池。");
      setProgress({ done: 0, total: 0 });
    } catch (e) {
      setMsg(String(e));
      setScraping(false);
      setTaskId(null);
    }
  };

  const tickers = result?.tickers ?? [];
  const [tickerLookup, setTickerLookup] = useState("");

  const tickerLookupMsg = useMemo(() => {
    const q = tickerLookup.trim().toUpperCase();
    if (!q || tickers.length === 0) return "";
    const idx = tickers.indexOf(q);
    if (idx >= 0) return `${q} 在结果中（第 ${idx + 1} / ${tickers.length} 个）`;
    return `${q} 不在当前 ${tickers.length} 只结果中`;
  }, [tickerLookup, tickers]);

  return (
    <div>
      <h2 style={{ fontSize: 16, marginBottom: 8 }}>Finviz 股票筛选</h2>
      <p style={{ fontSize: 12, color: dim, lineHeight: 1.55, marginBottom: 12 }}>
        从 Finviz 按条件抓取股票代码，导出 CSV 或一键导入扫描页「CSV 股票池」。抓取在后台进行，可离开本页，完成后回来保存 CSV。
        <br />
        <strong>Country</strong> 在 Finviz 上指<strong>公司总部所在地</strong>，不是交易所。未勾选下方选项时，<strong>不会</strong>
        自动加 USA 筛选；在纳斯达克交易但总部在海外的股票（如 ABCL）可出现在结果中。若只要总部在美国，请勾选「额外限定总部 USA」或在筛选里选
        Country=USA。若要限定在美交所挂牌，可用 <strong>Exchange</strong> 选 NASDAQ / NYSE / AMEX。
      </p>

      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 12, alignItems: "center" }}>
        <label style={{ fontSize: 12 }}>
          信号
          <select value={signal} onChange={(e) => setSignal(e.target.value)} style={{ marginLeft: 6 }}>
            {signals.map((s) => (
              <option key={s.label} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
        <button type="button" onClick={() => void loadMeta()} disabled={loadingFilters}>
          {loadingFilters ? "加载中…" : "刷新筛选条件"}
        </button>
        <button type="button" onClick={() => void runScrape()} disabled={scraping || loadingFilters}>
          {scraping ? "抓取中…" : "开始抓取"}
        </button>
        <button
          type="button"
          disabled={loadingFilters || Object.keys(selected).length === 0}
          onClick={async () => {
            setMsg("");
            try {
              const st = await fetch("/api/pipeline/status");
              const cur = st.ok ? await st.json() : {};
              const body = {
                finvizFilters: { ...selected },
                priceMin: cur.settings?.priceMin ?? null,
                priceMax: cur.settings?.priceMax ?? null,
                autoStart: Boolean(cur.settings?.autoStart),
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
              setMsg(`已保存 ${Object.keys(selected).length} 项筛选为流水线股票池（见设置 / 自动买点 Tab）`);
            } catch (e) {
              setMsg(String(e));
            }
          }}
        >
          保存为流水线股票池
        </button>
        <label style={{ fontSize: 12, display: "flex", alignItems: "center", gap: 6 }}>
          <input
            type="checkbox"
            checked={forceUsaHq}
            onChange={(e) => setForceUsaHq(e.target.checked)}
          />
          额外限定总部 USA（geo_usa）
        </label>
        {scraping && progress ? (
          <span style={{ fontSize: 12, color: dim }}>
            进度 {progress.done}/{progress.total || "?"}
          </span>
        ) : null}
      </div>

      {groupNames.length > 0 ? (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginBottom: 10 }}>
          {groupNames.map((g) => (
            <button
              key={g}
              type="button"
              onClick={() => setActiveGroup(g)}
              style={{
                fontSize: 11,
                padding: "4px 10px",
                borderRadius: 4,
                border: `1px solid ${border}`,
                background: activeGroup === g ? (theme === "dark" ? "#2e4d32" : "#e8f5e9") : undefined,
                fontWeight: activeGroup === g ? 700 : 400,
              }}
            >
              {g}
            </button>
          ))}
        </div>
      ) : null}

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))",
          gap: 8,
          marginBottom: 12,
          maxHeight: 360,
          overflowY: "auto",
          padding: 8,
          border: `1px solid ${border}`,
          borderRadius: 6,
        }}
      >
        {activeFilterNames.map((name) => {
          const opts = filters[name] ?? {};
          const labels = ["任意 Any", ...Object.keys(opts)];
          const current = Object.entries(opts).find(([, tag]) => selected[name] === tag)?.[0] ?? "任意 Any";
          return (
            <label key={name} style={{ fontSize: 11, display: "block" }}>
              {name}
              <select
                value={current}
                onChange={(e) => {
                  const v = e.target.value;
                  setSelected((prev) => {
                    const next = { ...prev };
                    if (v === "任意 Any") delete next[name];
                    else next[name] = opts[v];
                    return next;
                  });
                }}
                style={{ display: "block", width: "100%", marginTop: 2 }}
              >
                {labels.map((l) => (
                  <option key={l} value={l}>
                    {l}
                  </option>
                ))}
              </select>
            </label>
          );
        })}
      </div>

      {Object.keys(selected).length > 0 ? (
        <p style={{ fontSize: 11, color: dim, marginBottom: 8 }}>
          已选 {Object.keys(selected).length} 项筛选
        </p>
      ) : null}

      {msg ? <p style={{ fontSize: 12, color: scraping ? dim : "#c62828", marginBottom: 8 }}>{msg}</p> : null}

      {tickers.length > 0 ? (
        <div style={{ padding: 10, border: `1px solid ${border}`, borderRadius: 6, opacity: scraping ? 0.85 : 1 }}>
          {scraping ? (
            <p style={{ fontSize: 11, color: dim, marginTop: 0, marginBottom: 8 }}>
              新抓取进行中，下方为上次结果（完成后自动更新）。
            </p>
          ) : null}
          <div style={{ fontWeight: 600, marginBottom: 8 }}>结果：{tickers.length} 只</div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center", marginBottom: 8 }}>
            <label style={{ fontSize: 12 }}>
              查代码是否在结果中
              <input
                value={tickerLookup}
                onChange={(e) => setTickerLookup(e.target.value)}
                placeholder="如 ABCL"
                style={{ marginLeft: 6, width: 88 }}
              />
            </label>
            {tickerLookupMsg ? <span style={{ fontSize: 12, color: dim }}>{tickerLookupMsg}</span> : null}
          </div>
          <p style={{ fontSize: 11, color: dim, marginBottom: 8 }}>
            预览：{tickers.slice(0, 40).join(", ")}
            {tickers.length > 40 ? " …" : ""}
          </p>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            <button
              type="button"
              onClick={() => {
                downloadTextFile(
                  `finviz-${timestampForFilename()}.csv`,
                  result?.csv ?? buildCsv(["Ticker"], tickers.map((t) => [t])),
                );
              }}
            >
              下载 CSV
            </button>
            <button
              type="button"
              onClick={() => {
                onImportToScan(tickers);
                setMsg(`已导入 ${tickers.length} 只到扫描页 CSV 股票池`);
                onGotoScan?.();
              }}
            >
              导入扫描页股票池
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
