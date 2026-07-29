# Cursor `stop` hook: after this agent turn, mirror the repo into backup/ (robocopy).
# Does not block Cursor on failure; writes to stdout/stderr.
# Finds `scripts/backup-project.ps1` whether the workspace root is `us-stock-screener`
# or a parent folder (e.g. repo lives in `...\parent\us-stock-screener`).

$ErrorActionPreference = "Continue"

try {
    $null = [Console]::In.ReadToEnd()
} catch {
    # stdin may be empty
}

function Find-ProjectRootContainingBackupScript {
    param([string]$StartDir)
    $current = $StartDir
    for ($i = 0; $i -lt 12; $i++) {
        if (-not $current) { return $null }
        $direct = Join-Path $current "scripts\backup-project.ps1"
        if (Test-Path -LiteralPath $direct) {
            return $current
        }
        $nested = Join-Path $current "us-stock-screener\scripts\backup-project.ps1"
        if (Test-Path -LiteralPath $nested) {
            return (Join-Path $current "us-stock-screener")
        }
        $parent = Split-Path -Path $current -Parent
        if (-not $parent -or ($parent -eq $current)) {
            break
        }
        $current = $parent
    }
    return $null
}

# .cursor/hooks -> workspace root (folder that contains .cursor)
$hooksDir = $PSScriptRoot
$cursorDir = Split-Path -Path $hooksDir -Parent
$workspaceRoot = Split-Path -Path $cursorDir -Parent

$projectRoot = Find-ProjectRootContainingBackupScript -StartDir $workspaceRoot
if (-not $projectRoot) {
    Write-Host "backup-on-stop: could not find scripts\backup-project.ps1 starting from $workspaceRoot (open us-stock-screener or its parent in Cursor)."
    exit 0
}

$script = Join-Path $projectRoot "scripts\backup-project.ps1"
if (-not (Test-Path -LiteralPath $script)) {
    Write-Host "backup-on-stop: script missing at $script"
    exit 0
}

Write-Host "backup-on-stop: ProjectRoot=$projectRoot"
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $script -ProjectRoot $projectRoot 2>&1 | ForEach-Object { Write-Host $_ }
