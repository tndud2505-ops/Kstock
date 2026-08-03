param(
    [string]$ProjectRoot = "",
    [string]$AppUrl = "http://127.0.0.1:8000",
    [switch]$NoBrowser,
    [switch]$ValidateOnly,
    [switch]$AllowConfiguredLiveOrders
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$importScript = Join-Path $ProjectRoot "scripts\import_key_value_env.ps1"
if (-not (Test-Path -LiteralPath $importScript)) {
    throw ("env importer was not found: {0}" -f $importScript)
}
. $importScript

$projectEnv = Join-Path $ProjectRoot ".env"
Import-KeyValueEnvFile -Path $projectEnv -Quiet | Out-Null

$restEnvPath = ([string]$env:KSTOCK_KIWOOM_REST_ENV_FILE).Trim()
if ([string]::IsNullOrWhiteSpace($restEnvPath)) {
    $restEnvPath = Join-Path $ProjectRoot "kiwoom.rest.env"
} elseif (-not [System.IO.Path]::IsPathRooted($restEnvPath)) {
    $restEnvPath = Join-Path $ProjectRoot $restEnvPath
}
Import-KeyValueEnvFile -Path $restEnvPath -Quiet -Required | Out-Null
Import-KeyValueEnvFile -Path (Join-Path $ProjectRoot "kiwoom.rest.execution.env") -Quiet -Required | Out-Null

$env:KIWOM_EXECUTION_PROVIDER = "kiwoom_rest_live_pilot"
Remove-Item Env:\KIWOM_SESSION_GATEWAY_URL -ErrorAction SilentlyContinue

$reuseMarketCredentials = ([string]$env:KIWOOM_REST_TRADING_USE_MARKET_DATA_CREDENTIALS).Trim().ToLowerInvariant() -in @("1", "true", "yes", "on")
if ($reuseMarketCredentials) {
    if ([string]::IsNullOrWhiteSpace([string]$env:KIWOOM_REST_TRADING_APP_KEY)) {
        $env:KIWOOM_REST_TRADING_APP_KEY = [string]$env:KIWOOM_REST_APP_KEY
    }
    if ([string]::IsNullOrWhiteSpace([string]$env:KIWOOM_REST_TRADING_APP_SECRET)) {
        $env:KIWOOM_REST_TRADING_APP_SECRET = [string]$env:KIWOOM_REST_APP_SECRET
    }
}

$requiredNames = @(
    "KIWOOM_REST_APP_KEY",
    "KIWOOM_REST_APP_SECRET",
    "KIWOOM_REST_TRADING_APP_KEY",
    "KIWOOM_REST_TRADING_APP_SECRET",
    "KIWOOM_REST_TRADING_ACCOUNT_NO",
    "KIWOOM_REST_TRADING_HOST_ID"
)
$missing = @(
    $requiredNames | Where-Object {
        [string]::IsNullOrWhiteSpace([string][Environment]::GetEnvironmentVariable($_, "Process"))
    }
)
if ($missing.Count -gt 0) {
    throw ("REST execution configuration is incomplete. Missing variable names: {0}" -f ($missing -join ", "))
}

$liveOrdersEnabled = ([string]$env:KIWOOM_REST_TRADING_LIVE_ORDERS).Trim().ToLowerInvariant() -in @("1", "true", "yes", "on")
if ($liveOrdersEnabled -and -not $AllowConfiguredLiveOrders) {
    throw "Configured live orders require -AllowConfiguredLiveOrders. No order was sent."
}

if ($ValidateOnly) {
    $mode = if ($liveOrdersEnabled) { "configured-on" } else { "off" }
    Write-Host ("Kiwoom REST execution configuration is valid. provider=kiwoom_rest_live_pilot live_orders={0}" -f $mode)
    exit 0
}

$pythonPath = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$apiEntry = Join-Path $ProjectRoot "api_server.py"
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw ("workspace Python was not found: {0}" -f $pythonPath)
}
if (-not (Test-Path -LiteralPath $apiEntry)) {
    throw ("API entrypoint was not found: {0}" -f $apiEntry)
}

function Get-RestProviderStatus {
    try {
        $response = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/gateway/status" -UseBasicParsing -TimeoutSec 5
        if ($response.data) {
            return $response.data
        }
        return $response
    } catch {
        return $null
    }
}

$existingStatus = Get-RestProviderStatus
if ($null -ne $existingStatus) {
    if ([string]$existingStatus.source -ne "kiwoom_rest") {
        throw "Port 8000 is already served by a non-REST KIWOM runtime. Stop it explicitly before switching providers."
    }
    if ($null -eq $existingStatus.PSObject.Properties["live_orders_enabled"]) {
        throw "The existing REST runtime does not report its live-orders mode. Stop it explicitly before reuse."
    }
    if ([bool]$existingStatus.live_orders_enabled -ne $liveOrdersEnabled) {
        throw "The existing live-orders mode does not match this launch configuration. Stop the existing REST runtime and restart explicitly."
    }
} else {
    $tmpDir = Join-Path $ProjectRoot "tmp"
    New-Item -ItemType Directory -Force -Path $tmpDir | Out-Null
    Start-Process `
        -FilePath $pythonPath `
        -ArgumentList @($apiEntry) `
        -WorkingDirectory $ProjectRoot `
        -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $tmpDir "rest_api_stdout.log") `
        -RedirectStandardError (Join-Path $tmpDir "rest_api_stderr.log") | Out-Null

    $deadline = (Get-Date).AddSeconds(45)
    do {
        Start-Sleep -Milliseconds 500
        $existingStatus = Get-RestProviderStatus
    } while ($null -eq $existingStatus -and (Get-Date) -lt $deadline)

    if ($null -eq $existingStatus) {
        throw "Kiwoom REST API server did not become ready within 45 seconds."
    }
    if ([string]$existingStatus.source -ne "kiwoom_rest") {
        throw "API server started with an unexpected execution provider."
    }
    if ($null -eq $existingStatus.PSObject.Properties["live_orders_enabled"]) {
        throw "The started REST runtime does not report its live-orders mode."
    }
    if ([bool]$existingStatus.live_orders_enabled -ne $liveOrdersEnabled) {
        throw "The started live-orders mode does not match this launch configuration. Stop the REST runtime before retrying."
    }
}

if ($NoBrowser) {
    Write-Host "Kiwoom REST API server is ready; browser launch skipped."
    exit 0
}

Start-Process -FilePath $AppUrl | Out-Null
exit 0
