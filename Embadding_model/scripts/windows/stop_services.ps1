<#
.SYNOPSIS
Stops the Embadding services on ai-desktop (embedding, memory service,
PostgreSQL) and closes the local SSH tunnels. The main LLM and ComfyUI are
never touched.
.EXAMPLE
.\stop_services.ps1            # stop services + tunnels
.\stop_services.ps1 -KeepServices   # only close tunnels
#>
[CmdletBinding()]
param(
    [switch]$KeepServices
)
. "$PSScriptRoot\_common.ps1"

if (-not $KeepServices) {
    Write-Header "Stopping Embadding services"
    foreach ($svc in @("ai-memory-service", "ai-embedding", "ai-postgres")) {
        $state = Get-UbuntuServiceState $svc
        if ($state -eq "active") {
            Invoke-Ubuntu "systemctl --user stop $svc" 30 | Out-Null
            Write-Host "  stopped $svc" -ForegroundColor Green
        } else {
            Write-Host "  $svc not running ($state)" -ForegroundColor DarkGray
        }
    }
}

Write-Header "Closing local tunnels"
Get-Process ssh -ErrorAction SilentlyContinue | Where-Object {
    ($_.CommandLine -match "8002") -or ($_.CommandLine -match "8003")
} | ForEach-Object {
    # Only kill ssh processes that carry our tunnel flags (never the user's shells).
    try {
        $cmd = (Get-CimInstance Win32_Process -Filter "ProcessId=$($_.Id)").CommandLine
        if ($cmd -match "-N" -and $cmd -match "8002") {
            Stop-Process -Id $_.Id -Force
            Write-Host "  closed tunnel ssh PID $($_.Id)" -ForegroundColor Green
        }
    } catch { }
}
Write-Host "Done."