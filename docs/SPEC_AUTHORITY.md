# 指标类需求的权威来源（Specification authority）

本仓库中**麟龙三指标**指：

1. **决策曲线**（`decision_curve`：P → Juece / JueceA 及图中记号语义）  
2. **中期方向**（`mid_direction`）  
3. **饱和度**（`saturation`）

## 原则

- **唯一验收标准**：策略作者在 **TradingView** 中发布的 **Pine Script**（由作者提供完整源码）。  
- **不再以 Word / 早期 PRD 文档**作为上述三指标的公式或阈值依据；若旧 PRD 与 Pine 冲突，**以 Pine 为准**。  
- **工程落地**：Python 实现须与对应 Pine **逐项对表**（含 `input` 默认值、位移、na 处理等），并在文档中记录对表版本与日期。**P 各子项导出**：`decision_curve_pine.compute_p_pine_components`，步骤见 **`docs/PINE_ALIGNMENT_TRACKER.md`**。  
- **当前代码状态**：**中期方向线**与**饱和度**已按作者 Pine 在 `mid_direction.py` / `saturation.py` 落地（见 **`docs/MID_AND_SAT_TRADINGVIEW.md`**）。**决策曲线**的 **P** 已由 **`decision_curve_pine.compute_p_pine`** 按 study 的 **P01…P24+P26** 默认计算；与 TV 逐根完全一致仍需你对表微调（`rma`/暖机等）。若需旧占位扫描，设 **`DECISION_CURVE_LEGACY_24_RULES=1`**。

其它功能（Finviz、持仓 CRUD、卖出信号 15 类、买卖区间、扫描编排等）可继续以产品说明与代码注释迭代；若与三指标耦合（例如扫描命中条件），**命中逻辑须与三指标的 TV 定义一致**后再冻结。
