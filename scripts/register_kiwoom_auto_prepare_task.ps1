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

function Write-StartupLauncher([bool]$Disabled, [string]$Reason) {
    if ($Disabled) {
        $content = "@echo off`r`nREM Disabled in favor of the elevated scheduled task '$TaskName'.`r`nexit /b 0`r`n"
    } else {
        $content = "@echo off`r`nset `"PROJECT_ROOT=$projectRoot`"`r`nstart `"`" powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$bootstrapScript`"`r`nexit /b 0`r`n"
    }
    Set-Content -LiteralPath $startupCmd -Value $content -Encoding ASCII
    Write-Log ("startup launcher updated disabled={0} reason={1}" -f $Disabled, $Reason)
}

function Try-RegisterAutoPrepareTask([string]$TaskName, $Action, $Trigger, $Principal, $Settings, [string]$ModeLabel) {
    Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Principal $Principal -Settings $Settings -Force | Out-Null
    Write-Log ("registered scheduled task name={0} run_level={1}" -f $TaskName, $ModeLabel)
}

$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$bootstrapScript`""
$trigger = New-ScheduledTaskTrigger -AtLogOn
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest
$limitedPrincipal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

$taskRegistered = $false
try {
    Try-RegisterAutoPrepareTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -ModeLabel "highest"
    $taskRegistered = $true
} catch {
    $highestReason = $_.Exception.Message
    Write-Log ("scheduled task registration failed name={0} run_level=highest reason={1}" -f $TaskName, $highestReason)
    if ($highestReason -match "Access is denied") {
        try {
            Write-Log ("scheduled task registration highest_failed_access_denied_retrying_limited name={0}" -f $TaskName)
            Try-RegisterAutoPrepareTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $limitedPrincipal -Settings $settings -ModeLabel "limited"
            $taskRegistered = $true
        } catch {
            Write-Log ("scheduled task registration failed name={0} run_level=limited reason={1}" -f $TaskName, $_.Exception.Message)
        }
    }
}

foreach ($legacyTaskName in @("KIWOM Ensure API Server 2026-05-07", "KIWOM Ensure API Server 2026-05-08")) {
    try {
        Disable-ScheduledTask -TaskName $legacyTaskName -ErrorAction Stop | Out-Null
        Write-Log ("disabled legacy task name={0}" -f $legacyTaskName)
    } catch {
        Write-Log ("legacy task disable skipped name={0} reason={1}" -f $legacyTaskName, $_.Exception.Message)
    }
}

Write-StartupLauncher -Disabled:$false -Reason $(if ($taskRegistered) { "scheduled_task_registered_keep_startup_fallback" } else { "scheduled_task_unavailable_keep_startup_fallback" })

if ($RunNow) {
    if ($taskRegistered) {
        Start-ScheduledTask -TaskName $TaskName
        Write-Log "started scheduled task immediately"
    } else {
        Start-Process -FilePath "powershell.exe" -ArgumentList @(
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            $bootstrapScript
        ) -WindowStyle Hidden | Out-Null
        Write-Log "started startup fallback bootstrap immediately"
    }
}
