param(
    [string]$RootUrl = "http://127.0.0.1:8000",
    [int]$LoopDelaySec = 90,
    [int]$ReadyLoopDelaySec = 300,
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
$pausePath = Join-Path $projectRoot "tmp\auto_prepare.paused"
$breakerPath = Join-Path $projectRoot "tmp\auto_prepare_breaker.json"
New-Item -ItemType Directory -Force -Path (Split-Path $logPath) | Out-Null

function Write-Log($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $logPath -Value $line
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

$loopMutex = $null
try {
    $loopMutex = Acquire-LoopMutex
    Write-Log ("forever auto-prepare loop started pid={0}" -f $PID)
    $consecutiveFailures = 0

    while ($true) {
        if (Test-Path $pausePath) {
            Write-Log ("auto-prepare loop exiting because pause marker exists: {0}" -f $pausePath)
            exit 0
        }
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
        if ($prepareExitCode -eq 0) {
            $consecutiveFailures = 0
        } elseif ($prepareExitCode -eq 2) {
            Write-BreakerPause -Reason "simulation server session detected" -ConsecutiveFailures $consecutiveFailures
            exit 2
        } elseif ($prepareExitCode -in @(3, 4)) {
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
        } elseif ($consecutiveFailures -ge 3) {
            Write-Log ("prepare failed repeatedly; continuing with safe backoff consecutive_failures={0}" -f $consecutiveFailures)
            [Math]::Max($LoopDelaySec, $FailureBackoffSec)
        } else {
            [Math]::Max(5, $LoopDelaySec)
        }
        Write-Log ("sleeping before next prepare run seconds={0}" -f $sleepSec)
        Start-Sleep -Seconds $sleepSec
    }
} catch {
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
