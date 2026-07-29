# 决策曲线：TradingView（权威）与本仓库的对照

> 麟龙三指标以作者 Pine 为准，总述见 **`docs/SPEC_AUTHORITY.md`**。本文依据 TradingView **「决策曲线」** study（Pine v4）整理；**中期方向、饱和度** 见 **`docs/MID_AND_SAT_TRADINGVIEW.md`**。

## 1. 与当前实现一致的部分

| 项目 | TradingView（您的脚本） | 本仓库 |
|------|-------------------------|--------|
| **P** | `P01+…+P24+P25+P26+P27`（P25 VCI、P27 CSI 按麟龙 26 项文字补齐；作者 TV 原稿无 P25） | 默认 **`decision_curve_pine.compute_p_pine`**；可选 **`DECISION_CURVE_LEGACY_24_RULES=1`** 回退 24 条占位布尔 |
| **Juece / JueceA** | `(36+P)*1.36`，`ema(Juece,5)` | `decision_curve.compute_decision_frame`；括号/展开式见 `DECISION_JUECE_*` 环境变量 |
| **柱下 B/A** | `crossover(Juece,36/44)` | 前端 `DecisionCurveChart` |
| **柱上 S/C** | `crossunder(Juece,56/71)`（同 `crossover(56/71,Juece)`） | 前端 `DecisionCurveChart` / `juecePinePlotcharMarkers` |
| **hline 36/44/56/71** | 图中参考 | `meta.referenceLines` 与前端穿越记号、虚线横轴一致（B/A/S/C） |

**产品备注（2026-06）**：OHLC 与 TV 对齐后，本仓库 **Juece** 与 TV 仍可能有差异；TradingView 未单独画出 **P** 时，以本仓库 **P + 公式** 为准；若当前差值在可接受范围内，可优先迭代其它功能，仍以 Pine 为长期权威。

### 1.1 柱上 **C（71）** 等记号与「少 C」排查

- **Pine 语义**：柱上 **S / C** 对应 **`ta.crossunder(Juece, 56)`**、**`ta.crossunder(Juece, 71)`**（与 **`ta.crossover(56/71, Juece)`** 等价）：上一根 **Juece ≥ 线**，当根 **Juece < 线**。前端 **`juecePinePlotcharMarkers`** 与此一致。
- **为何 TV 上 C 更多、本端偏少**：  
  1. **Juece 数值与 TV 仍有差**（**P** 子项暖机、`na`、边界等）→ 本端 **Juece 峰值常达不到 71**，则不会出现「从 ≥71 跌到 <71」的 **C** 穿越。  
  2. **（已修）API 曾只返回末 320 根决策曲线**：在 **2y / max** 等长区间下，早期出现过 **C** 的日期根本不在序列里，图上自然「几乎没有 C」。现改为与 K 线对齐，最多返回末 **8000** 根（见 **`decision_curve_rows_for_api`**），仍可与 TV 全历史对表时存在窗口差。
- **对表建议**：同一标的、同一 **1d**、同一 **`range`**，导出 **`dump_p_pine_components.py`** 与 TV CSV 对 **P / Juece**（见 **`PINE_ALIGNMENT_TRACKER.md`**）。

### 1.2 同根多穿越时的主标签口径（扫描/前端统一）

- 单根 K 上可能同时满足多条穿越（例如 `72.74 -> 57.35` 同时满足 **C** 与 **S**）。
- 为避免 UI 同时出现多个主决策导致歧义，`scanDecision` 统一采用单标签优先级：
  - **`C > S > B > A`**
- 该优先级仅用于“主标签展示/筛选”，底层布尔字段 `buyHit/addHit/sellHit/clearHit` 仍保留，可用于明细与回归。
- 相关实现：
  - 后端：`screener/juece_cross_events.py::scan_decision_from_juece_cross`
  - 前端：`scan/scanFormat.ts::normalizeDecision`（兼容历史 `buy+add` / `sell+clear` 数据）

## 2. `Juece` 括号与 `P` 合成

- **Pine**：`Juece = (36 + P) * 1.36`。
- **默认后端**：同上；展开式设 **`DECISION_JUECE_LINEAR_FORM=1`**（或 **`DECISION_JUECE_LEGACY_PARENTHESES=0`**）。

## 3. `P` 的构成与 TV 差说明

- **Pine（作者 TV）**：`P01+…+P24+P26`（无 P25）；**本仓库另补 P25 VCI、P27 CSI**（《机会交易法》26 项采样），共 **27 子项**。
- **Python**：`backend/indicators/decision_curve_pine.py` 逐项移植；与 TV 在 **`rma`/`ema` 暖机、`stdev`/`dev`、除零与 `na`** 上仍可能有细微差，需以实盘对表校准。
- **分项导出**：`compute_p_pine_components(ohlcv)` → DataFrame（列 `P01_…`～`P27_…` + `P_total`），与 TV 按列对表步骤见 **`docs/PINE_ALIGNMENT_TRACKER.md`**。
- **DPO**：`barsback = 21//2 + 1`（=11），`dpo = close - ma[11]`（本实现为 `close - sma21.shift(11)` 语义）。
- **MASS / EMV / NVI** 等边界条件与 Pine 一致方向实现，见源码注释。

## 4. 绘图与配色（仅文档）

- TV：`plot(Juece)` fuchsia，`plot(JueceA)` green；前端配色为自有主题。

## 5. 中期方向、饱和度

见 **`docs/MID_AND_SAT_TRADINGVIEW.md`**（已实现）。

---

*本文件随 Pine 变更更新；源码以作者 TradingView 发布版本为准。*
