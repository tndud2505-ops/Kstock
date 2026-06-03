param(
    [string]$TaskName = "KIWOM Longterm Issue Weekly Sync",
    [string]$At = "18:10",
    [switch]$RunNow
)

$ErrorActionPreference = "Stop"
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$pythonExe = Join-Path $projectRoot ".venv\Scripts\python.exe"
$syncScript = Join-Path $projectRoot "scripts\run_longterm_issue_weekly_sync.py"
$logPath = Join-Path $projectRoot ("tmp\register_longterm_issue_weekly_task_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
New-Item -ItemType Directory -Force -Path (Split-Path $logPath) | Out-Null

function Write-Log($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $logPath -Value $line
}

if (-not (Test-Path -LiteralPath $pythonExe)) {
    throw "missing python executable: $pythonExe"
}

$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command `"& '$pythonExe' '$syncScript'`""
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Wednesday -At ([datetime]::ParseExact($At, 'HH:mm', $null))
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Write-Log ("registered scheduled task name={0} at={1}" -f $TaskName, $At)

if ($RunNow) {
    Start-ScheduledTask -TaskName $TaskName
    Write-Log "started scheduled task immediately"
}
