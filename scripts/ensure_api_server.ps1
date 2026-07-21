param(
    [string]$ProjectRoot = "",
    [string]$GatewayUrl = $env:KIWOM_SESSION_GATEWAY_URL,
    [switch]$RequireExternalGateway
)

$ErrorActionPreference = "SilentlyContinue"

if (-not $ProjectRoot) {
    $projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $projectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}
if ([string]::IsNullOrWhiteSpace($GatewayUrl)) {
    $GatewayUrl = "http://127.0.0.1:18765"
}
$GatewayUrl = $GatewayUrl.TrimEnd("/")
$pythonPath = Join-Path $projectRoot ".venv\Scripts\python.exe"
$apiEntry = Join-Path $projectRoot "api_server.py"
$platformApiEntry = Join-Path $projectRoot "platform\api\api_server.py"
$webShellServiceEntry = Join-Path $projectRoot "platform\api\web_shell_service.py"
$stdoutLog = Join-Path $projectRoot "tmp\api_server_stdout.log"
$stderrLog = Join-Path $projectRoot "tmp\api_server_stderr.log"
$launchLog = Join-Path $projectRoot "tmp\ensure_api_server_launch.log"
$startGatewayScript = Join-Path $projectRoot "scripts\start_kiwoom_session_gateway.ps1"
$sessionGuardScript = Join-Path $projectRoot "scripts\session_guard.ps1"

New-Item -ItemType Directory -Force -Path (Join-Path $projectRoot "tmp") | Out-Null

if (Test-Path -LiteralPath $sessionGuardScript) {
    try {
        . $sessionGuardScript
    } catch {
        Write-LaunchLog ("session guard load failed: {0}" -f $_.Exception.Message)
    }
}

function Write-LaunchLog($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $launchLog -Value $line
}

$script:LastApiCompatibilityIssue = $null

function Get-ApiWorkspaceProcesses() {
    try {
        return @(
            Get-CimInstance Win32_Process -ErrorAction Stop | Where-Object {
                $_.Name -like "python*.exe" -and
                $_.CommandLine -like "*api_server.py*" -and
                (
                    ([string]$_.ExecutablePath -eq $pythonPath) -or
                    ([string]$_.CommandLine -like "*$projectRoot*")
                )
            }
        )
    } catch {
        Write-LaunchLog ("existing process probe failed: {0}" -f $_.Exception.Message)
        return @()
    }
}

function Wait-ForHealth($timeoutSec = 20) {
    $deadline = (Get-Date).AddSeconds($timeoutSec)
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -Uri "http://127.0.0.1:8000/health" -UseBasicParsing -TimeoutSec 5
            if ($response.StatusCode -eq 200) {
                return $true
            }
        } catch {
        }
        Start-Sleep -Seconds 2
    }
    return $false
}

function Get-ApiWorkspaceSignature() {
    try {
        return Invoke-RestMethod -Uri "http://127.0.0.1:8000/__workspace_signature" -UseBasicParsing -TimeoutSec 5
    } catch {
        return $null
    }
}

function Get-ExpectedApiSignatureMetadata() {
    $expectedSignatureVersion = $null
    try {
        $signatureMatch = Select-String -LiteralPath $apiEntry -Pattern '_SIGNATURE_VERSION\s*=\s*"([^"]+)"' | Select-Object -First 1
        if ($null -ne $signatureMatch -and $signatureMatch.Matches.Count -gt 0) {
            $expectedSignatureVersion = [string]$signatureMatch.Matches[0].Groups[1].Value
        }
    } catch {
    }
    $wrapperSha256 = $null
    $platformSha256 = $null
    $webShellServiceSha256 = $null
    try {
        $wrapperSha256 = ((Get-FileHash -LiteralPath $apiEntry -Algorithm SHA256).Hash | ForEach-Object { $_.ToLowerInvariant() })
    } catch {
    }
    try {
        $platformSha256 = ((Get-FileHash -LiteralPath $platformApiEntry -Algorithm SHA256).Hash | ForEach-Object { $_.ToLowerInvariant() })
    } catch {
    }
    try {
        $webShellServiceSha256 = ((Get-FileHash -LiteralPath $webShellServiceEntry -Algorithm SHA256).Hash | ForEach-Object { $_.ToLowerInvariant() })
    } catch {
    }
    return [pscustomobject]@{
        signature_version = $expectedSignatureVersion
        wrapper_sha256 = $wrapperSha256
        platform_api_sha256 = $platformSha256
        web_shell_service_sha256 = $webShellServiceSha256
    }
}

function Ensure-ExternalGateway() {
    if (-not (Test-Path -LiteralPath $startGatewayScript)) {
        Write-LaunchLog ("start_kiwoom_session_gateway.ps1 was not found: {0}" -f $startGatewayScript)
        return $false
    }
    try {
        $gatewayUri = [Uri]$GatewayUrl
    } catch {
        Write-LaunchLog ("invalid gateway url: {0}" -f $GatewayUrl)
        return $false
    }
    $gatewayHost = $gatewayUri.Host
    $gatewayPort = $gatewayUri.Port
    if ($gatewayPort -le 0) {
        $gatewayPort = 18765
    }
    & $startGatewayScript -ProjectRoot $projectRoot -HostAddress $gatewayHost -Port $gatewayPort
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($exitCode -ne 0) {
        Write-LaunchLog ("external gateway ensure failed exit_code={0} url={1}" -f $exitCode, $GatewayUrl)
        return $false
    }
    return $true
}

function Get-ApiCompatibilityIssue() {
    $signature = Get-ApiWorkspaceSignature
    $expectedSignature = Get-ExpectedApiSignatureMetadata
    if ($null -eq $signature) {
        return [pscustomobject]@{
            code = "workspace_signature_unavailable"
            message = "api server workspace signature endpoint did not respond"
        }
    }
    if ($signature.owner -ne "kiwoom-workspace-api") {
        return [pscustomobject]@{
            code = "workspace_signature_mismatch"
            message = "api server workspace signature did not match expected workspace"
        }
    }
    if ([string]$signature.project_root -ne $projectRoot) {
        return [pscustomobject]@{
            code = "workspace_signature_mismatch"
            message = "api server workspace signature did not match expected workspace"
        }
    }
    if ([string]$signature.api_entry -ne $apiEntry) {
        return [pscustomobject]@{
            code = "workspace_signature_mismatch"
            message = "api server workspace signature did not match expected workspace"
        }
    }
    if ([string]$signature.platform_api_entry -ne $platformApiEntry) {
        return [pscustomobject]@{
            code = "workspace_signature_mismatch"
            message = "api server workspace signature did not match expected workspace"
        }
    }
    if (-not [string]::IsNullOrWhiteSpace([string]$expectedSignature.signature_version) -and [string]$signature.signature_version -ne [string]$expectedSignature.signature_version) {
        return [pscustomobject]@{
            code = "signature_version_mismatch"
            message = ("api server runtime signature version did not match source expected={0} current={1}" -f [string]$expectedSignature.signature_version, [string]$signature.signature_version)
        }
    }
    if (-not [string]::IsNullOrWhiteSpace([string]$expectedSignature.wrapper_sha256) -and [string]$signature.wrapper_sha256 -ne [string]$expectedSignature.wrapper_sha256) {
        return [pscustomobject]@{
            code = "source_hash_mismatch"
            message = ("api server wrapper sha256 did not match source expected={0} current={1}" -f [string]$expectedSignature.wrapper_sha256, [string]$signature.wrapper_sha256)
        }
    }
    if (-not [string]::IsNullOrWhiteSpace([string]$expectedSignature.platform_api_sha256) -and [string]$signature.platform_api_sha256 -ne [string]$expectedSignature.platform_api_sha256) {
        return [pscustomobject]@{
            code = "source_hash_mismatch"
            message = ("api server platform sha256 did not match source expected={0} current={1}" -f [string]$expectedSignature.platform_api_sha256, [string]$signature.platform_api_sha256)
        }
    }
    if (-not [string]::IsNullOrWhiteSpace([string]$expectedSignature.web_shell_service_sha256) -and [string]$signature.web_shell_service_sha256 -ne [string]$expectedSignature.web_shell_service_sha256) {
        return [pscustomobject]@{
            code = "source_hash_mismatch"
            message = ("api server web shell service sha256 did not match source expected={0} current={1}" -f [string]$expectedSignature.web_shell_service_sha256, [string]$signature.web_shell_service_sha256)
        }
    }
    $pythonRuntimeMatches = ([string]$signature.python_executable -eq $pythonPath)
    if ((-not $RequireExternalGateway) -and [string]::IsNullOrWhiteSpace($GatewayUrl)) {
        if (-not $pythonRuntimeMatches) {
            return [pscustomobject]@{
                code = "python_runtime_mismatch"
                message = ("api server python executable did not match workspace python expected={0} current={1}" -f $pythonPath, [string]$signature.python_executable)
            }
        }
        return $null
    }
    try {
        $status = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/gateway/status" -UseBasicParsing -TimeoutSec 5
        $data = $status.data
        if ($null -eq $data) {
            $data = $status
        }
        if ($null -eq $data) {
            return [pscustomobject]@{
                code = "gateway_status_missing"
                message = ("api server is not bound to external session gateway url={0}" -f $GatewayUrl)
            }
        }
        if ([string]$data.source -ne "external_session_gateway") {
            return [pscustomobject]@{
                code = "gateway_binding_mismatch"
                message = ("api server is not bound to external session gateway url={0}" -f $GatewayUrl)
            }
        }
    } catch {
        $errorBody = [string]$_.ErrorDetails.Message
        if ([string]::IsNullOrWhiteSpace($errorBody)) {
            $errorBody = $_.Exception.Message
        }
        if ($errorBody -match "WEB_SHELL_DISABLED_RESEARCH_ONLY_MODE") {
            return [pscustomobject]@{
                code = "research_only_runtime"
                message = "api runtime is in research-only mode and cannot serve Trading Center endpoints"
            }
        }
        return [pscustomobject]@{
            code = "gateway_status_probe_failed"
            message = ("api server gateway status probe failed url={0} detail={1}" -f $GatewayUrl, $errorBody)
        }
    }
    if (-not $pythonRuntimeMatches) {
        return [pscustomobject]@{
            code = "python_runtime_mismatch"
            message = ("api server python executable did not match workspace python expected={0} current={1}" -f $pythonPath, [string]$signature.python_executable)
        }
    }
    return $null
}

function Test-ReadyApi() {
    $script:LastApiCompatibilityIssue = $null
    $issue = Get-ApiCompatibilityIssue
    if ($null -ne $issue) {
        $script:LastApiCompatibilityIssue = $issue
        Write-LaunchLog ([string]$issue.message)
        return $false
    }
    return $true
}

function Test-SafeApiRuntimeReplacementAllowed([string]$Reason) {
    if (-not (Get-Command Test-KiwomSessionRestartAllowed -ErrorAction SilentlyContinue)) {
        Write-LaunchLog "session guard helper is unavailable; refusing incompatible api runtime replacement"
        return $false
    }
    try {
        $decision = Test-KiwomSessionRestartAllowed `
            -RootUrl "http://127.0.0.1:8000" `
            -Reason $Reason `
            -RestartMode "ApiRestart"
        if (-not [bool]$decision.allowed) {
            $guardReasons = @($decision.api_restart_protect_reasons)
            if ($guardReasons.Count -eq 0) {
                $guardReasons = @($decision.state.protect_reasons)
            }
            Write-LaunchLog (
                "incompatible api runtime replacement blocked by session guard reason={0} guard_reasons={1}" -f
                $Reason,
                ($guardReasons -join "; ")
            )
            return $false
        }
        return $true
    } catch {
        Write-LaunchLog ("session guard decision failed for incompatible api runtime replacement: {0}" -f $_.Exception.Message)
        return $false
    }
}

function Stop-IncompatibleApiRuntime([string]$Reason) {
    $stopped = @()
    $warnings = @()
    $listeners = @(
        Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue |
            Where-Object { $_.OwningProcess -gt 0 } |
            Select-Object -ExpandProperty OwningProcess -Unique
    )
    foreach ($listenerPid in ($listeners | Sort-Object -Unique)) {
        try {
            Stop-Process -Id $listenerPid -Force -ErrorAction Stop
            $stopped += $listenerPid
        } catch {
            $warnings += ("listener_pid={0}:{1}" -f $listenerPid, $_.Exception.Message)
        }
    }
    foreach ($proc in (Get-ApiWorkspaceProcesses | Sort-Object ProcessId -Descending)) {
        if ($stopped -contains $proc.ProcessId) {
            continue
        }
        try {
            Stop-Process -Id $proc.ProcessId -Force -ErrorAction Stop
            $stopped += $proc.ProcessId
        } catch {
            $warnings += ("process_pid={0}:{1}" -f $proc.ProcessId, $_.Exception.Message)
        }
    }

    $deadline = (Get-Date).AddSeconds(10)
    while ((Get-Date) -lt $deadline) {
        $remaining = @(
            Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue |
                Where-Object { $_.OwningProcess -gt 0 }
        )
        if ($remaining.Count -eq 0) {
            break
        }
        Start-Sleep -Milliseconds 500
    }

    $remaining = @(
        Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue |
            Where-Object { $_.OwningProcess -gt 0 }
    )
    if ($warnings.Count -gt 0) {
        Write-LaunchLog ("incompatible api runtime stop warnings reason={0} warnings={1}" -f $Reason, ($warnings -join " | "))
    }
    if ($remaining.Count -gt 0) {
        Write-LaunchLog ("failed to clear incompatible api runtime reason={0} remaining_listener_pids={1}" -f $Reason, (($remaining | Select-Object -ExpandProperty OwningProcess -Unique) -join ","))
        return $false
    }
    Write-LaunchLog ("stopped incompatible api runtime reason={0} pids={1}" -f $Reason, (($stopped | Sort-Object -Unique) -join ","))
    return $true
}

function Try-ReplaceIncompatibleApiRuntime([string]$Stage) {
    $issue = $script:LastApiCompatibilityIssue
    if ($null -eq $issue) {
        return $false
    }
    $replaceableCodes = @(
        "research_only_runtime",
        "signature_version_mismatch",
        "source_hash_mismatch"
    )
    if ($replaceableCodes -notcontains [string]$issue.code) {
        return $false
    }
    if (-not (Test-SafeApiRuntimeReplacementAllowed -Reason "ensure_api_server_incompatible_runtime")) {
        return $false
    }
    Write-LaunchLog ("api runtime is incompatible during {0}; attempting replacement reason={1}" -f $Stage, [string]$issue.code)
    return (Stop-IncompatibleApiRuntime -Reason ([string]$issue.code))
}

if (-not (Ensure-ExternalGateway)) {
    Write-Error ("External Kiwoom session Gateway is not ready: {0}" -f $GatewayUrl)
    exit 1
}

try {
    if (Wait-ForHealth -timeoutSec 5) {
        if (Test-ReadyApi) {
            exit 0
        }
        if (Try-ReplaceIncompatibleApiRuntime -Stage "initial health probe") {
            Write-LaunchLog "incompatible api runtime was cleared; continuing startup"
        } else {
        Write-LaunchLog "health responded but api readiness contract did not match expected workspace/gateway"
        exit 1
        }
    }
} catch {
}

try {
    $existing = Get-ApiWorkspaceProcesses
    if ($existing) {
        Write-LaunchLog ("api server process already exists pids={0}" -f (($existing | ForEach-Object { $_.ProcessId }) -join ","))
        if (Wait-ForHealth -timeoutSec 20) {
            if (Test-ReadyApi) {
                exit 0
            }
            if (Try-ReplaceIncompatibleApiRuntime -Stage "existing process health probe") {
                Write-LaunchLog "incompatible research-only api runtime was cleared after process probe; continuing startup"
            } else {
            Write-LaunchLog "api server process responded to health but readiness contract did not match expected workspace/gateway"
            exit 1
            }
        }
        Write-LaunchLog "api server process exists but health check did not become ready"
        exit 1
    }
} catch {
    Write-LaunchLog ("existing process probe failed: {0}" -f $_.Exception.Message)
}

if (Test-Path $pythonPath) {
    Write-LaunchLog ("starting api_server.py with external gateway url={0}" -f $GatewayUrl)
    $previousGatewayUrl = $env:KIWOM_SESSION_GATEWAY_URL
    $hadResearchOnlyApi = Test-Path Env:\KIWOM_RESEARCH_ONLY_API
    $previousResearchOnlyApi = if ($hadResearchOnlyApi) { $env:KIWOM_RESEARCH_ONLY_API } else { $null }
    $env:KIWOM_SESSION_GATEWAY_URL = $GatewayUrl
    Remove-Item Env:\KIWOM_RESEARCH_ONLY_API -ErrorAction SilentlyContinue
    try {
        Start-Process -FilePath $pythonPath -ArgumentList "api_server.py" -WorkingDirectory $projectRoot -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog -WindowStyle Hidden | Out-Null
    } finally {
        if ($hadResearchOnlyApi) {
            $env:KIWOM_RESEARCH_ONLY_API = $previousResearchOnlyApi
        } else {
            Remove-Item Env:\KIWOM_RESEARCH_ONLY_API -ErrorAction SilentlyContinue
        }
        if ($null -eq $previousGatewayUrl) {
            Remove-Item Env:\KIWOM_SESSION_GATEWAY_URL -ErrorAction SilentlyContinue
        } else {
            $env:KIWOM_SESSION_GATEWAY_URL = $previousGatewayUrl
        }
    }
    if (Wait-ForHealth -timeoutSec 25) {
        if (Test-ReadyApi) {
            Write-LaunchLog "api server health check became ready"
            exit 0
        }
        Write-LaunchLog "api server started but readiness contract did not match expected workspace/gateway"
        exit 1
    }
    Write-LaunchLog "api server started but health check did not become ready"
    exit 1
}

Write-LaunchLog ("workspace python missing: {0}" -f $pythonPath)
Write-Error ("Workspace Python was not found: {0}" -f $pythonPath)
exit 1
