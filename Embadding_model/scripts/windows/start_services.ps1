<#
.SYNOPSIS
Starts the Embadding services on the Ubuntu desktop (embedding :8002,
PostgreSQL :5432, memory service :8003) and opens local SSH tunnels.
Never touches the main LLM (:8001) or ComfyUI (:8188).
.EXAMPLE
.\start_services.ps1
#>
[CmdletBinding()]
param(
    [switch]$SkipTunnels
)
. "$PSScriptRoot\_common.ps1"

Write-Header "Starting Embadding services on ai-desktop"
foreach ($svc in @("ai-postgres", "ai-embedding", "ai-memory-service")) {
    $state = Get-UbuntuServiceState $svc
    if ($state -eq "active") {
        Write-Host "  $svc already active" -ForegroundColor DarkGray
        continue
    }
    Write-Host "  starting $svc ..."
    $r = Invoke-Ubuntu "systemctl --user start $svc" 60
    if ($r.Ok) { Write-Host "  $svc started" -ForegroundColor Green }
    else { Write-Host "  $svc FAILED: $($r.Output)" -ForegroundColor Red }
}

if (-not $SkipTunnels) {
    Write-Header "Local tunnels"
    Start-EmbaddingTunnels
    Write-Host "  embedding :$($Script:LocalEmbeddingPort) -> $(Test-LocalPort $Script:LocalEmbeddingPort)"
    Write-Host "  memory    :$($Script:LocalMemoryPort) -> $(Test-LocalPort $Script:LocalMemoryPort)"
}

Write-Header "Health"
$h = Invoke-Ubuntu "curl -s --max-time 8 http://127.0.0.1:8002/health; echo; curl -s --max-time 8 http://127.0.0.1:8003/health"
Write-Host $h.Output