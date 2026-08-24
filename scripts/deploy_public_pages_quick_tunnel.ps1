param(
    [string]$ProjectRoot = "",
    [string]$ProjectName = "kiwom-public-web",
    [string]$PagesOrigin = "https://web-service.kiwom-public-web.pages.dev",
    [string]$ProductionBranch = "main",
    [string]$CompatibilityDate = "",
    [switch]$CreateProjectIfMissing,
    [switch]$InstallCloudflared
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$quickTunnelScript = Join-Path $ProjectRoot "scripts\start_public_api_quick_tunnel.ps1"
$deployScript = Join-Path $ProjectRoot "scripts\deploy_public_pages_bundle.ps1"
$buildScript = Join-Path $ProjectRoot "scripts\build_public_pages_bundle.ps1"
$smokeScript = Join-Path $ProjectRoot "scripts\invoke_sealed_dist_browser_smoke.ps1"

if (-not (Test-Path -LiteralPath $quickTunnelScript)) {
    throw "start_public_api_quick_tunnel.ps1 was not found: $quickTunnelScript"
}
if (-not (Test-Path -LiteralPath $deployScript)) {
    throw "deploy_public_pages_bundle.ps1 was not found: $deployScript"
}
if (-not (Test-Path -LiteralPath $buildScript)) {
    throw "build_public_pages_bundle.ps1 was not found: $buildScript"
}
if (-not (Test-Path -LiteralPath $smokeScript -PathType Leaf)) {
    throw "invoke_sealed_dist_browser_smoke.ps1 was not found: $smokeScript"
}

$quickTunnelArgs = @{
    ProjectRoot = $ProjectRoot
    PagesOrigin = "https://kiwom-public-web.pages.dev"
    BranchPagesOrigin = $PagesOrigin
}
if ($InstallCloudflared.IsPresent) {
    $quickTunnelArgs.InstallCloudflared = $true
}

$quickTunnelPayload = & $quickTunnelScript @quickTunnelArgs | ConvertFrom-Json
$publicApiBase = [string]$quickTunnelPayload.url
if (-not $publicApiBase) {
    throw "Quick tunnel did not return a public API URL."
}

& $buildScript `
    -ProjectRoot $ProjectRoot `
    -PublicApiBase $publicApiBase `
    -RuntimeApiBase $publicApiBase `
    -DeploymentMode preview `
    -BuildProfile release `
    -ValidationProfile auto
$buildExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($buildExitCode -ne 0) {
    throw "Quick tunnel Pages release build failed. exit_code=$buildExitCode"
}

& $smokeScript -ProjectRoot $ProjectRoot
$smokeExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($smokeExitCode -ne 0) {
    throw "Quick tunnel sealed-dist browser smoke failed. exit_code=$smokeExitCode"
}

$deployArgs = @{
    ProjectRoot = $ProjectRoot
    PublicApiBase = $publicApiBase
    ProjectName = $ProjectName
    PagesOrigin = $PagesOrigin
    ProductionBranch = $ProductionBranch
    DeploymentMode = "preview"
    ValidationProfile = "auto"
    RuntimeApiBase = $publicApiBase
}
if ($CompatibilityDate) {
    $deployArgs.CompatibilityDate = $CompatibilityDate
}
if ($CreateProjectIfMissing.IsPresent) {
    $deployArgs.CreateProjectIfMissing = $true
}

& $deployScript @deployArgs
$deployExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($deployExitCode -ne 0) {
    throw "Quick tunnel Pages deploy failed. exit_code=$deployExitCode"
}

$payload = [ordered]@{
    deployed = $true
    project_name = $ProjectName
    pages_origin = $PagesOrigin
    public_api_base = $publicApiBase
    quick_tunnel_health = [string]$quickTunnelPayload.health_url
}

$payload | ConvertTo-Json -Depth 4
