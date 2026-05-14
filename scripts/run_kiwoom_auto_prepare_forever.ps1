param(
    [int]$LoopDelaySec = 90,
    [int]$ReadyLoopDelaySec = 300,
    [int]$SimulationBlockDelaySec = 900,
    [int]$FailureBackoffSec = 900,
    [int]$FailureCircuitBreakerThreshold = 0,
    [int]$PrepareMaxAttempts = 120,
    [int]$PrepareRetryDelaySec = 15
)

$ErrorActionPreference = "Continue"
$projectRoot = "C:\DeVelop\KIWOM"
$logPath = Join-Path $projectRoot ("tmp\run_kiwoom_auto_prepare_forever_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
$pausePath = Join-Path $projectRoot "tmp\auto_prepare.paused"
$breakerPath = Join-Path $projectRoot "tmp\auto_prepare_breaker.json"
New-Item -ItemType Directory -Force -Path (Split-Path $logPath) | Out-Null

function Write-Log($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $logPath -Value $line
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
        try {
            & (Join-Path $projectRoot "scripts\prepare_kiwoom_account_session.ps1") `
                -MaxAttempts $PrepareMaxAttempts `
                -RetryDelaySec $PrepareRetryDelaySec `
                -PersistCredentials
            $prepareExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
            Write-Log ("prepare run exit_code={0}" -f $prepareExitCode)
        } catch {
            Write-Log ("prepare run exception: {0}" -f $_.Exception.Message)
        }
        if ($prepareExitCode -eq 0) {
            $consecutiveFailures = 0
        } elseif ($prepareExitCode -eq 2) {
            Write-BreakerPause -Reason "simulation server session detected" -ConsecutiveFailures $consecutiveFailures
            exit 2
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
