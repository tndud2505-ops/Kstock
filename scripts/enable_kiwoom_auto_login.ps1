param(
    [switch]$StartNow,
    [switch]$RestartServer,
    [switch]$ForceSessionRestart
)

$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$tmpDir = Join-Path $projectRoot "tmp"
$pausePath = Join-Path $tmpDir "auto_prepare.paused"
$breakerPath = Join-Path $tmpDir "auto_prepare_breaker.json"
$restartMarkerPath = Join-Path $tmpDir "restart_api_server.request"
$logPath = Join-Path $tmpDir ("enable_kiwoom_auto_login_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
$taskName = "KIWOM Auto Prepare Elevated"

New-Item -ItemType Directory -Force -Path $tmpDir | Out-Null

$sessionGuardScript = Join-Path $projectRoot "scripts\session_guard.ps1"
if (Test-Path -LiteralPath $sessionGuardScript) {
    . $sessionGuardScript
}

function Write-Log($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $logPath -Value $line
}

function Try-SetUserEnv([string]$Name, [string]$Value) {
    try {
        [Environment]::SetEnvironmentVariable($Name, $Value, "User")
        return $true
    } catch {
        Write-Log ("user env persist skipped name={0} error={1}" -f $Name, $_.Exception.Message)
        return $false
    }
}

function Test-EnvPresent([string]$Name) {
    $userValue = [Environment]::GetEnvironmentVariable($Name, "User")
    $machineValue = [Environment]::GetEnvironmentVariable($Name, "Machine")
    $processValue = [Environment]::GetEnvironmentVariable($Name, "Process")
    $firstValue = @($processValue, $userValue, $machineValue) | Where-Object { -not [string]::IsNullOrWhiteSpace($_) } | Select-Object -First 1
    return -not [string]::IsNullOrWhiteSpace($firstValue)
}

$credentialStatus = [ordered]@{
    login_id = Test-EnvPresent "KIWOM_API_USER_ID"
    login_password = Test-EnvPresent "KIWOM_API_USER_PASSWORD"
    cert_password = (Test-EnvPresent "KIWOM_API_CERT_PASSWORD") -or (Test-EnvPresent "KIWOM_CERT_PASSWORD")
    account_hint = Test-EnvPresent "KIWOM_ACCOUNT_HINT"
    account_password = Test-EnvPresent "KIWOM_ACCOUNT_PW"
}

if ($credentialStatus.login_id -and $credentialStatus.login_password) {
    $env:KIWOM_ENABLE_OPENAPI_LOGIN_AUTOMATION = "1"
    Try-SetUserEnv "KIWOM_ENABLE_OPENAPI_LOGIN_AUTOMATION" "1" | Out-Null
}
if ($credentialStatus.account_password) {
    $env:KIWOM_ENABLE_ACCOUNT_WINDOW_AUTOMATION = "1"
    Try-SetUserEnv "KIWOM_ENABLE_ACCOUNT_WINDOW_AUTOMATION" "1" | Out-Null
}

$removed = @()
foreach ($path in @($pausePath, $breakerPath)) {
    if (Test-Path $path) {
        Remove-Item -LiteralPath $path -Force -ErrorAction Stop
        $removed += (Split-Path $path -Leaf)
    }
}

$restartMarkerWritten = $false
$restartBlocked = $false
$restartDecision = $null
if ($RestartServer) {
    if (Get-Command Test-KiwomSessionRestartAllowed -ErrorAction SilentlyContinue) {
        $restartDecision = Test-KiwomSessionRestartAllowed -Reason "enable_auto_login_restart_server" -Force:$ForceSessionRestart
    } else {
        $restartDecision = [ordered]@{ allowed = $true; forced = $false; message = "session guard unavailable"; state = $null }
    }
    if (-not [bool]$restartDecision.allowed) {
        $restartBlocked = $true
        Write-Log ("restart marker blocked to preserve Kiwoom session reasons={0}" -f (@($restartDecision.state.protect_reasons) -join "; "))
    } else {
        $markerPayload = [ordered]@{
            requested_at = (Get-Date).ToString("o")
            source = "enable_kiwoom_auto_login.ps1"
            reason = "enable_auto_login_restart_server"
            force_session_restart = [bool]$ForceSessionRestart
        }
        $markerPayload | ConvertTo-Json -Depth 5 -Compress | Set-Content -LiteralPath $restartMarkerPath -Encoding UTF8
        $restartMarkerWritten = $true
    }
}

$taskExists = $false
try {
    $null = schtasks /Query /TN $taskName 2>$null
    $taskExists = ($LASTEXITCODE -eq 0)
} catch {
    $taskExists = $false
}

$started = $false
$startMethod = "none"
if ($StartNow) {
    if ($taskExists) {
        schtasks /Run /TN $taskName | Out-Null
        $started = ($LASTEXITCODE -eq 0)
        $startMethod = "scheduled_task"
    } else {
        $bootstrap = Join-Path $projectRoot "scripts\start_kiwoom_auto_prepare_session.ps1"
        Start-Process -FilePath "powershell.exe" -ArgumentList @(
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            $bootstrap
        ) -WindowStyle Hidden | Out-Null
        $started = $true
        $startMethod = "bootstrap_script"
    }
}

Write-Log (
    "enabled auto login removed={0} start_now={1} started={2} method={3} task_exists={4} restart_marker={5} restart_blocked={6} credentials login_id={7} login_pw={8} cert_pw={9} account_hint={10} account_pw={11} openapi_auto={12} account_window_auto={13}" -f
    (($removed -join ",") -replace "^$", "none"),
    [bool]$StartNow,
    $started,
    $startMethod,
    $taskExists,
    [bool]$restartMarkerWritten,
    [bool]$restartBlocked,
    $credentialStatus.login_id,
    $credentialStatus.login_password,
    $credentialStatus.cert_password,
    $credentialStatus.account_hint,
    $credentialStatus.account_password,
    ([Environment]::GetEnvironmentVariable("KIWOM_ENABLE_OPENAPI_LOGIN_AUTOMATION", "Process") -eq "1"),
    ([Environment]::GetEnvironmentVariable("KIWOM_ENABLE_ACCOUNT_WINDOW_AUTOMATION", "Process") -eq "1")
)

$result = [ordered]@{
    ok = $true
    removed_markers = $removed
    task_exists = $taskExists
    started = $started
    start_method = $startMethod
    restart_requested = [bool]$RestartServer
    restart_marker_written = [bool]$restartMarkerWritten
    restart_blocked = [bool]$restartBlocked
    restart_decision = $restartDecision
    credentials_present = $credentialStatus
    automation_flags = [ordered]@{
        openapi_login = ([Environment]::GetEnvironmentVariable("KIWOM_ENABLE_OPENAPI_LOGIN_AUTOMATION", "Process") -eq "1")
        account_window = ([Environment]::GetEnvironmentVariable("KIWOM_ENABLE_ACCOUNT_WINDOW_AUTOMATION", "Process") -eq "1")
    }
    log = $logPath
}

$result | ConvertTo-Json -Depth 5
