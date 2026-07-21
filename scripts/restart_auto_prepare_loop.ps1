$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$logPath = Join-Path $projectRoot ("tmp\restart_auto_prepare_loop_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
$bootstrapScript = Join-Path $projectRoot "scripts\start_kiwoom_auto_prepare_session.ps1"
$loopScript = Join-Path $projectRoot "scripts\run_kiwoom_auto_prepare_forever.ps1"

New-Item -ItemType Directory -Force -Path (Split-Path $logPath) | Out-Null

function Write-Log($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $logPath -Value $line
}

function Get-AutoPrepareLoopProcesses() {
    return @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
        $_.Name -eq "powershell.exe" -and $_.CommandLine -like ("*-File*{0}*" -f $loopScript)
    })
}

if (-not (Test-Path -LiteralPath $bootstrapScript)) {
    throw "missing bootstrap script: $bootstrapScript"
}
if (-not (Test-Path -LiteralPath $loopScript)) {
    throw "missing loop script: $loopScript"
}

Write-Log ("restart requested pid={0}" -f $PID)
$existingLoops = @(Get-AutoPrepareLoopProcesses)
if ($existingLoops.Count -gt 0) {
    Write-Log ("stopping existing loop pids={0}" -f (($existingLoops | ForEach-Object { $_.ProcessId }) -join ","))
    foreach ($proc in $existingLoops) {
        try {
            Stop-Process -Id $proc.ProcessId -Force -ErrorAction Stop
        } catch {
            Write-Log ("loop stop failed pid={0} error={1}" -f $proc.ProcessId, $_.Exception.Message)
        }
    }
    Start-Sleep -Seconds 2
} else {
    Write-Log "no existing auto-prepare loop process found"
}

& $bootstrapScript
$bootstrapExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
Write-Log ("bootstrap exit_code={0}" -f $bootstrapExitCode)
if ($bootstrapExitCode -ne 0) {
    exit $bootstrapExitCode
}

Start-Sleep -Seconds 2
$activeLoops = @(Get-AutoPrepareLoopProcesses)
if ($activeLoops.Count -eq 0) {
    Write-Log "restart failed: no active auto-prepare loop was found after bootstrap"
    throw "no active auto-prepare loop was found after bootstrap"
}

Write-Log ("restart complete active_loop_pids={0}" -f (($activeLoops | ForEach-Object { $_.ProcessId }) -join ","))
Write-Output ("restart complete active_loop_pids={0}" -f (($activeLoops | ForEach-Object { $_.ProcessId }) -join ","))
