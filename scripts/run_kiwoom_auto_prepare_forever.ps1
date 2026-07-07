param(
    [string]$RootUrl = "http://127.0.0.1:8000",
    [int]$LoopDelaySec = 90,
    [int]$ReadyLoopDelaySec = 300,
    [int]$ConnectedWarmupBackoffSec = 120,
    [int]$SimulationBlockDelaySec = 900,
    [int]$FailureBackoffSec = 900,
    [int]$GatewayDisconnectedBackoffSec = 1800,
    [int]$QueryLimitBackoffSec = 3600,
    [int]$FailureCircuitBreakerThreshold = 0,
    [int]$PrepareMaxAttempts = 120,
    [int]$PrepareRetryDelaySec = 15
)

$ErrorActionPreference = "Continue"
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$logPath = Join-Path $projectRoot ("tmp\run_kiwoom_auto_prepare_forever_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
$heartbeatPath = Join-Path $projectRoot "tmp\auto_prepare_heartbeat.json"
$pausePath = Join-Path $projectRoot "tmp\auto_prepare.paused"
$breakerPath = Join-Path $projectRoot "tmp\auto_prepare_breaker.json"
$scheduledPrepareScript = Join-Path $projectRoot "scripts\scheduled_pre_market_prepare.ps1"
$readinessScript = Join-Path $projectRoot "scripts\pre_market_readiness_check.ps1"
$watchdogScript = Join-Path $projectRoot "scripts\run_real_autotrade_watchdog.ps1"
$morningDiagnoseScript = Join-Path $projectRoot "scripts\morning_autostart_diagnose.ps1"
$preLiveVerificationScript = Join-Path $projectRoot "scripts\run_pre_live_full_verification.ps1"
$liveSyncScript = Join-Path $projectRoot "scripts\run_autotrade_live_sync_keepalive.ps1"
$longtermEnsureScript = Join-Path $projectRoot "scripts\ensure_longterm_engine.ps1"
$longtermOpenOrdersScript = Join-Path $projectRoot "scripts\run_longterm_next_session_orders.ps1"
$longtermCloseRefreshScript = Join-Path $projectRoot "scripts\run_longterm_close_refresh.ps1"
$longtermIssueWeeklySyncScript = Join-Path $projectRoot "scripts\run_longterm_issue_weekly_sync.ps1"
New-Item -ItemType Directory -Force -Path (Split-Path $logPath) | Out-Null

# Weekday opening chain owned by this loop:
# 08:40 premarket prepare
# 09:05 opening full scan
# 09:08 live sync keepalive
# 09:12 readiness check
# 09:15 real autostart watchdog
# 09:18 post-watchdog diagnose snapshot
# 09:19 pre-live full verification bundle
# 08:55 long-term engine ensure
# 09:01 long-term next-session orders
# 18:05 long-term close refresh
# 18:10 long-term weekly issue sync

function Write-Log($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $logPath -Value $line
}

function Write-Heartbeat([string]$Phase, [int]$RemainingSeconds = 0) {
    $payload = @{
        pid = $PID
        phase = $Phase
        remaining_seconds = $RemainingSeconds
        updated_at = (Get-Date).ToString("s")
    }
    $payload | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath $heartbeatPath -Encoding UTF8
}

function Wait-WithHeartbeat([int]$Seconds) {
    $remaining = [Math]::Max(0, [int]$Seconds)
    while ($remaining -gt 0) {
        Write-Heartbeat -Phase "sleep" -RemainingSeconds $remaining
        Write-Log ("heartbeat phase=sleep remaining_seconds={0}" -f $remaining)
        $chunk = [Math]::Min(60, $remaining)
        Start-Sleep -Seconds $chunk
        $remaining -= $chunk
    }
}

function Get-Json($url) {
    return Invoke-RestMethod -UseBasicParsing -Uri $url -TimeoutSec 15
}

function Test-LiveReadyPayload($data) {
    if ($null -eq $data) {
        return $false
    }
    return (
        ([bool]$data.connected) -and
        ([string]$data.server_mode -eq "real") -and
        ([string]$data.auth_status -eq "ready") -and
        ([bool]$data.financial_snapshot_ready) -and
        (-not [string]::IsNullOrWhiteSpace([string]$data.resolved_account_no))
    )
}

function Write-BreakerPause([string]$Reason, [int]$ConsecutiveFailures) {
    $payload = @{
        paused_at = (Get-Date).ToString("s")
        reason = $Reason
        consecutive_failures = $ConsecutiveFailures
        source = "run_kiwoom_auto_prepare_forever.ps1"
    }
    $payload | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $breakerPath -Encoding UTF8
    "auto prepare paused: $Reason" | Set-Content -LiteralPath $pausePath -Encoding UTF8
    Write-Log ("circuit breaker opened reason={0} consecutive_failures={1}" -f $Reason, $ConsecutiveFailures)
}

function Acquire-LoopMutex() {
    $createdNew = $false
    $mutex = New-Object System.Threading.Mutex($true, "Global\KIWOM_AUTO_PREPARE_LOOP", [ref]$createdNew)
    if (-not $createdNew) {
        try {
            if (-not $mutex.WaitOne(0)) {
                throw "Another auto-prepare loop is already running."
            }
        } catch {
            $mutex.Dispose()
            throw
        }
    }
    return $mutex
}

function Test-MarketWeekday([datetime]$Now) {
    return $Now.DayOfWeek -notin @([System.DayOfWeek]::Saturday, [System.DayOfWeek]::Sunday)
}

function Get-OpeningStepMarkerPath([datetime]$Now, [string]$StepId) {
    return Join-Path $projectRoot ("tmp\opening_schedule_state_{0}_{1}.marker" -f $Now.ToString("yyyy-MM-dd"), $StepId)
}

function Test-OpeningStepDone([datetime]$Now, [string]$StepId) {
    return Test-Path -LiteralPath (Get-OpeningStepMarkerPath -Now $Now -StepId $StepId)
}

function Set-OpeningStepDone([datetime]$Now, [string]$StepId, [string]$Outcome) {
    $markerPath = Get-OpeningStepMarkerPath -Now $Now -StepId $StepId
    Set-Content -LiteralPath $markerPath -Encoding UTF8 -Value (
        "{0} {1} {2}" -f $Now.ToString("yyyy-MM-dd HH:mm:ss"), $StepId, $Outcome
    )
}

function Convert-ArgumentMapToPowerShellArgs([hashtable]$ArgumentMap) {
    $serialized = @()
    if ($null -eq $ArgumentMap) {
        return $serialized
    }
    foreach ($entry in $ArgumentMap.GetEnumerator()) {
        $name = [string]$entry.Key
        if ([string]::IsNullOrWhiteSpace($name)) {
            continue
        }
        $value = $entry.Value
        if ($value -is [bool]) {
            if ([bool]$value) {
                $serialized += "-$name"
            }
            continue
        }
        $serialized += "-$name"
        if ($null -ne $value) {
            $serialized += [string]$value
        }
    }
    return $serialized
}

function Invoke-RepoPowerShellStep(
    [string]$StepId,
    [string]$ScriptPath,
    [hashtable]$ArgumentMap = @{},
    [int[]]$AcceptedExitCodes = @(0),
    [switch]$Background
) {
    if (-not (Test-Path -LiteralPath $ScriptPath)) {
        Write-Log ("opening chain missing step={0} script={1}" -f $StepId, $ScriptPath)
        return @{
            ok = $false
            outcome = "missing"
        }
    }

    if ($Background) {
        try {
            $fullArgs = @(
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-WindowStyle",
                "Hidden",
                "-File",
                $ScriptPath
            ) + (Convert-ArgumentMapToPowerShellArgs -ArgumentMap $ArgumentMap)
            Start-Process -FilePath "powershell.exe" -ArgumentList $fullArgs -WindowStyle Hidden | Out-Null
            Write-Log ("opening chain started background step={0} script={1}" -f $StepId, $ScriptPath)
            return @{
                ok = $true
                outcome = "started"
            }
        } catch {
            Write-Log ("opening chain background start failed step={0} error={1}" -f $StepId, $_.Exception.Message)
            return @{
                ok = $false
                outcome = "start_failed"
            }
        }
    }

    try {
        if ($ArgumentMap.Count -gt 0) {
            & $ScriptPath @ArgumentMap
        } else {
            & $ScriptPath
        }
        $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
        Write-Log ("opening chain step={0} exit_code={1}" -f $StepId, $exitCode)
        $accepted = @($AcceptedExitCodes)
        if ($accepted.Count -eq 0) {
            $accepted = @(0)
        }
        return @{
            ok = ($accepted -contains $exitCode)
            outcome = $(if ($accepted -contains $exitCode) { "ok" } else { "failed" })
        }
    } catch {
        Write-Log ("opening chain step failed step={0} error={1}" -f $StepId, $_.Exception.Message)
        return @{
            ok = $false
            outcome = "failed"
        }
    }
}

function Invoke-OpeningStepIfDue(
    [datetime]$Now,
    [string]$StepId,
    [datetime]$Earliest,
    [datetime]$Latest,
    [string]$ScriptPath,
    [hashtable]$ArgumentMap = @{},
    [int[]]$AcceptedExitCodes = @(0),
    [switch]$Background,
    [switch]$MarkFailureDone
) {
    if (-not (Test-MarketWeekday $Now)) {
        return
    }
    if ($Now -lt $Earliest -or $Now -gt $Latest) {
        return
    }
    if (Test-OpeningStepDone -Now $Now -StepId $StepId) {
        return
    }

    $stepResult = Invoke-RepoPowerShellStep -StepId $StepId -ScriptPath $ScriptPath -ArgumentMap $ArgumentMap -AcceptedExitCodes $AcceptedExitCodes -Background:$Background
    if ($stepResult.ok) {
        Set-OpeningStepDone -Now $Now -StepId $StepId -Outcome ([string]$stepResult.outcome)
        return
    }
    if ($MarkFailureDone -and (-not $Background)) {
        Set-OpeningStepDone -Now $Now -StepId $StepId -Outcome "failed"
    }
}

function Invoke-OpeningWorkflow([datetime]$Now) {
    $today = $Now.Date

    Invoke-OpeningStepIfDue `
        -Now $Now `
        -StepId "premarket_prepare_0840" `
        -Earliest ($today.AddHours(8).AddMinutes(40)) `
        -Latest ($today.AddHours(9).AddMinutes(10)) `
        -ScriptPath $scheduledPrepareScript `
        -ArgumentMap @{ ScanLimit = -1 }

    Invoke-OpeningStepIfDue `
        -Now $Now `
        -StepId "opening_full_scan_0905" `
        -Earliest ($today.AddHours(9).AddMinutes(5)) `
        -Latest ($today.AddHours(9).AddMinutes(20)) `
        -ScriptPath $scheduledPrepareScript `
        -ArgumentMap @{ ScanLimit = 0 }

    Invoke-OpeningStepIfDue `
        -Now $Now `
        -StepId "live_sync_keepalive_0908" `
        -Earliest ($today.AddHours(9).AddMinutes(8)) `
        -Latest ($today.AddHours(9).AddMinutes(15).AddSeconds(30)) `
        -ScriptPath $liveSyncScript `
        -ArgumentMap @{ RootUrl = $RootUrl; Until = $today.AddHours(9).AddMinutes(16).ToString("s"); IntervalSec = 120 } `
        -Background

    Invoke-OpeningStepIfDue `
        -Now $Now `
        -StepId "readiness_check_0912" `
        -Earliest ($today.AddHours(9).AddMinutes(12)) `
        -Latest ($today.AddHours(9).AddMinutes(25)) `
        -ScriptPath $readinessScript `
        -MarkFailureDone

    Invoke-OpeningStepIfDue `
        -Now $Now `
        -StepId "real_autostart_watchdog_0915" `
        -Earliest ($today.AddHours(9).AddMinutes(15)) `
        -Latest ($today.AddHours(9).AddMinutes(45)) `
        -ScriptPath $watchdogScript `
        -ArgumentMap @{ RootUrl = $RootUrl; LoopDelaySec = 60 } `
        -Background

    Invoke-OpeningStepIfDue `
        -Now $Now `
        -StepId "morning_autostart_diagnose_0918" `
        -Earliest ($today.AddHours(9).AddMinutes(18)) `
        -Latest ($today.AddHours(9).AddMinutes(35)) `
        -ScriptPath $morningDiagnoseScript `
        -ArgumentMap @{ RootUrl = $RootUrl }

    Invoke-OpeningStepIfDue `
        -Now $Now `
        -StepId "pre_live_full_verification_0919" `
        -Earliest ($today.AddHours(9).AddMinutes(19)) `
        -Latest ($today.AddHours(9).AddMinutes(40)) `
        -ScriptPath $preLiveVerificationScript `
        -AcceptedExitCodes @(0, 2)

    Invoke-OpeningStepIfDue `
        -Now $Now `
        -StepId "longterm_engine_ensure_0855" `
        -Earliest ($today.AddHours(8).AddMinutes(55)) `
        -Latest ($today.AddHours(9).AddMinutes(5)) `
        -ScriptPath $longtermEnsureScript `
        -AcceptedExitCodes @(0)

    Invoke-OpeningStepIfDue `
        -Now $Now `
        -StepId "longterm_next_session_orders_0901" `
        -Earliest ($today.AddHours(9).AddMinutes(1)) `
        -Latest ($today.AddHours(9).AddMinutes(10)) `
        -ScriptPath $longtermOpenOrdersScript `
        -AcceptedExitCodes @(0)

    Invoke-OpeningStepIfDue `
        -Now $Now `
        -StepId "longterm_close_refresh_1805" `
        -Earliest ($today.AddHours(18).AddMinutes(5)) `
        -Latest ($today.AddHours(18).AddMinutes(35)) `
        -ScriptPath $longtermCloseRefreshScript

    Invoke-OpeningStepIfDue `
        -Now $Now `
        -StepId "longterm_issue_weekly_sync_1810" `
        -Earliest ($today.AddHours(18).AddMinutes(10)) `
        -Latest ($today.AddHours(18).AddMinutes(40)) `
        -ScriptPath $longtermIssueWeeklySyncScript
}

function Get-OpeningWindowLoopDelay([datetime]$Now, [int]$DefaultDelaySec) {
    if (
        (Test-MarketWeekday $Now) -and
        ($Now -ge $Now.Date.AddHours(8).AddMinutes(35)) -and
        ($Now -le $Now.Date.AddHours(9).AddMinutes(20))
    ) {
        return [Math]::Min($DefaultDelaySec, 60)
    }
    if (
        (Test-MarketWeekday $Now) -and
        ($Now -ge $Now.Date.AddHours(18)) -and
        ($Now -le $Now.Date.AddHours(18).AddMinutes(15))
    ) {
        return [Math]::Min($DefaultDelaySec, 60)
    }
    return $DefaultDelaySec
}

$loopMutex = $null
try {
    $loopMutex = Acquire-LoopMutex
    Write-Log ("forever auto-prepare loop started pid={0}" -f $PID)
    Write-Heartbeat -Phase "started"
    $consecutiveFailures = 0

    while ($true) {
        if (Test-Path $pausePath) {
            Write-Heartbeat -Phase "pause_exit"
            Write-Log ("auto-prepare loop exiting because pause marker exists: {0}" -f $pausePath)
            exit 0
        }
        Write-Heartbeat -Phase "cycle_begin"
        $prepareExitCode = 1
        $skipPrepare = $false
        try {
            try {
                $auth = (Get-Json "$RootUrl/api/account/auth-status").data
                if (Test-LiveReadyPayload $auth) {
                    Write-Log ("prepare skipped because account already ready account={0}" -f $auth.resolved_account_no)
                    $prepareExitCode = 0
                    $skipPrepare = $true
                }
            } catch {
                Write-Log ("auth status probe before prepare failed: {0}" -f $_.Exception.Message)
            }

            if (-not $skipPrepare) {
                & (Join-Path $projectRoot "scripts\prepare_kiwoom_account_session.ps1") `
                    -RootUrl $RootUrl `
                    -MaxAttempts $PrepareMaxAttempts `
                    -RetryDelaySec $PrepareRetryDelaySec `
                    -PersistCredentials
                $prepareExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
                Write-Log ("prepare run exit_code={0}" -f $prepareExitCode)
            }
        } catch {
            Write-Log ("prepare run exception: {0}" -f $_.Exception.Message)
        }

        try {
            Invoke-OpeningWorkflow -Now (Get-Date)
        } catch {
            Write-Log ("opening workflow dispatch failed: {0}" -f $_.Exception.Message)
        }

        if ($prepareExitCode -eq 0) {
            $consecutiveFailures = 0
        } elseif ($prepareExitCode -eq 2) {
            Write-BreakerPause -Reason "simulation server session detected" -ConsecutiveFailures $consecutiveFailures
            exit 2
        } elseif ($prepareExitCode -in @(3, 4, 5)) {
            $consecutiveFailures = 0
        } else {
            $consecutiveFailures += 1
            if (($FailureCircuitBreakerThreshold -gt 0) -and ($consecutiveFailures -ge $FailureCircuitBreakerThreshold)) {
                Write-BreakerPause -Reason "prepare failed repeatedly" -ConsecutiveFailures $consecutiveFailures
                exit 1
            }
        }
        $sleepSec = if ($prepareExitCode -eq 0) {
            [Math]::Max(30, $ReadyLoopDelaySec)
        } elseif ($prepareExitCode -eq 2) {
            Write-Log "simulation server detected; backing off before retry to avoid repeated Kiwoom requests"
            [Math]::Max(300, $SimulationBlockDelaySec)
        } elseif ($prepareExitCode -eq 4) {
            Write-Log "query-limit style failure detected; backing off hard before the next prepare attempt"
            [Math]::Max($FailureBackoffSec, $QueryLimitBackoffSec)
        } elseif ($prepareExitCode -eq 3) {
            Write-Log "gateway disconnected failure detected; backing off before the next prepare attempt"
            [Math]::Max($LoopDelaySec, $GatewayDisconnectedBackoffSec)
        } elseif ($prepareExitCode -eq 5) {
            Write-Log "connected-but-not-ready or gateway queue saturation detected; backing off before the next prepare refresh attempt"
            [Math]::Max($LoopDelaySec, $ConnectedWarmupBackoffSec)
        } elseif ($consecutiveFailures -ge 3) {
            Write-Log ("prepare failed repeatedly; continuing with safe backoff consecutive_failures={0}" -f $consecutiveFailures)
            [Math]::Max($LoopDelaySec, $FailureBackoffSec)
        } else {
            [Math]::Max(5, $LoopDelaySec)
        }
        $sleepSec = Get-OpeningWindowLoopDelay -Now (Get-Date) -DefaultDelaySec $sleepSec
        Write-Log ("sleeping before next prepare run seconds={0}" -f $sleepSec)
        Wait-WithHeartbeat -Seconds $sleepSec
    }
} catch {
    Write-Heartbeat -Phase "skipped"
    Write-Log ("forever auto-prepare loop skipped: {0}" -f $_.Exception.Message)
    exit 0
} finally {
    if ($loopMutex -ne $null) {
        try {
            $loopMutex.ReleaseMutex() | Out-Null
        } catch {
        }
        $loopMutex.Dispose()
    }
}
