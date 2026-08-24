param(
    [string]$ProjectRoot = "",
    [string]$EnvFile = ""
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

if (-not $EnvFile) {
    $defaultEnvFile = Join-Path $ProjectRoot "public_pages.deploy.env"
    if (Test-Path -LiteralPath $defaultEnvFile) {
        $EnvFile = $defaultEnvFile
    } else {
        throw "EnvFile is required. Example: -EnvFile public_pages.deploy.env"
    }
}

$resolvedEnvFile = (Resolve-Path -LiteralPath $EnvFile).Path
Get-Content $resolvedEnvFile | ForEach-Object {
    $line = $_.Trim()
    if (-not $line -or $line.StartsWith("#")) {
        return
    }
    $parts = $line -split "=", 2
    if ($parts.Count -ne 2) {
        return
    }
    [System.Environment]::SetEnvironmentVariable($parts[0].Trim(), $parts[1].Trim(), "Process")
}

$deployScript = Join-Path $ProjectRoot "scripts\deploy_public_pages_bundle.ps1"
$buildScript = Join-Path $ProjectRoot "scripts\build_public_pages_bundle.ps1"
$smokeScript = Join-Path $ProjectRoot "scripts\invoke_sealed_dist_browser_smoke.ps1"
if (-not (Test-Path -LiteralPath $deployScript)) {
    throw "deploy_public_pages_bundle.ps1 was not found: $deployScript"
}
if (-not (Test-Path -LiteralPath $buildScript)) {
    throw "build_public_pages_bundle.ps1 was not found: $buildScript"
}
if (-not (Test-Path -LiteralPath $smokeScript -PathType Leaf)) {
    throw "invoke_sealed_dist_browser_smoke.ps1 was not found: $smokeScript"
}

function Get-ProcessEnvOrDefault([string]$Name, [string]$DefaultValue = "") {
    $value = [Environment]::GetEnvironmentVariable($Name, "Process")
    if ($null -eq $value -or $value -eq "") {
        return [string]$DefaultValue
    }
    return [string]$value
}

$apiBase = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_API_BASE"
$runtimeApiBase = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_RUNTIME_API_BASE"
$projectName = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_PROJECT_NAME" -DefaultValue "kiwom-public-web"
$pagesOrigin = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_ORIGIN"
$deploymentMode = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_DEPLOYMENT_MODE" -DefaultValue "production"
$productionBranch = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_PRODUCTION_BRANCH" -DefaultValue "main"
$branch = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_BRANCH"
$compatibilityDate = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_COMPATIBILITY_DATE"
$apiToken = Get-ProcessEnvOrDefault -Name "CLOUDFLARE_API_TOKEN"
$createIfMissing = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_CREATE_IF_MISSING" -DefaultValue "0"
$skipApiChecks = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_SKIP_API_CHECKS" -DefaultValue "0"
$staticOnly = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_STATIC_ONLY" -DefaultValue "0"
$refreshStaticSnapshots = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_REFRESH_STATIC_SNAPSHOTS" -DefaultValue "0"
$stockDetailLimit = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_STOCK_DETAIL_LIMIT" -DefaultValue "0"
$chartPeriod = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_CHART_PERIOD" -DefaultValue "120"
$minScanRows = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_MIN_SCAN_ROWS" -DefaultValue "0"
$allowPartialStockDetails = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_ALLOW_PARTIAL_STOCK_DETAILS" -DefaultValue "0"
$validationProfile = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_VALIDATION_PROFILE" -DefaultValue "auto"

if (-not $apiBase) {
    throw "KIWOM_PUBLIC_API_BASE is required in the deploy env file."
}
if ($deploymentMode -notin @("preview", "production")) {
    throw "KIWOM_PUBLIC_PAGES_DEPLOYMENT_MODE must be preview or production."
}
if ($deploymentMode -eq "production") {
    if ($branch -cne "main") {
        throw "Production deploy requires KIWOM_PUBLIC_PAGES_BRANCH=main."
    }
    if ($productionBranch -cne "main") {
        throw "Production deploy requires KIWOM_PUBLIC_PAGES_PRODUCTION_BRANCH=main."
    }
} elseif (-not $branch -or $branch -eq "main") {
    throw "Preview deploy requires KIWOM_PUBLIC_PAGES_BRANCH to be a non-main branch."
}
if ($validationProfile -notin @("auto", "ui-fast", "full")) {
    throw "KIWOM_PUBLIC_PAGES_VALIDATION_PROFILE must be auto, ui-fast, or full."
}

$buildArgs = @{
    ProjectRoot = $ProjectRoot
    PublicApiBase = $apiBase
    DeploymentMode = $deploymentMode
    MinScanRows = [int]$minScanRows
    StockDetailLimit = [int]$stockDetailLimit
    ChartPeriod = [int]$chartPeriod
    BuildProfile = "release"
    ValidationProfile = $validationProfile
}
if ($runtimeApiBase) {
    $buildArgs.RuntimeApiBase = $runtimeApiBase
}
if ($staticOnly -in @("1", "true", "TRUE", "yes", "YES")) {
    $buildArgs.StaticOnly = $true
}
if ($refreshStaticSnapshots -in @("1", "true", "TRUE", "yes", "YES")) {
    $buildArgs.RefreshStaticSnapshots = $true
}
if ($allowPartialStockDetails -in @("1", "true", "TRUE", "yes", "YES")) {
    $buildArgs.AllowPartialStockDetails = $true
}
& $buildScript @buildArgs
$buildExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($buildExitCode -ne 0) {
    throw "Public Pages release build failed. exit_code=$buildExitCode"
}

& $smokeScript -ProjectRoot $ProjectRoot
$smokeExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($smokeExitCode -ne 0) {
    throw "Public Pages sealed-dist browser smoke failed. exit_code=$smokeExitCode"
}

$args = @{
    ProjectRoot = $ProjectRoot
    PublicApiBase = $apiBase
    ProjectName = $projectName
    PagesOrigin = $pagesOrigin
    DeploymentMode = $deploymentMode
    ProductionBranch = $productionBranch
    CloudflareApiToken = $apiToken
    MinScanRows = [int]$minScanRows
    StockDetailLimit = [int]$stockDetailLimit
    ChartPeriod = [int]$chartPeriod
    ValidationProfile = $validationProfile
}
if ($branch) {
    $args.Branch = $branch
}
if ($compatibilityDate) {
    $args.CompatibilityDate = $compatibilityDate
}
if ($runtimeApiBase) {
    $args.RuntimeApiBase = $runtimeApiBase
}
if ($createIfMissing -in @("1", "true", "TRUE", "yes", "YES")) {
    $args.CreateProjectIfMissing = $true
}
if ($skipApiChecks -in @("1", "true", "TRUE", "yes", "YES")) {
    $args.SkipApiChecks = $true
}
if ($staticOnly -in @("1", "true", "TRUE", "yes", "YES")) {
    $args.StaticOnly = $true
}
if ($allowPartialStockDetails -in @("1", "true", "TRUE", "yes", "YES")) {
    $args.AllowPartialStockDetails = $true
}
& $deployScript @args
$exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
exit $exitCode
