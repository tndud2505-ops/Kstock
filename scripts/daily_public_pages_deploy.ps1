param(
    [string]$ProjectRoot = "",
    [string]$PublicApiBase = "http://127.0.0.1:8100",
    [string]$Branch = "main",
    [int]$StockDetailLimit = 0,
    [int]$ChartPeriod = 120,
    [int]$MinScanRows = 0,
    [switch]$AllowPartialStockDetails
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$tmpRoot = Join-Path $ProjectRoot "tmp"
New-Item -ItemType Directory -Force -Path $tmpRoot | Out-Null

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$logPath = Join-Path $tmpRoot "public_pages_daily_deploy-$stamp.log"
$lastRunPath = Join-Path $tmpRoot "public_pages_daily_deploy.last.json"
$deployScript = Join-Path $ProjectRoot "scripts\deploy_public_pages_bundle.ps1"
$buildScript = Join-Path $ProjectRoot "scripts\build_public_pages_bundle.ps1"
$smokeScript = Join-Path $ProjectRoot "scripts\invoke_sealed_dist_browser_smoke.ps1"

function Write-LastRunStatus([string]$Status, [string]$Message, [int]$ExitCode) {
    $payload = [ordered]@{
        generated_at = (Get-Date).ToString("o")
        status = $Status
        message = $Message
        exit_code = $ExitCode
        public_api_base = $PublicApiBase
        branch = $Branch
        log_path = $logPath
    }
    $payload | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $lastRunPath -Encoding UTF8
}

if (-not (Test-Path -LiteralPath $deployScript -PathType Leaf)) {
    Write-LastRunStatus -Status "failed" -Message "deploy script missing" -ExitCode 1
    throw "deploy_public_pages_bundle.ps1 was not found: $deployScript"
}
if (-not (Test-Path -LiteralPath $buildScript -PathType Leaf)) {
    Write-LastRunStatus -Status "failed" -Message "build script missing" -ExitCode 1
    throw "build_public_pages_bundle.ps1 was not found: $buildScript"
}
if (-not (Test-Path -LiteralPath $smokeScript -PathType Leaf)) {
    Write-LastRunStatus -Status "failed" -Message "sealed-dist smoke script missing" -ExitCode 1
    throw "invoke_sealed_dist_browser_smoke.ps1 was not found: $smokeScript"
}

$env:NO_COLOR = "1"

Start-Transcript -Path $logPath -Force | Out-Null
try {
    $scanSnapshot = Get-Content -LiteralPath (Join-Path $ProjectRoot "public-web\public\data\scan-snapshot.json") -Raw -Encoding UTF8 | ConvertFrom-Json
    $activeStockCount = @($scanSnapshot.rows).Count
    if ($activeStockCount -le 0) {
        throw "The committed public scanner snapshot is empty."
    }
    $coverageFloor = [Math]::Max(1, [Math]::Ceiling($activeStockCount * 0.90))
    if ($StockDetailLimit -le 0) { $StockDetailLimit = $activeStockCount }
    if ($MinScanRows -le 0 -or $MinScanRows -gt $coverageFloor) { $MinScanRows = $coverageFloor }

    $buildArgs = @{
        ProjectRoot = $ProjectRoot
        PublicApiBase = $PublicApiBase
        DeploymentMode = "production"
        BuildProfile = "release"
        ValidationProfile = "full"
        StaticOnly = $true
        StockDetailLimit = $StockDetailLimit
        ChartPeriod = $ChartPeriod
        MinScanRows = $MinScanRows
    }
    & $buildScript @buildArgs
    $buildExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($buildExitCode -ne 0) {
        throw "Public Pages daily release build failed. exit_code=$buildExitCode"
    }

    & $smokeScript -ProjectRoot $ProjectRoot
    $smokeExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($smokeExitCode -ne 0) {
        throw "Public Pages daily sealed-dist browser smoke failed. exit_code=$smokeExitCode"
    }

    $deployArgs = @{
        ProjectRoot = $ProjectRoot
        PublicApiBase = $PublicApiBase
        Branch = $Branch
        DeploymentMode = "production"
        StaticOnly = $true
        StockDetailLimit = $StockDetailLimit
        ChartPeriod = $ChartPeriod
        MinScanRows = $MinScanRows
        ValidationProfile = "full"
    }
    if ($AllowPartialStockDetails.IsPresent) {
        $deployArgs.AllowPartialStockDetails = $true
    }

    & $deployScript @deployArgs
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($exitCode -ne 0) {
        Write-LastRunStatus -Status "failed" -Message "deploy failed" -ExitCode $exitCode
        exit $exitCode
    }

    Write-LastRunStatus -Status "ok" -Message "deploy complete" -ExitCode 0
    exit 0
} catch {
    Write-LastRunStatus -Status "failed" -Message $_.Exception.Message -ExitCode 1
    Write-Error $_.Exception.Message
    exit 1
} finally {
    Stop-Transcript | Out-Null
}
