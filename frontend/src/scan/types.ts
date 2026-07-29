export type UiTheme = "light" | "dark";

export type LogLine = { t: number; text: string };

/** SSE hit 行，供虚拟列表展示 */
export type ScanHitRow = {
  key: string;
  symbol: string;
  urgency_score: number;
  indicatorHit: boolean;
  buyHit: boolean;
  addHit: boolean;
  sellHit: boolean;
  clearHit: boolean;
  triBuyHit: boolean;
  triSellHit: boolean;
  greenToRedSatHit: boolean;
  midGreenDetachHit?: boolean;
  midGreenDetachConsecutiveDays?: number;
  midRedDetachUpperHit?: boolean;
  midRedDetachConsecutiveDays?: number;
  jueceCrossLabels: string[];
  scanMode: string;
  scanDecision: string;
  p: number | null;
  signalSummary: string;
  /** 15 类卖出参考信号（形态库），仅 tooltip / 次要展示 */
  sellRefSignals?: string[];
  /** K 线形态参考（不改 triBuyHit） */
  descendingStructure?: boolean;
  ascendingStructure?: boolean;
  bounceUnconfirmed?: boolean;
  bounceConfirmed?: boolean;
  pullbackUnconfirmed?: boolean;
  ascendingExhaustion?: boolean;
  chartTagsZh?: string[];
  /** 加入信号追踪器用 */
  scanDate?: string;
  scanClosePrice?: number | null;
  diff?: number | null;
  juece?: number | null;
  sat?: number | null;
};

/** 专项扫描：末根满足绿转红 / sat热 / sat刚出现 之一的分解行 */
export type GrsPartialRow = {
  key: string;
  symbol: string;
  greenToRed: boolean;
  satHot: boolean;
  satAppeared: boolean;
  greenToRedSatHit: boolean;
  diff: number | null;
  sat: number | null;
};

export type ScanLastMeta = {
  mode: string;
  poolLabel: string;
  running: boolean;
  symbolCount?: number;
  interval?: "1d" | "1wk";
  scanFinished?: boolean;
} | null;

export type WarmupStatus = {
  running?: boolean;
  universe?: string;
  total?: number;
  done?: number;
  ok?: number;
  failed?: number;
  cacheHits?: number;
  missSkipped?: number;
  messageZh?: string;
  trigger?: string;
  finishedAt?: number | null;
};

export type WarmupConfig = {
  enabled?: boolean;
  universe?: string;
  scheduleEtZh?: string;
  warmupCacheTtlHours?: number;
  ohlcvCacheTtlHours?: number;
  parallel?: number;
  noteZh?: string;
};

export type ScanCacheStats = {
  total?: number;
  cacheReady?: number;
  missMarked?: number;
  needFetch?: number;
  postClose?: boolean;
  intraday?: boolean;
  sessionDay?: string;
  expectedBarDate?: string;
  noteZh?: string;
};

export type ScanHitFilter = "all" | "triBuy" | "triSell" | "jueceBuy" | "grs";
