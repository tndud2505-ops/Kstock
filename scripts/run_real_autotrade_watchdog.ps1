param(
    [int]$LoopDelaySec = 60
)

$ErrorActionPreference = "Continue"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$logPath = Join-Path $projectRoot ("tmp\run_real_autotrade_watchdog_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
$pausePath = Join-Path $projectRoot "tmp\auto_prepare.paused"
$debugPath = Join-Path $projectRoot "cache\debug\morning_autostart.jsonl"
$enableScript = Join-Path $projectRoot "scripts\enable_kiwoom_auto_login.ps1"
$startScript = Join-Path $projectRoot "scripts\conditional_real_autotrade_start.ps1"
$rootUrl = "http://127.0.0.1:8000"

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
        if ($null -ne $state -and [bool]$state.is_engine_active) {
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
        }

        try {
            & $startScript
            $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
            Write-Log ("safe-start exit_code={0}" -f $exitCode)
            Write-AutostartEvent "watchdog_safe_start_result" @{ exit_code = $exitCode }
            if ($exitCode -eq 0) {
                $state = Get-AutotradeState
                if ($null -ne $state -and [bool]$state.is_engine_active) {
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
