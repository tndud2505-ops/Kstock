$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$root = "http://127.0.0.1:8000"
$startTimeoutSec = 1200
$pausePath = Join-Path $projectRoot "tmp\auto_prepare.paused"
$logPath = Join-Path $projectRoot ("tmp\conditional_real_autotrade_start_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
$debugPath = Join-Path $projectRoot "cache\debug\morning_autostart.jsonl"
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
    if (-not $overview.orderable_cash -or [double]$overview.orderable_cash -le 0) {
        throw "Orderable cash is missing or zero."
    }

    $stateBefore = (Get-Json "$root/api/autotrade/state").data
    Write-Log ("state before engine={0} active={1} mode={2} start_available={3} buy_gate_reason={4} snapshot_scanned_at={5} snapshot_age_min={6} real_scan_fresh={7} live_available={8}" -f $stateBefore.engine_state, $stateBefore.is_engine_active, $stateBefore.mode, $stateBefore.start_available, $stateBefore.buy_gate_reason, $stateBefore.snapshot_scanned_at, $stateBefore.snapshot_age_minutes, $stateBefore.real_scan_fresh, $stateBefore.live_trading_available)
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
        gateway = $stateBefore.gateway
        capabilities = $stateBefore.capabilities
        last_start_scan_refresh_status = $stateBefore.last_start_scan_refresh_status
        last_start_scan_refresh_error = $stateBefore.last_start_scan_refresh_error
    }
    if ($stateBefore.live_trading_reason) {
        Write-Log ("state live reason={0}" -f $stateBefore.live_trading_reason)
    }
    if ($stateBefore.last_start_scan_refresh_status) {
        Write-Log ("last start scan refresh status={0} at={1} error={2}" -f $stateBefore.last_start_scan_refresh_status, $stateBefore.last_start_scan_refresh_attempt_at, $stateBefore.last_start_scan_refresh_error)
    }
    $allowServerStartAttempt = [bool]$stateBefore.buy_window_open
    if ((-not $stateBefore.start_available) -and $allowServerStartAttempt) {
        Write-Log ("state start_available=false but buy_window_open=true; posting start so server-side scan refresh/live sync readiness can recalculate. reason={0}" -f $stateBefore.start_reason)
        Write-AutostartEvent "conditional_real_start_precheck_deferred_to_server" @{
            start_available = $stateBefore.start_available
            start_reason = $stateBefore.start_reason
            buy_window_open = $stateBefore.buy_window_open
            buy_gate_reason = $stateBefore.buy_gate_reason
            last_start_scan_refresh_status = $stateBefore.last_start_scan_refresh_status
            last_start_scan_refresh_error = $stateBefore.last_start_scan_refresh_error
        }
    } elseif (-not $stateBefore.start_available) {
        throw ("Autotrade start is not available: {0}" -f $stateBefore.start_reason)
    }
    $allowAfterHoursStart = [string]$env:KIWOM_ALLOW_AFTER_HOURS_REAL_START -eq "1"
    if ((-not $stateBefore.buy_window_open) -and (-not $allowAfterHoursStart)) {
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
        live_trading_available = Get-OptionalValue $stateBefore "live_trading_available"
        live_trading_reason = Get-OptionalValue $stateBefore "live_trading_reason"
        last_live_sync_status = Get-OptionalValue $stateBefore "last_live_sync_status"
        last_live_sync_error = Get-OptionalValue $stateBefore "last_live_sync_error"
    }
    Write-Output ("blocked: {0}" -f $_.Exception.Message)
    exit 1
}
