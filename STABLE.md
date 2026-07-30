# 麟龙选股稳定版 (linlong-xuanggu-stable)

## Origin

- Snapshot of `us-stock-screener` at commit **c5e7172** (`202607240909`)
- **Last commit before automatic buy-point pipeline** (`f567393` and later)
- No `BuyPipelinePage`, `pipeline_store`, or `pipeline_runner`
- Watchlist notes are archived per symbol (`watchlist_symbol_notes`); deleting and re-adding restores the last saved note
- Kept as a runnable stable line separate from main development

## Ports (do not collide with main / other local apps)

| Service | Port | URL |
|---------|------|-----|
| Frontend (Vite) | **5177** | http://127.0.0.1:5177/ |
| Backend (Uvicorn) | **8004** | http://127.0.0.1:8004/ |

Vite proxies `/api` → `http://127.0.0.1:8004`.

## Quick start

```powershell
# Backend
cd backend
.\.venv\Scripts\uvicorn.exe main:app --reload --host 127.0.0.1 --port 8004

# Frontend (another terminal, repo root)
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-frontend.ps1
```

## Relation to main repo

This repository was created from a local clone of `nashinback/us-stock-screener` at `c5e7172`, then re-rooted as a new `main` history. Do not force-push into the original `us-stock-screener` repo from this tree.
