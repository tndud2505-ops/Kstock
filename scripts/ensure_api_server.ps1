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
$stdoutLog = Join-Path $projectRoot "tmp\api_server_stdout.log"
$stderrLog = Join-Path $projectRoot "tmp\api_server_stderr.log"
$launchLog = Join-Path $projectRoot "tmp\ensure_api_server_launch.log"
$startGatewayScript = Join-Path $projectRoot "scripts\start_kiwoom_session_gateway.ps1"

New-Item -ItemType Directory -Force -Path (Join-Path $projectRoot "tmp") | Out-Null

function Write-LaunchLog($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $launchLog -Value $line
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

function Test-WorkspaceSignature() {
    try {
        $signature = Invoke-RestMethod -Uri "http://127.0.0.1:8000/__workspace_signature" -UseBasicParsing -TimeoutSec 5
        if ($null -eq $signature) { return $false }
        if ($signature.owner -ne "kiwoom-workspace-api") { return $false }
        if ([string]$signature.project_root -ne $projectRoot) { return $false }
        if ([string]$signature.api_entry -ne $apiEntry) { return $false }
        if ([string]$signature.platform_api_entry -ne $platformApiEntry) { return $false }
        if ([string]$signature.python_executable -ne $pythonPath) { return $false }
        return $true
    } catch {
        return $false
    }
}

function Test-ExternalGatewayBinding() {
    if ((-not $RequireExternalGateway) -and [string]::IsNullOrWhiteSpace($GatewayUrl)) {
        return $true
    }
    try {
        $status = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/gateway/status" -UseBasicParsing -TimeoutSec 5
        $data = $status.data
        if ($null -eq $data) {
            $data = $status
        }
        if ($null -eq $data) {
            return $false
        }
        return ([string]$data.source -eq "external_session_gateway")
    } catch {
        return $false
    }
}

function Test-ReadyApi() {
    if (-not (Test-WorkspaceSignature)) {
        Write-LaunchLog "api server workspace signature did not match expected workspace"
        return $false
    }
    if (-not (Test-ExternalGatewayBinding)) {
        Write-LaunchLog ("api server is not bound to external session gateway url={0}" -f $GatewayUrl)
        return $false
    }
    return $true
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
        Write-LaunchLog "health responded but api readiness contract did not match expected workspace/gateway"
        exit 1
    }
} catch {
}

try {
    $existing = Get-CimInstance Win32_Process -ErrorAction Stop | Where-Object {
        $_.Name -like "python*.exe" -and
        $_.CommandLine -like "*api_server.py*" -and
        (
            ([string]$_.ExecutablePath -eq $pythonPath) -or
            ([string]$_.CommandLine -like "*$projectRoot*")
        )
    }
    if ($existing) {
        Write-LaunchLog ("api server process already exists pids={0}" -f (($existing | ForEach-Object { $_.ProcessId }) -join ","))
        if (Wait-ForHealth -timeoutSec 20) {
            if (Test-ReadyApi) {
                exit 0
            }
            Write-LaunchLog "api server process responded to health but readiness contract did not match expected workspace/gateway"
            exit 1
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
    $env:KIWOM_SESSION_GATEWAY_URL = $GatewayUrl
    try {
        Start-Process -FilePath $pythonPath -ArgumentList "api_server.py" -WorkingDirectory $projectRoot -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog -WindowStyle Hidden | Out-Null
    } finally {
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
