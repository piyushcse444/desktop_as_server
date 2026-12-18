<#
.SYNOPSIS
End-to-end memory service test through the tunnel: store a preference,
recall it, update it, verify supersession, forget it, verify deletion.
Requires the memory service + PostgreSQL to be running.
.EXAMPLE
.\test_memory.ps1
#>
[CmdletBinding()]
param()
. "$PSScriptRoot\_common.ps1"

if (-not (Test-LocalPort $Script:LocalMemoryPort)) { Start-EmbaddingTunnels }
$profile = "embadding-model"
$failures = 0
function Check([string]$Name, [bool]$Cond) {
    Write-Host ("  {0,-52} {1}" -f $Name, $(if ($Cond) {"PASS"} else {"FAIL"})) -ForegroundColor $(if ($Cond) {"Green"} else {"Red"})
    if (-not $Cond) { $script:failures++ }
}

Write-Header "Memory service end-to-end test"
$health = Invoke-MemoryApi "/health"
Check "service reachable" ($null -ne $health)
if (-not $health) { exit 1 }
Check "database up" ($health.database -eq "up")

# 1. store
$store = Invoke-MemoryApi "/memory/store" "POST" (@{
    profile = $profile; fact_text = "The user's favorite text editor is Helix.";
    category = "personal_preferences"; importance = 0.8; source = "acceptance_test"
} | ConvertTo-Json)
$memId = $store.memory_id
Check "store memory" ($null -ne $memId -and $memId)

# 2. recall (hybrid search)
Start-Sleep -Seconds 2  # let the embedding land
$search = Invoke-MemoryApi "/memory/search" "POST" (@{
    profile = $profile; query = "which text editor does the user like"; limit = 5
} | ConvertTo-Json)
$found = $search.results | Where-Object { $_.text -match "Helix" }
Check "recall finds the preference" ($null -ne $found -and $found.Count -ge 1)

# 3. update (supersession)
if ($memId) {
    $upd = Invoke-MemoryApi "/memory/update" "POST" (@{
        memory_id = $memId; new_fact_text = "The user's favorite text editor is Neovim.";
        reason = "acceptance test update"
    } | ConvertTo-Json)
    Check "update creates successor" ($null -ne $upd.new_memory_id -and $upd.new_memory_id)
    Start-Sleep -Seconds 4  # embedding job must land
    $search2 = Invoke-MemoryApi "/memory/search" "POST" (@{
        profile = $profile; query = "favorite text editor"; limit = 5
    } | ConvertTo-Json)
    $cur = @($search2.results | Where-Object { $_.text -match "Neovim" })
    Check "updated fact is retrievable" ($cur.Count -ge 1)
    if ($cur.Count -lt 1) {
        Write-Host "    debug: search2 results:" -ForegroundColor Yellow
        $search2.results | ForEach-Object { Write-Host "      [$( $_.source_type )] $( $_.text.Substring(0, [Math]::Min(60, $_.text.Length)))" }
    }
}

# 4. forget
if ($memId) {
    $del = Invoke-MemoryApi "/memory/$memId" "DELETE"
    Check "delete old memory" ($null -ne $del -and $del.deleted)
}
if ($upd) {
    $upd2 = Invoke-MemoryApi "/memory/$($upd.new_memory_id)" "DELETE"
    Check "delete successor memory" ($null -ne $upd2 -and $upd2.deleted)
}
Start-Sleep -Seconds 2
$search3 = Invoke-MemoryApi "/memory/search" "POST" (@{
    profile = $profile; query = "Helix Neovim text editor"; limit = 10
} | ConvertTo-Json)
# Only MEMORY records must be gone; conversation chunks from live sessions
# may legitimately mention those words.
$leftover = @($search3.results | Where-Object {
    $_.source_type -eq "memory" -and ($_.text -match "Helix|Neovim")
})
Check "deleted memories no longer retrievable" ($leftover.Count -eq 0)

Write-Header "RESULT: $(if ($failures -eq 0) {'ALL PASS'} else {"$failures FAILURE(S)"})"
exit $(if ($failures -eq 0) { 0 } else { 1 })