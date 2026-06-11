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
if (-not (Test-Path -LiteralPath $deployScript)) {
    throw "deploy_public_pages_bundle.ps1 was not found: $deployScript"
}

function Get-ProcessEnvOrDefault([string]$Name, [string]$DefaultValue = "") {
    $value = [Environment]::GetEnvironmentVariable($Name, "Process")
    if ($null -eq $value -or $value -eq "") {
        return [string]$DefaultValue
    }
    return [string]$value
}

$apiBase = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_API_BASE"
$projectName = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_PROJECT_NAME" -DefaultValue "kiwom-public-web"
$pagesOrigin = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_ORIGIN"
$productionBranch = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_PRODUCTION_BRANCH" -DefaultValue "main"
$branch = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_BRANCH"
$compatibilityDate = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_COMPATIBILITY_DATE"
$apiToken = Get-ProcessEnvOrDefault -Name "CLOUDFLARE_API_TOKEN"
$createIfMissing = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_CREATE_IF_MISSING" -DefaultValue "0"
$skipApiChecks = Get-ProcessEnvOrDefault -Name "KIWOM_PUBLIC_PAGES_SKIP_API_CHECKS" -DefaultValue "0"

if (-not $apiBase) {
    throw "KIWOM_PUBLIC_API_BASE is required in the deploy env file."
}

$args = @{
    ProjectRoot = $ProjectRoot
    PublicApiBase = $apiBase
    ProjectName = $projectName
    PagesOrigin = $pagesOrigin
    ProductionBranch = $productionBranch
    CloudflareApiToken = $apiToken
}
if ($branch) {
    $args.Branch = $branch
}
if ($compatibilityDate) {
    $args.CompatibilityDate = $compatibilityDate
}
if ($createIfMissing -in @("1", "true", "TRUE", "yes", "YES")) {
    $args.CreateProjectIfMissing = $true
}
if ($skipApiChecks -in @("1", "true", "TRUE", "yes", "YES")) {
    $args.SkipApiChecks = $true
}

& $deployScript @args
$exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
exit $exitCode
