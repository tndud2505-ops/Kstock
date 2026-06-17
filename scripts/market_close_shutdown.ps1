$ErrorActionPreference = "SilentlyContinue"

$projectRoot = if ($PSScriptRoot) {
    Split-Path -Parent $PSScriptRoot
} else {
    Convert-Path "."
}
$logDir = Join-Path $projectRoot "tmp"
$logPath = Join-Path $logDir "market_close_shutdown.log"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

function Write-Log {
    param([string]$Message)
    $stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss K"
    Add-Content -Path $logPath -Value "[$stamp] $Message"
}

Write-Log "Market-close shutdown task started."

try {
    $body = @{
        source = "market_close_shutdown"
        reason = "scheduled_market_close_shutdown"
    } | ConvertTo-Json -Compress
    Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/autotrade/stop" -Method Post -UseBasicParsing -ContentType "application/json" -Body $body | Out-Null
    Write-Log "Autotrade stop request sent."
} catch {
    Write-Log "Autotrade stop request failed or server unavailable."
}

Start-Sleep -Seconds 10
Write-Log "Issuing immediate shutdown."
shutdown.exe /s /t 0 /f
