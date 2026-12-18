<#
.SYNOPSIS
Restores the ai_memory database from a backup file (default: newest).
Confirms before dropping the current schema.
.EXAMPLE
.\restore_memory.ps1                     # restore newest backup (asks first)
.\restore_memory.ps1 -BackupFile backups\ai_memory_20261217-0945.sql.gz
.\restore_memory.ps1 -DryRun             # show what would happen
#>
[CmdletBinding()]
param(
    [string]$BackupFile,
    [switch]$DryRun,
    [switch]$Force
)
. "$PSScriptRoot\_common.ps1"

$BackupDir = Join-Path $Script:ProjectRoot "backups"
if (-not $BackupFile) {
    $newest = Get-ChildItem $BackupDir -Filter "ai_memory_*.sql.gz" -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $newest) { Write-Host "No backups found in $BackupDir" -ForegroundColor Red; exit 1 }
    $BackupFile = $newest.FullName
}
if (-not (Test-Path $BackupFile)) { Write-Host "Backup not found: $BackupFile" -ForegroundColor Red; exit 1 }

Write-Header "Restore plan"
Write-Host "  source : $BackupFile"
Write-Host "  target : ai_memory database on $($Script:SshTarget)"
if ($DryRun) { Write-Host "  (dry run - nothing changed)"; exit 0 }
if (-not $Force) {
    $answer = Read-Host "This REPLACES the current ai_memory contents. Continue? [y/N]"
    if ($answer -notmatch "^[yY]") { Write-Host "Aborted."; exit 0 }
}

$RemoteTmp = "~/model_learning/embedding_service/logs/_restore_tmp.sql.gz"
& scp -q $BackupFile "$($Script:SshTarget):$RemoteTmp"
if ($LASTEXITCODE -ne 0) { Write-Host "upload failed" -ForegroundColor Red; exit 1 }

Write-Header "Restoring"
$r = Invoke-Ubuntu "PGPASSWORD=`$(grep AI_MEMORY_DB_PASSWORD ~/model_learning/embedding_service/config/credentials.env | cut -d= -f2) ~/model_learning/postgres/bin/psql -h 127.0.0.1 -U ai_memory_app -d ai_memory -c 'DROP SCHEMA public CASCADE; CREATE SCHEMA public;' && PGPASSWORD=`$(grep AI_MEMORY_DB_PASSWORD ~/model_learning/embedding_service/config/credentials.env | cut -d= -f2) ~/model_learning/postgres/bin/psql -h 127.0.0.1 -U ai_memory_app -d ai_memory -v ON_ERROR_STOP=0 < `(gunzip -c $RemoteTmp) 2>&1 | tail -3; rm -f $RemoteTmp" 300
Write-Host $r.Output

Write-Header "Verifying"
Start-Sleep -Seconds 2
$s = Invoke-MemoryApi "/stats"
if ($s) {
    Write-Host ("  conversations={0} messages={1} memories={2}" -f $s.conversations, $s.messages, $s.long_term_memories)
} else {
    Write-Host "  memory service unreachable - restart it and check /stats" -ForegroundColor Yellow
}
Write-Host "Restore complete."