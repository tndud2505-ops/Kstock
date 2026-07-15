param(
    [string]$ProjectRoot = "",
    [string]$PublicApiBase = "http://127.0.0.1:8100",
    [string]$Branch = "main",
    [int]$StockDetailLimit = 2000,
    [int]$ChartPeriod = 120,
    [int]$MinScanRows = 900,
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

$env:NO_COLOR = "1"

Start-Transcript -Path $logPath -Force | Out-Null
try {
    $deployArgs = @{
        ProjectRoot = $ProjectRoot
        PublicApiBase = $PublicApiBase
        Branch = $Branch
        DeploymentMode = "production"
        StaticOnly = $true
        RefreshStaticSnapshots = $true
        StockDetailLimit = $StockDetailLimit
        ChartPeriod = $ChartPeriod
        MinScanRows = $MinScanRows
        CommitDirty = $true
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
