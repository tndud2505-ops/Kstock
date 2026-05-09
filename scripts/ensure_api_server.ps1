$ErrorActionPreference = "SilentlyContinue"

$projectRoot = "C:\DeVelop\KIWOM"
$pythonPath = Join-Path $projectRoot ".venv\Scripts\python.exe"
$stdoutLog = Join-Path $projectRoot "tmp\api_server_stdout.log"
$stderrLog = Join-Path $projectRoot "tmp\api_server_stderr.log"

New-Item -ItemType Directory -Force -Path (Join-Path $projectRoot "tmp") | Out-Null

try {
    $response = Invoke-WebRequest -Uri "http://127.0.0.1:8000/health" -UseBasicParsing -TimeoutSec 5
    if ($response.StatusCode -eq 200) {
        exit 0
    }
} catch {
}

if (Test-Path $pythonPath) {
    Start-Process -FilePath $pythonPath -ArgumentList "api_server.py" -WorkingDirectory $projectRoot -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog | Out-Null
}
