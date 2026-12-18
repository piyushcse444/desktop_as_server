<#
.SYNOPSIS
Tests the embedding service through the local tunnel (localhost:8002):
dimensions, normalization, and semantic similarity sanity checks.
.EXAMPLE
.\test_embedding.ps1
#>
[CmdletBinding()]
param()
. "$PSScriptRoot\_common.ps1"

if (-not (Test-LocalPort $Script:LocalEmbeddingPort)) { Start-EmbaddingTunnels }
$uri = "http://127.0.0.1:$($Script:LocalEmbeddingPort)/v1/embeddings"

function Get-Embedding([string]$Text) {
    $body = @{ model = "qwen-embedding"; input = $Text } | ConvertTo-Json
    $r = Invoke-RestMethod -Uri $uri -Method Post -Body $body -ContentType "application/json" -TimeoutSec 30
    return $r.data[0].embedding
}
function Cosine([double[]]$a, [double[]]$b) {
    $dot = 0.0; $na = 0.0; $nb = 0.0
    for ($i = 0; $i -lt $a.Count; $i++) { $dot += $a[$i]*$b[$i]; $na += $a[$i]*$a[$i]; $nb += $b[$i]*$b[$i] }
    return $dot / [Math]::Sqrt($na * $nb)
}

Write-Header "Embedding service test"
$vec = Get-Embedding "The user prefers concise technical answers and runs an AMD Ryzen desktop."
Write-Host ("  dimensions: {0}  (expect 1024)" -f $vec.Count) -ForegroundColor $(if ($vec.Count -eq 1024) {"Green"} else {"Red"})
$norm = [Math]::Sqrt(($vec | ForEach-Object { $_ * $_ } | Measure-Object -Sum).Sum)
Write-Host ("  L2 norm: {0:F6}  (expect 1.0)" -f $norm)

$related = Get-Embedding "He likes short, precise replies and his PC has a Ryzen CPU."
$unrelated = Get-Embedding "The recipe requires two cups of flour and baking for forty minutes."
$simR = Cosine $vec $related
$simU = Cosine $vec $unrelated
Write-Host ("  similarity related:   {0:F3}  (expect > 0.4)" -f $simR) -ForegroundColor $(if ($simR -gt 0.4) {"Green"} else {"Red"})
Write-Host ("  similarity unrelated: {0:F3}  (expect < 0.4)" -f $simU) -ForegroundColor $(if ($simU -lt 0.4) {"Green"} else {"Red"})

$pass = ($vec.Count -eq 1024) -and ([Math]::Abs($norm - 1) -lt 0.01) -and ($simR -gt 0.4) -and ($simU -lt 0.4)
Write-Header "RESULT: $(if ($pass) {'ALL PASS'} else {'FAILURES PRESENT'})"