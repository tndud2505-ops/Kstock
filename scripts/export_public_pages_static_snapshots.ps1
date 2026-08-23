param(
    [string]$ProjectRoot = "",
    [string]$ApiBase = "http://127.0.0.1:8100",
    [ValidateSet("preview", "production")]
    [string]$DeploymentMode = "production",
    [int]$StockDetailLimit = 0,
    [int]$ChartPeriod = 120,
    [int]$MinScanRows = 0,
    [int]$ExpectedStockCount = 0,
    [switch]$SkipApiEnsure,
    [switch]$AllowPartialStockDetails,
    [switch]$AllowStaleScanSnapshot,
    [ValidateRange(0.01, 1.0)]
    [double]$MinimumCoverageRatio = 0.90
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$scanSnapshotPath = Join-Path $ProjectRoot "public-web\public\data\scan-snapshot.json"
$scanSnapshot = Get-Content -LiteralPath $scanSnapshotPath -Raw -Encoding UTF8 | ConvertFrom-Json
$activeStockCount = @($scanSnapshot.rows).Count
if ($activeStockCount -le 0) {
    throw "The active scanner snapshot is empty or unparseable: $scanSnapshotPath"
}
if ($ExpectedStockCount -le 0) { $ExpectedStockCount = $activeStockCount }
if ($StockDetailLimit -le 0) { $StockDetailLimit = $ExpectedStockCount }
$coverageFloor = [Math]::Max(1, [Math]::Ceiling($ExpectedStockCount * $MinimumCoverageRatio))
if ($MinScanRows -le 0 -or $MinScanRows -gt $coverageFloor) { $MinScanRows = $coverageFloor }
if ($ChartPeriod -lt 20) { throw "ChartPeriod must be at least 20." }

$apiUri = [Uri]$ApiBase
$isLocalApi = $apiUri.IsLoopback
$ensurePublicApiScript = Join-Path $ProjectRoot "scripts\ensure_public_api_server.ps1"
if (-not $SkipApiEnsure.IsPresent -and $isLocalApi) {
    if (-not (Test-Path -LiteralPath $ensurePublicApiScript -PathType Leaf)) {
        throw "ensure_public_api_server.ps1 was not found: $ensurePublicApiScript"
    }
    $hostAddress = if ($apiUri.Host -eq "localhost") { "127.0.0.1" } else { $apiUri.Host }
    $port = if ($apiUri.IsDefaultPort) { 80 } else { $apiUri.Port }
    & powershell -NoProfile -ExecutionPolicy Bypass -File $ensurePublicApiScript `
        -ProjectRoot $ProjectRoot `
        -HostAddress $hostAddress `
        -Port $port
    if ($LASTEXITCODE -ne 0) {
        throw "Public API readiness failed. exit_code=$LASTEXITCODE"
    }
}

$pythonScript = Join-Path $ProjectRoot "scripts\export_public_pages_static_snapshots.py"
if (-not (Test-Path -LiteralPath $pythonScript -PathType Leaf)) {
    throw "export_public_pages_static_snapshots.py was not found: $pythonScript"
}
$venvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$pythonPath = if (Test-Path -LiteralPath $venvPython -PathType Leaf) {
    $venvPython
} else {
    [string](Get-Command python -ErrorAction Stop).Source
}

# Compatibility switches remain accepted. Partial stock publication is now the
# default, and freshness/version drift is reported by the shared Python policy.
$exportArgs = @(
    $pythonScript,
    "--project-root", $ProjectRoot,
    "--api-base", $ApiBase,
    "--deployment-mode", $DeploymentMode,
    "--stock-detail-limit", [string]$StockDetailLimit,
    "--chart-period", [string]$ChartPeriod,
    "--min-scan-rows", [string]$MinScanRows,
    "--expected-stock-count", [string]$ExpectedStockCount,
    "--minimum-coverage-ratio", [string]$MinimumCoverageRatio,
    "--timeout", "1800",
    "--max-workers", "8",
    "--progress-every", "100",
    "--allow-in-place-fallback"
)
& $pythonPath @exportArgs
$exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($exitCode -ne 0) {
    throw "Public static snapshot export failed. exit_code=$exitCode"
}
