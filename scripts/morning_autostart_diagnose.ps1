param(
    [string]$RootUrl = "http://127.0.0.1:8000",
    [string]$TaskName = "KIWOM Daily Real Autostart Watchdog 0915",
    [int]$TimeoutSec = 8
)

$ErrorActionPreference = "Continue"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$debugPath = Join-Path $projectRoot "cache\debug\morning_autostart.jsonl"
$pausePath = Join-Path $projectRoot "tmp\auto_prepare.paused"
$startupFallbackPath = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup\KIWOM_Auto_Prepare_Forever.cmd"
$watchdogLogPath = Join-Path $projectRoot ("tmp\run_real_autotrade_watchdog_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))

New-Item -ItemType Directory -Force -Path (Split-Path $debugPath) | Out-Null

function Get-ResponseData($response) {
    if ($null -eq $response) {
        return $null
    }
    $prop = $response.PSObject.Properties["data"]
    if ($null -ne $prop) {
        return $prop.Value
    }
    return $response
}

function Get-OptionalValue($object, [string]$name) {
    if ($null -eq $object) {
        return $null
    }
    $prop = $object.PSObject.Properties[$name]
    if ($null -eq $prop) {
        return $null
    }
    return $prop.Value
}

function Get-Json($path) {
    try {
        $response = Invoke-RestMethod -UseBasicParsing -Uri "$RootUrl$path" -TimeoutSec $TimeoutSec
        return @{
            ok = $true
            data = Get-ResponseData $response
            error = $null
        }
    } catch {
        return @{
            ok = $false
            data = $null
            error = $_.Exception.Message
        }
    }
}

function Get-TaskInfo {
    try {
        $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
        $info = Get-ScheduledTaskInfo -TaskName $TaskName -ErrorAction SilentlyContinue
        return @{
            exists = $true
            state = [string]$task.State
            last_run_time = Get-OptionalValue $info "LastRunTime"
            last_task_result = Get-OptionalValue $info "LastTaskResult"
            next_run_time = Get-OptionalValue $info "NextRunTime"
        }
    } catch {
        return @{
            exists = $false
            state = "missing"
            error = $_.Exception.Message
        }
    }
}

function Get-LastLogLines($path, [int]$count = 20) {
    if (-not (Test-Path -LiteralPath $path)) {
        return @()
    }
    try {
        return @(Get-Content -LiteralPath $path -Tail $count -Encoding UTF8)
    } catch {
        return @("failed to read log: $($_.Exception.Message)")
    }
}

$health = Get-Json "/health"
$autotrade = Get-Json "/api/autotrade/state"
$gateway = Get-Json "/api/gateway/status"
$account = Get-Json "/api/account/overview"

$autotradeData = $autotrade.data
$gatewayData = $gateway.data
$accountData = $account.data
$scheduledTask = Get-TaskInfo
$startupFallbackExists = Test-Path -LiteralPath $startupFallbackPath
$startupFallbackDisabled = $false
if ($startupFallbackExists) {
    try {
        $startupFallbackText = Get-Content -LiteralPath $startupFallbackPath -Raw -Encoding UTF8
        $startupFallbackDisabled = $startupFallbackText -like "*Disabled in favor of the elevated scheduled task*"
    } catch {
        $startupFallbackDisabled = $false
    }
}

$blockers = @()
if (Test-Path -LiteralPath $pausePath) { $blockers += "pause_marker_exists" }
if (-not $scheduledTask.exists) { $blockers += "scheduled_task_missing" }
if ($startupFallbackDisabled) { $blockers += "startup_fallback_disabled" }
if (-not $health.ok) { $blockers += "api_health_failed" }
if (-not $autotrade.ok) { $blockers += "autotrade_state_failed" }
if ($autotradeData -and $autotradeData.start_available -eq $false) { $blockers += "start_available_false" }
if ($autotradeData -and $autotradeData.buy_window_open -eq $false) { $blockers += "buy_window_closed" }
if ($accountData -and $accountData.auth_status -ne "ready") { $blockers += "account_not_ready" }
if ($gatewayData -and $gatewayData.connected -eq $false) { $blockers += "gateway_not_connected" }

$result = [ordered]@{
    generated_at = (Get-Date).ToString("o")
    ok = ($blockers.Count -eq 0)
    blockers = $blockers
    scheduled_task = $scheduledTask
    startup_fallback = @{
        path = $startupFallbackPath
        exists = $startupFallbackExists
        disabled = $startupFallbackDisabled
    }
    pause_marker = @{
        path = $pausePath
        exists = (Test-Path -LiteralPath $pausePath)
    }
    api = @{
        ok = $health.ok
        error = $health.error
    }
    account = @{
        ok = $account.ok
        connected = Get-OptionalValue $accountData "connected"
        auth_status = Get-OptionalValue $accountData "auth_status"
        orderable_cash_set = ($null -ne (Get-OptionalValue $accountData "orderable_cash"))
        error = $account.error
    }
    gateway = @{
        ok = $gateway.ok
        connected = Get-OptionalValue $gatewayData "connected"
        status = Get-OptionalValue $gatewayData "status"
        capabilities = Get-OptionalValue $gatewayData "capabilities"
        error = $gateway.error
    }
    autotrade = @{
        ok = $autotrade.ok
        engine_state = Get-OptionalValue $autotradeData "engine_state"
        mode = Get-OptionalValue $autotradeData "mode"
        is_engine_active = Get-OptionalValue $autotradeData "is_engine_active"
        start_available = Get-OptionalValue $autotradeData "start_available"
        start_reason = Get-OptionalValue $autotradeData "start_reason"
        buy_window_open = Get-OptionalValue $autotradeData "buy_window_open"
        buy_gate_reason = Get-OptionalValue $autotradeData "buy_gate_reason"
        live_trading_available = Get-OptionalValue $autotradeData "live_trading_available"
        live_trading_reason = Get-OptionalValue $autotradeData "live_trading_reason"
        last_live_sync_status = Get-OptionalValue $autotradeData "last_live_sync_status"
        last_live_sync_at = Get-OptionalValue $autotradeData "last_live_sync_at"
        last_live_sync_error = Get-OptionalValue $autotradeData "last_live_sync_error"
        snapshot_scanned_at = Get-OptionalValue $autotradeData "snapshot_scanned_at"
        snapshot_age_minutes = Get-OptionalValue $autotradeData "snapshot_age_minutes"
        error = $autotrade.error
    }
    watchdog_log = @{
        path = $watchdogLogPath
        exists = (Test-Path -LiteralPath $watchdogLogPath)
        tail = Get-LastLogLines $watchdogLogPath 20
    }
}

try {
    $event = [ordered]@{
        ts = (Get-Date).ToString("o")
        source = "morning_autostart_diagnose"
        event = "diagnose"
        details = $result
    }
    Add-Content -LiteralPath $debugPath -Value ($event | ConvertTo-Json -Depth 16 -Compress) -Encoding UTF8
} catch {
}

$result | ConvertTo-Json -Depth 16
