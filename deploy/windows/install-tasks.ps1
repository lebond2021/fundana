<#
.SYNOPSIS
    Register the FundANA scheduled tasks on native Windows (no Docker required).

.DESCRIPTION
    Creates two per-user tasks (no administrator rights needed, they run only while
    you are logged on):
      FundANA-Web    - starts the read-only web UI at logon, keeps it running
      FundANA-Daily  - runs the daily pipeline every day at each time in -DailyAt
                       (default "07:30,21:30": pre-open window + evening window)

    Re-running is safe: existing tasks are replaced.

.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File deploy\windows\install-tasks.ps1
#>
[CmdletBinding()]
param(
    [string] $TaskPrefix = "FundANA",
    [string] $DailyAt    = "07:30,21:30",
    [int]    $Port       = 8091,
    [switch] $NoStart
)

$ErrorActionPreference = "Stop"

$here     = Split-Path -Parent $MyInvocation.MyCommand.Path
$root     = (Resolve-Path (Join-Path $here "..\..")).Path
$serveCmd = Join-Path $here "serve.cmd"
$dailyCmd = Join-Path $here "daily.cmd"
$pyExe    = Join-Path $root ".venv\Scripts\python.exe"

foreach ($f in @($serveCmd, $dailyCmd)) {
    if (-not (Test-Path -LiteralPath $f)) { throw "missing launcher: $f" }
}
if (-not (Test-Path -LiteralPath (Join-Path $root "var\db\fundana.db"))) {
    Write-Warning "database not found: $root\var\db\fundana.db (import a state bundle first, see deploy\docker\README.md)"
}
if (-not (Test-Path -LiteralPath $pyExe)) {
    Write-Warning "venv python not found: $pyExe - the launchers will fall back to python on PATH"
}

$webName   = "$TaskPrefix-Web"
$dailyName = "$TaskPrefix-Daily"

$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -MultipleInstances IgnoreNew

# --- web UI: start at logon, run forever -------------------------------------
$webAction  = New-ScheduledTaskAction -Execute $serveCmd -WorkingDirectory $root
$webTrigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
Register-ScheduledTask -TaskName $webName -Action $webAction -Trigger $webTrigger `
    -Settings $settings -Force `
    -Description "FundANA web UI (python -m fundana serve) - native Windows fallback for docker compose" | Out-Null
Write-Host "registered: $webName  (at logon -> $serveCmd)"

# --- daily pipeline ----------------------------------------------------------
$dailySettings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Hours 6) `
    -MultipleInstances IgnoreNew
$dailyAction  = New-ScheduledTaskAction -Execute $dailyCmd -WorkingDirectory $root

# 双窗口：一个任务挂多个每日触发器，07:30 盘前 + 21:30 晚间（晚间没新净值时 daily 自己跳过）
$dailyTimes = @($DailyAt -split "," | ForEach-Object { $_.Trim() } | Where-Object { $_ })
if ($dailyTimes.Count -eq 0) { throw "-DailyAt is empty (expect HH:MM[,HH:MM])" }
foreach ($t in $dailyTimes) {
    if ($t -notmatch '^([01]?\d|2[0-3]):[0-5]\d$') { throw "bad -DailyAt value '$t' (expect HH:MM[,HH:MM])" }
}
$dailyTriggers = @($dailyTimes | ForEach-Object { New-ScheduledTaskTrigger -Daily -At $_ })
Register-ScheduledTask -TaskName $dailyName -Action $dailyAction -Trigger $dailyTriggers `
    -Settings $dailySettings -Force `
    -Description "FundANA daily pipeline (python -m fundana daily) - native Windows fallback for docker compose" | Out-Null
Write-Host "registered: $dailyName  (daily at $($dailyTimes -join ', ') -> $dailyCmd)"

if ($NoStart) { Write-Host "skip start (-NoStart)"; exit 0 }

Start-ScheduledTask -TaskName $webName
Write-Host "started: $webName"

$url = "http://127.0.0.1:$Port/api/v1/healthz"
$ok  = $false
for ($i = 1; $i -le 40; $i++) {
    try {
        $resp = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 3
        if ($resp.StatusCode -eq 200 -and $resp.Content -match '"ok"\s*:\s*true') { $ok = $true; break }
    } catch { }
    Start-Sleep -Seconds 1
}
if ($ok) {
    Write-Host "healthz OK: $url"
    Write-Host $resp.Content
} else {
    Write-Warning "healthz did not answer within 40s: $url"
    Write-Host "--- tail of var\logs\web.log ---"
    $log = Join-Path $root "var\logs\web.log"
    if (Test-Path -LiteralPath $log) { Get-Content -LiteralPath $log -Tail 30 }
}
