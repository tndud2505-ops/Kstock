param(
    [string]$ProjectRoot = "",
    [string]$PublicApiBase = "http://127.0.0.1:8100",
    [ValidateSet("preview", "production")]
    [string]$DeploymentMode = "production",
    [int]$StockDetailLimit = 0,
    [int]$ChartPeriod = 120,
    [int]$MinScanRows = 0,
    [int]$ExpectedStockCount = 0,
    [switch]$AllowPartialStockDetails,
    [switch]$AllowStaleScanSnapshot
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$scanSnapshotPath = Join-Path $ProjectRoot "public-web\public\data\scan-snapshot.json"
$scanSnapshot = Get-Content -LiteralPath $scanSnapshotPath -Raw -Encoding UTF8 | ConvertFrom-Json
$activeStockCount = @($scanSnapshot.rows).Count
if ($activeStockCount -le 0) { throw "The active scanner snapshot is empty: $scanSnapshotPath" }
if ($ExpectedStockCount -le 0) { $ExpectedStockCount = $activeStockCount }
if ($StockDetailLimit -le 0) { $StockDetailLimit = $activeStockCount }
if ($MinScanRows -le 0) { $MinScanRows = $activeStockCount }

if ($DeploymentMode -eq "production") {
    if ($StockDetailLimit -ne $ExpectedStockCount) {
        throw "Production refreshes require StockDetailLimit to equal the common-core cap."
    }
    if ($ExpectedStockCount -ne $activeStockCount) {
        throw "Production refreshes require ExpectedStockCount to equal the active scanner count."
    }
    if ($AllowPartialStockDetails.IsPresent) {
        throw "Production refreshes require AllowPartialStockDetails=0."
    }
}
if ($AllowStaleScanSnapshot.IsPresent) {
    throw "AllowStaleScanSnapshot is not supported. Freshness is a hard refresh gate."
}
if ($AllowPartialStockDetails.IsPresent) {
    throw "AllowPartialStockDetails is not supported by the canonical full-universe exporter."
}

$exportScript = Join-Path $ProjectRoot "scripts\export_public_pages_static_snapshots.py"
if (-not (Test-Path -LiteralPath $exportScript)) {
    throw "export_public_pages_static_snapshots.py was not found: $exportScript"
}
$venvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$pythonCommand = if (Test-Path -LiteralPath $venvPython) {
    $venvPython
} else {
    (Get-Command python -ErrorAction Stop).Source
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
    $exportArgs = @(
        $exportScript,
        "--project-root", $ProjectRoot,
        "--api-base", $PublicApiBase,
        "--deployment-mode", $DeploymentMode,
        "--stock-detail-limit", [string]$StockDetailLimit,
        "--chart-period", [string]$ChartPeriod,
        "--min-scan-rows", [string]$MinScanRows,
        "--expected-stock-count", [string]$ExpectedStockCount,
        "--timeout", "1800",
        "--max-workers", "8",
        "--progress-every", "100",
        "--allow-in-place-fallback"
    )
    $output = & $pythonCommand @exportArgs 2>&1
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
