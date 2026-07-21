param(
    [string]$ProjectRoot = "",
    [string]$TaskName = "KIWOM Public Pages Daily Deploy",
    [string]$At = "18:30",
    [string]$PublicApiBase = "http://127.0.0.1:8100",
    [string]$Branch = "main",
    [switch]$RunNow,
    [switch]$Disable
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$deployScript = Join-Path $ProjectRoot "scripts\daily_public_pages_deploy.ps1"
if (-not (Test-Path -LiteralPath $deployScript -PathType Leaf)) {
    throw "daily_public_pages_deploy.ps1 was not found: $deployScript"
}

function Quote-TaskArg([string]$Value) {
    return '"' + ($Value -replace '"', '\"') + '"'
}

if ($Disable.IsPresent) {
    Disable-ScheduledTask -TaskName $TaskName -ErrorAction Stop | Out-Null
    Write-Host ("Disabled scheduled task: {0}" -f $TaskName)
    exit 0
}

$runAt = [datetime]::ParseExact($At, "HH:mm", $null)
$argumentLine = @(
    "-NoProfile",
    "-ExecutionPolicy", "Bypass",
    "-WindowStyle", "Hidden",
    "-File", (Quote-TaskArg $deployScript),
    "-ProjectRoot", (Quote-TaskArg $ProjectRoot),
    "-PublicApiBase", (Quote-TaskArg $PublicApiBase),
    "-Branch", (Quote-TaskArg $Branch)
) -join " "

$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $argumentLine
$trigger = New-ScheduledTaskTrigger -Daily -At $runAt
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Principal $principal `
    -Settings $settings `
    -Description "Refresh local read-only public snapshots and deploy the static Cloudflare Pages bundle once per day." `
    -Force | Out-Null

Write-Host ("Registered scheduled task: {0} at {1}" -f $TaskName, $At)
Write-Host ("Action: powershell.exe {0}" -f $argumentLine)

if ($RunNow.IsPresent) {
    Start-ScheduledTask -TaskName $TaskName
    Write-Host ("Started scheduled task now: {0}" -f $TaskName)
}
