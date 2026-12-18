<#
.SYNOPSIS
Shows the status of every Embadding component: Ubuntu services, ports,
tunnels, embedding model info, memory service stats. Read-only.
.EXAMPLE
.\service_status.ps1
#>
[CmdletBinding()]
param()
. "$PSScriptRoot\_common.ps1"

Write-Header "Ubuntu services (ai-desktop)"
foreach ($svc in @("ai-postgres", "ai-embedding", "ai-memory-service")) {
    $state = Get-UbuntuServiceState $svc
    $color = if ($state -eq "active") { "Green" } else { "Yellow" }
    Write-Host ("  {0,-18} {1}" -f $svc, $state) -ForegroundColor $color
}

Write-Header "Main LLM / ComfyUI (informational - not managed here)"
$ports = Invoke-Ubuntu "ss -tlnp 2>/dev/null | grep -E ':(8001|8188)\s' | awk '{print `$4}' || true"
Write-Host ($ports.Output -replace "`n", "`n  ")

Write-Header "Local tunnels (this machine)"
Write-Host ("  embedding :{0}  {1}" -f $Script:LocalEmbeddingPort, (Test-LocalPort $Script:LocalEmbeddingPort))
Write-Host ("  memory    :{0}  {1}" -f $Script:LocalMemoryPort, (Test-LocalPort $Script:LocalMemoryPort))

Write-Header "Embedding server"
$e = Invoke-Ubuntu "curl -s --max-time 8 http://127.0.0.1:8002/v1/models"
if ($e.Ok) {
    try {
        $j = $e.Output | ConvertFrom-Json
        $meta = $j.data[0].meta
        Write-Host ("  model={0} dims={1} ctx={2} quant={3}" -f
            $j.data[0].id, $meta.n_embd, $meta.n_ctx, $meta.ftype)
    } catch { Write-Host $e.Output }
} else { Write-Host "  unreachable" -ForegroundColor Yellow }

Write-Header "Memory service"
$m = Invoke-MemoryApi "/stats"
if ($m) {
    Write-Host ("  version={0} db_size={1} conversations={2} messages={3} embeddings={4} memories={5} jobs pending/failed={6}/{7}" -f
        $m.service_version, $m.database_size_bytes, $m.conversations, $m.messages,
        $m.embeddings, $m.long_term_memories, $m.pending_jobs, $m.failed_jobs)
    Write-Host ("  embedding backend reachable={0}" -f $m.embedding.reachable)
} else { Write-Host "  unreachable (run start_ssh_tunnels.ps1)" -ForegroundColor Yellow }