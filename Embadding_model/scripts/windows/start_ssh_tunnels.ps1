<#
.SYNOPSIS
Opens SSH tunnels from Windows to the Ubuntu embedding (8002) and memory
(8003) services. Tunnels are additive: existing ones are kept.
.EXAMPLE
.\start_ssh_tunnels.ps1
#>
[CmdletBinding()]
param()
. "$PSScriptRoot\_common.ps1"

Write-Header "SSH tunnels -> ai-desktop"
$r = Invoke-Ubuntu "echo ok"
if (-not $r.Ok) {
    Write-Host "  SSH to $($Script:SshTarget) FAILED: $($r.Output)" -ForegroundColor Red
    exit 1
}
Start-EmbaddingTunnels
Write-Host "  embedding :$($Script:LocalEmbeddingPort) -> $(Test-LocalPort $Script:LocalEmbeddingPort)"
Write-Host "  memory    :$($Script:LocalMemoryPort) -> $(Test-LocalPort $Script:LocalMemoryPort)"
Write-Host "Done. (Tunnels close when this machine reboots; rerun to restore.)"