param(
    [string]$ProjectRoot = "",
    [string]$PublicApiBase = "",
    [string]$RuntimeApiBase = "",
    [switch]$StaticOnly,
    [switch]$RefreshStaticSnapshots,
    [int]$StockDetailLimit = 24,
    [int]$ChartPeriod = 120,
    [int]$MinScanRows = 900,
    [switch]$AllowPartialStockDetails,
    [switch]$AllowStaleScanSnapshot
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

if (-not $PublicApiBase) {
    throw "PublicApiBase is required. Example: -PublicApiBase https://api.example.com"
}

$publicWebRoot = Join-Path $ProjectRoot "public-web"
if (-not (Test-Path -LiteralPath (Join-Path $publicWebRoot "package.json"))) {
    throw "public-web package.json was not found: $publicWebRoot"
}

$ensureDepsScript = Join-Path $ProjectRoot "scripts\ensure_public_web_dependencies.ps1"
$exportSnapshotsScript = Join-Path $ProjectRoot "scripts\export_public_pages_static_snapshots.ps1"
if (-not (Test-Path -LiteralPath $ensureDepsScript)) {
    throw "ensure_public_web_dependencies.ps1 was not found: $ensureDepsScript"
}
if ($RefreshStaticSnapshots.IsPresent -and -not (Test-Path -LiteralPath $exportSnapshotsScript)) {
    throw "export_public_pages_static_snapshots.ps1 was not found: $exportSnapshotsScript"
}

& $ensureDepsScript -ProjectRoot $ProjectRoot
$exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($exitCode -ne 0) {
    throw "Public web dependencies are not ready. exit_code=$exitCode"
}

if ($RefreshStaticSnapshots.IsPresent) {
    $exportArgs = @{
        ProjectRoot = $ProjectRoot
        ApiBase = $PublicApiBase
        StockDetailLimit = $StockDetailLimit
        ChartPeriod = $ChartPeriod
        MinScanRows = $MinScanRows
    }
    if ($AllowPartialStockDetails.IsPresent) {
        $exportArgs.AllowPartialStockDetails = $true
    }
    if ($AllowStaleScanSnapshot.IsPresent) {
        $exportArgs.AllowStaleScanSnapshot = $true
    }

    & $exportSnapshotsScript @exportArgs
    $exportExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($exportExitCode -ne 0) {
        throw "Public static snapshot export failed. exit_code=$exportExitCode"
    }
}

Push-Location $publicWebRoot
$previousViteApiBase = $env:VITE_API_BASE
try {
    if ($StaticOnly.IsPresent) {
        $env:VITE_API_BASE = ""
    } elseif ($RuntimeApiBase) {
        $env:VITE_API_BASE = $RuntimeApiBase
    } else {
        $env:VITE_API_BASE = $PublicApiBase
    }
    npm run build
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($exitCode -ne 0) {
        throw "Public web build failed. exit_code=$exitCode"
    }
} finally {
    if ($null -eq $previousViteApiBase) {
        Remove-Item Env:VITE_API_BASE -ErrorAction SilentlyContinue
    } else {
        $env:VITE_API_BASE = $previousViteApiBase
    }
    Pop-Location
}

Write-Host ("Public Pages bundle ready: {0}" -f (Join-Path $publicWebRoot "dist"))
