<#
.SYNOPSIS
Runs the synthetic context-engine test suite (budget targets, latest-window
selection, tool-pair integrity, hard-limit fit, hysteresis) against the
deployed plugin, using a Hermes-bundled Python. No live LLM call required.
.EXAMPLE
.\test_context_policy.ps1
#>
[CmdletBinding()]
param()
$ErrorActionPreference = "Stop"

$TestScript = Join-Path $PSScriptRoot "..\..\tests\unit\test_context_engine.py"
if (-not (Test-Path $TestScript)) {
    $TestScript = Join-Path $PSScriptRoot "..\..\benchmarks\test_context_engine.py"
}
if (-not (Test-Path $TestScript)) {
    Write-Host "Test script not found (expected tests\unit\test_context_engine.py)" -ForegroundColor Red
    exit 1
}

# Hermes ships several Python environments; pick the first one whose runtime
# can actually import the test's dependencies (ruamel.yaml, etc.).
$hermesRoot = Join-Path $env:LOCALAPPDATA "hermes"
$candidates = @(Get-ChildItem -Path (Join-Path $hermesRoot "installs\*\environments\*\venv\Scripts\python.exe") -ErrorAction SilentlyContinue |
    Sort-Object FullName -Descending) +
@(Get-ChildItem -Path (Join-Path $hermesRoot "tools\python-*\python.exe") -ErrorAction SilentlyContinue |
    Sort-Object FullName -Descending)

if (-not $candidates) {
    Write-Host "No Hermes Python found under $hermesRoot" -ForegroundColor Red
    exit 1
}

$chosen = $null
$ErrorActionPreference = "Continue"   # native-command stderr must not abort the probe loop
foreach ($py in $candidates) {
    Write-Host "Trying: $($py.FullName)"
    try {
        & $py.FullName -c "import ruamel.yaml, yaml" 2>&1 | Out-Null
        if ($LASTEXITCODE -eq 0) { $chosen = $py.FullName; break }
    } catch { }
}
$ErrorActionPreference = "Stop"
if (-not $chosen) {
    Write-Host "No candidate Python could import the test dependencies." -ForegroundColor Red
    exit 1
}

Write-Host "Using:    $chosen"
Write-Host "Running:  $TestScript"
Write-Host ""
& $chosen $TestScript
exit $LASTEXITCODE