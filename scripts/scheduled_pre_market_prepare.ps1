param(
    [int]$ScanLimit = 0
)

$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$rootUrl = "http://127.0.0.1:8000"
$logPath = Join-Path $projectRoot ("tmp\scheduled_pre_market_prepare_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
New-Item -ItemType Directory -Force -Path (Split-Path $logPath) | Out-Null

function Write-Log($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $logPath -Value $line
}

function Invoke-JsonPost($url, $body) {
    $json = $body | ConvertTo-Json -Compress
    return Invoke-RestMethod -UseBasicParsing -Method Post -Uri $url -ContentType "application/json" -Body $json -TimeoutSec 60
}

try {
    Write-Log ("prepare begin scan_limit={0}" -f $ScanLimit)

    & (Join-Path $projectRoot "scripts\ensure_api_server.ps1")
    & (Join-Path $projectRoot "scripts\enable_kiwoom_auto_login.ps1") -StartNow | Out-Null
    & (Join-Path $projectRoot "scripts\prepare_kiwoom_account_session.ps1") -MaxAttempts 3 -RetryDelaySec 10 -PersistCredentials
    $prepareExit = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    Write-Log ("account prepare exit={0}" -f $prepareExit)

    try {
        $refresh = Invoke-JsonPost "$rootUrl/api/account/refresh" @{}
        Write-Log ("account refresh ok={0}" -f $refresh.ok)
    } catch {
        Write-Log ("account refresh failed: {0}" -f $_.Exception.Message)
    }

    if ($ScanLimit -ge 0) {
        $python = Join-Path $projectRoot ".venv\Scripts\python.exe"
        if (-not (Test-Path $python)) {
            $python = "python"
        }
        Write-Log ("real scan start limit={0}" -f $(if ($ScanLimit -gt 0) { $ScanLimit } else { "FULL" }))
        if ($ScanLimit -gt 0) {
            & $python (Join-Path $projectRoot "scripts\run_real_scan.py") --limit $ScanLimit 2>&1 | ForEach-Object { Write-Log ("scan: {0}" -f $_) }
        } else {
            & $python (Join-Path $projectRoot "scripts\run_real_scan.py") 2>&1 | ForEach-Object { Write-Log ("scan: {0}" -f $_) }
        }
        $scanExit = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
        Write-Log ("real scan exit={0}" -f $scanExit)
        if ($scanExit -ne 0) {
            throw ("real scan failed with exit code {0}" -f $scanExit)
        }
    } else {
        Write-Log "real scan skipped because scan_limit<0"
    }

    try {
        $state = Invoke-RestMethod -UseBasicParsing -Uri "$rootUrl/api/autotrade/state" -TimeoutSec 30
        $data = if ($state.data) { $state.data } else { $state }
        Write-Log ("state engine={0} mode={1} live_available={2} start_available={3} reason={4}" -f $data.engine_state, $data.mode, $data.live_trading_available, $data.start_available, $data.start_reason)
    } catch {
        Write-Log ("state check failed: {0}" -f $_.Exception.Message)
    }

    Write-Log "prepare done"
} catch {
    Write-Log ("prepare failed: {0}" -f $_.Exception.Message)
    exit 1
}
