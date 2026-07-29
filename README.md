# 美股智能选股系统（US Stock Screener）

基于《美股选股系统 PRD v3.0 最终版》整理的本地化选股工具：**以麟龙三指标 + Juece 穿越做买卖点判断**（扫描买、持仓卖、追踪验证 B/A）；含可选 Finviz/CSV 预筛、15 类形态参考、Watchlist、财报提醒与买卖区间建议。

详细设计见 [docs/DESIGN.md](docs/DESIGN.md)；**工程路线图**见 [docs/PRD_FULL_ROADMAP.md](docs/PRD_FULL_ROADMAP.md)。**麟龙三指标**（决策曲线、中期方向、饱和度）以策略作者在 **TradingView 的 Pine** 为唯一权威，见 **[docs/SPEC_AUTHORITY.md](docs/SPEC_AUTHORITY.md)**；Word PRD 不与 Pine 冲突时仍可作路由、缓存、页面等非指标参考。**帮助测试**：[docs/SELF_TEST.md](docs/SELF_TEST.md)。

**维护约定**：较大功能或发版前，**建议**同步更新 **[docs/SELF_TEST.md](docs/SELF_TEST.md)**（**主测试文档**）；**新功能**自测步骤可复制到 **「一、新功能快速测试」** 最上，并在 **「十三、自测文档变更速览」** 表顶追加一行。**GitHub Actions** 仅跑 **backend pytest**（**不再**强制同批改 `SELF_TEST.md`）。Cursor 仓库规则见 **`.cursor/rules/self-test-doc-sync.mdc`**（建议性）。

## 仓库结构（当前）

```
us-stock-screener/
├── backend/
│   ├── main.py
│   ├── core/           # 配置（CORS、环境变量）
│   ├── routers/        # API 路由
│   ├── indicators/     # 三指标引擎（mid / saturation / decision_curve 已接 /indicators）
│   ├── screener/       # universe + 逐股扫描（MVP，已接 /api/scan/stream）
│   ├── db/             # SQLite（OHLCV 缓存等）
│   └── models/         # 共享 Pydantic 模型（占位）
├── frontend/           # Vite + React（MVP：一键跑扫描 SSE 日志）
├── docs/DESIGN.md
├── docs/PRD_FULL_ROADMAP.md
└── scripts/ …
```

在 `frontend/` 执行 `npm install` 与 `npm run dev`（需本机已装 Node 18+）。

### GitHub Actions（云侧 CI）

**【更新 2026-06-22】** 任意分支的 **push** 与 **pull_request** 会跑 **[.github/workflows/ci.yml](.github/workflows/ci.yml)**：**backend**（compileall + **pytest**）。**`self-test-doc`** 已移除，改代码**不必**同批改 `SELF_TEST.md` 才能 push。在 GitHub 仓库页打开 **Actions** 标签即可查看。

## 环境要求

- Python **3.12**（安装完整依赖 `requirements.txt` 时推荐；`pandas-ta` 在 PyPI 上已无 0.3.x，0.4.x 需较新 pandas/numpy，且上游要求 Python≥3.12）
- Node.js 18+

### pip 在中文 Windows 上报 `UnicodeDecodeError` / `gbk` / `cp936`

通常是因为 **`requirements*.txt` 含中文注释且文件为 UTF-8**，系统默认用 GBK 读 requirements，pip 会解码失败。本仓库的 `requirements-smoke.txt`、`requirements.txt` 顶部注释已改为 **纯 ASCII**；若你本地或旧备份里仍带中文注释，请删掉中文行或整文件改为 UTF-8 且设置 `PYTHONUTF8=1` 后再装。临时绕过：`pip install fastapi==0.111.0 "uvicorn[standard]==0.29.0"`（不读 requirements 文件）。

### Yahoo 拉不到 OHLCV（`no OHLCV rows` 或 `candles` 为空）

`yfinance` 访问的是 Yahoo Finance。若你所在网络对 Yahoo **超时、阻断或返回非 JSON**（控制台常见 `Expecting value: line 1 column 1`），接口会拿不到数据。请按 **`requirements-smoke.txt`** 安装 **`yfinance` 0.2.x + `curl_cffi`**（**不要**单独执行 `pip install -U yfinance`，否则会装上 **1.x** 且与本项目当前用法不兼容）；装完后**重启 uvicorn**。

1. **推荐：配置代理后，在「同一 PowerShell 窗口」里启动 uvicorn**  
   环境变量**不会**自动带到新窗口；你在 `C:\Users\grace` 设了变量，若另开窗口进 `backend` 再跑 uvicorn，进程里**没有**代理。请按顺序执行（端口改成你的）：

   ```powershell
   cd "你的路径\us-stock-screener\backend"
   $env:HTTPS_PROXY="http://127.0.0.1:15236"
   $env:HTTP_PROXY="http://127.0.0.1:15236"
   # 可选：只给 yfinance 用单独地址
   # $env:YFINANCE_PROXY="http://127.0.0.1:15236"
   .\.venv\Scripts\uvicorn.exe main:app --reload --host 127.0.0.1 --port 8004
   ```

   代码会从上述变量读取代理，并**显式传入 yfinance**（仅设系统代理而进程内未读 env 时，以前会拉不到 Yahoo）。

2. **启动前自检（仍在同一窗口）**：

   ```powershell
   .\.venv\Scripts\python.exe -c "import os; from core.config import get_yfinance_proxy_url; print('proxy=', get_yfinance_proxy_url())"
   ```

   应打印出 `http://127.0.0.1:15236`；若为 `None`，说明当前进程**没有**带上代理，不要先开 uvicorn。

3. **可选环境变量**  
   - `YFINANCE_PROXY`：只给行情用，优先于 `HTTPS_PROXY`。  
   - `OHLCV_YFINANCE_RETRIES`：Yahoo 连续空表时的重试次数（默认 `3`）。  
   - `OHLCV_DISABLE_STOOQ_FALLBACK`：设为 `1` / `true` 则**关闭** Stooq 日线备用（默认开启，但 Stooq 在部分网络会要求浏览器验证，不一定可用）。

4. **用 `backend/.env` 固定代理（推荐，避免每次手敲）**  
   - 在 `backend` 目录有模板文件 **`env.example`**（无点前缀，资源管理器里好找；若你仓库里仍有 `.env.example` 也可用）。在 PowerShell 中执行：  
     `copy env.example .env`  
   - 用记事本打开 **`.env`**，把 `http://127.0.0.1:15236` 改成你的 VPN HTTP 代理地址。  
   - `pip install -r requirements-smoke.txt` 会安装 `python-dotenv`；**重启 uvicorn** 后，启动日志里应出现 `yfinance proxy is configured`。  
   - 同一台机器上，**已在 PowerShell 里 `$env:HTTPS_PROXY=...` 设置的代理仍优先于 `.env`**（`override=false`）。

5. **备用源**：在 `interval=1d` 时，若 Yahoo 无数据，会尝试 **Stooq**；成功时 JSON 里会有 `"provider":"stooq"`。

## 备份到另一台电脑

**通俗说明（钩子、缺文件、是否要手跑）**：见 **[docs/BACKUP_说明.md](docs/BACKUP_说明.md)**。

1. **手动备份（推荐先试用）**  
   在 `us-stock-screener` 根目录执行：

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup-project.ps1
   ```

   会在项目下的 `backup\us-stock-screener_YYYYMMDD_HHMMSS\` 生成一份拷贝（已排除 `node_modules`、`.venv`、`backup` 等；默认不含 `.git`，需要版本历史时加 `-IncludeGit`）。

2. **Agent 结束后自动备份（推荐）**  
   已配置项目级 Cursor 钩子：`stop` 时运行 `.cursor/hooks/backup-on-stop.ps1`，会调用 `scripts\backup-project.ps1`，在 **`backup\us-stock-screener_时间戳\`** 生成一份与当前磁盘源码一致的拷贝。  
   - **请用「打开文件夹」选择 `us-stock-screener` 根目录**作为工作区（或工作区根下能向上/向下找到 `us-stock-screener\scripts\backup-project.ps1`）；否则钩子可能找不到脚本。若只打开上一级「麟龙选股」且该目录下没有 `.cursor/hooks`，子文件夹里的钩子**不会**执行。  
   - 在 Cursor **Hooks** 设置里可查看是否加载；备份完成后控制台会输出 `Backup completed: ...`。  
   - 钩子超时已设为 **300 秒**（大目录 robocopy 较慢）。  
   - **AI 编辑 `backend/**/*.py` 时**：项目规则会提醒在本轮结束前再跑一次备份（与 `stop` 钩子互补）。

3. **拷到另一台机器**  
   复制整个 `us-stock-screener_时间戳` 文件夹即可；包内 `BACKUP_README.txt` 有简要运行说明。  
   **说明**：备份是运行脚本**当时**磁盘上工程目录的镜像；若某文件尚未保存、或你从旧目录跑脚本，备份里会缺新文件。脚本在结束后会对比 `backend/routers/*.py` 并在控制台打出 **WARNING**（若有缺失）。

4. **新电脑上的 `.venv` 与 `uvicorn.exe`（重要）**  
   - 备份**故意不包含** `.venv` / `venv`（体积大、且与机器绑定），拷过去后**必须在新机器上重新建虚拟环境**。  
   - `requirements-smoke.txt` 只装少量包，`.venv` 里文件数**会比**装过完整 `requirements.txt` 的机器**少很多**，这是正常的。  
   - 若 **`backend\.venv\Scripts` 里几乎没有东西、也没有 `uvicorn.exe`**，多半是 **`pip` 装进了系统 Python**（没进 venv）：常见原因包括未激活 venv、在错误目录执行了 `pip`、或 PATH 里只有 **Microsoft Store 的 `python` 占位符**（能弹出商店，不能真跑）。  
   - **推荐**：在备份解压后的 **`us-stock-screener` 根目录**执行一键脚本（用 venv 里的 `python -m pip`，避免装错地方）：

     ```powershell
     powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-backend-venv.ps1
     ```

     然后从 `backend` 启动（见上文「配置代理」小节里的 `uvicorn` 命令）。若脚本提示找不到 Python，请从 [python.org](https://www.python.org/downloads/) 安装 **3.12**，勾选 **Add to PATH**，不要用商店占位符。

## 详细测试方法

以下按「先自动化、再浏览器」顺序写；**逐步自测请以 [docs/SELF_TEST.md](docs/SELF_TEST.md) 为准（主文档，随代码更新）**；本节为摘要，便于快速浏览。

### 1. 后端自动化（pytest）

在 **`backend`** 目录：

```powershell
cd "你的路径\us-stock-screener\backend"
.\.venv\Scripts\python.exe -m pip install -r requirements-smoke.txt
.\.venv\Scripts\python.exe -m pytest tests -q
```

**期望**：全部通过（例如 `5 passed`），无 ERROR。失败时先确认使用的是 **`.venv` 里的 Python**，而非系统未装依赖的 `python`。

### 2. 环境与进程自检

| 步骤 | 操作 | 期望 |
|------|------|------|
| 健康检查 | 浏览器或 `curl http://127.0.0.1:8004/api/health` | `{"status":"ok"}` |
| 扫描环境 | 打开 `http://127.0.0.1:8004/api/debug/scan-env` | 可见 `get_scan_max_symbols`、`symbolValidateOnCreate` 等；与 `backend/.env` 一致 |
| 代理 / yfinance | `http://127.0.0.1:8004/api/debug/proxy` | `proxyConfigured`、`curlCffiInstalled` 等；不泄露代理口令 |
| OpenAPI | `http://127.0.0.1:8004/docs` | 可见 `/api/scan/*`、`/api/stock/*`、`/api/finviz_filters/*`、`/api/portfolio` 等 |

### 3. 扫描页（Finviz 预筛 + 虚拟命中列表 + SSE 日志）

1. 切到 **「扫描」** 页签。  
2. **Finviz 预筛区（页面上方）**  
   - 点击 **「加载筛选项（schema）」**：应出现提示文案（含 `finvizfinance` 版本）；**信号**下拉中有选项（若 `finvizfinance` 未安装或 `DISABLE_FINVIZ=1`，schema 会带中文 `hint`，预览会显示「已跳过」或结构化错误说明）。`requirements-smoke.txt` 已包含 `finvizfinance`，请用 **启动 uvicorn 的同一 `.venv`** 执行 `pip install -r requirements-smoke.txt`。  
   - 中间 **JSON** 为 `finviz_filters` 对象（默认示例为大市值）；可选 **信号** 后点 **「预览代码列表」**：下方虚拟列表出现代码（最多 200 行），列表可滚动且大量代码时不卡顿。**可复制示例**见 [docs/SELF_TEST.md](docs/SELF_TEST.md) **第五节**；扫描页亦有「填入示例」按钮。  
3. **扫描请求体**：下方大文本框为 `POST /api/scan/start` 的 JSON（如 `universe`、`use_finviz`、`intersect_with_indicators`）。  
4. 点 **「运行扫描」**：  
   - **「扫描命中」** 表格为虚拟列表：每行含 **代码、P、紧迫度、是否三指标命中、信号摘要**；命中条数随 SSE 的 `hit` 事件增加。  
   - **「事件日志」** 仅保留最近约 **150 条** `progress` / `error` / `done` 文本，避免长任务卡死 DOM。  
5. **环境变量**：`SCAN_MAX_SYMBOLS`、`SCAN_OHLCV_RANGE` 控制扫描规模与 OHLCV 周期（见 `backend/env.example`）。

### 4. K 线页（日线 + 决策曲线副图）

1. 切到 **「K线」** 页签。  
2. 输入代码（如 `AAPL`），点 **「加载 K 线 + 决策曲线」**。  
3. **期望**：**联动视图**（`SyncedStockCharts`）：蜡烛图与决策曲线 **时间轴、十字线同步**；显示 **OHLC** 与 **Juece/JueceA**；**主图区滚轮** 同时缩放 **两图 X 轴**；**右侧价格轴窄条** 滚轮缩放 **该图 Y**，双击恢复自动 Y。标题行 **`jueceFormula`** 与接口 `decisionCurve.meta.jueceFormula` 一致（默认 **`(36 + P) * 1.36`**，与作者 TradingView「决策曲线」相同）。`decisionCurve.meta.params.jueceASpan` 与后端 **`DECISION_JUECE_A_SPAN`**（默认 5）一致，可在 `backend/.env` 调节。  
   - **与 TV 对表（可选）**：在 **`backend`** 运行 **`scripts/dump_p_pine_components.py`**（与 `GET .../data` 同源拉 OHLCV，并写出 `*_ohlcv.csv`、`*_p_parts.csv`），步骤见 **`docs/PINE_ALIGNMENT_TRACKER.md`**。  
   - **展开式**：若需 **`36 + P * 1.36`**，设 **`DECISION_JUECE_LINEAR_FORM=1`**（或 **`DECISION_JUECE_LEGACY_PARENTHESES=0`**）后重启。**P 的 25 个子项** 与占位 **24 条规则** 仍不同，逐根一致需按 Pine 重写（见 **`docs/DECISION_CURVE_TRADINGVIEW_PARITY.md`**）。  
4. 若 **K 线成功、指标失败**：应出现黄色提示「指标加载失败…」，蜡烛图仍可显示。  
5. **接口核对（可选）**：`GET /api/stock/AAPL/data?interval=1d&range=6mo` 与 `GET /api/stock/AAPL/indicators?interval=1d&range=6mo` 中 `decisionCurve.series` / `meta.referenceLines` 与页面一致。

### 5. 持仓页（行情 enrich + 卖出扫描）

1. 添加一条持仓后点 **「刷新」**（或从其他页切到 **「持仓」** 时会自动触发一次加载）。  
2. **期望**：列表在 **`GET /api/portfolio/?enrich=true` 成功后会先出现**（代码、股数、成本、现价等）；随后 **`POST /api/sell_scan`** 合并紧迫度与卖出信号；即使卖出扫描失败或超时，**持仓行不应被整表清空**（仅可能缺少紧迫度/信号或顶部有错误提示）。  
3. 若某行 **卖出信号** 列为红色错误文案，多为该股 OHLCV/指标失败，对照第 2 节代理与 `/api/debug/proxy`。

### 6. 自选股与设置

- **自选股**：添加 / 删除 / 刷新列表；后端支持 `PATCH` 改标签与备注，当前 MVP 界面以列表展示为主。  
- **设置**：加载 JSON、勾选卖出信号、保存后 prefs 与 UI 主题生效（依赖后端 `/api/settings`）。  

### 7. 前端构建（发布前）

```powershell
cd "你的路径\us-stock-screener\frontend"
npm install
npm run build
```

**期望**：`tsc -b` 与 `vite build` 无错误。

**【常见】`npm install` 报 `ERESOLVE`（Vite 与 `@vitejs/plugin-react` 冲突）**：多半是在本目录执行过 **`npm audit fix --force`**，把 **Vite 升到 8** 而 **`@vitejs/plugin-react@4.x` 仅支持 Vite 4–7**。请打开 **`frontend/package.json`**，将 **`vite`** 改回 **`^5.4.11`**（与仓库一致），**`@vitejs/plugin-react`** 保持 **`^4.3.1`**；删除本目录下的 **`node_modules`** 与 **`package-lock.json`** 后重新执行 **`npm install`**。不要再用 **`npm audit fix --force`** 处理本前端（易破坏 semver）。若确需消除审计告警，应在确认 **Vite 与 plugin-react 主版本成对**后再手工升级（例如 Vite 8 需 **`@vitejs/plugin-react` 6+**），并自行跑通 `npm run dev` / `npm run build`。

### 8. 其他 API 速查（可选）

| 测试项 | 做法 | 期望 |
|--------|------|------|
| 个股 OHLCV | `GET http://127.0.0.1:8004/api/stock/AAPL/data?interval=1d&range=1y` | `candles` 非空；`provider` 为 `yahoo` 或 `stooq` |
| 三指标 + 卖出摘要 | `GET .../indicators?...` | `decisionCurve`、`sellSignals` 等字段存在 |
| Finviz 预览（API） | `POST /api/finviz_filters/preview`，body 含 `filters` / `signal` / `limit` | 返回 `symbols`；失败时多为 HTTP 200 且 `count=0`，看 `hintZh` / `finvizError` / `skipped` |
| 持仓 / 自选 CRUD | 见 `/docs` 或 Swagger | `placeholder: false`；非法代码 400；DB 路径见 `db/paths.py` |
| 备份脚本 | 项目根：`.\scripts\backup-project.ps1` | `backup\` 下新生成时间戳目录 |

说明：`requirements.txt` 含 finviz 等，安装更久；**日常验证用 `requirements-smoke.txt` 即可**。Finviz 相关功能需满足 **未设置 `DISABLE_FINVIZ`** 且依赖可导入。

## 后续实现步骤

1. ~~在 `backend/` 初始化 FastAPI、挂载 `routers/` 与 CORS~~（已完成骨架）。
2. ~~`indicators/` 三指标基线~~、`screener/` 小样本扫描 + ~~`scan` SSE 真数据~~、~~`frontend/` Vite 最小页~~（MVP 已接；TV 对表与 PRD 公式仍待迭代）。
3. ~~扫描页：Finviz 预筛区 + 命中虚拟列表~~；持仓现价与信号 chips、卖出扫描持久化；Finviz **全量表单化**筛选、Scan 独立路由/组件等见 `PRD_FULL_ROADMAP.md`。

## 免责声明

本软件不执行任何交易指令；所有信号仅供辅助判断。
