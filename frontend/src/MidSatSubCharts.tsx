/**
 * 中期方向 / 饱和度 API 点类型（与 GET /api/stock/.../indicators 一致）。
 * 图表已并入 SyncedStockCharts，与 K 线、决策曲线共用时间轴。
 */

export type MidDirectionApiPoint = {
  time?: string | null;
  exp12?: number | null;
  exp50?: number | null;
  diff?: number | null;
  mb?: number | null;
  upper?: number | null;
  lower?: number | null;
  trend?: string | null;
};

export type SaturationApiPoint = {
  time?: string | null;
  sat?: number | null;
  satSignal?: string | null;
};
