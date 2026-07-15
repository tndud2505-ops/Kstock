param(
    [string]$ProjectRoot = "",
    [string]$TaskName = "KIWOM REST Morning Pipeline",
    [string]$At = "06:20",
    [string]$PythonPath = "",
    [string]$RestEnvFile = "",
    [string]$PipelineEnvFile = "",
    [string]$StatusPath = "",
    [string]$LockPath = "",
    [switch]$RunNow,
    [switch]$Disable
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

if (-not $PythonPath) { $PythonPath = Join-Path $ProjectRoot ".venv-server\Scripts\python.exe" }
$pipelineScript = Join-Path $ProjectRoot "scripts\run_rest_morning_pipeline.py"
if (-not $RestEnvFile) { $RestEnvFile = Join-Path $ProjectRoot "kiwoom.rest.env" }
if (-not $PipelineEnvFile) { $PipelineEnvFile = Join-Path $ProjectRoot "public_pipeline.env" }
if (-not $StatusPath) { $StatusPath = Join-Path $ProjectRoot "tmp\rest_morning_pipeline.last.json" }
if (-not $LockPath) { $LockPath = Join-Path $ProjectRoot "tmp\rest_morning_pipeline.lock" }

if ($Disable.IsPresent) {
    Disable-ScheduledTask -TaskName $TaskName -ErrorAction Stop | Out-Null
    Write-Host ("Disabled scheduled task: {0}" -f $TaskName)
    exit 0
}

$timeZoneId = (Get-TimeZone).Id
if ($timeZoneId -ne "Korea Standard Time") {
    throw (
        "The REST morning task requires Windows timezone 'Korea Standard Time'; current='{0}'. " +
        "Run Set-TimeZone -Id 'Korea Standard Time' before registration."
    ) -f $timeZoneId
}

foreach ($requiredPath in @($pythonPath, $pipelineScript, $RestEnvFile, $PipelineEnvFile)) {
    if (-not (Test-Path -LiteralPath $requiredPath -PathType Leaf)) {
        throw "Required REST pipeline file was not found: $requiredPath"
    }
}

function Get-IdentitySid([System.Security.Principal.IdentityReference]$Identity) {
    try {
        return $Identity.Translate([System.Security.Principal.SecurityIdentifier]).Value
    } catch {
        return ""
    }
}

function Assert-ProtectedPipelineEnv([string]$Path) {
    $acl = Get-Acl -LiteralPath $Path
    $unsafeSids = @("S-1-1-0", "S-1-5-11", "S-1-5-32-545")
    $systemHasAccess = $false
    foreach ($rule in @($acl.Access)) {
        if ($rule.AccessControlType -ne [System.Security.AccessControl.AccessControlType]::Allow) { continue }
        $sid = Get-IdentitySid -Identity $rule.IdentityReference
        if ($sid -eq "S-1-5-18") { $systemHasAccess = $true }
        if ($unsafeSids -contains $sid) {
            throw (
                "Secret env ACL is too broad: {0}. Remove read access for Everyone, Authenticated Users, and BUILTIN\Users before registration." -f $Path
            )
        }
    }
    if (-not $systemHasAccess) {
        throw "Secret env ACL must grant NT AUTHORITY\SYSTEM access: $Path"
    }
}

Assert-ProtectedPipelineEnv -Path $RestEnvFile
Assert-ProtectedPipelineEnv -Path $PipelineEnvFile

function Find-MachinePathCommand([string]$CommandName) {
    $machinePath = [Environment]::GetEnvironmentVariable("Path", "Machine")
    foreach ($directory in @($machinePath -split ";")) {
        if ([string]::IsNullOrWhiteSpace($directory)) { continue }
        $candidate = Join-Path ([Environment]::ExpandEnvironmentVariables($directory.Trim())) $CommandName
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            return $candidate
        }
    }
    return $null
}

foreach ($commandName in @("node.exe", "npm.cmd", "npx.cmd", "git.exe", "powershell.exe")) {
    if (-not (Find-MachinePathCommand -CommandName $commandName)) {
        throw "SYSTEM scheduled execution requires $commandName on the machine-wide PATH."
    }
}

function Quote-TaskArg([string]$Value) {
    return '"' + ($Value -replace '"', '\"') + '"'
}

$runAt = [datetime]::ParseExact($At, "HH:mm", $null)
$argumentLine = @(
    (Quote-TaskArg $pipelineScript),
    "--project-root", (Quote-TaskArg $ProjectRoot),
    "--env-file", (Quote-TaskArg $RestEnvFile),
    "--pipeline-env-file", (Quote-TaskArg $PipelineEnvFile),
    "--status-path", (Quote-TaskArg $StatusPath),
    "--lock-path", (Quote-TaskArg $LockPath)
) -join " "

$action = New-ScheduledTaskAction -Execute $pythonPath -Argument $argumentLine -WorkingDirectory $ProjectRoot
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday -At $runAt
$principal = New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -WakeToRun `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours 4)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Principal $principal `
    -Settings $settings `
    -Description "Weekday read-only Kiwoom REST collection, research engine, static bundle, and guarded Pages deploy." `
    -Force | Out-Null

Write-Host ("Registered scheduled task: {0} at {1} (SYSTEM, weekday only)" -f $TaskName, $At)
Write-Host "The task remains read-only and the pipeline blocks any live-order environment flag."
Write-Host "SYSTEM execution requires machine-wide Node.js/npm and access to the project, REST env, pipeline env, and Cloudflare token."

if ($RunNow.IsPresent) {
    Start-ScheduledTask -TaskName $TaskName
    Write-Host ("Started scheduled task now: {0}" -f $TaskName)
}
