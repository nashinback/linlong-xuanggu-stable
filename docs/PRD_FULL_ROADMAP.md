# PRD v3.0 全量落地路线图（工程跟踪）

与 `docs/DESIGN.md` 对齐。**麟龙三指标**（决策曲线、中期方向、饱和度）的公式与阈值**不以 Word PRD 为准**，而以策略作者提供的 **TradingView Pine** 为唯一权威，见 **`docs/SPEC_AUTHORITY.md`**。**状态**：`Done` | `Partial` | `Todo`。

---

## 产品焦点（2026-07）

**主用途**：麟龙 **买卖点判断**（三指标组合 + Juece B/A/S/C 穿越），不是持仓盈亏记账。

| 模块 | 买入 | 卖出 |
|------|------|------|
| 扫描 | 命中 + 系统推荐（`triBuyHit`） | 命中可含卖讯；**无**扫描页卖推荐面板 |
| 自选 | `buy_scan` | 不做 |
| 持仓 | 可否买入（参考） | **三指标卖** 权威；15 类次要；回测五项折叠 |
| 信号追踪 | B/A 穿越胜率 | 不做 S/C 统计 |
| 回测 | `tri_indicator_buy` 预设 | `tri_indicator_sell` 预设 |

规则权威：**`docs/SANZU_SCAN_RULES.md`** · 自测：**`docs/SELF_TEST.md`** 【2026-07-13】条。

---

## A. 后端 API 与数据

| 项 | 状态 | 说明 |
|----|------|------|
| 三指标 OHLCV + `indicators`（含 `sellSignals`、`priceZones`） | Partial | **三指标以作者 Pine 验收**；`/indicators` 中 **midDirection / saturation / decisionCurve** 的 `series` 与 K 线日期对齐（末至多 **8000** bar）；其余见 `SPEC_AUTHORITY.md` |
| 扫描 SSE + `intersect_with_indicators` | Done | `false` 时对每只成功股推送 `hit`；`true` 时买/卖任一侧三指标组合成立即推送（载荷含 `buyHit` / `sellHit` / `scanDecision`，`indicatorHit`≡`buyHit`） |
| Finviz 预筛 + **SQLite TTL 缓存**（参数 hash） | Partial | `screener/finviz_universe.py` + `string_cache` |
| `GET/POST /api/finviz_filters/*` | Partial | 与 finvizfinance 文案一致 |
| `GET /api/market_data/{symbol}` | Partial | yfinance |
| 持仓 CRUD + enrich（**快照优先**） | Partial | `quote_snapshots` + 调度预热 |
| `POST /api/sell_scan` + catalog + 历史 | Partial | 15 类基线 + **triSellHit** / Juece 卖侧；持仓分层展示 |
| `GET /api/settings` + `PATCH` | Done | `user_prefs` 单行 JSON |
| `GET /api/earnings/{symbol}` | Partial | yfinance + 缓存；K 线摘要 + **持仓顶栏** 14 天内分析 |
| **APScheduler** 持仓行情快照 | Done | `DISABLE_SCHEDULER=1` 关闭 |
| `GET /api/debug/data-db` | Done | |
| 集成测试 / CI | Partial | `pytest` + `pytest.ini`；GitHub Actions **`ci.yml`**（**backend** job；**不再**强制 `SELF_TEST` 同批） |

---

## B. 指标与信号

| 项 | 状态 | 说明 |
|----|------|------|
| 中期方向 / 饱和度 / 决策曲线 | Partial | 三指标均已按作者 Pine 默认落地；决策曲线 **P** 见 `decision_curve_pine.py`，与 TV 暖机/边界需抽样对表 |
| `sell_signals.py`（15 类） | Partial | 非三指标核心；迭代时避免与麟龙三指标 Pine 定义冲突 |
| `price_zones.py` 买卖区间 | Partial | 非三指标核心；可与 Pine/产品说明另表对表 |
| 扫描命中规则可配置 / 预设 | Partial | 扫描页一键预设；`preset_id` 保留 |
| **回测 `tri_indicator_*` 条件** | Done | `backtest/conditions.py` 与 `sanzu_scan_decision` 对齐 |
| **OHLCV 收盘预热 + 扫描缓存** | Done | `jobs/ohlcv_warmup.py`；`GET/POST /api/scan/warmup/*` |

---

## C. 股票池与 Finviz

| 项 | 状态 | 说明 |
|----|------|------|
| **SP500 / NASDAQ100** 网络拉取 + 缓存 | Partial | Wikipedia + pandas；失败回退样本池 |
| **ALL_US / RUSSELL2000** | Partial | **nasdaqtraded 美股列表代理**（非正式 Russell 成员股） |
| `CUSTOM` | Done | |
| Finviz 结果 TTL | Done | 见 A |

---

## D. 前端

| 项 | 状态 | 说明 |
|----|------|------|
| 扫描 / 持仓 / 自选 | Partial | `App.tsx`；**买卖侧分工**见上文「产品焦点」 |
| **扫描 JSON 体** + SSE | Partial | 一键预设 + 高级 JSON 折叠；命中表 **决策/摘要/参考** 分列 |
| **Finviz 预筛** + 条件摘要 + 预设 | Partial | `user_prefs.finvizPresets`（可选；亦支持 CSV 池） |
| **扫描命中虚拟列表** + Finviz 预筛区 | Partial | `SimpleVirtualList`；**「系统推荐 · 买入侧」**（仅 `triBuyHit`）；**参考**列=15 类形态；`localStorage` 恢复 |
| **持仓页** | Partial | 三指标卖顶栏 + **15类参考** 列 + 财报顶栏 + 回测卖出折叠 + 三指标卖优先排序 |
| **回测工具** | Partial | `BacktestPage`；**一键三指标买/卖**（`tri_indicator_*` 与 `sanzu_scan_decision` 一致） |
| **信号追踪** | Partial | 信号日/买入日分离；**B/A** 穿越胜率（不卖 S/C） |
| **K 线** Lightweight Charts | Partial | 「K线」页：**蜡烛 + 决策曲线 + 中期方向 + 饱和度**（`SyncedStockCharts` 四图同轴）；`interval` **1d / 1wk / 60m** + `range`（分钟线 range 受 Yahoo 上限约束）；`/indicators` 三序列对齐；进页与改 range/interval 自动拉取 |
| **K 线 + 决策曲线副图** | Partial | `decisionCurve` 时间轴/十字线联动；B/A/S/C 记号与 Pine `crossover`/`crossunder` 一致；与 TV 数值与记号对表见 **`DECISION_CURVE_TRADINGVIEW_PARITY.md`**（§1.1 **C** 偏少排查） |
| **设置** JSON 编辑 + PATCH | Partial | 与后端 `user_prefs` 同步 |
| **Scan 页提取为独立路由/组件** | Partial | `scan/GreenToRedSatPanel`、`scan/ScanEventLog`、`scan/scanFormat`；主逻辑仍在 `App.tsx` |
| **卖出信号开关 UI 与 prefs 字段对齐** | Partial | `sellSignalToggles` → 15 类参考分；**不**改三指标卖判定 |

---

## E. 运维与质量

| 项 | 状态 | 说明 |
|----|------|------|
| `backend/env.example` | Done | 含调度与缓存 TTL |
| `requirements-smoke.txt` | Done | 含 httpx、lxml、APScheduler（与 main 对齐） |
| 备份脚本与 data.db 说明 | Done | |

---

## 建议迭代顺序

1. ~~股票池 + Finviz 缓存 + 调度 + 财报 + 买卖区间 + 设置 API~~（本轮已接骨架）。  
2. **麟龙三指标：按作者 Pine 逐项落地**（决策曲线 25 子项 → 中期方向 → 饱和度；收录与对表见 `SPEC_AUTHORITY.md` 与 `DECISION_CURVE_TRADINGVIEW_PARITY.md`；**P 分项 CSV 对表**见 **`docs/PINE_ALIGNMENT_TRACKER.md`**）。  
3. **Scan 虚拟列表**与其余产品项。  
4. ~~**K 线更小周期**（如 60m）~~：**60m 已接**（四图联动 + 成交量；分钟线指标标「参考」）。更小周期（15m/5m）与 TV 对表策略可再扩展；决策曲线仍以 **1d** 权威为主。

更新本文档时请同步改状态。
