param(
    [datetime]$ScanAt = [datetime]"2026-06-04T08:30:00",
    [datetime]$ReadinessAt = [datetime]"2026-06-04T09:05:00",
    [int]$ScanRetryMinutes = 3
)

$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$logPath = Join-Path $projectRoot ("tmp\today_premarket_scan_and_check_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
$scanScript = Join-Path $projectRoot "scripts\run_autotrade_scan_refresh.ps1"
$readinessScript = Join-Path $projectRoot "scripts\pre_market_readiness_check.ps1"
$rootUrl = "http://127.0.0.1:8000"
New-Item -ItemType Directory -Force -Path (Split-Path $logPath) | Out-Null

function Write-Log($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8
}

function Wait-Until($target, $label) {
    $now = Get-Date
    if ($target -le $now) {
        Write-Log ("{0} target already passed; running now target={1}" -f $label, $target.ToString("s"))
        return
    }
    $seconds = [int][Math]::Ceiling(($target - $now).TotalSeconds)
    Write-Log ("waiting for {0} target={1} seconds={2}" -f $label, $target.ToString("s"), $seconds)
    Start-Sleep -Seconds $seconds
}

function Get-AutotradeState() {
    $response = Invoke-RestMethod -UseBasicParsing -Method Get -Uri "$rootUrl/api/autotrade/state" -TimeoutSec 20
    if ($response.data) {
        return $response.data
    }
    return $response
}

try {
    Write-Log ("premarket helper begin scan_at={0} readiness_at={1}" -f $ScanAt.ToString("s"), $ReadinessAt.ToString("s"))

    Wait-Until $ScanAt "scan"
    Write-Log "running pre-scan live account sync"
    try {
        Invoke-RestMethod -UseBasicParsing -Method Post -Uri "$rootUrl/api/gateway/account-snapshot/refresh" -TimeoutSec 90 | Out-Null
        Write-Log "pre-scan live account sync ok"
    } catch {
        Write-Log ("pre-scan live account sync failed: {0}" -f $_.Exception.Message)
    }

    $attempt = 0
    while ($true) {
        $attempt += 1
        Write-Log ("running scan refresh attempt={0}" -f $attempt)
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $scanScript *> (Join-Path $projectRoot "tmp\today_scan_refresh_task_output.log")
        $scanExit = $LASTEXITCODE
        Write-Log ("scan refresh attempt={0} exit={1}" -f $attempt, $scanExit)

        try {
            $state = Get-AutotradeState
            Write-Log (
                "scan state attempt={0} real_scan_fresh={1} snapshot={2} blocker={3}" -f
                $attempt,
                $state.real_scan_fresh,
                $state.snapshot_scanned_at,
                (($state.readiness.live_blockers | Select-Object -First 1) -join "")
            )
            if ([bool]$state.real_scan_fresh) {
                break
            }
        } catch {
            Write-Log ("scan state probe failed attempt={0}: {1}" -f $attempt, $_.Exception.Message)
        }

        $next = (Get-Date).AddMinutes($ScanRetryMinutes)
        if ($next -ge $ReadinessAt) {
            Write-Log ("scan retry window ended before readiness target next={0}" -f $next.ToString("s"))
            break
        }
        Write-Log ("waiting before scan retry minutes={0}" -f $ScanRetryMinutes)
        Start-Sleep -Seconds ([Math]::Max(30, $ScanRetryMinutes * 60))
    }

    Write-Log "running post-scan live account sync"
    try {
        Invoke-RestMethod -UseBasicParsing -Method Post -Uri "$rootUrl/api/gateway/account-snapshot/refresh" -TimeoutSec 90 | Out-Null
        Write-Log "post-scan live account sync ok"
    } catch {
        Write-Log ("post-scan live account sync failed: {0}" -f $_.Exception.Message)
    }

    Wait-Until $ReadinessAt "readiness"
    Write-Log "running readiness check"
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $readinessScript *> (Join-Path $projectRoot "tmp\today_readiness_check_task_output.log")
    Write-Log ("readiness check exit={0}" -f $LASTEXITCODE)

    Write-Log "premarket helper done"
} catch {
    Write-Log ("premarket helper failed: {0}" -f $_.Exception.Message)
    exit 1
}
