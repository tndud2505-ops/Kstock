param(
    [int]$LoopDelaySec = 60,
    [string]$RootUrl = "http://127.0.0.1:8000",
    [string]$EnableScriptPath = "",
    [string]$StartScriptPath = ""
)

$ErrorActionPreference = "Continue"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$logPath = if (-not [string]::IsNullOrWhiteSpace([string]$env:KIWOM_REAL_AUTOSTART_WATCHDOG_LOG_PATH)) {
    [string]$env:KIWOM_REAL_AUTOSTART_WATCHDOG_LOG_PATH
} else {
    Join-Path $projectRoot ("tmp\run_real_autotrade_watchdog_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
}
$pausePath = Join-Path $projectRoot "tmp\auto_prepare.paused"
$debugPath = if (-not [string]::IsNullOrWhiteSpace([string]$env:KIWOM_AUTOSTART_DEBUG_PATH)) {
    [string]$env:KIWOM_AUTOSTART_DEBUG_PATH
} else {
    Join-Path $projectRoot "cache\debug\morning_autostart.jsonl"
}
$rootUrl = $RootUrl.TrimEnd("/")
$enableScript = if (-not [string]::IsNullOrWhiteSpace($EnableScriptPath)) {
    $EnableScriptPath
} elseif (-not [string]::IsNullOrWhiteSpace([string]$env:KIWOM_TEST_ENABLE_SCRIPT)) {
    [string]$env:KIWOM_TEST_ENABLE_SCRIPT
} else {
    Join-Path $projectRoot "scripts\enable_kiwoom_auto_login.ps1"
}
$startScript = if (-not [string]::IsNullOrWhiteSpace($StartScriptPath)) {
    $StartScriptPath
} elseif (-not [string]::IsNullOrWhiteSpace([string]$env:KIWOM_TEST_START_SCRIPT)) {
    [string]$env:KIWOM_TEST_START_SCRIPT
} else {
    Join-Path $projectRoot "scripts\conditional_real_autotrade_start.ps1"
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
            source = "run_real_autotrade_watchdog"
            event = $event
            details = $details
        }
        Add-Content -LiteralPath $debugPath -Value ($payload | ConvertTo-Json -Depth 12 -Compress) -Encoding UTF8
    } catch {
    }
}

function Acquire-WatchdogMutex() {
    $createdNew = $false
    $mutex = New-Object System.Threading.Mutex($true, "Global\KIWOM_REAL_AUTOSTART_WATCHDOG", [ref]$createdNew)
    if (-not $createdNew) {
        try {
            if (-not $mutex.WaitOne(0)) {
                throw "Another real autostart watchdog is already running."
            }
        } catch {
            $mutex.Dispose()
            throw
        }
    }
    return $mutex
}

function Get-AutotradeState() {
    try {
        $response = Invoke-RestMethod -UseBasicParsing -Uri "$rootUrl/api/autotrade/state" -TimeoutSec 20
        return $response.data
    } catch {
        Write-Log ("state probe failed: {0}" -f $_.Exception.Message)
        Write-AutostartEvent "watchdog_state_probe_failed" @{ error = $_.Exception.Message }
        return $null
    }
}

function Request-AutotradeStopForRecovery($state) {
    if ($null -eq $state) {
        return $false
    }
    try {
        $response = Invoke-RestMethod -UseBasicParsing -Method Post -Uri "$rootUrl/api/autotrade/stop" -ContentType "application/json" -Body (@{
            source = "run_real_autotrade_watchdog"
            reason = "watchdog_stalled_cycle_recovery"
        } | ConvertTo-Json -Compress) -TimeoutSec 30
        $data = if ($null -ne $response -and $null -ne $response.data) { $response.data } else { $response }
        Write-Log ("watchdog stop-for-recovery requested engine_state={0} cycle_stalled={1}" -f $state.engine_state, $state.cycle_stalled)
        Write-AutostartEvent "watchdog_stop_for_recovery_requested" @{
            engine_state = $state.engine_state
            cycle_stalled = $state.cycle_stalled
            cycle_stalled_reason = $state.cycle_stalled_reason
            response = $data
        }
        return $true
    } catch {
        Write-Log ("watchdog stop-for-recovery failed: {0}" -f $_.Exception.Message)
        Write-AutostartEvent "watchdog_stop_for_recovery_failed" @{
            engine_state = $state.engine_state
            cycle_stalled = $state.cycle_stalled
            cycle_stalled_reason = $state.cycle_stalled_reason
            error = $_.Exception.Message
        }
        return $false
    }
}

function Test-WatchdogShouldForceStop($state) {
    if ($null -eq $state) {
        return $false
    }
    if (-not [bool]$state.cycle_stalled) {
        return $false
    }
    if (-not [bool]$state.stop_available) {
        return $false
    }
    if ([int]($state.pending_orders_count | ForEach-Object { $_ }) -gt 0) {
        return $false
    }
    if ([int]($state.working_live_orders_count | ForEach-Object { $_ }) -gt 0) {
        return $false
    }
    if ([int]($state.live_open_orders_count | ForEach-Object { $_ }) -gt 0) {
        return $false
    }
    return $true
}

function Test-WatchdogEngineNeedsRecovery($state) {
    if ($null -eq $state) {
        return $false
    }
    if (-not [bool]$state.is_engine_active) {
        return $false
    }
    $engineState = [string]$state.engine_state
    $buyWindowOpen = [bool]$state.buy_window_open
    $liveTradingAvailable = [bool]$state.live_trading_available
    if ($buyWindowOpen -and $engineState -eq "PAUSED") {
        return $true
    }
    if ($buyWindowOpen -and (-not $liveTradingAvailable)) {
        return $true
    }
    return $false
}

function Test-WatchdogEngineSatisfied($state) {
    if ($null -eq $state) {
        return $false
    }
    if (-not [bool]$state.is_engine_active) {
        return $false
    }
    return -not (Test-WatchdogEngineNeedsRecovery $state)
}

$watchdogMutex = $null
try {
    $watchdogMutex = Acquire-WatchdogMutex
    Write-Log ("real autostart watchdog started pid={0}" -f $PID)
    Write-AutostartEvent "watchdog_started" @{ pid = $PID; loop_delay_sec = $LoopDelaySec }

    if (Test-Path -LiteralPath $pausePath) {
        Write-Log ("watchdog exiting because pause marker exists: {0}" -f $pausePath)
        Write-AutostartEvent "watchdog_blocked_pause_marker" @{ pause_path = $pausePath }
        exit 0
    }

    try {
        & $enableScript -StartNow | Out-Null
        Write-Log "auto-prepare enable/start requested"
    } catch {
        Write-Log ("auto-prepare enable failed: {0}" -f $_.Exception.Message)
    }

    while ($true) {
        if (Test-Path -LiteralPath $pausePath) {
            Write-Log ("watchdog exiting because pause marker exists: {0}" -f $pausePath)
            Write-AutostartEvent "watchdog_blocked_pause_marker" @{ pause_path = $pausePath }
            exit 0
        }

        $state = Get-AutotradeState
        if (Test-WatchdogEngineSatisfied $state) {
            Write-Log ("watchdog done engine_state={0} mode={1}" -f $state.engine_state, $state.mode)
            Write-AutostartEvent "watchdog_engine_already_active" @{
                engine_state = $state.engine_state
                mode = $state.mode
            }
            exit 0
        }
        if ($null -ne $state) {
            Write-AutostartEvent "watchdog_state_snapshot" @{
                engine_state = $state.engine_state
                mode = $state.mode
                cycle_started_at = $state.cycle_started_at
                cycle_stalled = $state.cycle_stalled
                cycle_stalled_reason = $state.cycle_stalled_reason
                cycle_stalled_for_seconds = $state.cycle_stalled_for_seconds
                start_available = $state.start_available
                start_reason = $state.start_reason
                buy_window_open = $state.buy_window_open
                buy_gate_reason = $state.buy_gate_reason
                live_trading_available = $state.live_trading_available
                live_trading_reason = $state.live_trading_reason
                last_live_sync_status = $state.last_live_sync_status
                last_live_sync_at = $state.last_live_sync_at
                last_live_sync_error = $state.last_live_sync_error
                snapshot_scanned_at = $state.snapshot_scanned_at
                snapshot_age_minutes = $state.snapshot_age_minutes
            }
            if (Test-WatchdogEngineNeedsRecovery $state) {
                Write-Log ("watchdog active engine needs recovery engine_state={0} buy_window_open={1} live_available={2} reason={3}" -f $state.engine_state, $state.buy_window_open, $state.live_trading_available, $state.live_trading_reason)
                Write-AutostartEvent "watchdog_engine_needs_recovery" @{
                    engine_state = $state.engine_state
                    mode = $state.mode
                    buy_window_open = $state.buy_window_open
                    live_trading_available = $state.live_trading_available
                    live_trading_reason = $state.live_trading_reason
                    start_available = $state.start_available
                    start_reason = $state.start_reason
                    cycle_stalled = $state.cycle_stalled
                    cycle_stalled_reason = $state.cycle_stalled_reason
                }
            }
        }

        if (Test-WatchdogShouldForceStop $state) {
            Write-Log ("watchdog forcing stop before restart engine_state={0} stalled_for={1}s reason={2}" -f $state.engine_state, $state.cycle_stalled_for_seconds, $state.cycle_stalled_reason)
            Write-AutostartEvent "watchdog_force_stop_for_stalled_cycle" @{
                engine_state = $state.engine_state
                cycle_started_at = $state.cycle_started_at
                cycle_stalled_for_seconds = $state.cycle_stalled_for_seconds
                cycle_stalled_reason = $state.cycle_stalled_reason
            }
            if (Request-AutotradeStopForRecovery $state) {
                Start-Sleep -Seconds 5
                $state = Get-AutotradeState
            }
        }

        try {
            & $startScript
            $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
            Write-Log ("safe-start exit_code={0}" -f $exitCode)
            Write-AutostartEvent "watchdog_safe_start_result" @{ exit_code = $exitCode }
            if ($exitCode -eq 0) {
                $state = Get-AutotradeState
                if (Test-WatchdogEngineSatisfied $state) {
                    Write-Log ("watchdog confirmed engine_state={0} mode={1}" -f $state.engine_state, $state.mode)
                    Write-AutostartEvent "watchdog_engine_started" @{
                        engine_state = $state.engine_state
                        mode = $state.mode
                    }
                    exit 0
                }
            }
        } catch {
            Write-Log ("safe-start exception: {0}" -f $_.Exception.Message)
            Write-AutostartEvent "watchdog_safe_start_exception" @{ error = $_.Exception.Message }
        }

        Start-Sleep -Seconds ([Math]::Max(15, $LoopDelaySec))
    }
} catch {
    Write-Log ("watchdog skipped: {0}" -f $_.Exception.Message)
    Write-AutostartEvent "watchdog_skipped" @{ error = $_.Exception.Message }
    exit 0
} finally {
    if ($watchdogMutex -ne $null) {
        try {
            $watchdogMutex.ReleaseMutex() | Out-Null
        } catch {
        }
        $watchdogMutex.Dispose()
    }
}
