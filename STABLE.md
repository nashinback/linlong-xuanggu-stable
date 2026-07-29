# 麟龙选股稳定版 (us-stock-screener-stable)

## Origin

- Snapshot of `us-stock-screener` at commit **4509c0e** (`202607241543`)
- Pre–strict stage ladder baseline; kept as a runnable stable line separate from main development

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

This repository was created from a local clone of `nashinback/us-stock-screener` at `4509c0e`, then re-rooted as a new `main` history. Do not force-push into the original `us-stock-screener` repo from this tree.
