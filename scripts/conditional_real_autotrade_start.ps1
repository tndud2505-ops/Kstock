param(
    [string]$RootUrl = "http://127.0.0.1:8000"
)

$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$root = $RootUrl.TrimEnd("/")
$startTimeoutSec = 1200
$pausePath = Join-Path $projectRoot "tmp\auto_prepare.paused"
$logPath = if (-not [string]::IsNullOrWhiteSpace([string]$env:KIWOM_CONDITIONAL_REAL_START_LOG_PATH)) {
    [string]$env:KIWOM_CONDITIONAL_REAL_START_LOG_PATH
} else {
    Join-Path $projectRoot ("tmp\conditional_real_autotrade_start_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
}
$debugPath = if (-not [string]::IsNullOrWhiteSpace([string]$env:KIWOM_AUTOSTART_DEBUG_PATH)) {
    [string]$env:KIWOM_AUTOSTART_DEBUG_PATH
} else {
    Join-Path $projectRoot "cache\debug\morning_autostart.jsonl"
}
New-Item -ItemType Directory -Force -Path (Split-Path $logPath) | Out-Null
New-Item -ItemType Directory -Force -Path (Split-Path $debugPath) | Out-Null

function Write-Log($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $logPath -Value $line
}

function Write-AutostartEvent($event, $details) {
    try {
        $payload = [ordered]@{
            ts = (Get-Date).ToString("o")
            source = "conditional_real_autotrade_start"
            event = $event
            details = $details
        }
        Add-Content -LiteralPath $debugPath -Value ($payload | ConvertTo-Json -Depth 12 -Compress) -Encoding UTF8
    } catch {
    }
}

function Get-Json($url) {
    return Invoke-RestMethod -UseBasicParsing -Uri $url -TimeoutSec 20
}

function Post-Json($url, $body, $timeoutSec = 30) {
    $json = $body | ConvertTo-Json -Compress
    return Invoke-RestMethod -UseBasicParsing -Method Post -Uri $url -ContentType "application/json" -Body $json -TimeoutSec $timeoutSec
}

function Get-ResponseData($response) {
    if ($null -eq $response) {
        return $null
    }
    $dataProp = $response.PSObject.Properties["data"]
    if ($null -ne $dataProp -and $null -ne $dataProp.Value) {
        return $dataProp.Value
    }
    return $response
}

function Mask-Account($value) {
    $text = [string]$value
    if ([string]::IsNullOrWhiteSpace($text)) {
        return ""
    }
    if ($text.Length -le 4) {
        return "****"
    }
    return ("{0}****{1}" -f $text.Substring(0, 2), $text.Substring($text.Length - 2))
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

function Get-CollectionCount($value) {
    if ($null -eq $value) {
        return 0
    }
    if ($value -is [string]) {
        return 0
    }
    if ($value -is [System.Collections.IDictionary]) {
        return $value.Count
    }
    if ($value -is [System.Collections.IEnumerable]) {
        return @($value).Count
    }
    return 0
}

function Get-ConfiguredLiveOrderCaps() {
    $qty = 10000
    $value = 1500000.0
    if (-not [string]::IsNullOrWhiteSpace([string]$env:KIWOM_GATEWAY_MAX_ORDER_QTY)) {
        $qty = [Math]::Max(1, [int]$env:KIWOM_GATEWAY_MAX_ORDER_QTY)
    }
    if (-not [string]::IsNullOrWhiteSpace([string]$env:KIWOM_GATEWAY_MAX_ORDER_VALUE)) {
        $value = [Math]::Max(1.0, [double]$env:KIWOM_GATEWAY_MAX_ORDER_VALUE)
    }
    return [ordered]@{
        max_order_qty = $qty
        max_order_value = $value
    }
}

function Test-LiveOrderBlocked($state) {
    $liveOrderDisabledReason = "External Kiwoom Gateway live order submission is not enabled."
    $reason = [string](Get-OptionalValue $state "live_trading_reason")
    if ($reason -match [regex]::Escape($liveOrderDisabledReason)) {
        return $true
    }
    $readiness = Get-OptionalValue $state "real_readiness"
    $blockers = @()
    if ($null -ne $readiness) {
        $rawBlockers = Get-OptionalValue $readiness "live_blockers"
        if ($rawBlockers -is [System.Collections.IEnumerable] -and -not ($rawBlockers -is [string])) {
            $blockers = @($rawBlockers)
        } elseif ($null -ne $rawBlockers) {
            $blockers = @([string]$rawBlockers)
        }
    }
    return @($blockers | Where-Object { [string]$_ -match [regex]::Escape($liveOrderDisabledReason) }).Count -gt 0
}

function Refresh-LiveRuntimeState($root) {
    $gatewayRefresh = Get-ResponseData (Post-Json "$root/api/gateway/account-snapshot/refresh" @{} 90)
    $null = Post-Json "$root/api/account/refresh" @{} 90
    return $gatewayRefresh
}

function Invoke-AutoArmLiveOrders($root, $state) {
    $caps = Get-ConfiguredLiveOrderCaps
    Write-Log ("auto-arm live orders qty={0} value={1}" -f $caps.max_order_qty, $caps.max_order_value)
    Write-AutostartEvent "conditional_real_start_auto_arm_attempt" @{
        max_order_qty = $caps.max_order_qty
        max_order_value = $caps.max_order_value
        start_reason = Get-OptionalValue $state "start_reason"
        live_trading_reason = Get-OptionalValue $state "live_trading_reason"
    }
    $armPayload = Get-ResponseData (Post-Json "$root/api/gateway/live-orders/configure" @{
        enable_live_orders = $true
        max_order_qty = $caps.max_order_qty
        max_order_value = $caps.max_order_value
        confirm_live_orders = $true
    } 90)
    if ([string](Get-OptionalValue $armPayload "status") -ne "LIVE_ORDERS_ENABLED") {
        $armReason = [string](Get-OptionalValue $armPayload "reason")
        if ([string]::IsNullOrWhiteSpace($armReason)) {
            $armReason = [string](Get-OptionalValue $armPayload "error")
        }
        if ([string]::IsNullOrWhiteSpace($armReason)) {
            $armReason = "Gateway live order arming did not return LIVE_ORDERS_ENABLED."
        }
        throw $armReason
    }
    $refreshPayload = Refresh-LiveRuntimeState $root
    Write-AutostartEvent "conditional_real_start_auto_arm_done" @{
        status = Get-OptionalValue $armPayload "status"
        live_orders_enabled = Get-OptionalValue $armPayload "live_orders_enabled"
        last_live_sync_at = Get-OptionalValue $refreshPayload "last_live_sync_at"
    }
    return $armPayload
}

function Complete-ActiveEngineRecovery($state, [string]$eventName = "conditional_real_start_engine_already_active_recovered") {
    Write-Log ("engine already active after recovery engine_state={0} mode={1} live_available={2} live_reason={3}" -f $state.engine_state, $state.mode, $state.live_trading_available, $state.live_trading_reason)
    Write-AutostartEvent $eventName @{
        engine_state = $state.engine_state
        mode = $state.mode
        buy_window_open = $state.buy_window_open
        live_trading_available = $state.live_trading_available
        live_trading_reason = $state.live_trading_reason
        start_available = $state.start_available
        start_reason = $state.start_reason
    }
    Write-Log "conditional real start done"
    exit 0
}

$stateBefore = $null

try {
    Write-Log "conditional real start begin"
    Write-AutostartEvent "conditional_real_start_begin" @{}
    if (Test-Path -LiteralPath $pausePath) {
        throw "Real autotrade start is paused by tmp\auto_prepare.paused."
    }

    $health = Get-Json "$root/health"
    if (-not $health.ok) {
        throw "Health check failed."
    }

    try {
        $null = Post-Json "$root/api/account/refresh" @{}
        Write-Log "account refresh posted"
    } catch {
        throw ("account refresh failed: {0}" -f $_.Exception.Message)
    }

    $overview = (Get-Json "$root/api/account/overview").data
    Write-Log ("overview connected={0} auth_status={1} account={2} deposit_set={3} orderable_set={4}" -f $overview.connected, $overview.auth_status, (Mask-Account $overview.resolved_account_no), ($null -ne $overview.deposit), ($null -ne $overview.orderable_cash))
    if (-not $overview.connected) {
        throw "Kiwoom login is not connected."
    }
    if ([string]$overview.auth_status -ne "ready") {
        throw ("Account is not ready: {0}" -f $overview.auth_status)
    }
    $stateBefore = (Get-Json "$root/api/autotrade/state").data
    $positionsCount = Get-CollectionCount (Get-OptionalValue $stateBefore "positions")
    $pendingOrdersCount = Get-CollectionCount (Get-OptionalValue $stateBefore "pending_orders")
    $hasActiveWork = ($positionsCount -gt 0) -or ($pendingOrdersCount -gt 0)
    Write-Log ("state before engine={0} active={1} mode={2} start_available={3} buy_gate_reason={4} snapshot_scanned_at={5} snapshot_age_min={6} real_scan_fresh={7} live_available={8} positions_count={9} pending_orders_count={10} has_active_work={11}" -f $stateBefore.engine_state, $stateBefore.is_engine_active, $stateBefore.mode, $stateBefore.start_available, $stateBefore.buy_gate_reason, $stateBefore.snapshot_scanned_at, $stateBefore.snapshot_age_minutes, $stateBefore.real_scan_fresh, $stateBefore.live_trading_available, $positionsCount, $pendingOrdersCount, $hasActiveWork)
    Write-AutostartEvent "conditional_real_start_state_before" @{
        engine_state = $stateBefore.engine_state
        is_engine_active = $stateBefore.is_engine_active
        mode = $stateBefore.mode
        start_available = $stateBefore.start_available
        start_reason = $stateBefore.start_reason
        buy_window_open = $stateBefore.buy_window_open
        buy_gate_reason = $stateBefore.buy_gate_reason
        live_trading_available = $stateBefore.live_trading_available
        live_trading_reason = $stateBefore.live_trading_reason
        live_ready = $stateBefore.live_ready
        real_live_ready = $stateBefore.real_live_ready
        last_live_sync_status = $stateBefore.last_live_sync_status
        last_live_sync_at = $stateBefore.last_live_sync_at
        last_live_sync_error = $stateBefore.last_live_sync_error
        real_scan_fresh = $stateBefore.real_scan_fresh
        snapshot_scanned_at = $stateBefore.snapshot_scanned_at
        snapshot_age_minutes = $stateBefore.snapshot_age_minutes
        positions_count = $positionsCount
        pending_orders_count = $pendingOrdersCount
        has_active_work = $hasActiveWork
        gateway = $stateBefore.gateway
        capabilities = $stateBefore.capabilities
        last_start_scan_refresh_status = $stateBefore.last_start_scan_refresh_status
        last_start_scan_refresh_error = $stateBefore.last_start_scan_refresh_error
    }
    if ((-not $hasActiveWork) -and ((-not $overview.orderable_cash) -or [double]$overview.orderable_cash -le 0)) {
        throw "Orderable cash is missing or zero for a fresh buy start."
    }
    if ($stateBefore.live_trading_reason) {
        Write-Log ("state live reason={0}" -f $stateBefore.live_trading_reason)
    }
    if ($stateBefore.last_start_scan_refresh_status) {
        Write-Log ("last start scan refresh status={0} at={1} error={2}" -f $stateBefore.last_start_scan_refresh_status, $stateBefore.last_start_scan_refresh_attempt_at, $stateBefore.last_start_scan_refresh_error)
    }
    if (Test-LiveOrderBlocked $stateBefore) {
        $gatewayStatus = (Get-Json "$root/api/gateway/status").data
        if (
            $gatewayStatus -and
            [bool]$gatewayStatus.connected -and
            [string]$overview.server_mode -eq "real" -and
            [string]$overview.auth_status -eq "ready"
        ) {
            $armResult = Invoke-AutoArmLiveOrders $root $stateBefore
            Write-Log ("auto-arm live orders done status={0}" -f (Get-OptionalValue $armResult "status"))
            $stateBefore = (Get-Json "$root/api/autotrade/state").data
            Write-Log ("state after auto-arm start_available={0} live_available={1} live_reason={2}" -f $stateBefore.start_available, $stateBefore.live_trading_available, $stateBefore.live_trading_reason)
        }
    }
    if ([bool]$stateBefore.is_engine_active) {
        Complete-ActiveEngineRecovery $stateBefore
    }
    $allowServerStartAttempt = [bool]$stateBefore.buy_window_open -or $hasActiveWork
    if ((-not $stateBefore.start_available) -and $allowServerStartAttempt) {
        Write-Log ("state start_available=false but server start may still recover readiness; posting start so server-side scan refresh/live sync readiness can recalculate. buy_window_open={0} has_active_work={1} reason={2}" -f $stateBefore.buy_window_open, $hasActiveWork, $stateBefore.start_reason)
        Write-AutostartEvent "conditional_real_start_precheck_deferred_to_server" @{
            start_available = $stateBefore.start_available
            start_reason = $stateBefore.start_reason
            buy_window_open = $stateBefore.buy_window_open
            positions_count = $positionsCount
            pending_orders_count = $pendingOrdersCount
            has_active_work = $hasActiveWork
            buy_gate_reason = $stateBefore.buy_gate_reason
            last_start_scan_refresh_status = $stateBefore.last_start_scan_refresh_status
            last_start_scan_refresh_error = $stateBefore.last_start_scan_refresh_error
        }
    } elseif (-not $stateBefore.start_available) {
        throw ("Autotrade start is not available: {0}" -f $stateBefore.start_reason)
    }
    $allowAfterHoursStart = [string]$env:KIWOM_ALLOW_AFTER_HOURS_REAL_START -eq "1"
    if ((-not $stateBefore.buy_window_open) -and (-not $hasActiveWork) -and (-not $allowAfterHoursStart)) {
        throw ("Refusing after-hours real autotrade start: buy_window_open=false reason={0}. Set KIWOM_ALLOW_AFTER_HOURS_REAL_START=1 only for an explicit operator-supervised exception." -f $stateBefore.buy_gate_reason)
    }

    if ($stateBefore.mode -ne "real") {
        $modeResp = Post-Json "$root/api/autotrade/mode" @{ mode = "real" }
        $modeValue = if ($modeResp.data.mode) { $modeResp.data.mode } else { $modeResp.mode }
        Write-Log ("mode switched to {0}" -f $modeValue)
    }

    $startResp = Post-Json "$root/api/autotrade/start" @{ mode = "real"; confirm_live = $true } $startTimeoutSec
    $startState = if ($startResp.data) { $startResp.data } else { $startResp }
    Write-Log ("start response engine={0} mode={1} last_cycle_status={2}" -f $startState.engine_state, $startState.mode, $startState.last_cycle_status)
    Write-AutostartEvent "conditional_real_start_done" @{
        engine_state = $startState.engine_state
        mode = $startState.mode
        last_cycle_status = $startState.last_cycle_status
    }
    Write-Log "conditional real start done"
} catch {
    Write-Log ("conditional real start blocked: {0}" -f $_.Exception.Message)
    Write-AutostartEvent "conditional_real_start_blocked" @{
        error = $_.Exception.Message
        engine_state = Get-OptionalValue $stateBefore "engine_state"
        mode = Get-OptionalValue $stateBefore "mode"
        start_available = Get-OptionalValue $stateBefore "start_available"
        start_reason = Get-OptionalValue $stateBefore "start_reason"
        buy_window_open = Get-OptionalValue $stateBefore "buy_window_open"
        buy_gate_reason = Get-OptionalValue $stateBefore "buy_gate_reason"
        positions_count = $positionsCount
        pending_orders_count = $pendingOrdersCount
        has_active_work = $hasActiveWork
        live_trading_available = Get-OptionalValue $stateBefore "live_trading_available"
        live_trading_reason = Get-OptionalValue $stateBefore "live_trading_reason"
        last_live_sync_status = Get-OptionalValue $stateBefore "last_live_sync_status"
        last_live_sync_error = Get-OptionalValue $stateBefore "last_live_sync_error"
    }
    Write-Output ("blocked: {0}" -f $_.Exception.Message)
    exit 1
}
