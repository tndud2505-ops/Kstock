param(
    [string]$TaskName = "KIWOM Auto Prepare Elevated",
    [switch]$RunNow
)

$ErrorActionPreference = "Stop"
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$startupCmd = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\KIWOM_Auto_Prepare_Forever.cmd"
$bootstrapScript = Join-Path $projectRoot "scripts\start_kiwoom_auto_prepare_session.ps1"
$logPath = Join-Path $projectRoot ("tmp\register_kiwoom_auto_prepare_task_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
New-Item -ItemType Directory -Force -Path (Split-Path $logPath) | Out-Null

function Write-Log($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $logPath -Value $line
}

$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$bootstrapScript`""
$trigger = New-ScheduledTaskTrigger -AtLogOn
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Write-Log ("registered scheduled task name={0}" -f $TaskName)

foreach ($legacyTaskName in @("KIWOM Ensure API Server 2026-05-07", "KIWOM Ensure API Server 2026-05-08")) {
    try {
        Disable-ScheduledTask -TaskName $legacyTaskName -ErrorAction Stop | Out-Null
        Write-Log ("disabled legacy task name={0}" -f $legacyTaskName)
    } catch {
        Write-Log ("legacy task disable skipped name={0} reason={1}" -f $legacyTaskName, $_.Exception.Message)
    }
}

if (Test-Path $startupCmd) {
    Set-Content -LiteralPath $startupCmd -Value "@echo off`r`nREM Disabled in favor of the elevated scheduled task '$TaskName'.`r`nexit /b 0`r`n" -Encoding ASCII
    Write-Log "disabled Startup launcher cmd"
}

if ($RunNow) {
    Start-ScheduledTask -TaskName $TaskName
    Write-Log "started scheduled task immediately"
}
