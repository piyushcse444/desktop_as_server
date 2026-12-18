# _common.ps1 - shared helpers for Embadding_model Windows scripts.
# Dot-source from sibling scripts:  . "$PSScriptRoot\_common.ps1"

# Embadding_model root = two levels up from scripts\windows.
$Script:ProjectRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$Script:SshTarget = "ai-desktop"
$Script:LocalEmbeddingPort = 8002
$Script:LocalMemoryPort = 8003
$Script:TokenFile = Join-Path $Script:ProjectRoot "config\local-secrets\memory_service_token.txt"

function Get-ServiceToken {
    if (Test-Path $Script:TokenFile) {
        return (Get-Content $Script:TokenFile -Raw).Trim()
    }
    return ""
}

function Test-LocalPort {
    param([int]$Port)
    try {
        $c = New-Object System.Net.Sockets.TcpClient
        $iar = $c.BeginConnect("127.0.0.1", $Port, $null, $null)
        $ok = $iar.AsyncWaitHandle.WaitOne(1500)
        if ($ok -and $c.Connected) { $c.Close(); return $true }
        $c.Close(); return $false
    } catch { return $false }
}

function Invoke-Ubuntu {
    param([string]$Command, [int]$TimeoutSec = 30)
    try {
        $out = & ssh -o ConnectTimeout=8 $Script:SshTarget $Command 2>&1
        return @{ Ok = ($LASTEXITCODE -eq 0); Output = ($out | Out-String).Trim() }
    } catch {
        return @{ Ok = $false; Output = "$_" }
    }
}

function Get-UbuntuServiceState {
    param([string]$Name)
    $r = Invoke-Ubuntu "systemctl --user is-active $Name 2>/dev/null || true"
    return ($r.Output | Select-Object -Last 1)
}

function Start-EmbaddingTunnels {
    # Opens 127.0.0.1:8002 -> ai-desktop:8002 and :8003 -> :8003 if missing.
    foreach ($p in @($Script:LocalEmbeddingPort, $Script:LocalMemoryPort)) {
        if (Test-LocalPort -Port $p) {
            Write-Host "  tunnel :$p already up" -ForegroundColor DarkGray
            continue
        }
        Start-Process -FilePath "ssh" -WindowStyle Hidden -ArgumentList @(
            "-N", "-o", "ExitOnForwardFailure=yes",
            "-L", "$($Script:LocalEmbeddingPort):127.0.0.1:$($Script:LocalEmbeddingPort)",
            "-L", "$($Script:LocalMemoryPort):127.0.0.1:$($Script:LocalMemoryPort)",
            $Script:SshTarget) | Out-Null
        Write-Host "  started ssh tunnel for :$p" -ForegroundColor Green
    }
    Start-Sleep -Seconds 2
}

function Invoke-MemoryApi {
    param([string]$Path, [string]$Method = "GET", [string]$Body = $null)
    $headers = @{}
    $tok = Get-ServiceToken
    if ($tok) { $headers["Authorization"] = "Bearer $tok" }
    $uri = "http://127.0.0.1:$($Script:LocalMemoryPort)$Path"
    try {
        if ($Body) {
            return Invoke-RestMethod -Uri $uri -Method $Method -Headers $headers `
                -Body $Body -ContentType "application/json" -TimeoutSec 20
        }
        return Invoke-RestMethod -Uri $uri -Method $Method -Headers $headers -TimeoutSec 20
    } catch {
        Write-Host "  API $Method $Path failed: $($_.Exception.Message)" -ForegroundColor Yellow
        return $null
    }
}

function Write-Header { param([string]$Text)
    Write-Host ""
    Write-Host "== $Text ==" -ForegroundColor Cyan
}