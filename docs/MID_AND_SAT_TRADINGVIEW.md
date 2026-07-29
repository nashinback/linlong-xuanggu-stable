# 中期方向线 + 饱和度：TradingView（权威）与 Python 对齐说明

总原则见 **`docs/SPEC_AUTHORITY.md`**。以下为作者 Pine v4 摘要与仓库实现对应关系。

---

## 一、麟龙中期方向线（`mid_direction.py`）

**Study 名**：`中期方向线`

| Pine | Python / API |
|------|----------------|
| `EMA12 = ema(close, 12)` | `exp12` |
| `EMA50 = ema(close, 50)` | `exp50` |
| `EMADIFF = EMA12 - EMA50` | `diff` |
| `MB = ema(EMADIFF, 20)` | `mb`（`MidDirectionParams.mb_span=20`） |
| `MB + 1.96 * stdev(EMADIFF, 20)` | `upper`（`band_mult=1.96`，`band_period=20`，`stdev` 用 `ddof=0` 与 TV rolling 对齐） |
| `MB - 1.96 * stdev(EMADIFF, 20)` | `lower` |
| 柱体红绿（DIR 区） | API `trend`：**`diff > 0` → `up`（红）**，**`diff < 0` → `down`（绿）**，否则 `flat` |

**前端 `SyncedStockCharts` 副图（与作者 Pine 图例一致）**：零轴 **Baseline** 填色 = **DIFF**（`EMADIFF`）；**橙实线** = **上轨 `upper`**（`MB + 1.96×stdev(DIFF,20)`）；**蓝实线** = **下轨 `lower`**（`MB − 1.96×…`）。Pine **不单独 plot `MB`**；API 仍返回 `mb` 供核对与扫描规则。

**用法 1～13**（波浪、共振、天罗地网等）为交易解读，不在本仓库自动规则中实现；扫描若使用 `trend`，语义与 **DIFF 与 0 轴** 一致。

**中期方向线 · 区带脱离**（买/卖专项，与 TV study 柱体颜色一致但为仓库扩展规则）：

| 方向 | 模块 | 扫描 `scan_mode` | 规则文档 |
|------|------|------------------|----------|
| 绿区脱离下轨 | `mid_green_detach.py` | `mid_green_detach` | `docs/SANZU_SCAN_RULES.md` |
| 红区脱离上轨 | `mid_red_detach_upper.py` | `mid_red_detach` | 同上（2026-07-22 红区算法简化，绿区未改） |

---

## 二、饱和度（`saturation.py`）

**Study 名**：`饱和度test`（`overlay=true`）

| Pine | Python / API |
|------|----------------|
| `N = input(20, 1..100)` | `SaturationParams.n`；默认可用环境变量 **`SATURATION_N`**（1–100）覆盖 |
| `HighestVol = highest(volume, N)` | `rolling(N).max()` on volume |
| `HighestClose = highest(close, N)` | `rolling(N).max()` on close |
| `(V/C)/(HV/HC)*100 > 100` 即比值 **> 1** | `sat`：**1.0** 为真，**0.0** 为假；无效为 `null` |
| `plotshape` 菱形 | `satSignal`：**`hot`** = 真（作者：可考虑买入），**`neutral`** = 假，**`no_volume`** = 量/价无效或不足 N 根 |

**注意**：旧版「SAT 0～100 + cold/hot 量能带」已替换；卖出信号 **S08（过热）** 已停用，因 TV 语义下「饱和」偏 **买入参考**，非卖出过热。

---

## 三、与 TradingView 仍可能存在的细微差

- **EMA / stdev 暖机**：Pine 与 `pandas` 前几根数值可能有浮点差异；验收以日线后段或固定种子对表为准。  
- **`stdev`**：若你 TV 上发现与 `ddof=0` 不一致，再在 `mid_direction.py` 中单点调整。
