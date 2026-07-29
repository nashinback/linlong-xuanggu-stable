# 扫描：麟龙三指标组合规则（买 / 卖）

实现见 **`backend/screener/sanzu_scan_decision.py`**（三指标组合）与 **`backend/screener/juece_cross_events.py`**（Juece 穿越，与 TV Pine 一致）。

## Juece 穿越（末根 K 线，权威信号）

| 事件 | 条件（上一根 → 当根） | 含义 |
|------|----------------------|------|
| **B** | Juece ≤ 36 且 当根 > 36 | 买入 |
| **A** | Juece ≤ 44 且 当根 > 44 | 加仓 |
| **S** | Juece ≥ 56 且 当根 < 56 | 卖出 |
| **C** | Juece ≥ 71 且 当根 < 71 | 清盘 |

扫描默认（`intersect_with_indicators: true`）在末根出现 **B/A/S/C 任一穿越**，或三指标组合成立时推送 `hit`。

SSE 字段：`buyHit`≡B、`addHit`≡A、`sellHit`≡S、`clearHit`≡C；`jueceCross` / `jueceCrossLabels`；`triBuyHit` / `triSellHit` 为三指标组合。

## 三指标组合（triBuyHit / triSellHit）— 三条件须**同时**满足

### 买入 `triBuyHit`

| 条件 | 标准 |
|------|------|
| 中期方向 | `trend == "up"`（EMA12−EMA50 > 0，红柱） |
| 饱和度 | `satSignal == "hot"` |
| 决策曲线 | 末根 **Juece 上穿 36（B）或上穿 44（A）** |

### 卖出 `triSellHit`

| 条件 | 标准 |
|------|------|
| 中期方向 | `trend == "down"` **或** `MB < 0`（绿柱或黄线跌破 0 轴） |
| 饱和度 | `satSignal == "neutral"`（有量未 hot；`no_volume` 不算卖） |
| 决策曲线 | 末根 **Juece 下穿 56（S）或下穿 71（C）** |

> 不再使用「末根 Juece > 36 即买 / < 56 即卖」的快照近似。

## 专项扫描 `scan_mode: green_to_red_sat`

池内末根同时满足：

1. **绿转红**：中期 DIFF 由 ≤0 转为 >0  
2. **饱和度 hot**：末根 `sat=1`（`sat_signal=hot`）

> 旧版要求 sat **0→1 同一天**（极严，全网常 0 命中）请用 `scan_mode: green_to_red_sat_strict`。

SSE `done.summary.greenToRedSatDiag` 会给出绿转红只数 / sat热只数 / 命中数漏斗。

## 专项扫描 `scan_mode: mid_green_detach`（绿区脱离下轨）

实现：`backend/indicators/mid_green_detach.py`；扫描页可分批扫 CSV / 全市场。

池内**末根**同时满足（`gap = DIFF − lower`）：

| # | 条件 |
|---|------|
| 1 | **绿区**：`DIFF < 0` |
| 2 | **回升**：末根 `DIFF` > 前一根 |
| 3 | **间距拉大**：`gap` > 前一根 `gap` |
| 4 | **曾贴轨**：前 `hug_lookback=6` 根内 `min(gap) ≤ hug_thr`，`hug_thr = max(0.015, \|lower\| × 0.12)` |
| 5 | **脱离足够明显**：`gap ≥ max(prior_max × 1.35, prior_min + hug_thr × 0.5)` |

含义：绿柱下行贴下轨后，末根开始抬头、与下轨间距明显拉大 → 阶段低点参考（买侧）。

SSE：`midGreenDetachHit`；`midGreenDetachConsecutiveDays`（交易日，跨周末不断档）；`scanDecision = mid_green_detach`。

---

## 专项扫描 `scan_mode: mid_red_detach`（红区脱离上轨）

实现：`backend/indicators/mid_red_detach_upper.py`；扫描页可分批扫 CSV / 全市场；持仓 `sell_scan` 亦计算 `midRedDetachUpperHit` 用于粉色告警。

池内**末根**同时满足（`gap = upper − DIFF`，与绿区 `DIFF − lower` 对称）：

| # | 条件 |
|---|------|
| 1 | **红区**：`DIFF > 0` |
| 2 | **回落**：末根 `DIFF` < 前一根 |
| 3 | **间距拉大**：`gap` > 前一根 `gap` |
| 4 | **曾贴轨**：前 `hug_lookback=6` 根内 `min(gap) ≤ hug_thr`，`hug_thr = max(0.015, \|upper\| × 0.12)` |
| 5 | **脱离足够明显**：`gap ≥ max(prior_max × 1.35, prior_min + hug_thr × 0.5)` |

**周末**：末根若为美东周六/周日则不命中；`midRedDetachConsecutiveDays` 仅计交易日，跨周末不断档。

含义：红柱冲高贴上轨后，末根开始回落、与上轨间距明显拉大 → 阶段高点卖出参考；条件仍满足时**可连续多日命中**。

### 算法变更记录（2026-07-22）

| 项目 | 旧规则（至 2026-07-21） | 现规则 |
|------|-------------------------|--------|
| 红区脱离 | 与绿区对称：贴轨 6 根 + 间距 ≥ `prior_max × 1.35` | 固定 0.5 跨入（仅首日） |
| 绿区脱离 | 贴轨 + `detach_ratio` | **未改** |
| 连续命中天数 | 恒为 1 | 交易日累加（跨周末不断档） |

**停用信号**（末根任一成立即不再命中）：`DIFF ≤ 0`；`DIFF` 不再回落；未满足贴轨/脱离阈值；`gap` 不再增大；末根为周末。

**示例 MSFT（日线，本地缓存）**：2026-06-05 起连续命中至 06-09（6/6–6/7 周末不计），`midRedDetachConsecutiveDays` 至 06-09 为 **3**。

SSE：`midRedDetachUpperHit`；`midRedDetachConsecutiveDays`；`scanDecision = mid_red_detach`。

---

## 产品口径：各页职责（2026-07）

| 页面 | 麟龙买点 | 麟龙卖点 | 15 类形态库 |
|------|----------|----------|-------------|
| **扫描命中** | 决策 / 摘要列 | 可出现在决策/摘要 | **参考**列（`urgency_score` + `sellRefSignals`） |
| **系统推荐 · 买入侧** | 仅 `triBuyHit` | — | — |
| **自选** | `buy_scan` | 不做 | — |
| **持仓** | 可否买入（次要） | **权威**：`triSellHit` / 卖S / 清盘C；**参考**：`midRedDetachUpperHit`（红区脱离上轨） | **15类参考**列（次要） |
| **信号追踪** | B/A 穿越胜率 | 不做 S/C 统计 | — |
| **回测** | `tri_indicator_buy` | `tri_indicator_sell` | 可另勾五项卖出条件 |

回测 **`tri_indicator_buy` / `tri_indicator_sell`** 实现见 **`backend/backtest/conditions.py`**，逻辑与本文三指标组合节一致。

## 形态参考标签（不改 triBuyHit / triSellHit）

扫描命中 SSE 附带 **`chartTagsZh`**，仅供决策过滤：

| 标签 | 条件 |
|------|------|
| **下降结构** | 近 20 日最高价、最低价线性回归斜率均 &lt; 0（一浪低于一浪） |
| **上升结构** | 近 20 日最高价、最低价线性回归斜率均 &gt; 0（一浪高于一浪） |
| **反弹未确认** | 末根 `MB < 0`，或 DIFF 翻红 ≤ 3 根 |
| **反弹确认** | 末根 `MB ≥ 0` 且 DIFF 翻红 ≥ 4 根（与反弹未确认互斥） |
| **回调未确认** | 末根 `MB > 0` 且 DIFF 翻绿 1–3 根 |
| **上升乏力** | 上升结构 + 饱和度非 hot + 末根 DIFF&gt;0 且连续 3 根柱缩短 |

同一标的可同时命中多个标签（例如上升结构 + 回调未确认）。

实现：`backend/screener/chart_context_tags.py`。
