param(
    [string]$RootUrl = "http://127.0.0.1:8000",
    [string]$AccountHint = "",
    [string]$Password = "",
    [string]$UserId = "",
    [string]$UserPassword = "",
    [string]$CertPassword = "",
    [int]$MaxAttempts = 120,
    [int]$RetryDelaySec = 15,
    [int]$ApiTimeoutSec = 240,
    [switch]$PersistCredentials,
    [switch]$RestartServer,
    [switch]$ForceSessionRestart
)

$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$logPath = Join-Path $projectRoot ("tmp\prepare_kiwoom_account_session_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
$pausePath = Join-Path $projectRoot "tmp\auto_prepare.paused"
New-Item -ItemType Directory -Force -Path (Split-Path $logPath) | Out-Null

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

if (Test-Path $pausePath) {
    Write-Log ("prepare skipped because auto-prepare pause marker exists: {0}" -f $pausePath)
    exit 0
}

function Invoke-JsonPost($url, $body) {
    $json = $body | ConvertTo-Json -Compress
    return Invoke-RestMethod -UseBasicParsing -Method Post -Uri $url -ContentType "application/json" -Body $json -TimeoutSec $ApiTimeoutSec
}

function Test-ContainsAnyText([string]$Text, [string[]]$Candidates) {
    $normalized = [string]$Text
    foreach ($candidate in $Candidates) {
        if ([string]::IsNullOrWhiteSpace($candidate)) {
            continue
        }
        if ($normalized.IndexOf($candidate, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) {
            return $true
        }
    }
    return $false
}

function Get-FirstNonEmpty([string[]]$Values) {
    foreach ($value in $Values) {
        if (-not [string]::IsNullOrWhiteSpace($value)) {
            return [string]$value
        }
    }
    return ""
}

function Get-RuntimeStateSnapshot() {
    $statePath = Join-Path $projectRoot "cache\autotrade_state.json"
    if (-not (Test-Path -LiteralPath $statePath)) {
        return $null
    }
    try {
        return (Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json)
    } catch {
        Write-Log ("runtime state credential load skipped path={0} error={1}" -f $statePath, $_.Exception.Message)
        return $null
    }
}

function Resolve-PreferredAccountHint([string]$Hint, $State) {
    $normalized = [string]$Hint
    if ($null -eq $State) {
        return $normalized
    }
    $resolvedAccount = [string]$State.account_snapshot.resolved_account_no
    if ([string]::IsNullOrWhiteSpace($resolvedAccount)) {
        $resolvedAccount = [string]$State.account_snapshot.account_no
    }
    if (
        (-not [string]::IsNullOrWhiteSpace($normalized)) -and
        (-not [string]::IsNullOrWhiteSpace($resolvedAccount)) -and
        ($normalized -ne $resolvedAccount) -and
        ($resolvedAccount.Length -ge 8) -and
        $resolvedAccount.Contains($normalized)
    ) {
        return $resolvedAccount
    }
    return $normalized
}

function Load-RuntimeStateCredentialDefaults() {
    $state = Get-RuntimeStateSnapshot
    if ($null -eq $state) {
        return
    }
    if ([string]::IsNullOrWhiteSpace($script:AccountHint)) {
        $runtimeHint = Resolve-PreferredAccountHint ([string]$state.runtime_account_hint) $state
        if (-not [string]::IsNullOrWhiteSpace($runtimeHint)) {
            $script:AccountHint = $runtimeHint
        }
    }
    if ([string]::IsNullOrWhiteSpace($script:Password)) {
        $runtimePassword = [string]$state.runtime_account_password
        if (-not [string]::IsNullOrWhiteSpace($runtimePassword)) {
            $script:Password = $runtimePassword
        }
    }
}

function Test-PrepareBackoffText([string]$Text, [string[]]$Candidates) {
    return Test-ContainsAnyText -Text $Text -Candidates $Candidates
}

function Get-PrepareBackoffExitCode([string]$Text) {
    if (Test-PrepareBackoffText -Text $Text -Candidates @(
        "OP_ERR_SISE_OVERFLOW",
        "OP_ERR_OVER_MAX_DATA",
        "OP_ERR_COND_OVERFLOW",
        "too many requests",
        "rate limit",
        "시세조회 과부하",
        "조회요청 초과",
        "조회 가능한 종목수 초과",
        "과도한 조회"
    )) {
        return 4
    }
    if (Test-PrepareBackoffText -Text $Text -Candidates @(
        "gateway_disconnected",
        "WinError 10061",
        "connection refused",
        "연결을 거부",
        "연결할 수 없습니다"
    )) {
        return 3
    }
    if (Test-PrepareBackoffText -Text $Text -Candidates @(
        "gateway_request_queue_full",
        "request queue is full",
        "요청 큐"
    )) {
        return 5
    }
    return 0
}

function Test-LiveReadyPayload($data) {
    if ($null -eq $data) {
        return $false
    }
    if (-not (Test-PrimaryReadyPayload $data)) {
        return $false
    }
    return (
        ([bool]$data.connected) -and
        ([string]$data.server_mode -eq "real") -and
        ([string]$data.auth_status -eq "ready") -and
        ([bool]$data.financial_snapshot_ready) -and
        (-not [string]::IsNullOrWhiteSpace([string]$data.resolved_account_no))
    )
}

function Test-PrimaryReadyPayload($data) {
    if ($null -eq $data) {
        return $false
    }
    if ([string]$data.server_mode -ne "real") {
        return $true
    }
    if ([bool]$data.primary_connection_required) {
        return $false
    }
    $primaryValue = $data.PSObject.Properties["primary_connected"]
    if ($null -ne $primaryValue) {
        return [bool]$primaryValue.Value
    }
    return $true
}

function Test-LiveConnectedPayload($data) {
    if ($null -eq $data) {
        return $false
    }
    if (-not (Test-PrimaryReadyPayload $data)) {
        return $false
    }
    $authStatus = [string]$data.auth_status
    $resolvedAccount = [string]$data.resolved_account_no
    if ([string]::IsNullOrWhiteSpace($resolvedAccount)) {
        $resolvedAccount = [string]$data.account_no
    }
    $passwordConfigured = [bool]$data.password_configured
    if (-not $passwordConfigured) {
        $passwordConfigured = ($script:Password -match '^\d{4}$')
    }
    return (
        ([bool]$data.connected) -and
        ([string]$data.server_mode -eq "real") -and
        ($authStatus -notin @("disconnected", "simulation")) -and
        (-not [string]::IsNullOrWhiteSpace($resolvedAccount)) -and
        $passwordConfigured
    )
}

function Load-UserCredentialEnvsIfMissing() {
    Load-RuntimeStateCredentialDefaults
    if ([string]::IsNullOrWhiteSpace($script:UserId)) {
        $script:UserId = Get-FirstNonEmpty @(
            [Environment]::GetEnvironmentVariable("KIWOM_API_USER_ID", "User"),
            [Environment]::GetEnvironmentVariable("KIWOM_API_USER_ID", "Machine")
        )
    }
    if ([string]::IsNullOrWhiteSpace($script:UserPassword)) {
        $script:UserPassword = Get-FirstNonEmpty @(
            [Environment]::GetEnvironmentVariable("KIWOM_API_USER_PASSWORD", "User"),
            [Environment]::GetEnvironmentVariable("KIWOM_API_USER_PASSWORD", "Machine")
        )
    }
    if ([string]::IsNullOrWhiteSpace($script:CertPassword)) {
        $script:CertPassword = Get-FirstNonEmpty @(
            [Environment]::GetEnvironmentVariable("KIWOM_API_CERT_PASSWORD", "User"),
            [Environment]::GetEnvironmentVariable("KIWOM_API_CERT_PASSWORD", "Machine"),
            [Environment]::GetEnvironmentVariable("KIWOM_CERT_PASSWORD", "User"),
            [Environment]::GetEnvironmentVariable("KIWOM_CERT_PASSWORD", "Machine")
        )
    }
    if ([string]::IsNullOrWhiteSpace($script:AccountHint)) {
        $script:AccountHint = Get-FirstNonEmpty @(
            [Environment]::GetEnvironmentVariable("KIWOM_ACCOUNT_HINT", "User"),
            [Environment]::GetEnvironmentVariable("KIWOM_ACCOUNT_HINT", "Machine")
        )
    }
    if ([string]::IsNullOrWhiteSpace($script:Password)) {
        $script:Password = Get-FirstNonEmpty @(
            [Environment]::GetEnvironmentVariable("KIWOM_ACCOUNT_PW", "User"),
            [Environment]::GetEnvironmentVariable("KIWOM_ACCOUNT_PW", "Machine")
        )
    }
}

function Set-ProcessCredentialEnvs() {
    if (-not [string]::IsNullOrWhiteSpace($UserId)) {
        $env:KIWOM_API_USER_ID = $UserId
    }
    if (-not [string]::IsNullOrWhiteSpace($UserPassword)) {
        $env:KIWOM_API_USER_PASSWORD = $UserPassword
    }
    if (-not [string]::IsNullOrWhiteSpace($CertPassword)) {
        $env:KIWOM_API_CERT_PASSWORD = $CertPassword
    }
    if (-not [string]::IsNullOrWhiteSpace($AccountHint)) {
        $env:KIWOM_ACCOUNT_HINT = $AccountHint
    }
    if (-not [string]::IsNullOrWhiteSpace($Password)) {
        $env:KIWOM_ACCOUNT_PW = $Password
    }
    if (
        (-not [string]::IsNullOrWhiteSpace($UserId)) -and
        (-not [string]::IsNullOrWhiteSpace($UserPassword))
    ) {
        $env:KIWOM_ENABLE_OPENAPI_LOGIN_AUTOMATION = "1"
    }
    if (-not [string]::IsNullOrWhiteSpace($Password)) {
        $env:KIWOM_ENABLE_ACCOUNT_WINDOW_AUTOMATION = "1"
    }
}

function Save-UserCredentialEnvs() {
    if (-not $PersistCredentials) {
        return
    }
    if (-not [string]::IsNullOrWhiteSpace($UserId)) {
        Try-SetUserEnv "KIWOM_API_USER_ID" $UserId | Out-Null
    }
    if (-not [string]::IsNullOrWhiteSpace($UserPassword)) {
        Try-SetUserEnv "KIWOM_API_USER_PASSWORD" $UserPassword | Out-Null
    }
    if (-not [string]::IsNullOrWhiteSpace($CertPassword)) {
        Try-SetUserEnv "KIWOM_API_CERT_PASSWORD" $CertPassword | Out-Null
    }
    if (-not [string]::IsNullOrWhiteSpace($AccountHint)) {
        Try-SetUserEnv "KIWOM_ACCOUNT_HINT" $AccountHint | Out-Null
    }
    if (-not [string]::IsNullOrWhiteSpace($Password)) {
        Try-SetUserEnv "KIWOM_ACCOUNT_PW" $Password | Out-Null
    }
    if (
        (-not [string]::IsNullOrWhiteSpace($UserId)) -and
        (-not [string]::IsNullOrWhiteSpace($UserPassword))
    ) {
        Try-SetUserEnv "KIWOM_ENABLE_OPENAPI_LOGIN_AUTOMATION" "1" | Out-Null
    }
    if (-not [string]::IsNullOrWhiteSpace($Password)) {
        Try-SetUserEnv "KIWOM_ENABLE_ACCOUNT_WINDOW_AUTOMATION" "1" | Out-Null
    }
}

function Stop-ApiServerIfRequested() {
    if (-not $RestartServer) {
        return
    }
    if (Get-Command Test-KiwomSessionRestartAllowed -ErrorAction SilentlyContinue) {
        $restartDecision = Test-KiwomSessionRestartAllowed -RootUrl $RootUrl -Reason "prepare_restart_server" -Force:$ForceSessionRestart
        if (-not [bool]$restartDecision.allowed) {
            Write-Log ("api server restart blocked to preserve Kiwoom session reasons={0}" -f (@($restartDecision.state.protect_reasons) -join "; "))
            return
        }
    }
    try {
        $connections = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction Stop
        foreach ($conn in $connections) {
            if ($conn.OwningProcess -gt 0) {
                Stop-Process -Id $conn.OwningProcess -Force -ErrorAction SilentlyContinue
                Write-Log ("stopped existing api server pid={0}" -f $conn.OwningProcess)
            }
        }
        Start-Sleep -Seconds 2
    } catch {
        Write-Log ("api server restart skip: {0}" -f $_.Exception.Message)
    }
}

function Wait-ForApiHealth($rootUrl, $timeoutSec = 30) {
    $deadline = (Get-Date).AddSeconds($timeoutSec)
    while ((Get-Date) -lt $deadline) {
        try {
            $health = Invoke-RestMethod -UseBasicParsing -Uri "$rootUrl/health" -TimeoutSec 5
            if ($health.ok) {
                return
            }
        } catch {
        }
        Start-Sleep -Seconds 2
    }
    throw "API server health check did not become ready in time."
}

function Acquire-PrepareMutex() {
    $createdNew = $false
    $mutex = New-Object System.Threading.Mutex($true, "Global\KIWOM_AUTO_PREPARE_MUTEX", [ref]$createdNew)
    if (-not $createdNew) {
        try {
            if (-not $mutex.WaitOne(0)) {
                throw "Another prepare session is already running."
            }
        } catch {
            $mutex.Dispose()
            throw
        }
    }
    return $mutex
}

$prepareMutex = $null
try {
    $prepareMutex = Acquire-PrepareMutex
    Write-Log "prepare account session begin"

    Load-UserCredentialEnvsIfMissing
    Set-ProcessCredentialEnvs
    Save-UserCredentialEnvs
    Stop-ApiServerIfRequested

    Write-Log (
        "credential availability login_id={0} login_pw={1} cert_pw={2} account_hint={3} account_pw={4} openapi_auto={5} account_window_auto={6}" -f
        (-not [string]::IsNullOrWhiteSpace($UserId)),
        (-not [string]::IsNullOrWhiteSpace($UserPassword)),
        (-not [string]::IsNullOrWhiteSpace($CertPassword)),
        (-not [string]::IsNullOrWhiteSpace($AccountHint)),
        (-not [string]::IsNullOrWhiteSpace($Password)),
        ($env:KIWOM_ENABLE_OPENAPI_LOGIN_AUTOMATION -eq "1"),
        ($env:KIWOM_ENABLE_ACCOUNT_WINDOW_AUTOMATION -eq "1")
    )

    if ($env:KIWOM_SKIP_ENSURE_API_SERVER -eq "1") {
        Write-Log "prepare test hook enabled; skipping ensure_api_server bootstrap"
    } else {
        & (Join-Path $projectRoot "scripts\ensure_api_server.ps1")
    }
    Wait-ForApiHealth -rootUrl $RootUrl

    $runtimeState = Get-RuntimeStateSnapshot
    $AccountHint = Resolve-PreferredAccountHint $AccountHint $runtimeState
    if (-not [string]::IsNullOrWhiteSpace($Password)) {
        if ($Password -notmatch '^\d{4}$') {
            throw "Password must be exactly 4 digits."
        }
        $stateHint = ""
        $statePassword = ""
        if ($null -ne $runtimeState) {
            $stateHint = Resolve-PreferredAccountHint ([string]$runtimeState.runtime_account_hint) $runtimeState
            $statePassword = [string]$runtimeState.runtime_account_password
        }
        if (
            (-not [string]::IsNullOrWhiteSpace($stateHint)) -and
            ($stateHint -eq $AccountHint) -and
            ($statePassword -eq $Password)
        ) {
            Write-Log ("runtime credentials unchanged; skipping runtime-credentials post account_hint={0}" -f $AccountHint)
        } else {
            $credentialPayload = @{
                account_hint = $AccountHint
                password = $Password
            }
            $credentialResponse = Invoke-JsonPost "$RootUrl/api/account/runtime-credentials" $credentialPayload
            Write-Log ("runtime credentials saved account_hint={0} auth_status={1}" -f $AccountHint, $credentialResponse.data.auth_status)
            if (Test-LiveReadyPayload $credentialResponse.data) {
                Write-Log ("prepare skipped because account is already ready account={0}" -f $credentialResponse.data.resolved_account_no)
                exit 0
            }
            if (Test-LiveConnectedPayload $credentialResponse.data) {
                Write-Log ("runtime credentials attached to an already-connected live session; continue unattended refresh account={0} auth_status={1}" -f $credentialResponse.data.resolved_account_no, $credentialResponse.data.auth_status)
            }
        }
    }

    for ($attempt = 1; $attempt -le [Math]::Max(1, $MaxAttempts); $attempt++) {
        $prepareResponse = Invoke-JsonPost "$RootUrl/api/account/prepare" @{}
        $data = if ($prepareResponse.data) { $prepareResponse.data } else { $prepareResponse }
        $automation = if ($data.account_window_automation) { $data.account_window_automation } else { $null }
        $automationSuccess = if ($automation) { [bool]$automation.success } else { $false }
        Write-Log (
            "attempt={0} connected={1} server_mode={2} auth_status={3} account={4} automation_success={5} next_step={6}" -f
            $attempt, $data.connected, $data.server_mode, $data.auth_status, $data.resolved_account_no, $automationSuccess, $data.next_step
        )

        if (Test-LiveReadyPayload $data) {
            Write-Log "prepare account session done"
            exit 0
        }

        $nextStep = [string]$data.next_step
        $authStatus = [string]$data.auth_status
        $serverMode = [string]$data.server_mode
        $connected = [bool]$data.connected
        $backoffText = @(
            [string]$data.last_error,
            [string]$data.next_step
        ) -join "`n"
        $backoffExitCode = Get-PrepareBackoffExitCode $backoffText
        if ($backoffExitCode -gt 0) {
            Write-Log ("prepare account session backoff exit={0} reason={1}" -f $backoffExitCode, $backoffText)
            exit $backoffExitCode
        }
        if (Test-LiveConnectedPayload $data) {
            Write-Log ("prepare account session connected-but-not-ready; GUI retry suppressed while outer loop keeps refreshing auth_status={0} account={1}" -f $data.auth_status, $data.resolved_account_no)
            exit 5
        }

        if (($serverMode -eq "simulation") -or ($authStatus -eq "simulation")) {
            Write-Log "prepare account session blocked: Kiwoom is connected to the simulation server; live-server relogin is required."
            exit 2
        }

        $fatalText = ""
        if ($automation -and $automation.fatal_error) {
            $fatalText = [string]$automation.fatal_error
        } elseif ($data.last_error) {
            $fatalText = [string]$data.last_error
        }
        if (Test-ContainsAnyText -Text $fatalText -Candidates @("fatal popup")) {
            throw ("fatal login condition detected: {0}" -f $fatalText)
        }
        if (
            ($attempt -ge 1) -and (
                (-not $connected) -or
                ($authStatus -in @("connected", "needs_password")) -or
                (Test-ContainsAnyText -Text $nextStep -Candidates @(
                    "Complete the Kiwoom login window",
                    "Choose the live account",
                    "register the inquiry password",
                    "enable AUTO"
                ))
            )
        ) {
            Write-Log ("prepare account session pausing for outer loop retry auth_status={0} next_step={1}" -f $authStatus, $nextStep)
            exit 1
        }
        Start-Sleep -Seconds ([Math]::Max(3, $RetryDelaySec))
    }

    Write-Log "prepare account session exhausted retries"
    exit 1
} catch {
    Write-Log ("prepare account session failed: {0}" -f $_.Exception.Message)
    exit 1
} finally {
    if ($prepareMutex -ne $null) {
        try {
            $prepareMutex.ReleaseMutex() | Out-Null
        } catch {
        }
        $prepareMutex.Dispose()
    }
}
