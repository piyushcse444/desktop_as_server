<#
.SYNOPSIS
Shows memory service statistics and the active context policy. Read-only.
.EXAMPLE
.\show_memory_stats.ps1
#>
[CmdletBinding()]
param()
. "$PSScriptRoot\_common.ps1"

if (-not (Test-LocalPort $Script:LocalMemoryPort)) { Start-EmbaddingTunnels }

Write-Header "Memory service stats"
$s = Invoke-MemoryApi "/stats"
if (-not $s) { Write-Host "  unreachable - is the tunnel/service up?" -ForegroundColor Yellow; exit 1 }
Write-Host ("  service version      : {0}" -f $s.service_version)
Write-Host ("  database size        : {0:N0} bytes" -f $s.database_size_bytes)
Write-Host ("  conversations        : {0}" -f $s.conversations)
Write-Host ("  messages             : {0}" -f $s.messages)
Write-Host ("  chunks               : {0}" -f $s.chunks)
Write-Host ("  embeddings           : {0}" -f $s.embeddings)
Write-Host ("  long-term memories   : {0}" -f $s.long_term_memories)
Write-Host ("  rolling summaries    : {0}" -f $s.summaries)
Write-Host ("  jobs pending / failed: {0} / {1}" -f $s.pending_jobs, $s.failed_jobs)
Write-Host ("  embedding backend    : {0} (reachable={1}, dims={2})" -f
    $s.embedding.base_url, $s.embedding.reachable, $s.embedding.dimensions)

Write-Header "Active context policy (deployed copy)"
$p = Invoke-MemoryApi "/context/policy"
if ($p) {
    $hist = $p.policy.history
    Write-Host ("  preferred_recent_tokens : {0}" -f $hist.preferred_recent_tokens)
    Write-Host ("  smaller_model_fraction  : {0}" -f $hist.smaller_model_fraction)
    Write-Host ("  retrieval max_tokens    : {0}" -f $p.policy.retrieval.max_tokens)
    Write-Host ("  archive_conversations   : {0}" -f $p.policy.memory.archive_conversations)
    Write-Host ("  redact_secrets          : {0}" -f $p.policy.privacy.redact_secrets)
    Write-Host ("  policy file             : {0}" -f $p.policy_file)
}