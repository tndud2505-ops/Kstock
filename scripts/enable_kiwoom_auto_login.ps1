param(
    [switch]$StartNow,
    [switch]$RestartServer
)

$ErrorActionPreference = "Stop"

$projectRoot = "C:\DeVelop\KIWOM"
$tmpDir = Join-Path $projectRoot "tmp"
$pausePath = Join-Path $tmpDir "auto_prepare.paused"
$breakerPath = Join-Path $tmpDir "auto_prepare_breaker.json"
$restartMarkerPath = Join-Path $tmpDir "restart_api_server.request"
$logPath = Join-Path $tmpDir ("enable_kiwoom_auto_login_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
$taskName = "KIWOM Auto Prepare Elevated"

New-Item -ItemType Directory -Force -Path $tmpDir | Out-Null

function Write-Log($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $logPath -Value $line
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

$removed = @()
foreach ($path in @($pausePath, $breakerPath)) {
    if (Test-Path $path) {
        Remove-Item -LiteralPath $path -Force -ErrorAction Stop
        $removed += (Split-Path $path -Leaf)
    }
}

if ($RestartServer) {
    "restart requested by enable_kiwoom_auto_login.ps1" | Set-Content -LiteralPath $restartMarkerPath -Encoding UTF8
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
    "enabled auto login removed={0} start_now={1} started={2} method={3} task_exists={4} restart_marker={5} credentials login_id={6} login_pw={7} cert_pw={8} account_hint={9} account_pw={10}" -f
    (($removed -join ",") -replace "^$", "none"),
    [bool]$StartNow,
    $started,
    $startMethod,
    $taskExists,
    [bool]$RestartServer,
    $credentialStatus.login_id,
    $credentialStatus.login_password,
    $credentialStatus.cert_password,
    $credentialStatus.account_hint,
    $credentialStatus.account_password
)

$result = [ordered]@{
    ok = $true
    removed_markers = $removed
    task_exists = $taskExists
    started = $started
    start_method = $startMethod
    restart_requested = [bool]$RestartServer
    credentials_present = $credentialStatus
    log = $logPath
}

$result | ConvertTo-Json -Depth 5
