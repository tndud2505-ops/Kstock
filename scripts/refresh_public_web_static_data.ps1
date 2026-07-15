param(
    [string]$ProjectRoot = "",
    [string]$PublicApiBase = "http://127.0.0.1:8100",
    [ValidateSet("preview", "production")]
    [string]$DeploymentMode = "production",
    [int]$StockDetailLimit = 2000,
    [int]$ChartPeriod = 120,
    [int]$MinScanRows = 900,
    [int]$ExpectedStockCount = 948,
    [switch]$AllowPartialStockDetails,
    [switch]$AllowStaleScanSnapshot
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

if ($DeploymentMode -eq "production") {
    if ($MinScanRows -lt 900) {
        throw "Production refreshes require MinScanRows >= 900."
    }
    if ($StockDetailLimit -ne 2000) {
        throw "Production refreshes require StockDetailLimit=2000."
    }
    if ($ExpectedStockCount -ne 948) {
        throw "Production refreshes require ExpectedStockCount=948."
    }
    if ($AllowPartialStockDetails.IsPresent) {
        throw "Production refreshes require AllowPartialStockDetails=0."
    }
}
if ($AllowStaleScanSnapshot.IsPresent) {
    throw "AllowStaleScanSnapshot is not supported. Freshness is a hard refresh gate."
}

$exportScript = Join-Path $ProjectRoot "scripts\export_public_pages_static_snapshots.ps1"
if (-not (Test-Path -LiteralPath $exportScript)) {
    throw "export_public_pages_static_snapshots.ps1 was not found: $exportScript"
}

$tmpRoot = Join-Path $ProjectRoot "tmp"
New-Item -ItemType Directory -Force -Path $tmpRoot | Out-Null
$statusPath = Join-Path $tmpRoot "public_web_refresh.last.json"
$logPath = Join-Path $tmpRoot ("public_web_refresh.{0}.log" -f (Get-Date -Format "yyyyMMdd-HHmmss"))

$startedAt = (Get-Date).ToString("o")
$status = [ordered]@{
    ok = $false
    status = "running"
    started_at = $startedAt
    finished_at = $null
    api_base = $PublicApiBase
    deployment_mode = $DeploymentMode
    project_root = $ProjectRoot
    script_path = $exportScript
    log_path = $logPath
}

function Write-Utf8Json([string]$Path, [object]$Payload) {
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, ($Payload | ConvertTo-Json -Depth 50), $utf8NoBom)
}

Write-Utf8Json -Path $statusPath -Payload $status

try {
    $exportArgs = @{
        ProjectRoot = $ProjectRoot
        ApiBase = $PublicApiBase
        DeploymentMode = $DeploymentMode
        StockDetailLimit = $StockDetailLimit
        ChartPeriod = $ChartPeriod
        MinScanRows = $MinScanRows
        ExpectedStockCount = $ExpectedStockCount
    }
    if ($AllowPartialStockDetails.IsPresent) {
        $exportArgs.AllowPartialStockDetails = $true
    }
    $output = & $exportScript @exportArgs 2>&1
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    $outputText = ($output | Out-String).Trim()
    if ($outputText) {
        $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::WriteAllText($logPath, $outputText, $utf8NoBom)
    }
    if ($exitCode -ne 0) {
        throw "Public static snapshot export failed. exit_code=$exitCode"
    }

    $status.ok = $true
    $status.status = "ok"
    $status.finished_at = (Get-Date).ToString("o")
    if ($outputText) {
        try {
            $status.export_result = $outputText | ConvertFrom-Json
        } catch {
            $status.output = $outputText
        }
    }
    Write-Utf8Json -Path $statusPath -Payload $status
    $status | ConvertTo-Json -Depth 50
} catch {
    $status.ok = $false
    $status.status = "failed"
    $status.finished_at = (Get-Date).ToString("o")
    $status.error = $_.Exception.Message
    Write-Utf8Json -Path $statusPath -Payload $status
    throw
}
