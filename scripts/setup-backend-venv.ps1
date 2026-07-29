# Create backend\.venv and install requirements-smoke.txt (Windows PowerShell 5.x).
# Run from repo root:
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-backend-venv.ps1
# Why: backup excludes .venv; pip without venv fills global Python and leaves .venv empty.
param(
    [string]$ProjectRoot = ""
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
}
$backend = Join-Path $ProjectRoot "backend"
$req = Join-Path $backend "requirements-smoke.txt"
if (-not (Test-Path -LiteralPath $req)) {
    throw "Not found: $req (open us-stock-screener as project root?)"
}

function Test-RealPython {
    param([string]$Exe)
    if (-not $Exe -or -not (Test-Path -LiteralPath $Exe)) { return $false }
    if ($Exe -match '\\WindowsApps\\') { return $false }
    $save = $ErrorActionPreference
    $ErrorActionPreference = "SilentlyContinue"
    try {
        $out = & $Exe -c "import sys; print(sys.executable)" 2>$null
        return ($LASTEXITCODE -eq 0 -and $out)
    }
    finally {
        $ErrorActionPreference = $save
    }
}

function Resolve-PythonForVenv {
    $save = $ErrorActionPreference
    $ErrorActionPreference = "SilentlyContinue"
    try {
        $pyCmd = Get-Command py -ErrorAction SilentlyContinue
        if ($pyCmd) {
            foreach ($spec in @("-3.12", "-3.11", "-3.10")) {
                $out = & py $spec -c "import sys; print(sys.executable)" 2>$null
                if ($LASTEXITCODE -eq 0 -and $out) {
                    $cand = $out.Trim()
                    if (Test-RealPython -Exe $cand) { return $cand }
                }
            }
        }
    }
    finally {
        $ErrorActionPreference = $save
    }
    $whereOut = & where.exe python 2>$null
    if ($whereOut) {
        foreach ($line in $whereOut) {
            $cand = $line.Trim()
            if (Test-RealPython -Exe $cand) {
                $resolved = & $cand -c "import sys; print(sys.executable)" 2>$null
                if ($resolved) { return $resolved.Trim() }
            }
        }
    }
    throw "Python 3.10+ not found (skip Microsoft Store stub). Install from https://www.python.org/downloads/ and enable 'Add to PATH', or use py -3.12."
}

$pythonExe = Resolve-PythonForVenv
$ver = & $pythonExe -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
if (-not $ver) { throw "Cannot read Python version from: $pythonExe" }
$maj, $min = $ver.Split(".")
if ([int]$maj -lt 3 -or ([int]$maj -eq 3 -and [int]$min -lt 10)) {
    throw "Need Python 3.10+ (README recommends 3.12). Got $ver from $pythonExe"
}

$venvPy = Join-Path $backend ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $venvPy)) {
    Write-Host "Creating venv: $backend\.venv"
    Push-Location $backend
    try {
        & $pythonExe -m venv .venv
    }
    finally {
        Pop-Location
    }
    if (-not (Test-Path -LiteralPath $venvPy)) {
        throw "venv python missing after venv create: $venvPy"
    }
}
else {
    Write-Host "Reusing existing venv: $venvPy"
}

Write-Host "Upgrading pip..."
& $venvPy -m pip install --upgrade pip
Write-Host "Installing: $req"
& $venvPy -m pip install -r $req

$uvicorn = Join-Path $backend ".venv\Scripts\uvicorn.exe"
if (-not (Test-Path -LiteralPath $uvicorn)) {
    Write-Error "uvicorn.exe still missing: $uvicorn`nScroll up for pip errors (network, proxy, or version conflict)."
    exit 1
}

Write-Host ""
Write-Host "OK. Start server from backend folder:"
Write-Host "  cd `"$backend`""
Write-Host "  .\.venv\Scripts\uvicorn.exe main:app --reload --host 127.0.0.1 --port 8004"
