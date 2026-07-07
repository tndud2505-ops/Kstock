$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$logPath = Join-Path $projectRoot ("tmp\start_kiwoom_auto_prepare_session_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
New-Item -ItemType Directory -Force -Path (Split-Path $logPath) | Out-Null

$sessionGuardScript = Join-Path $projectRoot "scripts\session_guard.ps1"
if (Test-Path -LiteralPath $sessionGuardScript) {
    . $sessionGuardScript
}

function Write-Log($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $logPath -Value $line
}

function Test-MarketWeekday([datetime]$Now) {
    return $Now.DayOfWeek -notin @([System.DayOfWeek]::Saturday, [System.DayOfWeek]::Sunday)
}

function Get-OpeningStepMarkerPath([datetime]$Now, [string]$StepId) {
    return Join-Path $projectRoot ("tmp\opening_schedule_state_{0}_{1}.marker" -f $Now.ToString("yyyy-MM-dd"), $StepId)
}

function Test-SameKstDate([object]$Timestamp, [datetime]$ReferenceNow) {
    if ($null -eq $Timestamp) {
        return $false
    }
    try {
        $parsed = [datetimeoffset]::Parse([string]$Timestamp)
        return $parsed.ToOffset([timespan]::FromHours(9)).Date -eq $ReferenceNow.Date
    } catch {
        return $false
    }
}

$pausePath = Join-Path $projectRoot "tmp\auto_prepare.paused"
$script:ApiRestartedForBootstrap = $false

if (Test-Path $pausePath) {
    Write-Log ("auto-prepare bootstrap skipped before API ensure because pause marker exists: {0}" -f $pausePath)
    exit 0
}

function Get-AutoPrepareLoopProcesses() {
    $loopScript = Join-Path $projectRoot "scripts\run_kiwoom_auto_prepare_forever.ps1"
    return @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
        $_.Name -eq "powershell.exe" -and $_.CommandLine -like ("*-File*{0}*" -f $loopScript)
    })
}

function Start-AutoPrepareLoop() {
    $loopScript = Join-Path $projectRoot "scripts\run_kiwoom_auto_prepare_forever.ps1"
    Start-Process -FilePath "powershell.exe" -ArgumentList @(
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-WindowStyle",
        "Hidden",
        "-File",
        $loopScript
    ) -WindowStyle Hidden | Out-Null
}

function Invoke-LateLongTermNextSessionCatchup() {
    $now = Get-Date
    if (-not (Test-MarketWeekday $now)) {
        return
    }

    # Allow a controlled late long-term next-session order catch-up until 09:30
    # when the bootstrap starts after the normal 09:01 owner-loop window.
    $catchupStart = $now.Date.AddHours(9).AddMinutes(10)
    $catchupEnd = $now.Date.AddHours(9).AddMinutes(30)
    if ($now -lt $catchupStart -or $now -gt $catchupEnd) {
        return
    }

    $stepId = "longterm_next_session_orders_0901"
    $markerPath = Get-OpeningStepMarkerPath -Now $now -StepId $stepId
    if (Test-Path -LiteralPath $markerPath) {
        return
    }

    $ordersScript = Join-Path $projectRoot "scripts\run_longterm_next_session_orders.ps1"
    if (-not (Test-Path -LiteralPath $ordersScript)) {
        Write-Log ("late long-term next-session order catch-up skipped missing_script={0}" -f $ordersScript)
        return
    }

    try {
        $response = Invoke-RestMethod -UseBasicParsing -Uri "http://127.0.0.1:8000/api/longterm/state" -TimeoutSec 30
        $state = if ($response.data) { $response.data } else { $response }
    } catch {
        Write-Log ("late long-term next-session order catch-up state probe failed: {0}" -f $_.Exception.Message)
        return
    }

    $alreadyExecutedToday = $false
    if ($state.last_execution_result) {
        $alreadyExecutedToday = Test-SameKstDate -Timestamp $state.last_execution_result.generated_at -ReferenceNow $now
    }
    if ($alreadyExecutedToday) {
        Set-Content -LiteralPath $markerPath -Encoding UTF8 -Value (
            "{0} {1} already_executed" -f $now.ToString("yyyy-MM-dd HH:mm:ss"), $stepId
        )
        Write-Log "late long-term next-session order catch-up skipped because today's execution already exists"
        return
    }

    $readinessReady = $false
    if ($state.readiness) {
        $readinessReady = [bool](($state.readiness).ready)
    }
    $ready = [bool]$state.is_active -and
        ([string]$state.engine_state -eq "READY_FOR_NEXT_SESSION") -and
        [bool]$state.order_enabled -and
        [bool]$state.autotrade_eligible -and
        [bool]$state.live_trading_approved -and
        $readinessReady
    if (-not $ready) {
        Write-Log ("late long-term next-session order catch-up skipped state engine={0} active={1} order_enabled={2} ready={3}" -f $state.engine_state, $state.is_active, $state.order_enabled, $readinessReady)
        return
    }

    Write-Log "late long-term next-session order catch-up dispatching missed 09:01 window"
    try {
        & $ordersScript
        $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
        Write-Log ("late long-term next-session order catch-up exit={0}" -f $exitCode)
        if ($exitCode -eq 0) {
            Set-Content -LiteralPath $markerPath -Encoding UTF8 -Value (
                "{0} {1} late_catchup" -f $now.ToString("yyyy-MM-dd HH:mm:ss"), $stepId
            )
        }
    } catch {
        Write-Log ("late long-term next-session order catch-up failed: {0}" -f $_.Exception.Message)
    }
}

function Test-ForceSessionRestartMarker([string]$MarkerPath) {
    try {
        $raw = Get-Content -LiteralPath $MarkerPath -Raw -ErrorAction Stop
        if ([string]::IsNullOrWhiteSpace($raw)) {
            return $false
        }
        try {
            $payload = $raw | ConvertFrom-Json
            if ($payload.force_session_restart -or $payload.force -or $payload.forced) {
                return $true
            }
        } catch {
        }
        if ($raw.Trim() -match '^(?i:force|force_session_restart\s*=\s*true|force\s*=\s*true)$') {
            return $true
        }
    } catch {
    }
    return $false
}

function Restart-ApiServerIfRequested() {
    $markerPath = Join-Path $projectRoot "tmp\restart_api_server.request"
    if (-not (Test-Path $markerPath)) {
        return
    }

    $forceSessionRestart = Test-ForceSessionRestartMarker $markerPath
    if (Get-Command Test-KiwomSessionRestartAllowed -ErrorAction SilentlyContinue) {
        $restartDecision = Test-KiwomSessionRestartAllowed -Reason "elevated_restart_marker" -Force:$forceSessionRestart
        if (-not [bool]$restartDecision.allowed) {
            Remove-Item -LiteralPath $markerPath -Force -ErrorAction SilentlyContinue
            Write-Log ("restart marker blocked to preserve Kiwoom session reasons={0}" -f (@($restartDecision.state.protect_reasons) -join "; "))
            return
        }
    }

    Remove-Item -LiteralPath $markerPath -Force -ErrorAction SilentlyContinue
    $script:ApiRestartedForBootstrap = $true
    Write-Log "restart marker detected; stopping API server before ensure"

    $stopped = @()
    try {
        $listeners = @(Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique)
        foreach ($listenerPid in $listeners) {
            try {
                Stop-Process -Id $listenerPid -Force -ErrorAction Stop
                $stopped += $listenerPid
            } catch {
                Write-Log ("api listener stop failed pid={0} error={1}" -f $listenerPid, $_.Exception.Message)
            }
        }
    } catch {
        Write-Log ("api listener probe failed: {0}" -f $_.Exception.Message)
    }

    try {
        $existing = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
            $_.Name -like "python*.exe" -and $_.CommandLine -like "*api_server.py*"
        }
        foreach ($proc in $existing) {
            if ($stopped -contains $proc.ProcessId) {
                continue
            }
            try {
                Stop-Process -Id $proc.ProcessId -Force -ErrorAction Stop
                $stopped += $proc.ProcessId
            } catch {
                Write-Log ("api process stop failed pid={0} error={1}" -f $proc.ProcessId, $_.Exception.Message)
            }
        }
    } catch {
        Write-Log ("api process probe failed: {0}" -f $_.Exception.Message)
    }

    Write-Log ("api restart stop phase done pids={0}" -f ($stopped -join ","))
    Start-Sleep -Seconds 2
}

Write-Log ("bootstrap start pid={0}" -f $PID)
Restart-ApiServerIfRequested
& (Join-Path $projectRoot "scripts\ensure_api_server.ps1")

try {
    & (Join-Path $projectRoot "scripts\ensure_longterm_engine.ps1")
    $longtermEnsureExit = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    Write-Log ("longterm engine ensure exit={0}" -f $longtermEnsureExit)
} catch {
    Write-Log ("longterm engine ensure failed: {0}" -f $_.Exception.Message)
}
Invoke-LateLongTermNextSessionCatchup

if ($script:ApiRestartedForBootstrap) {
    Write-Log "api server was restarted; running immediate account prepare"
    try {
        & (Join-Path $projectRoot "scripts\prepare_kiwoom_account_session.ps1") -MaxAttempts 3 -RetryDelaySec 5 -PersistCredentials
        $prepareExit = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
        Write-Log ("immediate account prepare exit={0}" -f $prepareExit)
    } catch {
        Write-Log ("immediate account prepare failed: {0}" -f $_.Exception.Message)
    }
}

if (Test-Path $pausePath) {
    Write-Log ("auto-prepare loop start skipped by pause marker: {0}" -f $pausePath)
    exit 0
}

$existingLoops = @(Get-AutoPrepareLoopProcesses)
if ($existingLoops.Count -eq 0) {
    Write-Log "no existing auto-prepare loop found; starting one"
    Start-AutoPrepareLoop
    Start-Sleep -Seconds 2
    $existingLoops = @(Get-AutoPrepareLoopProcesses)
} else {
    Write-Log ("auto-prepare loop already running pids={0}" -f (($existingLoops | ForEach-Object { $_.ProcessId }) -join ","))
}

Write-Log ("bootstrap done active_loop_pids={0}" -f (($existingLoops | ForEach-Object { $_.ProcessId }) -join ","))
