<#
.SYNOPSIS
Backs up the ai_memory database (pg_dump via SSH) into backups\ with
rotation. Never touches the main LLM or ComfyUI.
.EXAMPLE
.\backup_memory.ps1                 # dump + rotate to Keep=7
.\backup_memory.ps1 -Keep 14        # keep 14 backups
#>
[CmdletBinding()]
param(
    [int]$Keep = 7
)
. "$PSScriptRoot\_common.ps1"

$BackupDir = Join-Path $Script:ProjectRoot "backups"
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Dest = Join-Path $BackupDir "ai_memory_$Stamp.sql.gz"
$RemoteTmp = "~/model_learning/embedding_service/logs/_backup_tmp.sql.gz"

Write-Header "Database backup"
Write-Host "  dumping ai_memory via ssh -> $Dest"
$r = Invoke-Ubuntu "PGPASSWORD=`$(grep AI_MEMORY_DB_PASSWORD ~/model_learning/embedding_service/config/credentials.env | cut -d= -f2) ~/model_learning/postgres/bin/pg_dump -h 127.0.0.1 -U ai_memory_app -d ai_memory | gzip > $RemoteTmp && ls -la $RemoteTmp" 120
if ($r.Output -notmatch "sql.gz") {
    Write-Host "  pg_dump FAILED: $($r.Output)" -ForegroundColor Red
    exit 1
}
# scp the dump down (scp uses the same ssh config/keys)
& scp -q "$($Script:SshTarget):$RemoteTmp" $Dest
if (-not (Test-Path $Dest)) { Write-Host "  download failed" -ForegroundColor Red; exit 1 }
Invoke-Ubuntu "rm -f $RemoteTmp" | Out-Null
$size = [Math]::Round((Get-Item $Dest).Length / 1KB, 1)
Write-Host "  saved: $Dest ($size KB)" -ForegroundColor Green

Write-Header "Rotation (keep $Keep)"
$all = Get-ChildItem $BackupDir -Filter "ai_memory_*.sql.gz" | Sort-Object LastWriteTime -Descending
if ($all.Count -gt $Keep) {
    $all | Select-Object -Skip $Keep | ForEach-Object {
        Remove-Item $_.FullName
        Write-Host "  removed old backup: $($_.Name)" -ForegroundColor DarkGray
    }
}
Write-Host "  $(($all | Select-Object -First $Keep).Count) backup(s) retained."