<#
.SYNOPSIS
Restarts the Embadding services on ai-desktop and reopens local tunnels.
.EXAMPLE
.\restart_services.ps1
#>
[CmdletBinding()]
param()
. "$PSScriptRoot\_common.ps1"

Write-Header "Restarting Embadding services"
foreach ($svc in @("ai-memory-service", "ai-embedding", "ai-postgres")) {
    $state = Get-UbuntuServiceState $svc
    Write-Host "  restarting $svc (was: $state) ..."
    Invoke-Ubuntu "systemctl --user restart $svc" 60 | Out-Null
}
Start-Sleep -Seconds 4
Start-EmbaddingTunnels

Write-Header "Health"
$h = Invoke-Ubuntu "curl -s --max-time 8 http://127.0.0.1:8002/health; echo; curl -s --max-time 8 http://127.0.0.1:8003/health"
Write-Host $h.Output
Write-Host "  tunnels: embedding=$(Test-LocalPort $Script:LocalEmbeddingPort) memory=$(Test-LocalPort $Script:LocalMemoryPort)"