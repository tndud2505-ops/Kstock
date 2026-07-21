param(
    [string]$ProjectRoot = ""
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $projectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$publicWebRoot = Join-Path $projectRoot "public-web"
$publicNodeModules = Join-Path $publicWebRoot "node_modules"
$operatorNodeModules = Join-Path $projectRoot "KIWOMWEB\node_modules"

if (-not (Test-Path -LiteralPath (Join-Path $publicWebRoot "package.json"))) {
    Write-Error ("public-web package.json was not found: {0}" -f $publicWebRoot)
    exit 1
}

if (Test-Path -LiteralPath $publicNodeModules) {
    Write-Host ("Public web dependencies ready: {0}" -f $publicNodeModules)
    exit 0
}

if (-not (Test-Path -LiteralPath $operatorNodeModules)) {
    Write-Error "public-web dependencies are missing, and KIWOMWEB/node_modules is also missing. Run `cd KIWOMWEB && npm install` or `cd public-web && npm install` first."
    exit 1
}

New-Item -ItemType Junction -Path $publicNodeModules -Target $operatorNodeModules | Out-Null
Write-Host ("Public web dependencies linked to operator install: {0}" -f $operatorNodeModules)
exit 0
