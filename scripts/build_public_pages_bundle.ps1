param(
    [string]$ProjectRoot = "",
    [string]$PublicApiBase = "",
    [switch]$SkipStaticSnapshots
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
$snapshotScript = Join-Path $ProjectRoot "scripts\export_public_pages_static_snapshots.ps1"
if (-not (Test-Path -LiteralPath $ensureDepsScript)) {
    throw "ensure_public_web_dependencies.ps1 was not found: $ensureDepsScript"
}
if (-not (Test-Path -LiteralPath $snapshotScript)) {
    throw "export_public_pages_static_snapshots.ps1 was not found: $snapshotScript"
}

& $ensureDepsScript -ProjectRoot $ProjectRoot
$exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($exitCode -ne 0) {
    throw "Public web dependencies are not ready. exit_code=$exitCode"
}

if (-not $SkipStaticSnapshots.IsPresent) {
    & $snapshotScript -ProjectRoot $ProjectRoot -ApiBase $PublicApiBase
    $snapshotExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($snapshotExitCode -ne 0) {
        throw "Public static snapshot export failed. exit_code=$snapshotExitCode"
    }
}

Push-Location $publicWebRoot
try {
    $env:VITE_API_BASE = $PublicApiBase
    $env:VITE_STATIC_FALLBACK_ENABLED = "1"
    npm run build
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($exitCode -ne 0) {
        throw "Public web build failed. exit_code=$exitCode"
    }
} finally {
    Pop-Location
}

Write-Host ("Public Pages bundle ready: {0}" -f (Join-Path $publicWebRoot "dist"))
