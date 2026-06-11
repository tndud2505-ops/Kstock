param(
    [string]$ProjectRoot = "",
    [string]$PublicApiBase = ""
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
if (-not (Test-Path -LiteralPath $ensureDepsScript)) {
    throw "ensure_public_web_dependencies.ps1 was not found: $ensureDepsScript"
}

& $ensureDepsScript -ProjectRoot $ProjectRoot
$exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($exitCode -ne 0) {
    throw "Public web dependencies are not ready. exit_code=$exitCode"
}

Push-Location $publicWebRoot
try {
    $env:VITE_API_BASE = $PublicApiBase
    npm run build
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($exitCode -ne 0) {
        throw "Public web build failed. exit_code=$exitCode"
    }
} finally {
    Pop-Location
}

Write-Host ("Public Pages bundle ready: {0}" -f (Join-Path $publicWebRoot "dist"))
