param(
    [string]$TaskName = "KIWOM Auto Prepare Elevated",
    [switch]$EnableAutoPrepare,
    [switch]$EnableLoginFallbacks,
    [switch]$RunNow
)

$ErrorActionPreference = "Stop"
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$startupCmd = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\KIWOM_Auto_Prepare_Forever.cmd"
$runRegistryPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
$runRegistryValueName = "KIWOMAutoPrepareForever"
$bootstrapScript = Join-Path $projectRoot "scripts\start_kiwoom_auto_prepare_session.ps1"
$logPath = Join-Path $projectRoot ("tmp\register_kiwoom_auto_prepare_task_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
New-Item -ItemType Directory -Force -Path (Split-Path $logPath) | Out-Null
$autoPrepareEnabled = $EnableAutoPrepare.IsPresent
$loginFallbacksEnabled = $EnableLoginFallbacks.IsPresent -and $autoPrepareEnabled

function Write-Log($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $logPath -Value $line
}

function Write-StartupLauncher([bool]$Disabled, [string]$Reason) {
    if ($Disabled) {
        $content = "@echo off`r`nREM KIWOM auto-prepare autostart disabled. Run scripts\register_kiwoom_auto_prepare_task.ps1 -EnableAutoPrepare -EnableLoginFallbacks to opt in.`r`nexit /b 0`r`n"
    } else {
        $content = "@echo off`r`nset `"PROJECT_ROOT=$projectRoot`"`r`nstart `"`" powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$bootstrapScript`"`r`nexit /b 0`r`n"
    }
    Set-Content -LiteralPath $startupCmd -Value $content -Encoding ASCII
    Write-Log ("startup launcher updated disabled={0} reason={1}" -f $Disabled, $Reason)
}

function Write-RunRegistryLauncher([bool]$Disabled, [string]$Reason) {
    $command = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$bootstrapScript`""
    New-Item -Path $runRegistryPath -Force | Out-Null
    if ($Disabled) {
        Remove-ItemProperty -Path $runRegistryPath -Name $runRegistryValueName -ErrorAction SilentlyContinue
    } else {
        New-ItemProperty -Path $runRegistryPath -Name $runRegistryValueName -Value $command -PropertyType String -Force | Out-Null
    }
    Write-Log ("run registry launcher updated disabled={0} reason={1}" -f $Disabled, $Reason)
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
if ($autoPrepareEnabled) {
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
} else {
    try {
        Disable-ScheduledTask -TaskName $TaskName -ErrorAction Stop | Out-Null
        Write-Log ("disabled scheduled task by default name={0}" -f $TaskName)
    } catch {
        Write-Log ("scheduled task default-disable skipped name={0} reason={1}" -f $TaskName, $_.Exception.Message)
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

$loginFallbackReason = if (-not $autoPrepareEnabled) {
    "auto_prepare_autostart_disabled_by_default"
} elseif ($taskRegistered) {
    "scheduled_task_registered"
} else {
    "scheduled_task_unavailable"
}
Write-StartupLauncher -Disabled:(-not $loginFallbacksEnabled) -Reason $loginFallbackReason
Write-RunRegistryLauncher -Disabled:(-not $loginFallbacksEnabled) -Reason $loginFallbackReason

if ($RunNow) {
    if (-not $autoPrepareEnabled) {
        Write-Log "run now skipped because EnableAutoPrepare was not supplied"
        exit 0
    }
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
