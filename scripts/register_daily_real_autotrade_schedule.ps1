param(
    [switch]$RunPrepareNow
)

$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$logPath = Join-Path $projectRoot ("tmp\register_daily_real_autotrade_schedule_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
New-Item -ItemType Directory -Force -Path (Split-Path $logPath) | Out-Null

function Write-Log([string]$message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8
}

function New-WeekdayTrigger([datetime]$at) {
    $days = @(
        [System.DayOfWeek]::Monday,
        [System.DayOfWeek]::Tuesday,
        [System.DayOfWeek]::Wednesday,
        [System.DayOfWeek]::Thursday,
        [System.DayOfWeek]::Friday
    )
    return New-ScheduledTaskTrigger -Weekly -DaysOfWeek $days -At $at
}

function Register-OrUpdateTask(
    [string]$TaskName,
    [string]$Description,
    [string]$ArgumentLine,
    [datetime]$At
) {
    $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $ArgumentLine
    $trigger = New-WeekdayTrigger -at $At
    $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description $Description -Force | Out-Null
    Write-Log ("registered task name={0} at={1}" -f $TaskName, $At.ToString("HH:mm"))
}

function Try-Register-OrUpdateTask(
    [string]$TaskName,
    [string]$Description,
    [string]$ArgumentLine,
    [datetime]$At
) {
    try {
        Register-OrUpdateTask -TaskName $TaskName -Description $Description -ArgumentLine $ArgumentLine -At $At
        return $true
    } catch {
        Write-Log ("scheduled task registration failed name={0} reason={1}" -f $TaskName, $_.Exception.Message)
        return $false
    }
}

function Disable-LegacyTaskIfPresent([string]$TaskName) {
    try {
        $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
        if ($null -ne $task) {
            Disable-ScheduledTask -TaskName $TaskName -ErrorAction Stop | Out-Null
            Write-Log ("disabled legacy task name={0}" -f $TaskName)
        }
    } catch {
        Write-Log ("legacy task skip name={0} reason={1}" -f $TaskName, $_.Exception.Message)
    }
}

function Disable-LegacyTasksByCommandPattern([string]$Pattern) {
    try {
        $tasks = @(Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object {
            $_.Actions -and ($_.Actions | Where-Object { $_.Arguments -like "*$Pattern*" -or $_.Execute -like "*$Pattern*" })
        })
        foreach ($task in $tasks) {
            try {
                Disable-ScheduledTask -TaskName $task.TaskName -TaskPath $task.TaskPath -ErrorAction Stop | Out-Null
                Write-Log ("disabled legacy patterned task path={0}{1}" -f $task.TaskPath, $task.TaskName)
            } catch {
                Write-Log ("legacy patterned task skip path={0}{1} reason={2}" -f $task.TaskPath, $task.TaskName, $_.Exception.Message)
            }
        }
    } catch {
        Write-Log ("legacy pattern scan failed pattern={0} reason={1}" -f $Pattern, $_.Exception.Message)
    }
}

Write-Log "daily autotrade schedule registration begin"

$bootstrapScript = Join-Path $projectRoot "scripts\start_kiwoom_auto_prepare_session.ps1"
$prepareScript = Join-Path $projectRoot "scripts\scheduled_pre_market_prepare.ps1"
$readinessScript = Join-Path $projectRoot "scripts\pre_market_readiness_check.ps1"
$watchdogScript = Join-Path $projectRoot "scripts\run_real_autotrade_watchdog.ps1"
$liveSyncScript = Join-Path $projectRoot "scripts\run_autotrade_live_sync_keepalive.ps1"

& (Join-Path $projectRoot "scripts\register_kiwoom_auto_prepare_task.ps1")
Write-Log "registered/evaluated logon bootstrap task"

Disable-LegacyTasksByCommandPattern "C:\DeVelop\KIWOM\scripts\"
foreach ($legacyName in @(
    "KIWOM Today Readiness Check 2026-05-13",
    "KIWOM Today Readiness Check 2026-05-14",
    "KIWOM Today Readiness Check 2026-05-15",
    "KIWOM Tomorrow Opening Full Scan 2026-05-22",
    "KIWOM Tomorrow PreMarket Prepare 2026-05-22",
    "KIWOM Tomorrow Readiness Check 2026-05-22",
    "KIWOM Tomorrow Real Autostart Watchdog 2026-05-22"
)) {
    Disable-LegacyTaskIfPresent -TaskName $legacyName
}

$prepareArgs = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$prepareScript`" -ScanLimit -1"
$scanArgs = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$prepareScript`" -ScanLimit 0"
$readinessArgs = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$readinessScript`""
$watchdogArgs = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$watchdogScript`" -LoopDelaySec 60"
$liveSyncArgs = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command `"& '$liveSyncScript' -RootUrl 'http://127.0.0.1:8000' -Until ((Get-Date).Date.AddHours(9).AddMinutes(16)) -IntervalSec 120`""

$registeredTaskCount = 0
if (Try-Register-OrUpdateTask -TaskName "KIWOM Daily PreMarket Prepare 0840" -Description "Weekday 08:40 KST account/API premarket prepare without full scan." -ArgumentLine $prepareArgs -At ([datetime]"2000-01-01T08:40:00")) { $registeredTaskCount += 1 }
if (Try-Register-OrUpdateTask -TaskName "KIWOM Daily Opening Full Scan 0905" -Description "Weekday 09:05 KST full post-open real scan and account refresh." -ArgumentLine $scanArgs -At ([datetime]"2000-01-01T09:05:00")) { $registeredTaskCount += 1 }
if (Try-Register-OrUpdateTask -TaskName "KIWOM Daily Live Sync Keepalive 0908" -Description "Weekday 09:08 KST live account sync keepalive until 09:16." -ArgumentLine $liveSyncArgs -At ([datetime]"2000-01-01T09:08:00")) { $registeredTaskCount += 1 }
if (Try-Register-OrUpdateTask -TaskName "KIWOM Daily Readiness Check 0912" -Description "Weekday 09:12 KST strict readiness check after opening scan." -ArgumentLine $readinessArgs -At ([datetime]"2000-01-01T09:12:00")) { $registeredTaskCount += 1 }
if (Try-Register-OrUpdateTask -TaskName "KIWOM Daily Real Autostart Watchdog 0915" -Description "Weekday 09:15 KST safe real autotrade watchdog." -ArgumentLine $watchdogArgs -At ([datetime]"2000-01-01T09:15:00")) { $registeredTaskCount += 1 }
Write-Log ("registered daily scheduled task count={0}" -f $registeredTaskCount)
if ($registeredTaskCount -lt 5) {
    Write-Log "falling back to startup bootstrap + run_kiwoom_auto_prepare_forever.ps1 morning chain"
}

if ($RunPrepareNow) {
    try {
        Start-ScheduledTask -TaskName "KIWOM Auto Prepare Elevated"
        Write-Log "started logon bootstrap task immediately"
    } catch {
        Write-Log ("immediate bootstrap start failed: {0}" -f $_.Exception.Message)
    }
}

Write-Log "daily autotrade schedule registration done"
