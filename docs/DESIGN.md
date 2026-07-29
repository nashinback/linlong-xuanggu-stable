# 美股智能选股系统 — 程序设计说明（基于 PRD v3.0）

本文档将业务与接口约定整理为可落地的**模块边界、数据流与开发阶段**。

**麟龙三指标**（决策曲线、中期方向、饱和度）与旧 Word PRD 若有不一致，**以策略作者在 TradingView 的 Pine Script 为准**，见 **`docs/SPEC_AUTHORITY.md`**。PRD v3.0 仍可作为路由、缓存、页面结构等非指标细节的参考。

---

## 1. 系统目标与范围

| 维度 | 说明 |
|------|------|
| 核心闭环 | 选股（麟龙三指标 + 可选预筛）→ Watchlist（买）→ 持仓（卖）→ 三指标卖信号 + 15 类参考 |
| 运行形态 | 本地桌面：Windows / macOS；前后端分离，浏览器或嵌入式 WebView 访问前端 |
| 非目标 | 不接券商、不下单；所有「卖出」均为信号与高亮提醒 |

---

## 2. 总体架构

```mermaid
flowchart LR
  subgraph client [Frontend React]
    HP[HomePage 持仓核心]
    SP[ScanPage 扫描]
    WP[WatchlistPage]
    SD[StockDetail]
    ST[Settings]
  end
  subgraph api [Backend FastAPI]
    R1[routers: scan stock finviz portfolio ...]
    IND[indicators 三指标+卖出+区间]
    SCR[screener engine + universe + finviz]
    DB[(SQLite + LRU)]
    SCH[APScheduler 定时刷新]
  end
  subgraph ext [External]
    YF[yfinance]
    FV[finviz / finvizfinance]
    WIKI[Wikipedia S&P500]
    NAS[Nasdaq FTP 全量列表]
  end
  client -->|REST + SSE| api
  R1 --> IND
  R1 --> SCR
  SCR --> DB
  SCR --> YF
  SCR --> FV
  SCH --> R1
```

- **实时扫描**：`POST /api/scan/start` 启动任务；`GET /api/scan/stream` 使用 SSE 推送进度与命中结果。
- **缓存**：按 PRD 的 TTL（日线 OHLCV、Finviz 结果、财报等）写入 SQLite；热点数据可叠加进程内 LRU。

---

## 3. 领域模块划分

### 3.1 指标引擎（`backend/indicators/`）

| 模块 | 职责 | 权威来源 / 说明 |
|------|------|----------------|
| `mid_direction.py` | 中期方向线及序列字段 | **作者 TV「中期方向线」** 已实现；说明见 **`MID_AND_SAT_TRADINGVIEW.md`** |
| `saturation.py` | 饱和度 `sat` / `satSignal` | **作者 TV「饱和度test」** 已实现；`SATURATION_N` 见 `env.example` |
| `decision_curve.py` | P → Juece / JueceA；API 元数据 | **默认 `decision_curve_pine`（P01…P24+P26）**；`DECISION_CURVE_LEGACY_24_RULES=1` 回退占位；公式见 **`DECISION_CURVE_TRADINGVIEW_PARITY.md`** |
| `sell_signals.py` | 15 个卖出信号 → `SellSignal` + `urgency_score` | 产品/风控说明；与三指标耦合时须服从 `SPEC_AUTHORITY.md` |
| `price_zones.py` | 日线/周线买卖区间 | 非三指标核心；可与产品说明另表迭代 |

**`mid_direction.py`（实现说明）**：与作者 TradingView **「中期方向线」** 一致：`MB=ema(DIFF,20)`，上下轨 **±1.96×stdev(DIFF,20)**，`trend` 取 **DIFF 与 0 轴**（红上绿下）。详见 **`MID_AND_SAT_TRADINGVIEW.md`**。

**`saturation.py`（实现说明）**：与作者 **「饱和度test」** 一致：`SAT ⇔ (V/C)/(HV/HC)>1`；`sat∈{0,1}`，`hot` 表示作者用法中的买入参考。详见 **`MID_AND_SAT_TRADINGVIEW.md`**。

**`decision_curve.py`（实现说明）**：默认 **`compute_p_pine`**（`decision_curve_pine.py`）与作者 **「决策曲线」** 的 **P01…P24+P26** 对齐；**`DECISION_CURVE_LEGACY_24_RULES=1`** 时回退 24 条布尔占位。**`Juece = (36+P)*1.36`**、**`JueceA=ema(Juece,5)`**。**`meta.referenceLines`** 为 TV 分位横线 **B/A/S/C = 36/44/56/71**（与 Pine `hline` 及前端穿越记号一致）。**`/indicators` → `midDirection.series` / `saturation.series` / `decisionCurve.series`** 与 K 线对齐，末段各至多 **8000** 根 bar（旧版仅末 320 根会与中长 `range` 错位）。详见 **`DECISION_CURVE_TRADINGVIEW_PARITY.md`**。

**设计要点**：指标层只依赖 `pandas.DataFrame`（OHLCV），不直接访问网络；便于单测与和 TradingView 对表。

### 3.2 扫描与股票池（`backend/screener/`）

**MVP 进度**：`universe.py` 提供默认约 25 只高流动性样本 + `CUSTOM` 符号列表；`engine.py` 对单股同步拉 OHLCV 并计算三指标末根快照；`routers/scan.py` 的 SSE 已逐股推送 `progress`/`hit`/`error`/`done`。**Finviz**：`use_finviz` 为真且未 `DISABLE_FINVIZ` 时由 `finviz_universe.py` 拉取代码列表（失败回退本地 universe）；`routers/finviz_filters.py` 提供 schema/preview。

| 模块 | 职责 |
|------|------|
| `universe.py` | 维护 S&P500、NASDAQ100、Russell2000、全美股、自定义列表；成分股周期更新 |
| `engine.py` | 异步批量拉取（`asyncio` + `aiohttp`），**每批约 50 只**；与指标管道组合 |
| `finviz_engine.py` | UI 参数 → `filters_dict` + `signal` → 代码列表；结果缓存 key = 参数 hash |

**两层漏斗**：Finviz 粗筛（秒级）∩ 三指标精筛（百只级 &lt; 30s 量级）；支持单独使用任一层。

### 3.3 数据与持久化（`backend/db/`）

- `schema.py`：`portfolio`、`portfolio_scan_results`、`watchlist`、OHLCV/Finviz 缓存表等（以 PRD 第 23 章为基准扩展）。
- `db.py`：连接池、`aiosqlite` 异步访问、迁移策略（初期可 `CREATE IF NOT EXISTS`）。

### 3.4 路由层（`backend/routers/`）

与 PRD 第 5、21 章路径对齐：`scan`、`stock`、`finviz_filters`、`portfolio`、`sell_scan`、`watchlist`、`market_data`、`earnings`。

### 3.5 定时任务

- `APScheduler` + `AsyncIOScheduler`：持仓代码行情快照默认每 15 分钟写入 `quote_snapshots`（`SCHEDULER_PORTFOLIO_MINUTES`，`DISABLE_SCHEDULER=1` 关闭）；与 PRD「定时刷新」对齐，可再扩展 `refresh_portfolio_prices` 业务逻辑。
- 每日开盘后可选自动跑一次持仓卖出扫描（与 PRD 29 章一致）。

---

## 4. 前端信息架构

| 路由/页 | 核心组件 | 说明 |
|---------|-----------|------|
| 默认首页 | `HomePage` + `PositionCard` | 持仓紧迫度排序、概况栏、今日提醒、角标 |
| `/scan` | `FilterPanel`、`FinvizFilterPanel`、`ResultTable` | 预筛 + 三指标 + 预设方案 |
| `/watchlist` | `WatchlistTable` | 标签、备注、到价提醒、转持仓 |
| `/stock/:symbol` | `ChartView`（Lightweight Charts）、副图、右侧面板 | K 线标注卖出日 ▼、副图竖线 |
| `/settings` | `SellConfigPanel`、刷新频率 | 15 信号开关可存 `localStorage` + 同步后端用户偏好（若后续加用户表） |

**状态管理**：扫描进度与 SSE 可用 `EventSource` + 轻量 store（如 Zustand）；表格用 `@tanstack/react-table` + 虚拟列表满足 &lt;200ms 渲染目标。

---

## 5. 关键接口契约（摘要）

- **扫描**：请求体包含股票池枚举、三指标参数、Finviz 参数、是否 AND 交集；SSE 事件建议：`progress`、`hit`、`error`、`done`。
- **持仓**：`GET /api/portfolio` 返回列含当前价、盘前盘后、触发信号 chips、`urgency_score`。
- **个股**：`/data` 与 `/indicators` 分离，避免详情页一次拉取过大 JSON；**`POST /api/stock/batch_price_zones`** 批量返回 `priceZones`（扫描「买入参考」与持仓「卖出参考」区间 UI 使用，并发受限）。

错误模型：统一 `{ "detail": "..." }` 或业务码，前端可 toast + 重试。

---

## 6. 非功能需求映射

| 非功能目标（原 PRD 性能等） | 设计对策 |
|----------|----------|
| S&P500 扫描 &lt; 3 分钟 | 并发 50、SQLite 命中优先、Finviz 预筛减小 universe |
| 单股指标 &lt; 50ms | 向量化 pandas、避免逐行 Python 循环 |
| SSE &lt; 1s | 命中即推、批量聚合不超过 N ms |
| 跨平台 | 路径用 `pathlib`；前端仅 Web API |

---

## 7. 开发阶段（与产品路线图对齐；原 Word PRD 一至十一章）

1. **阶段一**：**麟龙三指标按作者 Pine 落地** + 单元测试 + TradingView 对表。  
2. **阶段二**：universe + engine + DB 缓存 + `scan` SSE。  
3. **阶段三**：Scan 页联调。  
4. **阶段四**：StockDetail + 图表。  
5. **阶段五**：Finviz 两层漏斗。  
6. **阶段六～九**：卖出信号、持仓 CRUD、高亮、SellConfigPanel。  
7. **阶段十～十一**：盘前盘后、财报、Watchlist、买卖区间、首页重构、定时刷新。

---

## 8. 风险与待定项

- **Finviz 非官方接口**：需容错、限流与降级（仅三指标全市场扫描）。
- **yfinance 稳定性**：备用重试、部分字段为空时的 UI 占位。
- **Russell2000 全量**：列表来源与更新频率需在 `universe.py` 中单独文档化。

---

## 9. 仓库内文件导航

- `README.md`：如何启动后端/前端、环境变量说明。  
- `docs/DESIGN.md`：本文档。  
- **`docs/SPEC_AUTHORITY.md`**：麟龙三指标以 **TradingView Pine** 为唯一权威；旧 Word PRD 不与 Pine 争优先级。  
- `docs/DECISION_CURVE_TRADINGVIEW_PARITY.md`：决策曲线 Pine ↔ Python 对表。  
- **`docs/MID_AND_SAT_TRADINGVIEW.md`**：中期方向线 + 饱和度 Pine ↔ Python。  
- Word PRD 原文（非三指标公式依据）：上级目录 `美股选股系统_PRD_v3.0_最终版.docx`。  
- `backend/main.py`：应用入口，挂载 `routers/*`、CORS。  
- `backend/routers/`：与各 `/api/...` 路径对应的 FastAPI 路由（当前多为占位实现）。  
- `backend/core/config.py`：`CORS_ORIGINS`、`SCAN_BATCH_SIZE` 等环境变量读取。  
- `backend/data/ohlcv.py`：yfinance 拉取与 K 线规范化。  
- `backend/db/paths.py`、`backend/db/ohlcv_cache.py`：SQLite 路径与 OHLCV 缓存表。  
- `backend/indicators/`、`backend/screener/`：指标与扫描引擎。

---

## 10. REST API 契约（初稿，实现时以 OpenAPI 为准）

以下路径均挂在 FastAPI 应用根下；**本地默认仅绑定 `127.0.0.1`**，避免局域网误暴露。

| 方法 | 路径 | 用途 | 备注 |
|------|------|------|------|
| `GET` | `/api/health` | 存活检查 | 已实现骨架 |
| `POST` | `/api/scan/start` | 启动一次扫描任务 | 返回 `task_id`（UUID） |
| `GET` | `/api/scan/stream?task_id=` | 订阅该任务的 SSE | 见第 11 节 |
| `POST` | `/api/scan/cancel` | 取消任务 | body: `{ "task_id" }` |
| `GET` | `/api/stock/{symbol}/data` | OHLCV 等行情序列 | 查询参数：`interval`、`range` 或起止日期 |
| `GET` | `/api/stock/{symbol}/indicators` | 三指标 + 卖出信号摘要 | 与详情页副图对齐；可与 `/data` 并行请求 |
| `GET` | `/api/finviz_filters/schema` | Finviz 筛选项元数据 | 供前端动态表单 |
| `POST` | `/api/finviz_filters/preview` | 仅 Finviz 预筛 | 返回代码列表（可分页） |
| `GET` | `/api/portfolio` | 持仓列表（含价、信号 chips、`urgency_score`） | |
| `POST` | `/api/portfolio` | 新增持仓 | body 含 symbol、数量、成本等（字段以 PRD 为准） |
| `PATCH` | `/api/portfolio/{id}` | 更新单条持仓 | |
| `DELETE` | `/api/portfolio/{id}` | 删除持仓 | |
| `POST` | `/api/sell_scan` | 对当前持仓跑一次卖出扫描 | 可同步返回或写库后由前端刷新 |
| `GET` | `/api/watchlist` | 自选股列表 | |
| `POST` | `/api/watchlist` | 添加 | |
| `PATCH` | `/api/watchlist/{id}` | 标签、备注、到价提醒等 | |
| `DELETE` | `/api/watchlist/{id}` | 删除 | |
| `GET` | `/api/market_data/{symbol}` | 盘前盘后、最新价等轻量字段 | 可与 portfolio 刷新共用 |
| `GET` | `/api/earnings/{symbol}` | 财报日历摘要 | 走缓存表 |

**`POST /api/scan/start` 请求体（概念模型）**

```json
{
  "universe": "SP500",
  "use_finviz": true,
  "finviz_filters": {},
  "finviz_signal": null,
  "intersect_with_indicators": true,
  "indicator_params": {
    "mid_direction": {},
    "saturation": {},
    "decision_curve": {}
  },
  "preset_id": null
}
```

- `universe`：枚举如 `SP500` | `NASDAQ100` | `RUSSELL2000` | `ALL_US` | `CUSTOM`（`CUSTOM` 时另传 `symbols[]`）。  
- `finviz_filters`：与 `finvizfinance` / 自建映射一致的字典；**缓存 key = 稳定序列化后的 hash**。  
- 与 PRD 第 5、21 章字段不一致时，以 PRD 扩展本表。

**错误响应**：HTTP 4xx/5xx + `{"detail": "人类可读说明"}`；可选 `{"code": "FINVIZ_TIMEOUT", "detail": "..."}` 供前端分支处理。

---

## 11. SSE 扫描流协议

- **Content-Type**：`text/event-stream`。  
- **查询参数**：`task_id`（必填），与 `POST /api/scan/start` 返回值一致。  
- **事件名**（`event:` 字段）：建议固定下列几种，前端 `switch (event.type)` 即可。

| `event`（或 data 内 `type`） | 载荷要点 |
|-----------------------------|----------|
| `progress` | `{ "task_id", "done", "total", "current_symbol": "AAPL", "phase": "fetch|indicators|finviz" }` |
| `hit` | `{ "task_id", "symbol", "scores": {}, "signals": [] }`；命中即推，可批量合并为 `hits`（数组）以降低帧率 |
| `error` | `{ "task_id", "symbol": "MSFT", "message": "..." }`；单股失败不终止整任务（除非致命错误） |
| `done` | `{ "task_id", "summary": { "hits": 12, "errors": 3, "duration_ms": 45000 } }` |

**背压**：服务端对 `hit` 做简单合并（例如每 100ms 或每满 20 条发一批），满足「体感实时」且避免浏览器卡顿。

**任务状态**：内存 dict + 可选 SQLite 表 `scan_tasks`（崩溃后可查最后一次 `progress`，MVP 可仅用内存）。

---

## 12. SQLite 表结构（草案）

路径建议：`%LOCALAPPDATA%/us-stock-screener/data.db`（Windows）或 `~/Library/Application Support/...`（macOS），由环境变量 `DATABASE_URL` 或 `DATA_DIR` 覆盖。

| 表名 | 用途 |
|------|------|
| `ohlcv_cache` | symbol、interval、起止日期、序列 JSON 或规范化行、**expires_at** |
| `finviz_cache` | filters_hash、结果列表 JSON、**expires_at** |
| `earnings_cache` | symbol、财报事件 JSON、**expires_at** |
| `portfolio` | 持仓主表（与 PRD 字段对齐） |
| `portfolio_scan_results` | 每次卖出扫描的持久化结果（可选，便于首页「今日提醒」） |
| `watchlist` | 自选股 |
| `user_prefs` | 卖出信号开关、刷新间隔等（单用户本地应用一条记录即可） |
| `scan_tasks` | （可选）task_id、状态、JSON 摘要 |

索引：`(symbol, interval)`、`expires_at`、watchlist 的 `symbol` 唯一等。初期可用 `CREATE TABLE IF NOT EXISTS`；表多后再引入迁移工具（如 Alembic 或手写版本号）。

---

## 13. 类型与契约对齐

- **后端**：Pydantic v2 模型放在 `backend/models/` 或各 router 的 `schemas.py`，字段名 **camelCase 或 snake_case 二选一全局统一**；若前端用 camelCase，推荐 API 输出 camelCase（FastAPI `alias_generator`）。  
- **前端**：从 OpenAPI 生成 TypeScript（`openapi-typescript`）或手写 `types/api.ts`，**禁止**扫描页与持仓页各写一套重复接口类型。  
- **指标输出**：指标模块返回的 DataFrame / dict 与 API 层之间加一层「序列化适配」，避免把内部列名直接暴露为公共 API（便于改算法不改契约）。

---

## 14. 配置与环境变量

| 变量 | 说明 | 默认 |
|------|------|------|
| `DATA_DIR` | SQLite 与日志根目录 | 按 OS 用户目录 |
| `CORS_ORIGINS` | 前端开发时代源，生产可仅 `http://127.0.0.1:5177` | `*` 仅开发 |
| `SCAN_BATCH_SIZE` | 每批并发拉取数量 | `50` |
| `YFINANCE_TIMEOUT` | 单请求超时秒数 | 与 PRD 或实测调优 |
| `DISABLE_FINVIZ` | 降级为仅三指标全市场 | `false` |
| `OHLCV_CACHE_TTL_SECONDS` | 日线等 OHLCV 在 SQLite 中的缓存秒数 | `900`（15 分钟） |
| `OHLCV_YFINANCE_RETRIES` | Yahoo 返回空表时的重试次数 | `3` |
| `OHLCV_DISABLE_STOOQ_FALLBACK` | 设为 `1`/`true` 关闭 Stooq 日线备用 | 未设（允许备用） |
| `YFINANCE_PROXY` | 仅 yfinance / Stooq 使用的代理 URL，优先于 `HTTPS_PROXY` | 未设 |

---

## 15. 与上一版设计文档的衔接（实现顺序建议）

在「阶段一～二」已写清的前提下，**下一批设计落地**建议按下列顺序写代码与补 OpenAPI，避免返工：

1. `universe.py` + `ohlcv_cache` 读写到通（单 symbol 拉取 + TTL）。  
2. `POST /api/scan/start` + 内存任务 + `GET /api/scan/stream` 打通（假数据 `progress`/`hit` 亦可）。  
3. 接入真实 `engine.py` 批处理，再挂指标管道。  
4. `GET /api/stock/{symbol}/data` 与 `/indicators` 定型后，再开前端 `ScanPage` / `StockDetail`。

OpenAPI / 路由 docstring 可与 Word PRD 章节对照，便于字段审计；**麟龙三指标数值以 Pine 实现为准**。

---

## 16. 待定项（相对第 8 节补充）

- **认证**：纯本地单用户时可无登录；若未来同步云盘，需单独安全设计。  
- **Finviz HTML 变更**：解析层加单元测试夹具（fixture HTML），变更时只改适配器。  
- **Lightweight Charts 数据格式**：K 线与副图时间对齐方案（Unix ms vs 交易日索引）在实现 `StockDetail` 前在本文档补一小节即可。
