$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$root = "http://127.0.0.1:8000"
$startTimeoutSec = 1200
$pausePath = Join-Path $projectRoot "tmp\auto_prepare.paused"
$logPath = Join-Path $projectRoot ("tmp\conditional_real_autotrade_start_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
New-Item -ItemType Directory -Force -Path (Split-Path $logPath) | Out-Null

function Write-Log($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $logPath -Value $line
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

try {
    Write-Log "conditional real start begin"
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
    if ($stateBefore.live_trading_reason) {
        Write-Log ("state live reason={0}" -f $stateBefore.live_trading_reason)
    }
    if ($stateBefore.last_start_scan_refresh_status) {
        Write-Log ("last start scan refresh status={0} at={1} error={2}" -f $stateBefore.last_start_scan_refresh_status, $stateBefore.last_start_scan_refresh_attempt_at, $stateBefore.last_start_scan_refresh_error)
    }
    if (-not $stateBefore.start_available) {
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
    Write-Log "conditional real start done"
} catch {
    Write-Log ("conditional real start blocked: {0}" -f $_.Exception.Message)
    Write-Output ("blocked: {0}" -f $_.Exception.Message)
    exit 1
}
