# Start Vite dev server (port 5177, proxies /api to :8004).
# Run from repo root:
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-frontend.ps1
param(
    [string]$ProjectRoot = ""
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
}
$frontend = Join-Path $ProjectRoot "frontend"
$pkg = Join-Path $frontend "package.json"
$nm = Join-Path $frontend "node_modules"
if (-not (Test-Path -LiteralPath $pkg)) {
    throw "Not found: $pkg"
}
if (-not (Test-Path -LiteralPath $nm)) {
    throw "node_modules missing. Run first: powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-frontend.ps1"
}

function Resolve-NodeExe {
    if ($env:NODE_HOME) {
        $cand = Join-Path $env:NODE_HOME "node.exe"
        if (Test-Path -LiteralPath $cand) { return $cand }
    }
    $whereOut = & where.exe node 2>$null
    if ($whereOut) {
        foreach ($line in $whereOut) {
            $cand = $line.Trim()
            if ($cand -and (Test-Path -LiteralPath $cand) -and $cand -notmatch '\\WindowsApps\\') {
                return $cand
            }
        }
    }
    throw "Node.js not found. Run setup-frontend.ps1 after installing Node 18+ from https://nodejs.org/"
}

$nodeExe = Resolve-NodeExe
$npmCmd = Join-Path (Split-Path $nodeExe -Parent) "npm.cmd"

Write-Host "Frontend dev -> http://127.0.0.1:5177/  (API proxy -> http://127.0.0.1:8004)"
Write-Host "Keep backend running: cd backend; .\.venv\Scripts\uvicorn.exe main:app --reload --host 127.0.0.1 --port 8004"
Write-Host ""

Push-Location $frontend
try {
    & $npmCmd run dev
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
finally {
    Pop-Location
}

