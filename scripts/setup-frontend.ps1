# Install frontend dependencies (and optionally build) on Windows.
# Run from repo root:
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-frontend.ps1
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-frontend.ps1 -Build
param(
    [string]$ProjectRoot = "",
    [switch]$Build
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
}
$frontend = Join-Path $ProjectRoot "frontend"
$pkg = Join-Path $frontend "package.json"
if (-not (Test-Path -LiteralPath $pkg)) {
    throw "Not found: $pkg (open us-stock-screener as project root?)"
}

function Resolve-NodeExe {
    $candidates = @()
    if ($env:NODE_HOME) {
        $candidates += (Join-Path $env:NODE_HOME "node.exe")
    }
    $whereOut = & where.exe node 2>$null
    if ($whereOut) {
        foreach ($line in $whereOut) { $candidates += $line.Trim() }
    }
    $candidates += @(
        "C:\Program Files\nodejs\node.exe",
        "C:\Program Files (x86)\nodejs\node.exe"
    )
    foreach ($exe in $candidates) {
        if (-not $exe -or -not (Test-Path -LiteralPath $exe)) { continue }
        if ($exe -match '\\WindowsApps\\') { continue }
        $ver = & $exe --version 2>$null
        if ($LASTEXITCODE -eq 0 -and $ver) { return $exe }
    }
    throw @"
Node.js 18+ not found in PATH.

Install from https://nodejs.org/ (LTS), check 'Add to PATH', then open a NEW PowerShell and rerun:
  powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-frontend.ps1
"@
}

$nodeExe = Resolve-NodeExe
$npmCmd = Join-Path (Split-Path $nodeExe -Parent) "npm.cmd"
if (-not (Test-Path -LiteralPath $npmCmd)) {
    throw "npm.cmd not found next to node: $nodeExe"
}

Write-Host "Using Node: $nodeExe"
& $nodeExe --version
& $npmCmd --version

Push-Location $frontend
try {
    Write-Host "Running npm install in $frontend ..."
    & $npmCmd install
    if ($LASTEXITCODE -ne 0) {
        throw "npm install failed (exit $LASTEXITCODE). If you see ERESOLVE, keep vite@^5.4.11 in package.json and delete node_modules + package-lock.json before retry."
    }
    if ($Build) {
        Write-Host "Running npm run build ..."
        & $npmCmd run build
        if ($LASTEXITCODE -ne 0) { throw "npm run build failed (exit $LASTEXITCODE)" }
        Write-Host ""
        Write-Host "OK. Frontend built. Start ONLY backend and open http://127.0.0.1:8004/"
    }
    else {
        Write-Host ""
        Write-Host "OK. Start dev server:"
        Write-Host "  powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-frontend.ps1"
        Write-Host "Then open http://127.0.0.1:5177/ (backend must run on :8004)"
    }
}
finally {
    Pop-Location
}
