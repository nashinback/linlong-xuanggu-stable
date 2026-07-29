/** 分批扫描断点续扫（localStorage，按日线/周线分槽） */

export type ScanInterval = "1d" | "1wk";

export const BATCH_SCAN_JOB_KEY_DAILY = "us-stock-screener:batch-scan-job:1d:v1";
export const BATCH_SCAN_JOB_KEY_WEEKLY = "us-stock-screener:batch-scan-job:1wk:v1";
/** @deprecated 旧版共用 key，启动时迁移 */
export const BATCH_SCAN_JOB_KEY_LEGACY = "us-stock-screener:batch-scan-job:v1";

export type BatchScanJob = {
  pool: string[];
  nextBatchIndex: number;
  bodyTemplate: Record<string, unknown>;
  labelPrefix: string;
  scanBatchSize: number;
  savedAt: number;
};

function jobKey(interval: ScanInterval): string {
  return interval === "1wk" ? BATCH_SCAN_JOB_KEY_WEEKLY : BATCH_SCAN_JOB_KEY_DAILY;
}

export function batchIntervalFromJob(job: BatchScanJob): ScanInterval {
  return String(job.bodyTemplate?.interval ?? "1d") === "1wk" ? "1wk" : "1d";
}

function parseJob(raw: string): BatchScanJob | null {
  try {
    const j = JSON.parse(raw) as BatchScanJob;
    if (!j || !Array.isArray(j.pool) || !j.pool.length || typeof j.nextBatchIndex !== "number") {
      return null;
    }
    if (j.nextBatchIndex < 0) return null;
    if (!j.bodyTemplate || typeof j.bodyTemplate !== "object") return null;
    return j;
  } catch {
    return null;
  }
}

export function loadBatchScanJob(interval: ScanInterval): BatchScanJob | null {
  try {
    const raw = localStorage.getItem(jobKey(interval));
    if (!raw) return null;
    return parseJob(raw);
  } catch {
    return null;
  }
}

export function saveBatchScanJob(interval: ScanInterval, job: BatchScanJob): void {
  try {
    localStorage.setItem(jobKey(interval), JSON.stringify(job));
  } catch {
    /* ignore */
  }
}

export function clearBatchScanJob(interval: ScanInterval): void {
  try {
    localStorage.removeItem(jobKey(interval));
  } catch {
    /* ignore */
  }
}

/** 将旧版单一 key 迁移到对应 interval 槽（仅当新槽为空时） */
export function migrateLegacyBatchScanJob(): void {
  try {
    const raw = localStorage.getItem(BATCH_SCAN_JOB_KEY_LEGACY);
    if (!raw) return;
    const job = parseJob(raw);
    if (!job) {
      localStorage.removeItem(BATCH_SCAN_JOB_KEY_LEGACY);
      return;
    }
    const iv = batchIntervalFromJob(job);
    if (!loadBatchScanJob(iv)) {
      saveBatchScanJob(iv, job);
    }
    localStorage.removeItem(BATCH_SCAN_JOB_KEY_LEGACY);
  } catch {
    /* ignore */
  }
}
