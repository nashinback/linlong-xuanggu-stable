# Backup project tree for copying to another PC (ASCII script for Windows PowerShell 5.x encoding safety).
# Usage from repo root:
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup-project.ps1
# Optional:
#   -BackupParent "D:\Backups"
#   -IncludeGit   (include .git folder)
#   -AlsoZip      (create us-stock-screener_YYYYMMDD_HHMMSS.zip next to the folder; easier USB copy)
param(
    [string]$BackupParent = "",
    [string]$ProjectRoot = "",
    [switch]$IncludeGit,
    [switch]$AlsoZip
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
}
if (-not $BackupParent) {
    $BackupParent = Join-Path $ProjectRoot "backup"
}

$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$dest = Join-Path $BackupParent "us-stock-screener_$stamp"

New-Item -ItemType Directory -Force -Path $dest | Out-Null

$exclude = @(
    "node_modules", "__pycache__", ".venv", "venv", ".pytest_cache",
    "dist", "build", "backup"
)
if (-not $IncludeGit) {
    $exclude += ".git"
}

$xdArgs = @()
foreach ($d in $exclude) {
    $xdArgs += "/XD"
    $xdArgs += $d
}

$logFile = Join-Path $dest "BACKUP_ROBOCOPY.log"
$allArgs = @(
    $ProjectRoot,
    $dest,
    "/E",
    "/R:2",
    "/W:2",
    "/LOG:$logFile",
    "/TEE",
    "/XF", "*.pyc"
) + $xdArgs

& robocopy.exe @allArgs
$exit = $LASTEXITCODE
if ($null -eq $exit) {
    throw "robocopy did not set LASTEXITCODE"
}
if ($exit -ge 8) {
    throw "robocopy failed with exit code $exit (see BACKUP_ROBOCOPY.log in the backup folder)"
}

$srcRoot = (Resolve-Path $ProjectRoot).Path
$dstRoot = (Resolve-Path $dest).Path

function Test-ShouldSkipRelativePath {
    param(
        [string]$RelPathLower,
        [bool]$GitIncluded
    )
    $r = $RelPathLower.Replace("/", "\")
    if ($r.StartsWith("backup\")) { return $true }
    if (-not $GitIncluded -and $r.StartsWith(".git\")) { return $true }
    if ($r.StartsWith("node_modules\")) { return $true }
    if ($r.StartsWith("dist\")) { return $true }
    if ($r.StartsWith("build\")) { return $true }
    if ($r -match '\\__pycache__\\') { return $true }
    if ($r -match '\\\.venv\\') { return $true }
    if ($r -match '\\venv\\') { return $true }
    if ($r -match '\\.pytest_cache\\') { return $true }
    return $false
}

# Full-tree verify: every source file (except excluded dirs) must exist in backup with same length.
$missing = New-Object System.Collections.Generic.List[string]
$mismatchSize = New-Object System.Collections.Generic.List[string]
$fileCount = 0
Get-ChildItem -LiteralPath $srcRoot -Recurse -File -Force -ErrorAction SilentlyContinue | ForEach-Object {
    $full = $_.FullName
    if ($full.Length -le $srcRoot.Length) { return }
    $rel = $full.Substring($srcRoot.Length).TrimStart([char]92, [char]47)
    $relLower = $rel.ToLowerInvariant()
    if (Test-ShouldSkipRelativePath -RelPathLower $relLower -GitIncluded:$IncludeGit) { return }
    $fileCount++
    $dstFile = Join-Path $dstRoot $rel
    if (-not (Test-Path -LiteralPath $dstFile)) {
        [void]$missing.Add($rel)
        return
    }
    $srcLen = (Get-Item -LiteralPath $full).Length
    $dstLen = (Get-Item -LiteralPath $dstFile).Length
    if ($srcLen -ne $dstLen) {
        [void]$mismatchSize.Add("$rel (src=$srcLen dst=$dstLen)")
    }
}

$verifyPath = Join-Path $dstRoot "BACKUP_VERIFY.txt"
$lines = @(
    "Source: $srcRoot",
    "Backup: $dstRoot",
    "Compared file count (non-excluded): $fileCount",
    "Missing in backup: $($missing.Count)",
    "Size mismatch: $($mismatchSize.Count)",
    ""
)
if ($missing.Count -gt 0) {
    $lines += "=== MISSING (copy failed or robocopy skipped) ==="
    $lines += $missing
    $lines += ""
}
if ($mismatchSize.Count -gt 0) {
    $lines += "=== SIZE MISMATCH ==="
    $lines += $mismatchSize
    $lines += ""
}
Set-Content -Path $verifyPath -Value ($lines -join [Environment]::NewLine) -Encoding UTF8

if ($missing.Count -gt 0) {
    foreach ($m in $missing) {
        Write-Warning "BACKUP VERIFY MISSING: $m"
    }
    Write-Warning "See BACKUP_VERIFY.txt and BACKUP_ROBOCOPY.log inside: $dstRoot"
}
if ($mismatchSize.Count -gt 0) {
    foreach ($m in $mismatchSize) {
        Write-Warning "BACKUP VERIFY SIZE: $m"
    }
}

# Quick routers/*.py name check (same as before, helps spot unsaved new files in routers)
$routerSrc = Join-Path $srcRoot "backend\routers"
$routerDst = Join-Path $dstRoot "backend\routers"
if ((Test-Path $routerSrc) -and (Test-Path $routerDst)) {
    $srcPy = Get-ChildItem -LiteralPath $routerSrc -Filter "*.py" -File -ErrorAction SilentlyContinue | Sort-Object Name
    $dstPy = Get-ChildItem -LiteralPath $routerDst -Filter "*.py" -File -ErrorAction SilentlyContinue | Sort-Object Name
    $cmp = Compare-Object -ReferenceObject ($srcPy | ForEach-Object Name) -DifferenceObject ($dstPy | ForEach-Object Name)
    if ($cmp) {
        foreach ($row in $cmp) {
            if ($row.SideIndicator -eq "<=") {
                Write-Warning "BACKUP routers/*.py name missing in dest: $($row.InputObject)"
            }
        }
    }
} elseif (Test-Path $routerSrc) {
    Write-Warning "BACKUP: backend\routers missing in destination. dest=$dstRoot"
}

if ($AlsoZip) {
    $zipPath = Join-Path $BackupParent "us-stock-screener_$stamp.zip"
    if (Test-Path -LiteralPath $zipPath) {
        Remove-Item -LiteralPath $zipPath -Force
    }
    Compress-Archive -Path (Join-Path $dstRoot '*') -DestinationPath $zipPath -CompressionLevel Optimal
    Write-Host "ZIP created: $zipPath"
}

$when = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
$readmeLines = @(
    "Backup created at: $when",
    "",
    "After copying to another PC, open BACKUP_VERIFY.txt in this folder.",
    "If 'Missing in backup' is not 0, the copy was incomplete — see BACKUP_ROBOCOPY.log.",
    "For USB copy, consider running backup with -AlsoZip for a single .zip file.",
    "",
    "On another machine:",
    "1) Copy this whole folder (or the .zip) — do not copy only part of it.",
    "2) Install Python 3.12+ from python.org (Add to PATH). Avoid Windows Store python stub.",
    "3) Open PowerShell in this folder (you should see scripts\\ and backend\\ here):",
    "    powershell -NoProfile -ExecutionPolicy Bypass -File .\\scripts\\setup-backend-venv.ps1",
    "   (Backup excludes .venv; that script creates backend\\.venv and installs requirements-smoke.txt via venv python.)",
    "4) cd backend; .\\.venv\\Scripts\\uvicorn.exe main:app --reload --host 127.0.0.1 --port 8004",
    "5) Open http://127.0.0.1:8004/api/health",
    "",
    "Manual alternative: cd backend; python -m venv .venv; .\\.venv\\Scripts\\python.exe -m pip install -r requirements-smoke.txt",
    "",
    "Excluded: node_modules, __pycache__, .venv, venv, .pytest_cache, dist, build, backup, .git (unless -IncludeGit).",
    "",
    "See README.md in the project root and docs/BACKUP_说明.md (Chinese)."
)
$readme = $readmeLines -join [Environment]::NewLine
Set-Content -Path (Join-Path $dest "BACKUP_README.txt") -Value $readme -Encoding UTF8

Write-Host "Backup completed: $dest"
if ($missing.Count -eq 0 -and $mismatchSize.Count -eq 0) {
    Write-Host "VERIFY OK: $fileCount files matched (see BACKUP_VERIFY.txt)."
} else {
    Write-Host "VERIFY ISSUES: missing=$($missing.Count) sizeMismatch=$($mismatchSize.Count) — open BACKUP_VERIFY.txt"
}
