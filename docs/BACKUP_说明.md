# 备份到另一台电脑 — 通俗说明

## 「钩子」是什么？我还要不要手跑备份？

- **钩子（hook）**：是 Cursor 软件的一个**自动功能**——当本轮和 AI 的对话**正常结束**时，它会**尝试**自动跑一次备份脚本。你**不需要懂**钩子也能用项目；它只是少点一次鼠标。  
- **手跑备份**：永远可以用，而且**最可靠、最透明**。在 `us-stock-screener` 根目录打开 PowerShell，执行：

  ```powershell
  powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup-project.ps1
  ```

- **结论**：  
  - **不强制**你每天手跑；若 Cursor 钩子生效，对话结束会自动备份。  
  - **重要更新前/拷 U 盘前**，建议**仍手跑一次**，并看下面的 **`BACKUP_VERIFY.txt`**，确认没有缺文件。

---

## 为什么到另一台电脑会「缺文件」？

常见原因有三类：

1. **源电脑当时磁盘上就不全**（例如改完没保存、备份跑得太早）。  
2. **拷贝不完整**（只拷了部分文件夹、U 盘没安全弹出、网盘中途断线）。  
3. **两台电脑路径或操作不一致**（例如漏拷 `backend\routers` 里的新文件）。

---

## 另一台电脑 `git status` 报 `fatal: not a git repository`？

这是**正常现象**，多半不是「Git 坏了」，而是**那台机器上的这份目录里根本没有 `.git`**。

### 常见原因

1. **用了本仓库自带的备份脚本**（`scripts\backup-project.ps1`）  
   脚本**默认不包含**隐藏文件夹 **`.git`**（和 `.venv` 一样被排除），备份包更小、拷 U 盘更快。解压后的目录**能跑项目**，但**不是** Git 克隆下来的仓库，所以 `git status` 会报错。  
   脚本说明里写明了：`Excluded: ... .git (unless -IncludeGit)`。

2. **资源管理器手动复制**  
   Windows 默认**不显示隐藏项**，`.git` 是隐藏目录，容易**没被一起选中**，拷到另一台就只有代码没有版本库。

### 推荐做法（任选其一）

| 做法 | 说明 |
|------|------|
| **在新电脑用 `git clone`** | 若已在 GitHub 建过仓库，这是**最省事**的方式：整份历史、分支、远程都在，直接 `git status` 可用。 |
| **备份时带上 Git** | 在**有 `.git` 的那台电脑**、项目根目录执行：`powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup-project.ps1 -IncludeGit` 再拷备份文件夹（体积会大一些）。 |
| **只要代码、不介意本地无历史** | 在新电脑解压备份后，若仍想用 Git：进入 **`us-stock-screener` 根目录**执行 `git init`，再在 GitHub 上 `git remote add origin ...` 后 `git pull` 或重新关联远程（适合「备份只有代码、远程才是真相」的情况）。 |

**结论**：本仓库设计的「拷到另一台」备份**默认不保证带 Git**；需要 Git 时，请用 **`-IncludeGit`** 或 **GitHub clone**。

---

## 现在脚本做了哪些改进？

每次备份完成后，在 **`backup\us-stock-screener_时间戳\`** 里会多两个文件：

| 文件 | 作用 |
|------|------|
| **`BACKUP_VERIFY.txt`** | 统计：应拷的文件数、**是否在备份里缺文件**、**大小是否一致**。若「Missing」不是 0，说明这次备份本身就不完整。拷到另一台电脑前，**先看这个文件**。 |
| **`BACKUP_ROBOCOPY.log`** | robocopy 详细日志，用于排查为什么某个文件没过去。 |

拷到另一台电脑后，也可以再对比一次（可选）：把整包拷过去，不要只挑子目录。

---

## 新电脑：没有 `uvicorn.exe`、`.venv` 里文件很少？

这与「备份缺文件」往往是两回事：

1. **备份里本来就不带 `.venv`**（脚本用 robocopy 排除了 `.venv` / `venv`），避免几百 MB 虚拟环境拷来拷去。新机器上**一定要自己再建** `backend\.venv`。  
2. **`requirements-smoke.txt` 只装少量依赖**，装完后的 `.venv` **一定比**装过完整 `requirements.txt` 的机器**小很多**，这是正常的。  
3. 若 **`backend\.venv\Scripts` 几乎空、没有 `uvicorn.exe`**，多数是 **`pip` 没装进这个 venv**（装到系统 Python 了）：例如没激活 venv 就执行了 `pip`、或当前 `python` 是 **Microsoft Store 占位符**。  

**建议**：在解压后的 `us-stock-screener` **根目录**执行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-backend-venv.ps1
```

脚本会用 `backend\.venv\Scripts\python.exe -m pip install ...`，避免装错环境。装完再 `cd backend` 用 `.\.venv\Scripts\uvicorn.exe ...` 启动。

---

## 想减少「拷漏」：可选打一个 ZIP

在工程根目录执行（会多生成一个压缩包，方便整包复制）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup-project.ps1 -AlsoZip
```

会得到同名 **`us-stock-screener_时间戳.zip`**，复制时**只拷这一个文件**即可，减少漏文件夹的概率。

---

## Cursor 工作区怎么开，钩子才容易生效？

用 **「打开文件夹」** 直接选 **`us-stock-screener` 这一层**（能看到 `scripts`、`backend` 的那一级）。  
若只打开上一级大文件夹，而上一级没有自己的 `.cursor` 配置，**子目录里的钩子可能不会运行**——这时就靠**手跑**备份即可。
