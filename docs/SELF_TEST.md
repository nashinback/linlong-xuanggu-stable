# 全量自测手册（us-stock-screener）

本文是**整个软件**的手动 + 自动化自测说明。路径 **`你的路径`** 请换成本机目录（例如 `c:\zhugu\app developement\麟龙选股\us-stock-screener`）。

---

## 一、新功能快速测试

> **维护约定（必遵守）**  
> 1. 每次加入 **新功能** 后，把该功能的自测步骤 **整段复制到本节最上面**（**新条目始终在最前**，便于你每次只测新东西）。  
> 2. 每条开头加 **`【YYYY-MM-DD】`**。  
> 3. 本节只保留「近期新功能」即可；条目过期可删除，或把稳定步骤下沉到后文固定章节，并在 **「十三、自测文档变更速览」** 留一行摘要。  
> 4. **GitHub CI**：**不再**因改 `backend/` / `frontend/` 而强制同批改本文（2026-06 起仅跑 **pytest**）。**建议**在发版、对外演示或交接前仍按上三条维护；本地可选：`python scripts/check_self_test_doc.py <base> <head>`（仅提示，exit 1 不阻断 push）。

### 【2026-07-13】买卖判断口径：扫描「参考」列 / 持仓三指标卖 / 财报顶栏 / 回测三指标预设

**目的**：软件主用途是 **麟龙买卖点判断**（三指标 + Juece 穿越），不是盈亏记账。各页分工：

| 页面 | 买入侧 | 卖出侧 |
|------|--------|--------|
| **扫描** | 决策/摘要 = 麟龙；系统推荐仅 `triBuyHit` | 命中表可有卖讯；**无**单独「扫描卖推荐」面板 |
| **自选** | 可否买入 + 参考价 | **不做**卖出扫描 |
| **持仓** | 可否买入（次要） | **麟龙三指标卖** 权威；15 类仅参考；回测五项默认折叠 |
| **信号追踪** | B/A 穿越胜率 | **不做** S/C 卖出侧统计（请看持仓） |
| **回测** | 可一键 **三指标买** | 可一键 **三指标卖**（与 `sanzu_scan_decision.py` 一致） |

**步骤（扫描命中表）**：

1. **「扫描」** → 跑完一批命中 → 看 **「扫描命中」** 表。  
2. **决策** 列：Juece 穿越主标签（`C>S>B>A`）或 **三指标买/卖** 文案。  
3. **摘要** 列：麟龙组合摘要（`buildScanHitLinchongSummary`），与决策同源。  
4. **参考** 列（原「紧迫度」）：15 类卖出形态加权分；悬停 **参考** 徽章可看 `sellRefSignals` 明细——**非** `triSellHit`。  
5. 列说明区应写清：**决策/摘要 = 麟龙**；**参考 = 15 类形态库**。

**步骤（持仓）**：

1. **「持仓」** → **刷新（行情+卖出扫描）**。  
2. 表头 **15类参考**（非紧迫度）：分数来自 15 类形态库，悬停有说明。  
3. **麟龙三指标卖** 列 + 顶部红色 **「麟龙三指标 · 卖出提示」**：`triSellHit` / 卖S / 清盘C 为权威卖点。  
4. 橙色 **「回测集中卖出 · 参考」** 默认 **收起**；展开后见五项回测卖出条件末根触发。  
5. 表格排序：**三指标卖 → 卖S → 清盘C** 优先，其次 15 类参考分。  
6. **财报提醒（14 天内）** 顶栏：完整分析；行内 **财报** 仅日期（避免重复）。  
7. 顶栏财报 **综合参考** 为规则引擎统计，**不覆盖** 三指标卖信号。

**步骤（回测）**：

1. **「验证」→「回测工具」** → 买入/卖出条件区点 **「一键：三指标买」** / **「一键：三指标卖」**。  
2. 期望仅勾选 `tri_indicator_buy` 或 `tri_indicator_sell`（规则见 **`docs/SANZU_SCAN_RULES.md`**）。  
3. 跑小池回测 → 有交易记录或合理的 `zeroResultHintZh`。

**步骤（信号追踪 · 口径更正）**：

1. **「验证」→「信号追踪器」** → **Juece 买入信号胜率** 表仅 **B/A**（买入B、加仓A），**不含** S/C。  
2. 列说明：卖出 S/C 请在 **持仓** 页看三指标卖提示。

**期望**：扫描不再出现「决策写买、参考列像卖」的混淆；持仓卖点层级清晰；回测预设与扫描规则一致；追踪器不卖侧胜率表。

---

### 【2026-07-11】扫描日课 + 信号追踪 B/A 胜率 / 重算扫描日信号

**目的**：（1）**扫描日课**：扫描页顶部蓝色卡片，固定流程「预热 → SP500/CSV 系统推荐扫描 → 命中加追踪 → 验证页看胜率」；一键 **「日课 · SP500 分批扫」** / **「日课 · CSV 池」**。（2）**信号追踪**：**「重算扫描日信号」** 按每条记录的扫描日从本地 OHLCV 重算 Juece 穿越；汇总区 **B/A 买入穿越胜率表**（与所选持有周期一致；**不含** 卖 S/C，见 **【2026-07-13】** 条）。

**步骤（日课）**：

1. **「扫描」** 页最上方见 **「扫描日课」** 卡片，四步清单有 ✓/…/! 状态。  
2. 可选点 **「仅预热」** 或下方紫色 **收盘预热** → 步骤①变 ✓。  
3. 点 **「日课 · SP500 分批扫」** → 事件日志含 `[日课]` → 扫描完成后步骤②③变 ✓，命中表有数据。  
4. 在命中行点 **「追踪」** → **「验证 → 信号追踪器」** 或日课区 **「打开信号追踪器」**。

**步骤（追踪增强）**：

1. **「验证」→「信号追踪器」** → 若有含 B/A 穿越的记录，见 **「Juece 买入信号胜率（B/A）」** 表。  
2. 点 **「重算扫描日信号」** → 提示更新条数 → 信号列与 K 线扫描日穿越一致（非状态标签「方向红柱」）。  
3. 切换胜率下拉 **1周/1月** → B/A 表随之更新。

**期望**：日课一键可启动 SP500 分批扫；追踪器可批量重算信号；B/A 表笔数/胜率合理（无数据时显示 —）；**不出现** S/C 卖出侧胜率行。

---

### 【2026-06-23】扫描页：收盘预热 + 一键预设 + Finviz 组合保存；K 线页财报摘要；自选股「看 K线」

**目的**：（1）**收盘预热**：美东收盘后（或手动）把 **ALL_US** 等池的日线写入本地 SQLite，白天全网/专项扫描读缓存显著加速。（2）**扫描预设**：SP500 / ALL_US / Finviz 一键按钮；高级 JSON 折叠。（3）**Finviz 预设**：筛选组合 **保存/加载/删除**（`user_prefs.finvizPresets`）。（4）**K 线页**：加载时并行请求 **`GET /api/earnings/{symbol}`**，在图表上方显示 Yahoo 财报相关日期。（5）**自选股**：每行 **「看 K线」** 跳转并加载该代码。

**步骤（预热）**：启动后端（未设 `DISABLE_SCHEDULER=1`）→ **「扫描」** 页紫色卡片 **「收盘预热」** → 点 **「立即预热」** → 进度条到 100% 或 **「刷新状态」** 见成功数 → 再跑 **「分批扫完全市场」** 或专项扫描，日志中 `cache` 命中应增多、单只更快。

**步骤（预设）**：**「扫描」** → 点 **「系统推荐 · SP500」**（或 ALL_US / Finviz）→ 无需改 JSON 即开始 SSE 扫描 → 命中表与 **「系统推荐 · 买入侧」** 有数据。Finviz 区选好条件 → **保存当前组合** → 刷新页面 → **加载** 刚存的名字 → 条件恢复。

**步骤（财报）**：**「K线」** → 输入 `AAPL` → **「加载 K 线 + 三指标」** → 图表上方出现灰色 **「财报相关日期（Yahoo）：…」**（无数据时提示「未返回日历」；需 Yahoo 可访问）。

**步骤（自选 K 线）**：**「自选股」** → 添加 `MSFT` → 点该行 **「看 K线」** → 自动切到 **「K线」** 并加载 `MSFT`。

**期望**：预热进度可刷新；预设扫描能完成；财报行有文案或明确无数据；自选跳转 K 线且代码正确。

---

### 【2026-07-08】Juece 主标签优先级统一：`C > S > B > A`（后端判定 + 前端展示）

**目的**：同一根 K 线可能同时跨越多条阈值（如 `clear` 与 `sell` 同时成立）。为保证扫描命中列表、推荐区、CSV 导出口径一致，`scanDecision` 统一为**单主标签**，优先级：**`C > S > B > A`**；历史组合值（`buy+add`、`sell+clear`）在前端显示时自动归一。

**步骤**：

1. 跑一次扫描，确保命中中出现 Juece 事件。  
2. 找到同根可能多触发样本（例如 Juece 从 `>71` 直接跌到 `<56`）。  
3. 检查 **扫描命中列表**「决策」列、**系统推荐区**、**导出 CSV 的决策列**。  
4. 期望主标签只显示一个，且按优先级：`clear` 覆盖 `sell`，`sell` 覆盖 `buy`，`buy` 覆盖 `add`。

**期望**：前后端与导出结果一致，不再出现 `buy+add` / `sell+clear` 作为主标签。

---

### 【2026-06-06】K 线页 / 扫描 / 持仓：**批量价格区间** `POST /api/stock/batch_price_zones` + 扫描「买入参考」+ 持仓「卖出参考」列

**目的**：（1）**扫描页**「系统推荐 · 买入侧」已有代码列表，用户需**今日适宜买入价带**。（2）**持仓页**有 **15类参考** 与麟龙三指标卖，用户需**参考卖出价带**。**现法**：后端 **`indicators/price_zones.py`** 日线快照（与 **`/stock/{sym}/indicators`** 中 **`priceZones`** 同源），新 **`POST /api/stock/batch_price_zones`**：`symbols` 去重至多 25、**信号量 4** 并发拉 OHLCV；**`ohlcv_range` 空**则用 **`SCAN_OHLCV_RANGE`**（与扫描默认一致）。前端：**扫描**绿框内 **「刷新买入价格区间」**；**持仓**橙框 **「加载卖出参考区间」** + 表列 **参考卖出区间**（未加载前灰字提示）。

**步骤**：**扫描**→ 跑完扫描且有绿色推荐 → 点 **刷新买入价格区间** → 表出 **买入参考区间** 与 **模型末收**。**持仓**→ **刷新（行情+卖出扫描）** → **加载卖出参考区间** → 表列 **参考卖出区间** 有 USD 下沿~上沿；换仓/改代码后需再点加载。

---

### 【2026-06-06】K 线页：中期 / 饱和度 **文字栏**随十字光标（与 OHLC、Juece 同源 **`jueceHover.time`**）+ DIFF **实心艳红/绿** 填充

**目的**：（1）**K 线** 顶行 **OHLC**、**决策区** **Juece/JueceA** 已随 **`jueceHover`** / **`applyCrosshairFromTime`** 按虚线日切换，**中期方向、饱和度** 标题下原先仍只显示 **末根**。**现法**：**`useMidByTime` / `useSatByTime`** 按 `YYYY-MM-DD` 建 Map；**`midLegendRow` / `satLegendRow`**＝存在 **`jueceHover`** 时取该日 **API 点**，否则 **lastMid / lastSat**；文案含 **「十字光标：YYYY-MM-DD」** 或 **「末根日期：…」**，以及 **trend、DIFF、UPPER、LOWER、MB·EMA12·EMA50**、**satSignal、sat**；该日无指标点时提示 **「该日无中期数据」/「该日无饱和度数据」**，数值为 **—**（**`fmtNum`**）。（2）中期 **DIFF** **`BaselineSeries`**：**上/下填充** 改为 **同色双键高不透明**（观感接近 **实心艳红 / 艳绿**），**DIFF 图例数字** 按正负 **红 / 绿**（**`SyncedStockCharts.tsx`**）。

**步骤**：「K线」→ 在 **K / 决策 / 中期 / 饱和** 任一副图主区（含透明输入层）移动十字线 → **中期、饱和度** 说明段 **日期与各数值** 与 **同一交易日** 的蜡烛、决策读数一致；移出图区清除光标后 → 两栏恢复 **末根日期** 与末根数；目视中期 **零轴上红、下绿** 为 **实心块**（非极淡渐变）。

---

### 【2026-06-06】K 线页：**左键拖动**四图同步平移（**每张图 host 顶透明输入层** + **`document` `mousemove`/`mouseup`** + **`handleScroll: false`**）

**目的**：**lightweight-charts 4.2** 在 **内部 canvas** 上收 **`mousedown`** 做内置拖滚；仅在父级或 **`chartElement()`** 上 **`mousedown` 捕获**，在 Edge/Chrome/Firefox 下仍常**抢不过子 canvas**，表现为**只有 K 线能拖、下面三图拖不动**。**现法**：在 **`createChart` 的 host**（`elC` / `elD` / `elM` / `elS`）**最上层**追加 **`position:absolute; inset:0; z-index:60`** 的透明 **`div`**（`touch-action:none`），在该层 **`mousedown` capture** 上 **`beginDragPanFromChart` + `stopImmediatePropagation`**，从物理上先于 canvas 收到按下；**滚轮**（capture + K/D 的 bubble **`onWheelC`/`onWheelD`**）、**双击价轴条复位 Y** 也挂在该层，并**移除**原绑在 **`chartElement()`** 上的 wheel/dblclick。十字线在层上 **`mousemove`**：用 **`timeScale().coordinateToTime(x)`** + **`applyCrosshairFromTime`** 驱动四图与 **OHLC、Juece、中期/饱和度文字栏** 读数（库内 **`subscribeCrosshairMove`** 仍保留作补充路径）。**`syncAllChartWidths()` 之后双 `requestAnimationFrame`** 再挂层，排在 **Juece DOM overlay**（`pointer-events:none`、`z-index:4`）之后。host 设 **`position:relative`**。拖移仍用 **`document` capture `mousemove`/`mouseup`**（移出某一图后不断拖）；**不再用 `e.buttons & 1`** 结束拖拽。建图后 **`applyOptions({ handleScroll: false })`** 关库内置滚/拖（4.2 将 `false` 展开为各向全关）。**已移除** **`chartsStackRef` 整列 `mousedown` 捕获**（由输入层取代）。**补充（时间窗与贯穿竖线）**：副图 **`timeScale().applyOptions(barSpacing/rightOffset/…)`** 后须 **`pushFollowersViewportFromC`**：**决策 + 中期 + 饱和度** 均用主图 **`getVisibleLogicalRange`→`setVisibleLogicalRange`**（与 K **同留白、缩放一致**）；中期/饱和度图内增加与 **蜡烛同日序列** 的 **不可见 `LineSeries`（`candleTimelineAnchorPts`）**，使与 K **同一逻辑 bar 轴**（否则仅 `setVisibleRange` 会贴边、轴与上两图不齐）。失败时中/饱和退回 **`getChartCPlotEdgeTimeRange`**。**`scheduleSettleVisibleToChartC`**：有逻辑窗时 **四副图** 均比 **逻辑窗**；遇 **`isSyncing()`** 须 **`requestAnimationFrame` 重试**（最多约 240 帧）。透明层 **`coordinateToTime`** 对 **x** 按 **绘图区宽度**夹紧。

**步骤**：「K线」→ 在 **K / 决策 / 中期 / 饱和** 任一副图 **主区**（非最右价轴条）**按住左键左右拖** → 四图时间窗一起平移，**松手后保持**；在 **决策 / 中期 / 饱和** 主区按下并拖（可移到其他图上方）须 **四图同步平移**，**不得**再现「只有 K 动」；价轴条上拖 → 不应平移时间窗。DevTools  Elements 中各图容器末子节点可见 **`data-synced-chart-input`** 透明层。

---

### 【2026-06-06】K 线页：十字线日期贴**视口底** + 中期 X 轴与主图对齐（`barSpacing` 等）+「历史长度」说明

**目的**：（1）日期胶囊改 **`position:fixed`** + **`scroll`/`resize`** 用 **`chartsStackRef` 左缘 + 栈内 `sharedRulerPx`** 重算横坐标，使标签始终在**当前屏幕最下沿**与虚线对齐。（2）中期与上下图 **X 刻度错位**：在 **`from/to` 已同步** 后从 **`chartC.timeScale().options()`** 取 **`barSpacing`/`rightOffset` 等** 写到副图；**四图初始 `width` 统一为 `layoutW`**。（3）**决策 S**：overlay **顶区 `topPad`** 加大 + 与 B/A 同套的 **X 窄图居中**。（4）**App**：**历史长度** `title` + 文段说明 **range 与拖动的关系**。

**步骤**：「K线」→ 滚页到副图区 → 十字线日期仍在**视口底部**；中期与 K 线 **竖格对齐**；决策顶 **S** 不挤出图；悬停「历史长度」见提示。（**左键拖移** 验收见**上条**）

---

### 【2026-06-06】K 线页：四图 X 轴同步（`subscribeVisibleTimeRangeChange` 无参）+ 决策 B/A 夹紧 + 贯穿虚线底端日期（TV 式）

**目的**：**lightweight-charts 4.x** 的 **`subscribeVisibleTimeRangeChange` 回调不传 `visibleRange`**，原先依赖首参 `tr` 的同步几乎不生效，**捏合/拖拽/滚轮后** 各图 **`getVisibleRange()` 易漂移**。已改为 **`requestAnimationFrame`** 内用 **主图 `chartC`** 再对齐副图（`scheduleSettleVisibleToChartC`）。**补充（2026）**：**仅 `chartC` 订阅** `subscribeVisibleTimeRangeChange` 并向下 **`setVisibleRange`**；**副图不再订阅**——否则副图在松手/舍入后回调里用仍贴在末根的 `tr` **回写主图**，主图拖移会弹回末根日。**`propagateVisibleFromChartC` 不得在 `isSyncing()` 时直接 return**（`setVisibleLogicalRange` 在 `beginSync` 内会同步触发回调，否则副图收不到主图时间窗）。**捏合 X** 以在 **主图** 上操作为准（副图捏合如需全图同步可再议）。决策 **★+字母** overlay：对 **`timeToCoordinate` 的 X 做边距夹紧**（考虑 `translateX(-50%)`），避免 **B/A 落到右价轴外**。整列 **`chartsStackRef` 最底端** 在十字线有效时显示 **黑底白字日期条**（与 TV 十字线底端时间类似），**长页滚到饱和度区** 仍能读当前光标日。

**步骤**：「K线」→ 在 **K/决策/中期/饱和** 主区 **滚轮缩放、横向平移、触控板捏合** 多次 → 四图 **同一竖网格/同一时间窗**；决策图最右缘记号 **不挤进价轴窄条**；移动十字线后 **滚到页面最下** → **整列最下方** 仍见 **与虚线对齐的日期胶囊**。

---

### 【2026-06-18】K 线页：K 线隐库竖线 + 四图右价轴 `minimumWidth` 同步（贯穿线与魔力点重合）

**目的**：**K 线** 仍画 **`crosshair.vertLine`** 时与 **共享贯穿虚线** 叠成 **双竖虚线**；各图 **右侧价轴宽度不一** 时，**同一时间** 在副图上的 **`timeToCoordinate` X 与主图差几像素**，魔力点按 **本图** 刻度画在柱心，虚线却按 **主图** 算 → **圆点常偏在虚线右侧**。已：**`chartC` 也 `vertLine.visible: false`**（四图竖线仅共享层）；在 **`syncAllChartWidths` 后 `requestAnimationFrame`** 取 **`max(chart.priceScale('right').width())`** 为各图 **`minimumWidth`**；**`applySharedRuler` 仅用 `chartC.timeToCoordinate(time)`**（去掉各图 `param.point.x` 分支）。共享层 **`translateX(-0.5px)`** 减轻 `borderLeft` 半像素偏移。

**步骤**：「K线」→ K 线区 **只一根** 竖虚线；在决策/中期/饱和度上对准柱或 **sat 尖峰** → **圆点在虚线上**。

---

### 【2026-06-18】K 线页：`SyncedStockCharts` 十字线回调 `try/finally` 断裂致 Vite 无法编译

**目的**：`onCrossC`～`onCrossS` 的 **`try` 未各自闭合**（`finally { xhDepth--; }` 与函数收尾 `};` 丢失），多段回调被拼进同一 `try`，Vite/Babel 报 **`Missing catch or finally clause`**；**`chartC.subscribeCrosshairMove(onCrossC)`** 亦丢失，K 线十字线不触发联动。已恢复四回调完整结构及 **`chartC` 订阅**。

**步骤**：`frontend` 目录 **`npm run dev`** → 控制台无上述解析错误；打开「K线」页 → 十字线与四图联动、贯穿虚线正常。

---

### 【2026-06-17】K 线页：贯穿虚线 X 与 K 柱/副图魔力点对齐（`chartElement` + 四图等宽）

**目的**：早期用 **`candleElRef` 外框** 或 **`param.point.x`** 与 **`timeToCoordinate`** 混算导致偏移。**现以【2026-06-18】** 为准：**主图 `timeToCoordinate` + 四图等宽 + 右价轴 `minimumWidth` 同步 + K 线隐 `vertLine`**；本节保留作背景，验收见 **上条 2026-06-18**。

**步骤**：见 **上条【2026-06-18】**。

---

### 【2026-06-17】K 线页：决策 / 中期 / 饱和度关闭库内置竖十字线（消除「双虚线」）

**目的**：**`chartsStackRef` 上的共享贯穿竖虚线** 与各副图 **lightweight-charts 默认 `crosshair.vertLine`** 同时绘制，**决策、中期方向、饱和度** 上出现 **两条错开的竖虚线**。已在 **`chartD` / `chartMid` / `chartSat`** 的 `createChart` 中设置 **`crosshair.vertLine: { visible: false, labelVisible: false }`**，**横线 `horzLine` 与价格标签保留**。**K 线 `chartC` 仍保留**库内置竖线（时间轴读数主要在上图）。

**步骤**：「K线」加载 → 在 **决策 / 中期 / 饱和度** 主图区移动十字线 → **每块区域竖直方向仅一根虚线**（与整列共享线对齐），无「重影」。

---

### 【2026-06-17】K 线页：贯穿虚线在「中期 / 饱和度」主图区随十字线更新（四图 `subscribeCrosshairMove`）

**目的**：此前仅 **K 线、决策** 图调用 `subscribeCrosshairMove` 更新 `sharedRulerPx`，鼠标在 **中期方向、饱和度** 上移动时 **整列竖虚线不跟新**（或看似只在一层）。现已为 **`chartMid` / `chartSat`** 同样订阅；并用 **`syncCandleCrosshairAtTime` / `syncDecisionCrosshairAtTime` / `syncMidCrosshairAtTime` / `syncSatCrosshairAtTime`** 在四图间对齐十字线（`xhDepth` 防递归）。与 **「下条【2026-06-16】虚线 DOM 叠层」** 一并验收。

**步骤**：「K线」→ 加载有数据的标的 → 鼠标在 **中期**、**饱和度** 主图区（非最右侧价轴窄条）左右移动十字线 → **自上而下同一 X 的竖虚线**与 K 线一致；顶部 **OHLC / Juece** 读数随时间变化；**中期 / 饱和度文字栏** 与光标日一致（**第一节**「中/饱和文字栏」条）。

---

### 【2026-06-16】K 线页：中期方向副图对齐 TV（DIFF 零轴区 + 橙 UPPER + 蓝 LOWER）

**目的**：与作者 Pine「中期方向线」一致：**DIFF** 相对零轴 **上红下绿** **范围图**（现为 **高不透明实心观感** 填充，非极淡渐变）；**橙实线 = `upper`（UPPER）**、**蓝实线 = `lower`（LOWER）**（`MB ± 1.96×stdev(DIFF,20)`，见 `docs/MID_AND_SAT_TRADINGVIEW.md`）；**不单独画 MB 线**；标题下 **末根 / 十字光标日** 的 **DIFF / UPPER / LOWER** + 灰字 **MB** 与 EMA12·EMA50 校准（文字栏随光标见 **第一节**「中/饱和文字栏」条）。

**步骤**：「K线」加载 → 中期副图可见四要素；与 TV 同标的对比数值与线形。

---

### 【2026-06-16】K 线页：四图贯穿虚线（DOM 叠层）+ 决策记号裁剪 + 中期末根校准

**目的**：**竖虚线**节点置于 **`chartsStackRef` 最末子节点**、`z-index` 提高，避免被各图 canvas 盖住；**X 坐标**仍按主图 `timeToCoordinate` 与 stack 左缘换算。决策图 **S/C ★** 在 X 轴缩放后不溢出（overlay `overflow:hidden` + 越界不绘）。**在副图区移动十字线能驱动虚线** 见 **上条【2026-06-17】四图 `subscribeCrosshairMove`**。

**步骤**：「K线」加载 → 在 **K 线 / 决策 / 中期 / 饱和** 主图区移动十字线，竖虚线均贯穿四块；缩放决策 X 轴，记号不飞出白边。

---

### 【2026-06-16】K 线页：修复 `focusPaneForKeys` TDZ 导致整页崩溃（白屏）

**目的**：`SyncedStockCharts` 的 `useEffect` 里 **`elDomM`/`elDomS` 的 `mousedown` 早于 `const focusPaneForKeys`**，运行时报 **`Cannot access 'focusPaneForKeys' before initialization`**，React 整树卸载 → **白屏**。已将 **`focusPaneForKeys` 改为在 candle 校验通过后立刻用 `function` 声明**（提升、无 TDZ），**`onKeyPan` 用 `function` 放在 `applySyncedTimePan` 之后**。

**步骤**：**「K线」** → 加载；控制台无上述 `ReferenceError`，图表保持。

---

### 【2026-06-06】K 线页：乱序 API 响应覆盖（并发 `loadChart`）— 与「几天前闪一下再空白」同类

**目的**：两次 `loadChart` 并行（典型：**「看 K线」** 里 `setTab("chart")` 与 **`void loadChart(u)`** 同时、进 tab 的 `useEffect` 再拉一次；或快速改 **历史长度** 连点）时，**较慢的旧响应**若在较新成功响应之后 `setState`，会把蜡烛清空 → **先出 K 线一瞬再整页空白**。用 **`chartLoadGenRef` 世代号** 在每次 `await` 后丢弃过期结果；从非 K 线 tab 点「看 K线」时 **不再双发** `loadChart`（仅由进 tab 的 effect 拉一次）。

**步骤**

1. **「扫描」** → 点某只 **「看 K线」**（或反复切换 tab + 看 K线）。  
2. **期望**：不出现「闪一下再空白」；Network 里可见 `/data` 与 `/indicators` 仍可能各 1～2 次，但界面不被旧响应清空。

**期望**：2 必过。

---

### 【2026-06-06】K 线页：再修「闪一下后整页空白」（`loadChart` 依赖 + overlay 时序）

**目的**：**进「K线」tab 或改历史长度/周期** 时，不因 `loadChart` 随 **股票代码** 变引用而 **重复跑 effect → 反复销毁/重建图表**；`SyncedStockCharts` 建图 effect **不** 因仅 **`formulaText`**（展示用）与指标同批更新而多 teardown；决策 **★+字母** overlay **延后一帧挂载** 并防护 `timeToCoordinate` / ResizeObserver 在 **chart 已 remove** 时的异常。

**步骤**

1. **「K线」** → 自动加载或点 **「加载 K 线 + 三指标」**。  
2. **期望**：**不出现**「先出 K 线一瞬再整页空白」；控制台无未捕获红错。  
3. （可选）在 K 线页快速切换 **历史长度** / **K 线周期**：图表应稳定刷新，不白屏。

**期望**：2 必过。

---

### 【2026-06-06】K 线页：修复「进页白屏」（`chartMid?.timeScale().subscribe…` 可选链）

**目的**：当 **未创建** 中期方向 / 饱和度子图（无数据或暂无可画点）时，`useEffect` 内 **不得** 对 `undefined` 调用 `subscribeVisibleTimeRangeChange`；中期 **无 DIFF/upper/lower 可画点**、饱和度 **无 sat 点** 时 **不** `createChart` 空图，避免库在 `fitContent` 上抛错。

**步骤**

1. **「K线」** → 自动加载或点 **「加载 K 线 + 三指标」**。  
2. **期望**：**不出现整页白屏**；浏览器控制台无 **`Cannot read properties of undefined (reading 'subscribeVisibleTimeRangeChange')`**。  
3. （可选）在 Network 里将 **`/indicators`** 置为失败或返回空 `midDirection.series`：K 线与决策仍应可交互，仅副图为「无数据」提示。

**期望**：2 必过。

---

### 【2026-06-06】K 线页：四图同轴 + 中期零轴填色 + 决策 TV 式记号 + 历史长度自动拉数

**目的**：**K 线、决策曲线、中期方向、饱和度** 在同一 **`SyncedStockCharts`** 内 **时间轴一致**；主图区滚轮 **同步缩放四图 X**；中期方向为 **零轴上艳红 / 下艳绿（DIFF，实心观感填充）+ 橙 UPPER + 蓝 LOWER**；**中期/饱和度标题下文字栏** 随 **十字光标日** 与 **OHLC、Juece** 一致（**第一节**「中/饱和文字栏」）；决策穿越为 **图顶 ★+S/C、图底 A/B+★**（对齐日期，不压在曲线上）；在 **「K线」** 页修改 **历史长度** 或 **K 线周期** 时 **自动重新拉取** `/data` 与 `/indicators`（改股票代码仍须点 **「加载 K 线 + 三指标」**）。

**步骤**

1. 启动后端、前端（见 **二、环境与依赖**）。  
2. **「K线」** → 代码 `AAPL` → 点 **「加载 K 线 + 三指标」**。自上而下应为：**蜡烛** → **决策（Juece / JueceA + 分位线）** → **中期方向（红绿 DIFF + 橙 UPPER + 蓝 LOWER）** → **饱和度（sat）**。  
3. 在 **K 线、决策、中期、饱和** 任一主图区（避开最右侧价轴条）**纵向滚轮**：四图 X 轴应 **同时** 缩放。  
4. **触控板横滑** 或 **← / →**（先点击图表）：四图 X 轴 **同步平移**。  
5. 将 **「历史长度」** 从 **6mo** 改为 **1y**（不点「加载」）：应 **自动** 重新请求，柱数与副图序列变长（网络正常时）。  
6. 观察决策副图：穿越日附近为 **顶/底 ★ 与字母**，不与曲线糊在一起。

**期望**：2–4、6 行为符合；5 自动拉数成功（若未触发，确认当前 tab 为 **「K线」** 且控制台无报错）。

---

### 【2026-06-06】K 线页：三指标副图；扫描页：系统推荐买入

**目的**：个股页同时看到 **中期方向**、**饱和度**、**决策曲线**；扫描完成后看到 **买入侧推荐列表**（并可一键打开 K 线）；刷新后仍可看到**上次扫描命中**（`localStorage`）。**（三指标已与 K 线并入同一联动组件，见上条「四图同轴」。）**

**步骤**

1. 启动后端、前端。  
2. **「K线」**：加载任意标的 → 蜡烛下依次为 **决策曲线**、**中期方向**、**饱和度**（均在 **`SyncedStockCharts`** 内）。  
3. **「扫描」**：请求体含 **`"intersect_with_indicators": true`** → 运行扫描 → 绿色框 **「系统推荐 · 买入侧」** 出现至多 8 只；点 **「看 K线」** 跳转并加载该代码。  
4. 刷新页面后再进 **「扫描」**：命中表应从缓存恢复（若本机未清 `localStorage`）。

**期望**：2 三副图有数据；3 推荐与命中表 `buyHit` 一致；4 恢复成功。

---

### 【2026-06-06】K 线页：X 轴平移（触控板横滑 / 方向键）+ 日线 `range` 下拉

**目的**：在**不缩放**的前提下左右浏览时间窗（上下两图同步）；并按需拉取更长历史日线（与后端 Yahoo `range` 一致）。

**步骤**

1. 按 **二、环境与依赖** 启动后端 `:8004`、前端 `:5177`。  
2. **「K线」** → 代码 `AAPL` → **「历史长度」** 选 **1y** → **「加载 K 线 + 三指标」**；柱数应明显多于 **6mo**（网络正常时）。  
3. 在 **K 线蜡烛区**（避开最右侧价轴条）用触控板 **横向双指滑动**（或鼠标滚轮在「横向占优」时产生的 <code>deltaX</code>）：**K 线、决策、中期方向、饱和度** 四图 X 轴应 **同时左右平移**。  
4. 在 **决策 / 中期 / 饱和** 任一主图区重复 3，行为一致。  
5. **先点击** 任一主图区，再按键盘 **← / →**：**四图** X 轴应 **同步平移**（步进略小于横滑）。  
6. **纵向滚轮**（<code>deltaY</code> 占优）时主图区仍为 **四图同步缩放 X**（与 **【2026-06-15】** 条目一致）。

**期望**：2 拉取区间与下拉一致；3–6 四图时间窗始终对齐。

---

### 【2026-06-15】K 线页：主图区滚轮同步缩放 X 轴（四图）

**目的**：在 **K 线、决策曲线、中期方向、饱和度** 任一主图区滚轮（不在右侧价轴窄条），**四图时间轴同时缩放 X**。

**步骤**

1. 按 **二、环境与依赖** 启动后端 `:8004`、前端 `:5177`。  
2. 点 **「K线」**，输入 `AAPL`，点 **「加载 K 线 + 三指标」**。  
3. 鼠标在 **K 线蜡烛区域**（避开最右侧价轴条）滚轮上下：**四图** X 轴应 **同时** 变宽/变窄。  
4. 鼠标在 **决策 / 中期方向 / 饱和度** 主图区同样滚轮：**四图** X 轴仍 **同步**。  
5. 鼠标移到 **任一幅图最右侧价格轴窄条** 上滚轮：应 **只缩放该图 Y 轴**；双击该窄条恢复自动 Y。

**期望**：3–4 通过；5 行为与 TradingView「价轴滚轮缩 Y」一致。

---

## 二、环境与依赖

### 2.1 后端虚拟环境与依赖

```powershell
cd "你的路径\us-stock-screener\backend"
```

若已有 **`.venv`**，始终用其 Python：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-smoke.txt
```

无 venv 时：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-smoke.txt
```

### 2.2 启动后端

```powershell
cd "你的路径\us-stock-screener\backend"
.\.venv\Scripts\uvicorn.exe main:app --reload --host 127.0.0.1 --port 8004
```

窗口出现 **Uvicorn running on http://127.0.0.1:8004** 即正常。配置见 **`backend/.env`**（与仓库根目录区分），变量说明见 **`backend/env.example`**。

### 2.3 启动前端

```powershell
cd "你的路径\us-stock-screener\frontend"
npm install
npm run dev
```

默认 **`http://localhost:5177`**；`/api` 由 Vite 代理到 `8000`（见 `frontend/vite.config.ts`）。

### 2.4 与 README 的关系

根目录 **[README.md](../README.md)**「详细测试方法」为摘要；**逐步验收以本文为准**。

---

## 三、后端自动化测试（pytest）

**目的**：不启动浏览器，验证依赖与核心逻辑可导入、测试通过。

```powershell
cd "你的路径\us-stock-screener\backend"
.\.venv\Scripts\python.exe -m pytest tests -q
```

**通过**：最后一行 **`N passed`**（N 随用例增加），exit code **0**。

**常见失败**

| 现象 | 处理 |
|------|------|
| `No module named 'fastapi'` / `numpy` / `apscheduler` | 使用 `.venv`，并重装 `requirements-smoke.txt` |
| 用例数明显偏少 | 确认在 **`backend`** 目录执行，且 `tests/` 为当前仓库版本 |

---

## 四、调试 API（可选）

| 步骤 | URL / 操作 | 期望 |
|------|--------------|------|
| 健康检查 | `GET http://127.0.0.1:8004/api/health` | `{"status":"ok"}` |
| 扫描环境 | `GET http://127.0.0.1:8004/api/debug/scan-env` | `get_scan_max_symbols` 等与 **`backend/.env`** 一致；`backendDotEnvPath` 指向正确 `.env` |
| 代理 / yfinance | `GET http://127.0.0.1:8004/api/debug/proxy` | 代理是否生效；不泄露口令 |
| SQLite | `GET http://127.0.0.1:8004/api/debug/data-db` | 路径合理 |
| OpenAPI | `http://127.0.0.1:8004/docs` | 可见 scan / stock / portfolio / settings 等路由 |

**扫描上限与 OHLCV 周期**：以 **`/api/debug/scan-env`** 中 `SCAN_MAX_SYMBOLS`、`SCAN_OHLCV_RANGE`（及 `*_raw`）为准；改 `.env` 后须 **重启 uvicorn**。

---

## 五、扫描页（Finviz 预筛 + 命中列表 + SSE）

**前提**：后端、前端均已启动。

### 5.1 Finviz 预筛区

1. 点 **「扫描」**。  
2. **「加载筛选项（schema）」**：有提示（含 `finvizfinance` 版本）、**信号** 下拉有选项；**New High / New Low** 等含中文时间口径。  
3. 中间 **JSON** 为筛选项键值对（不要嵌套整段 `finviz_filters` 外壳）；可点 **「预览代码列表」**。  
4. **期望**：虚拟列表出现代码（最多约 200 行），可滚动。条数与 Finviz 浏览器可能不一致时，看 API `finvizWebParityNoteZh` / `hintZh`。

**Finviz 筛选 JSON 示例**（更多键名与可选值见 `GET /api/finviz_filters/schema` 或扫描页「填入示例」）：

```json
{ "Market Cap.": "+Large (over $10bln)" }
```

```json
{ "Index": "S&P 500" }
```

### 5.2 运行扫描

1. 下方 JSON 为 **`POST /api/scan/start`** 请求体（`universe`、`use_finviz`、`intersect_with_indicators` 等）。  
2. **「运行扫描」**。  
3. **期望**：**「扫描命中」** 表含代码、P、**参考**（15 类形态加权，非三指标卖）、**决策**、**摘要**（麟龙买卖点）；SSE `hit` 含 `triBuyHit` / `triSellHit` / `buyHit` / `sellHit` / `scanDecision` / `sellRefSignals`（规则见 **`docs/SANZU_SCAN_RULES.md`**）。**「事件日志」** 约 **150 条** 封顶。  
4. Network 可见 **`POST /api/scan/start`** 与 **`GET /api/scan/stream`**（SSE）。

---

## 六、K 线页（四图：`SyncedStockCharts`）

**前提**：后端、前端已启动。

1. **「K线」** → 输入代码 → **「加载 K 线 + 三指标」**（与 **`/data` + `/indicators`** 一致）。  
2. **布局**：自上而下为 **K 线蜡烛** → **决策曲线（Juece / JueceA + B/A/S/C 分位横线）** → **中期方向（零轴：DIFF 上艳红下艳绿实心区 + 橙 UPPER + 蓝 LOWER）** → **饱和度（sat 橙线）**，均在同一 **`SyncedStockCharts`** 内。  
3. **联动**：**时间轴、十字线** 在 **K 线、决策、中期方向、饱和度** 四图间同步；**贯穿竖虚线**与 **魔力点 / 柱心** 重合（**第一节**「2026-06-18」：**K 隐 `vertLine`、右价轴 `minimumWidth`、主图 `timeToCoordinate`**）；副图 **不** 再画库内置竖线（**「消双虚线」**）；**在副图区移动十字线能驱动虚线** 见 **「四图 subscribeCrosshairMove」** + **透明输入层**上的 **`coordinateToTime` / `applyCrosshairFromTime`**；**DOM 叠层** 见 **「2026-06-16 虚线叠层」**。**四图 X 轴** 随主图区滚轮缩放、横滑 / ←→ 平移 **同步**；**左键按住主区拖移时间窗** 见 **第一节**「左键拖动」条（**`data-synced-chart-input`** 层）。**中期 / 饱和度标题下文字栏**（trend、DIFF/UPPER/LOWER/MB、satSignal、sat）随 **十字光标日** 与 **OHLC、Juece** 一致，见 **第一节**「中/饱和文字栏」条。  
4. **历史**：在 **「K线」** 页修改 **「历史长度」** 或 **「K 线周期」** 会 **自动** 重新拉取 OHLCV 与三指标；仅改 **股票代码** 时须再点 **「加载」**。  
5. **决策穿越记号**：穿越日为 **图顶 ★+S/C、图底 A/B+★**（DOM 对齐日期），不与曲线挤在一起。  
6. **`jueceFormula`** 与 `decisionCurve.meta.jueceFormula` 一致（默认 **`(36 + P) * 1.36`**）；**日线 `range`** 与请求参数一致。  
7. **无决策数据**：决策区可有淡 **占位线**，**整页不白屏**；若白屏查浏览器控制台。  
8. **指标失败**：黄色提示，K 线仍可显示。  
9. **公式环境变量**：展开式 **`36 + P * 1.36`** → **`DECISION_JUECE_LINEAR_FORM=1`**（或 **`DECISION_JUECE_LEGACY_PARENTHESES=0`**）并重启后端。  
10. **分位线**：`referenceLines` **B/A/S/C = 36/44/56/71**（与 TV）；见 **`GET .../indicators`**。  
11. **JueceA 平滑**：**`DECISION_JUECE_A_SPAN`**（默认 5）；与 TV 逐根对表见 **`docs/DECISION_CURVE_TRADINGVIEW_PARITY.md`**。  
12. **与 TV 对表（可选）**：**`backend/scripts/dump_p_pine_components.py`** 导出 OHLCV + P 分项 CSV，见 **`docs/PINE_ALIGNMENT_TRACKER.md`**。  
13. **无中期/饱和度或无可画点**：不得 **整页白屏**（`chartMid`/`chartSat` 未创建时不得对 `undefined` 调 `timeScale` 方法；无可画点时不建空副图）；回归步骤见 **「一」** 最上条。

---

## 七、持仓页

1. **「持仓」**（从其它页切入会触发加载）。  
2. **期望**：**`GET /api/portfolio/?enrich=true`** 成功后表先出现；**`POST /api/sell_scan`** 合并三指标与 15 类信号；**sell_scan 失败不得清空整表**。  
3. **卖点层级**：**麟龙三指标卖**（`triSellHit` / 卖S / 清盘C）为权威——表列 + 顶部红色提示；**15类参考** 列为次要；**回测集中卖出** 橙色块默认折叠。  
4. **排序**：三指标卖优先，其次 15 类参考分（非仅按紧迫度）。  
5. **财报**：14 天内持仓在顶栏 **财报提醒** 展示完整分析；行内仅日期。  
6. **刷新**、**添加/删除**、股数/成本编辑、非法代码提示。  
7. **自选页不做卖出扫描**；卖出判断以本页为准。

---

## 八、自选股页

1. **「自选股」** → 自动 **`GET /api/watchlist/`** 列表；**`POST /api/watchlist/buy_scan`** 仅算可否买入与买入参考价。  
2. 添加 / 删除 / 刷新与接口一致；**无** 卖出信号列。

---

## 九、设置页

1. **「设置」** → 加载 **`GET /api/settings/`** JSON。  
2. 可含 **`uiTheme`**：`"dark"` / `"light"`；保存后 **`PATCH`** 生效、主题切换。  
3. **卖出信号勾选** → 写入 **`sellSignalToggles`**，影响持仓 15 类参考分、扫描命中 **参考** 列、**`/indicators`** 紧迫度等（**不**改变麟龙三指标卖判定）。

---

## 十、前端构建（发布前）

```powershell
cd "你的路径\us-stock-screener\frontend"
npm install
npm run build
```

**期望**：`tsc -b` 与 **`vite build`** 无错误。

**勿使用 `npm audit fix --force`**：易把 Vite 升到 8 与 **`@vitejs/plugin-react@4`** 冲突；恢复方式见 **[README.md](../README.md)** 相关说明。

### 10.1 GitHub Actions 与 `git push` 失败排查

| 现象 | 处理 |
|------|------|
| Actions 里 **backend** job 失败（pytest / compileall） | 本地 `cd backend && pytest tests -q` 修红后再 push。 |
| **`self-test-doc` 失败**（历史） | **2026-06 起已移除**该 job；若旧日志仍见此任务，拉最新 `ci.yml` 即可。 |
| 仅改文档仍失败 | 确认 **`docs/SELF_TEST.md`** 路径正确、已 `git add` 进将 push 的 commit。 |
| **`git push` 被拒**（non-fast-forward） | 先 **`git pull --rebase origin <分支>`**（或团队规定的 merge），解决冲突后再 push。 |
| **`fatal: unable to access 'https://github.com/...': Proxy CONNECT aborted`** | Git 正走 **HTTP(S) 代理**（`git config --global --get http.proxy` / `https.proxy`），代理不可达或拒绝连 GitHub。不需要代理时本机执行 **`git config --global --unset http.proxy`** 与 **`https.proxy`**；需要代理则打开 VPN/修正代理地址端口；临时单次：**`git -c http.proxy= -c https.proxy= push origin main`**。 |
| 认证失败 / 无权限 | 检查 **SSH key** 是否加载、`remote` 是否 HTTPS+token；GitHub 上是否需 **PR** 而不能直推 `main`。 |
| 首 push 到新空仓库 | 仅 **backend** job；无 `self-test-doc`。 |

---

## 十一、对照清单（打印用）

- [ ] **三** `pytest tests -q` → 全绿  
- [ ] **四** `scan-env` / `proxy` 等与 `.env` 一致  
- [ ] **五** 扫描：Finviz schema/预览、运行扫描、命中列（**决策/摘要/参考**）与 SSE  
- [ ] **六** K 线：四图布局、联动、纵向滚轮 **四图** 同步缩放 X、横滑/方向键平移 X、**四图主区左键拖移**时间窗（**第一节** 透明输入层）、价轴 Y、`range`/interval 自动拉数、决策顶/底记号、无数据不白屏；**K 线仅一根竖虚线**、**圆点在贯穿虚线上**（**第一节** 2026-06-18）；**中期/饱和度文字栏随十字线**（**第一节**「中/饱和文字栏」）；**无中期/饱和度或无可画点时不整页崩溃**（见 **第一节** 白屏修复条）；**扫描/持仓** **`batch_price_zones`** 买入·卖出参考区间（**第一节** 同日期条）
- [ ] **七** 持仓：三指标卖优先排序、15类参考、财报顶栏、回测卖出折叠、sell_scan 行为  
- [ ] **七·回测**（验证页）：一键三指标买/卖预设与 `SANZU_SCAN_RULES` 一致  
- [ ] **七·追踪**（验证页）：B/A 买入穿越胜率（无 S/C 卖侧表）  
- [ ] **八** 自选股  
- [ ] **九** 设置与主题  
- [ ] **十** `npm run build`；**`npm run dev`** 无 **`SyncedStockCharts` try/finally** 类解析错误（见 **第一节** 2026-06-18）  
- [ ] **GitHub Actions** **backend** job 通过（pytest）

---

## 十二、附录：常用变量与脚本

| 用途 | 说明 |
|------|------|
| `check_self_test_doc.py` | **可选**本地：改应用代码时提示是否同步 **`docs/SELF_TEST.md`**（**不再**跑在 CI） |
| P 分项与 TV 对表 | **`backend/scripts/dump_p_pine_components.py`**；**`docs/PINE_ALIGNMENT_TRACKER.md`** |
| 决策曲线括号 | **`DECISION_JUECE_LINEAR_FORM`** / **`DECISION_JUECE_LEGACY_PARENTHESES`**（见 `env.example`） |
| 三指标权威 | **`docs/SPEC_AUTHORITY.md`** |
| 关闭 Yahoo 代码校验（测试常用） | **`DISABLE_SYMBOL_VALIDATE=1`** |
| 关闭 Finviz | **`DISABLE_FINVIZ=1`** |

---

## 十三、自测文档变更速览

> 新条目写在表顶；纯错别字可不改表。

| 日期 | 摘要 |
|------|------|
| 2026-07-13 | **买卖判断口径**：扫描 **决策/摘要**=麟龙、**参考**=15 类；持仓 **三指标卖** 权威 + **15类参考** + 财报顶栏 + 回测卖出默认折叠；回测 **一键三指标买/卖**；追踪器胜率 **仅 B/A**（不卖 S/C） |
| 2026-07-08 | 扫描 `scanDecision` 主标签口径统一为 **`C > S > B > A`**；前端兼容历史组合值展示并归一（`buy+add`→`buy`，`sell+clear`→`clear`） |
| 2026-06-23 | **扫描**：收盘预热卡片、`/api/scan/warmup/*`；一键预设 + Finviz 预设 save/load；**K线**：`GET /api/earnings` 摘要行；**自选**：看 K线 |
| 2026-06-22 | **CI**：移除 **`self-test-doc`** job；push/PR 仅 **backend pytest**；`SELF_TEST` 改为**建议**维护，本地脚本可选 |
| 2026-06-06 | **K 线页**：**中期 / 饱和度文字栏** 用 **`jueceHover.time`** + **`useMidByTime`/`useSatByTime`**（**`midLegendRow`/`satLegendRow`**）与 **OHLC、Juece** 同光标日；无该日数据时提示 + **—** |
| 2026-06-06 | **K 线页**：中期 **DIFF `BaselineSeries`** **实心艳红/艳绿** 填充（高不透明同色 `topFillColor1/2`、`bottomFillColor1/2`）；**DIFF 图例** 正负 **红/绿** |
| 2026-06-06 | **K 线页**：中期/饱和度加 **蜡烛锚点不可见 `LineSeries`（`candleTimelineAnchorPts`）** 后与 K **同逻辑轴**，**三副图** 统一 **`setVisibleLogicalRange`**；`getChartCPlotEdgeTimeRange` 作回退 |
| 2026-06-06 | **K 线页**（历史）：中期/饱和度时间窗用主图 **`coordinateToTime` 绘图区边界**；决策逻辑、中/饱和时间混步 |
| 2026-06-06 | **K 线页**（历史）：**决策** 逻辑窗、**中期/饱和度** 仅用 **时间窗**（bar 少于 K 时不可套 `lr`） |
| 2026-06-06 | **K 线页**（历史）：曾对**全部**副图 **`setVisibleLogicalRange(lr)`**（中期/饱和度 bar 轴与 K 不同 → 错位与滚轮缩死） |
| 2026-06-06 | **K 线页**（历史）：曾仅用 **`syncTimeScaleMetricsFromC` 末尾 `getVisibleRange`→`setVisibleRange`** 推副图（metrics 后时间窗仍可能偏） |
| 2026-06-06 | **K 线页**：左键四图拖移——**每张 `createChart` host 顶透明层**（`data-synced-chart-input`、`z-index:60`）统一 **`mousedown`/`wheel`/`mousemove`**；**双 rAF** 晚于 Juece overlay；**取代** `chartsStackRef` 捕获与 **`chartElement()`** 上 wheel/dblclick；**`applyCrosshairFromTime`**；**`document` mousemove/up** + **`handleScroll: false`**；去掉 **`e.buttons`** 断拖 |
| 2026-06-06 | **K 线页**（历史）：左键拖移曾用 **`chartsStackRef` `mousedown` 捕获** + **`document` mousemove/up** + **`applyOptions({ handleScroll: false })`** |
| 2026-06-06 | **K 线页**（历史）：左键拖移曾用 **`chartsStackRef` `pointerdown` 捕获** + **`clientX/Y` 与各图 `getBoundingClientRect` 命中（S→M→D→C）** |
| 2026-06-06 | **K 线页**：拖移——**主图唯一权威**（防副图回写弹回末根日）；**`elementFromPoint` 命中**；逻辑域平移 + 时间域回退；**`fixRightEdge: false`** |
| 2026-06-06 | **K 线页**：**←→** 用 **`window` 捕获 keydown** + 图表列 **`mousedown` 武装**（canvas 不持焦）；列外点击解除 |
| 2026-06-06 | **K 线页**：十字线日期 **`fixed` 视口底** + **`scroll`/`resize`** 对齐虚线；**`syncTimeScaleMetricsFromC`**（`barSpacing` 等）+ **四图初始 `layoutW`** 修中期 X 格；决策 **S** overlay；**App** **历史长度** `title`+说明 |
| 2026-06-06 | **K 线页**：**四图时间窗**——`subscribeVisibleTimeRangeChange` **无参**时从各图 **`getVisibleRange`** 同步；**`rAF`** 用 **`chartC`** 再对齐副图；决策 **B/A** overlay **X 夹紧**；**贯穿虚线底端** **TV 式日期胶囊** |
| 2026-06-18 | **K 线页**：**K 线 `vertLine` 关闭** 消双线；**四图 `right.minimumWidth`** 取 max 对齐价轴，**`applySharedRuler` 仅用主图 `timeToCoordinate`**；共享层 **`translateX(-0.5px)`** |
| 2026-06-18 | **K 线页**：**`SyncedStockCharts`** 修复 **`onCrossC`～`onCrossS`** 的 **`try/finally`** 与 **`chartC.subscribeCrosshairMove`**，消除 Vite **`Missing catch or finally`** |
| 2026-06-17 | **K 线页**：贯穿虚线 **`chartElement` + 四图等宽 `ResizeObserver`**；魔力点与线对齐以 **2026-06-18 右价轴 + 主图 `timeToCoordinate`** 为准（曾试 `param.point.x`） |
| 2026-06-17 | **K 线页**：决策 / 中期 / 饱和度 **`crosshair.vertLine.visible: false`**，与共享贯穿虚线叠画时 **消除双竖虚线** |
| 2026-06-17 | **K 线页**：**中期/饱和度** `subscribeCrosshairMove` + **`sync*CrosshairAtTime`**，贯穿虚线在副图区随鼠标更新；**`SELF_TEST`** 第六节、**十.1**（含 **`Proxy CONNECT aborted`**）；另 **`dump_p_pine_components.py`**、PINE 对表、`.gitignore` 输出目录 |
| 2026-06-16 | **K 线页**：中期方向图 **对齐 Pine**——零轴 DIFF 区 + **橙 UPPER** + **蓝 LOWER**（不画 MB 线）；末根文案含 DIFF/UPPER/LOWER + 灰字 MB |
| 2026-06-16 | **K 线页**：**贯穿四图虚线**（叠在四图之上、`z-index` 提高）；决策 **TV 记号裁剪**；中期末根校准文案 |
| 2026-06-16 | **K 线页**：**`focusPaneForKeys` TDZ**——事件绑定早于 `const` 声明致 `ReferenceError` 白屏；已调整 `SyncedStockCharts` 声明顺序 |
| 2026-06-06 | **K 线页**：**并发 `loadChart` 乱序覆盖**——`chartLoadGenRef` 丢弃过期响应；**「看 K线」** 从非 chart tab 进入时不双发请求 |
| 2026-06-06 | **K 线页**：**闪一下再白屏**——`App` 进 tab 用 **`loadChartRef`** 避免 `loadChart` 随代码变引用反复拉数；`SyncedStockCharts` 去掉 **`formulaText`** 建图 deps；决策 overlay **rAF** + **`mountJueceTvSignalOverlayLayer`** / **ResizeObserver** 防护 |
| 2026-06-06 | **K 线页**：修复进页**白屏**——`chartMid?.timeScale()?.subscribe…` 等安全可选链；中期/饱和**无可画点**时不建空图 |
| 2026-06-06 | **K 线页**：**四图同轴**（`SyncedStockCharts`：K+决策+中期+饱和）；中期 **Baseline 零轴红绿** + UPPER/LOWER；决策 **TV 式 ★+字母**；**range/interval** 在 K 线页 **自动拉数**；**十.1** GitHub CI / push 排查 |
| 2026-06-06 | **K 线页**：`midDirection` / `saturation` 副图；**扫描页**：「系统推荐买入」+ 上次命中 `localStorage` |
| 2026-06-15 | **重写** `SELF_TEST.md`：文首 **「一、新功能快速测试」** 专收新功能步骤；全文重组为全量手册；K 线 **主图区滚轮同步 X** 写入第一节 |
| 2026-06-16 | `compute_p_pine_components`、`PINE_ALIGNMENT_TRACKER` |
| 2026-06-15 | K 线白屏 / `unsubscribeVisibleTimeRangeChange` / StrictMode 等前端修复 |
| 2026-06-10 | K 线占位线、`setData`、容器宽度 |
| 2026-06-09 | `SyncedStockCharts` 联动、`App` K 线页 |
| 2026-06-08 | `scan-env` 与 OHLCV range 自测 |
| 2026-06-07 | GitHub **`self-test-doc`** CI、`check_self_test_doc.py` |
| 2026-06-06 | 扫描买/卖列、决策分位 36/44/56/71、清单与附录 |

**Cursor 规则**：**`.cursor/rules/self-test-doc-sync.mdc`** — 可测行为变更时须同步 **`docs/SELF_TEST.md`**（**新功能步骤优先写入第一节最上**），并更新 **第十三节** 表。
