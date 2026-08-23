param(
    [switch]$Json,
    [string]$ProjectRoot = "",
    [string]$DataRoot = "",
    [switch]$StaticDataOnly,
    [switch]$FastFreshnessGate,
    [int]$MinScanRows = 0,
    [int]$ExpectedStockCount = 0,
    [ValidateRange(0.01, 1.0)]
    [double]$MinimumCoverageRatio = 0.90
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..\..\..\..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

if (-not $DataRoot) {
    $DataRoot = Join-Path $ProjectRoot "public-web\public\data"
} else {
    $DataRoot = (Resolve-Path -LiteralPath $DataRoot).Path
}

$pythonValidator = Join-Path $ProjectRoot "scripts\verify_public_data_quality.py"
if (-not (Test-Path -LiteralPath $pythonValidator -PathType Leaf)) {
    throw "verify_public_data_quality.py was not found: $pythonValidator"
}

$pythonCandidates = New-Object System.Collections.Generic.List[string]
try {
    $gitCommonDir = (& git -C $ProjectRoot rev-parse --path-format=absolute --git-common-dir 2>$null | Select-Object -First 1)
    if ($LASTEXITCODE -eq 0 -and $gitCommonDir) {
        $primaryCheckout = Split-Path -Parent ([string]$gitCommonDir).Trim()
        $pythonCandidates.Add((Join-Path $primaryCheckout ".venv\Scripts\python.exe"))
    }
} catch {
    # A source archive may not have Git metadata; PATH remains the fallback.
}
$pythonCandidates.Add((Join-Path $ProjectRoot ".venv\Scripts\python.exe"))
$pythonPath = @($pythonCandidates | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1)[0]
if (-not $pythonPath) {
    $pythonPath = [string](Get-Command python -ErrorAction Stop).Source
}

# This file intentionally owns no validation rules. Keep it only as a Windows
# compatibility entrypoint while Python remains the single public-data owner.
# StaticDataOnly and Json remain accepted for callers that predate that boundary.
$releaseProfile = if ($FastFreshnessGate.IsPresent) { "ui-fast" } else { "full" }
$validatorArgs = @(
    $pythonValidator,
    "--data-root", $DataRoot,
    "--release-profile", $releaseProfile,
    "--min-scan-rows", [string]$MinScanRows,
    "--max-stock-count", [string]$ExpectedStockCount,
    "--minimum-stock-coverage-ratio", [string]$MinimumCoverageRatio
)

& $pythonPath @validatorArgs
$exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
exit $exitCode
