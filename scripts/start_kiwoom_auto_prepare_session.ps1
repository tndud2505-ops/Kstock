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

$pausePath = Join-Path $projectRoot "tmp\auto_prepare.paused"
$script:ApiRestartedForBootstrap = $false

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
