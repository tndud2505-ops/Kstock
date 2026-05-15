$ErrorActionPreference = "SilentlyContinue"

$projectRoot = "C:\DeVelop\KIWOM"
$pythonPath = Join-Path $projectRoot ".venv\Scripts\python.exe"
$apiEntry = Join-Path $projectRoot "api_server.py"
$platformApiEntry = Join-Path $projectRoot "platform\api\api_server.py"
$stdoutLog = Join-Path $projectRoot "tmp\api_server_stdout.log"
$stderrLog = Join-Path $projectRoot "tmp\api_server_stderr.log"
$launchLog = Join-Path $projectRoot "tmp\ensure_api_server_launch.log"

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

try {
    if (Wait-ForHealth -timeoutSec 5) {
        if (Test-WorkspaceSignature) {
            exit 0
        }
        Write-LaunchLog "health responded but workspace signature did not match expected workspace"
        exit 1
    }
} catch {
}

try {
    $existing = Get-CimInstance Win32_Process -ErrorAction Stop | Where-Object {
        $_.Name -like "python*.exe" -and $_.CommandLine -like "*api_server.py*"
    }
    if ($existing) {
        Write-LaunchLog ("api server process already exists pids={0}" -f (($existing | ForEach-Object { $_.ProcessId }) -join ","))
        if (Wait-ForHealth -timeoutSec 20) {
            if (Test-WorkspaceSignature) {
                exit 0
            }
            Write-LaunchLog "api server process responded to health but workspace signature did not match expected workspace"
            exit 1
        }
        Write-LaunchLog "api server process exists but health check did not become ready"
        exit 1
    }
} catch {
    Write-LaunchLog ("existing process probe failed: {0}" -f $_.Exception.Message)
}

if (Test-Path $pythonPath) {
    Write-LaunchLog "starting api_server.py"
    Start-Process -FilePath $pythonPath -ArgumentList "api_server.py" -WorkingDirectory $projectRoot -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog -WindowStyle Hidden | Out-Null
    if (Wait-ForHealth -timeoutSec 25) {
        if (Test-WorkspaceSignature) {
            Write-LaunchLog "api server health check became ready"
            exit 0
        }
        Write-LaunchLog "api server started but workspace signature did not match expected workspace"
        exit 1
    }
    Write-LaunchLog "api server started but health check did not become ready"
    exit 1
}

Write-LaunchLog ("workspace python missing: {0}" -f $pythonPath)
Write-Error ("Workspace Python was not found: {0}" -f $pythonPath)
exit 1
