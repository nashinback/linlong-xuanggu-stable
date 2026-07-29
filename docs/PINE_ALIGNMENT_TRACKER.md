# 麟龙三指标 · Pine 对表跟踪（路线 2）

总原则见 **`docs/SPEC_AUTHORITY.md`**。

| 指标 | 权威文档 | 实现入口 | 对表状态 |
|------|-----------|----------|----------|
| 中期方向 | **`docs/MID_AND_SAT_TRADINGVIEW.md`** §一 | `backend/indicators/mid_direction.py` | 已按 Pine 落地；暖机/浮点见该文 §三 |
| 饱和度 | 同上 §二 | `backend/indicators/saturation.py` | 已按 Pine 落地 |
| 决策曲线 **P** | **`docs/DECISION_CURVE_TRADINGVIEW_PARITY.md`** | `backend/indicators/decision_curve_pine.py` | **P01…P24+P25+P26+P27** 已编码；P25/P27 按麟龙文字；与 TV 逐根差见该文 §3 |

---

## 决策曲线 P：子项与代码映射

子项列名与 **`decision_curve_pine.pine_submetric_names()`** 一致。分项矩阵由 **`compute_p_pine_components(ohlcv)`** 返回（含 **`P_total`**，应与 **`compute_p_pine`** 一致）。

| 列名 | 含义（摘要） | Python 辅助函数 |
|------|----------------|------------------|
| `P01_MA_3_5` | 双均线交叉 3/5 | `_ma_score(close,3,5)` |
| `P02_MA_5_10` | 5/10 | `_ma_score(close,5,10)` |
| `P03_MA_12_50` | 12/50 | `_ma_score(close,12,50)` |
| `P04_KDJ` | KDJ 交叉 | `_kdj_score` |
| `P05_MACD` | MACD vs Signal | `_macd_score` |
| `P06_TRIX` | TRIX 拐点 | `_trix_score` |
| `P07_DMI_ADX` | ADX 形态 ±3 | `_dmi_score` |
| `P08_RSI` | RSI 极区 | `_rsi_score` |
| `P09_CCI` | CCI 极区（`dev` 平均绝对偏差） | `_cci_score` |
| `P10_WR` | Williams %R | `_wr_score` |
| `P11_OSC` | 量振荡 | `_osc_score` |
| `P12_MOM` | 动量 | `_mom_score` |
| `P13_DPO` | DPO | `_dpo_score` |
| `P14_BB` | 布林带穿透（**SMA20 ± 2×stdev**；high/low） | `_bb_score` |
| `P15_BRAR` | BRAR（Pine sum 公式；BR>350/AR>180 ±3，《机会交易法》） | `_brar_score` |
| `P16_VR` | VR | `_vr_score` |
| `P17_WVAD` | WVAD | `_wvad_score` |
| `P18_EMV` | EMV | `_emv_score` |
| `P19_OBV` | OBV vs EMA | `_fix_obv` |
| `P20_PVI` | PVI | `_fix_pvi` |
| `P21_NVI` | NVI | `_nvi_score` |
| `P22_MASS` | MASS | `_mass_score` |
| `P23_CVI` | CVI | `_cvi_score` |
| `P24_VHF` | VHF | `_vhf_score`（**>0.3 → +1，<0.3 → -1**，与 Pine / 《机会交易法》一致） |
| `P25_VCI` | 蔡金波幅：涨势凸出 +1 / 跌势凸出 -1 | `_vci_score` |
| `P26_PUCU` | 价量齐升（逆时钟曲线） | `_pucu_score` |
| `P27_CSI` | 商品选择指数 vs 24 日 EMA | `_csi_score` |

**说明**：作者 TradingView Pine 为 **P01…P24+P26**（P25 空缺）；**P25 VCI**、**P27 CSI** 按《机会交易法》/麟龙 **26 项采样**文字补齐，与 **P23 CVI**（作者 TV 专有子项）并存。

---

## 如何导出 CSV 与 TV 对表

### 路径 A：与 K 线页 / 扫描同源（推荐第一步）

在 **`backend`** 目录、使用项目 **`.venv`**（需能访问 Yahoo；失败时可依赖 `backend/.env` 里代理与 Stooq 回退，与线上一致）：

```powershell
cd "你的路径\us-stock-screener\backend"
.\.venv\Scripts\python.exe scripts\dump_p_pine_components.py AAPL --interval 1d --range 6mo -o .\out_pine_dump
```

在 **`-o` 目录**下会生成两个 UTF-8（带 BOM，Excel 友好）文件：

- `AAPL_1d_6mo_ohlcv.csv`：与 **`GET /api/stock/AAPL/data?interval=1d&range=6mo`** 同源的 OHLCV（经 `candles_ohlcv_finite_rows` 过滤）。可导入 TV 或表格，与 TV 自带数据对照是否同源。  
- `AAPL_1d_6mo_p_parts.csv`：列 **`time`** + **P01…P27** + **`P_total`**，与 TV 决策曲线 study 按日对齐用。

**类股代码（带点）**：如 **BRK.B**，Yahoo 上为 **BRK-B**；后端拉数时会自动把 ``.`` 转为 ``-``（与 Stooq ``.us`` 规则一致）。命令行写 **BRK.B** 即可。

脚本：`backend/scripts/dump_p_pine_components.py`（`--help` 查看参数）。

### 路径 B：TradingView 已导出 OHLCV CSV

TV 导出表需含列 **`time` 或 `date`**，以及 **`open, high, low, close`**（可选 **`volume`**）：

```powershell
.\.venv\Scripts\python.exe scripts\dump_p_pine_components.py --input-csv ".\从TV导出的.csv" --label AAPL_TV -o .\out_pine_dump
```

生成文件名形如 **`AAPL_TV_1d_6mo_*`**（`--interval` / `--range` 仍参与文件名，便于标注周期；若与 TV 周期不一致可改参数与 TV 对齐）。

### 若无 TradingView 导出 CSV

**可以**：没有 TV 侧 CSV 时，不必强行做「逐列 diff」；仍建议保留本仓库导出的 **`*_ohlcv.csv` / `*_p_parts.csv`** 作为回归基线（发版前可 diff 自己的 golden 文件）。日后能导出 TV 表或能请人代下时，再按 **`time`** 对齐补做 TV 对表即可。

### 路径 C：已有自拼 DataFrame（高级）

仍可用一行 Python 调用 **`compute_p_pine_components(df).to_csv(...)`**（列名须能被 `decision_curve_pine._coerce_ohlcv` 识别，见源码）。

### 对表动作

在 TV 或表格软件中按 **`time` 对齐**，逐列对比 **`P01_…`～`P27_…` 与 `P_total`**；先锁定**最先系统性偏差**的列，再只改 `decision_curve_pine.py` 里对应 **`_xxx_score`** 或 **`_rma_pine`** / **`_ema`** 暖机语义。

环境变量 **`DECISION_CURVE_LEGACY_24_RULES=1`** 会走旧 24 条占位 **P**，与上表无关，仅用于历史扫描对比。

### 路径 D：先跑本地「基线缺口报告」（推荐每轮迭代后）

当 TV CSV 还没准备好时，先跑稳定样本集，确认 `P` 分布与 `B/A/S/C` 事件频次是否异常；若提供 TV CSV 目录，会自动计算 MAE：

```powershell
cd "你的路径\us-stock-screener\backend"
.\.venv\Scripts\python.exe scripts\run_decision_parity_baseline.py --interval 1d --range 1y
```

输出目录：`backend/out_pine_baseline/`

- `baseline_1d_1y.md`：可读报告（每只股票的行数、P 分布、B/A/S/C 计数、错误）
- `baseline_1d_1y.json`：结构化结果（便于 CI 或后续自动比对）

若你手头有 TV 导出 CSV，可加：

```powershell
.\.venv\Scripts\python.exe scripts\run_decision_parity_baseline.py --tv-csv-dir .\tv_exports
```

脚本会按 `SYMBOL*_tv.csv` 或 `SYMBOL*.csv` 自动匹配，读取列 `time/date + p_total/p + juece` 并给出 `P`、`Juece` 的 MAE。

---

## 迭代记录

| 日期 | 内容 |
|------|------|
| 2026-07-10 | 按作者 Pine「决策曲线」study 还原：**P14** SMA20±2×stdev+high/low；**P15** sum(H,C,L,O) BRAR；**P24** ±1@0.3；**P09** 用 `dev`；**P22** 与 Pine 一致无需改 | `_bb_score`、`_brar_score`、`_vhf_score`、`_cci_score` |
| 2026-07-09 | **P14_BB** 改为 12 周期收盘突破；**P15_BRAR** 改为经典 BR/AR 公式；**P24** 急跌冷却 + 大跌强制清零；新增 **`diagnose_component_gaps.py`** | `_bb_score`、`_brar_score`、`_vhf_score` |
| 2026-07-16 | **P24_VHF** 恢复 Pine / 书本 **±1@0.3**（撤销 +2/0 状态机，与 TV v6 一致） | `_vhf_score` |
| 2026-07-09 | **P24_VHF** 对表修正：由 ±1 改为 **+2/0** 并加 **0.29~0.31** 滞后带；新增 **`validate_tv_juece_samples.py`** + **`test_juece_tv_aapl_samples.py`**（仅需 TV Juece 手工样本） | `_vhf_score` |
| 2026-06-06 | **类股 Yahoo 代码**（**BRK.B→BRK-B**）与 `ohlcv` 同源；**无 TV CSV 时可跳过对表**（见 §「若无 TradingView 导出 CSV」）；路径 A 类股说明 |
| 2026-06-17 | 新增脚本 **`backend/scripts/dump_p_pine_components.py`**（同源拉 Yahoo + 写 `*_ohlcv.csv` / `*_p_parts.csv`；支持 `--input-csv` / `--label`）；`.gitignore` 忽略 `out_pine_dump` 等输出目录 | 本文 §「如何导出」 |
| 2026-06-16 | 新增 **`compute_p_pine_components`**、`_coerce_ohlcv` / `_p_series_dict` 重构；本文作为路线 2 对表入口 | 代码、`SPEC_AUTHORITY` 等 |

更新子项逻辑时：**同步** `pine_submetric_names()`、`_p_series_dict`、`DECISION_CURVE_TRADINGVIEW_PARITY.md` 与本表。
