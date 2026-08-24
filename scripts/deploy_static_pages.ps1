param(
    [string]$ProjectRoot = "",
    [string]$EnvFile = "",
    [switch]$CommitDirty,
    [switch]$CreateProjectIfMissing,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

if (-not $EnvFile) {
    $EnvFile = Join-Path $ProjectRoot "public_pages.deploy.env"
}
if (-not (Test-Path -LiteralPath $EnvFile -PathType Leaf)) {
    throw "Deploy env file was not found. Copy public_pages.deploy.env.example to public_pages.deploy.env first: $EnvFile"
}

function Import-EnvFile([string]$Path) {
    foreach ($rawLine in Get-Content -LiteralPath $Path) {
        $line = $rawLine.Trim()
        if (-not $line -or $line.StartsWith("#")) {
            continue
        }
        $parts = $line -split "=", 2
        if ($parts.Count -ne 2) {
            continue
        }
        $name = $parts[0].Trim()
        if ($name -notmatch "^[A-Za-z_][A-Za-z0-9_]*$") {
            throw "Invalid environment variable name in deploy env file: $name"
        }
        [Environment]::SetEnvironmentVariable($name, $parts[1].Trim(), "Process")
    }
}

function Get-ProcessEnvOrDefault([string]$Name, [string]$DefaultValue = "") {
    $value = [Environment]::GetEnvironmentVariable($Name, "Process")
    if ($null -eq $value -or $value -eq "") {
        return [string]$DefaultValue
    }
    return [string]$value
}

function Test-Truthy([string]$Value) {
    return $Value -in @("1", "true", "TRUE", "yes", "YES")
}

Import-EnvFile -Path ((Resolve-Path -LiteralPath $EnvFile).Path)

$deploymentMode = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_DEPLOYMENT_MODE" -DefaultValue "production"
$projectName = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_PROJECT_NAME" -DefaultValue "kiwom-public-web"
$branch = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_BRANCH"
$productionBranch = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_PRODUCTION_BRANCH" -DefaultValue "main"
$pagesOrigin = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_ORIGIN" -DefaultValue "https://kstockclock.com"
$apiBase = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_API_BASE" -DefaultValue "http://127.0.0.1:8100"
$compatibilityDate = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_COMPATIBILITY_DATE"
$apiToken = Get-ProcessEnvOrDefault -Name "CLOUDFLARE_API_TOKEN"
$stockDetailLimit = [int](Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_STOCK_DETAIL_LIMIT" -DefaultValue "0")
$chartPeriod = [int](Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_CHART_PERIOD" -DefaultValue "120")
$minScanRows = [int](Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_MIN_SCAN_ROWS" -DefaultValue "0")
$refreshSnapshots = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_REFRESH_STATIC_SNAPSHOTS" -DefaultValue "0"
$validationProfile = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_VALIDATION_PROFILE" -DefaultValue "auto"

if ($deploymentMode -notin @("preview", "production")) {
    throw "KIWOM_PUBLIC_PAGES_DEPLOYMENT_MODE must be preview or production."
}
if ($validationProfile -notin @("auto", "ui-fast", "full")) {
    throw "KIWOM_PUBLIC_PAGES_VALIDATION_PROFILE must be auto, ui-fast, or full."
}
if ($refreshSnapshots -and (Test-Truthy $refreshSnapshots)) {
    Write-Warning "Ignoring KIWOM_PUBLIC_PAGES_REFRESH_STATIC_SNAPSHOTS for static-only deploy; existing public JSON will be used."
}
if ($CommitDirty.IsPresent) {
    throw "-CommitDirty is no longer supported. Commit the public data and build from a clean worktree."
}

$deployScript = Join-Path $ProjectRoot "scripts\deploy_public_pages_bundle.ps1"
$buildScript = Join-Path $ProjectRoot "scripts\build_public_pages_bundle.ps1"
$smokeScript = Join-Path $ProjectRoot "scripts\invoke_sealed_dist_browser_smoke.ps1"
if (-not (Test-Path -LiteralPath $deployScript -PathType Leaf)) {
    throw "deploy_public_pages_bundle.ps1 was not found: $deployScript"
}
if (-not (Test-Path -LiteralPath $buildScript -PathType Leaf)) {
    throw "build_public_pages_bundle.ps1 was not found: $buildScript"
}
if (-not (Test-Path -LiteralPath $smokeScript -PathType Leaf)) {
    throw "invoke_sealed_dist_browser_smoke.ps1 was not found: $smokeScript"
}

$buildArgs = @{
    ProjectRoot = $ProjectRoot
    PublicApiBase = $apiBase
    DeploymentMode = $deploymentMode
    BuildProfile = "release"
    ValidationProfile = $validationProfile
    StaticOnly = $true
    StockDetailLimit = $stockDetailLimit
    ChartPeriod = $chartPeriod
    MinScanRows = $minScanRows
}
& $buildScript @buildArgs
$buildExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($buildExitCode -ne 0) {
    throw "Static Pages release build failed. exit_code=$buildExitCode"
}

& $smokeScript -ProjectRoot $ProjectRoot
$smokeExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($smokeExitCode -ne 0) {
    throw "Static Pages sealed-dist browser smoke failed. exit_code=$smokeExitCode"
}

$deployArgs = @{
    ProjectRoot = $ProjectRoot
    PublicApiBase = $apiBase
    ProjectName = $projectName
    PagesOrigin = $pagesOrigin
    DeploymentMode = $deploymentMode
    ProductionBranch = $productionBranch
    CloudflareApiToken = $apiToken
    StaticOnly = $true
    SkipApiChecks = $true
    StockDetailLimit = $stockDetailLimit
    ChartPeriod = $chartPeriod
    MinScanRows = $minScanRows
    ValidationProfile = $validationProfile
}
if ($branch) {
    $deployArgs.Branch = $branch
}
if ($compatibilityDate) {
    $deployArgs.CompatibilityDate = $compatibilityDate
}
if ($CreateProjectIfMissing.IsPresent) {
    $deployArgs.CreateProjectIfMissing = $true
}
if ($DryRun.IsPresent) {
    $deployArgs.DryRun = $true
}

Write-Host "Static Pages deploy: one release build was sealed from existing public JSON."
Write-Host "Runtime API checks: skipped because this is a static-only deployment."
& $deployScript @deployArgs
$exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
exit $exitCode
