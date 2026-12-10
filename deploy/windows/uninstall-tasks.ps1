<#
.SYNOPSIS
    Stop and remove the FundANA scheduled tasks created by install-tasks.ps1.

.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File deploy\windows\uninstall-tasks.ps1
#>
[CmdletBinding()]
param([string] $TaskPrefix = "FundANA")

$ErrorActionPreference = "Stop"
$names = @("$TaskPrefix-Web", "$TaskPrefix-Daily")

foreach ($n in $names) {
    $t = Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue
    if (-not $t) { Write-Host "not registered: $n"; continue }
    if ($t.State -eq "Running") {
        Stop-ScheduledTask -TaskName $n
        Start-Sleep -Seconds 2
    }
    Unregister-ScheduledTask -TaskName $n -Confirm:$false
    Write-Host "removed: $n"
}
Write-Host "done. data is untouched (var/ and reports/ are left in place)."
