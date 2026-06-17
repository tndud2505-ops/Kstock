param(
    [string]$RootUrl = "http://127.0.0.1:8000",
    [int]$TimeoutSec = 1200
)

$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$logPath = Join-Path $projectRoot ("tmp\autotrade_scan_refresh_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
New-Item -ItemType Directory -Force -Path (Split-Path $logPath) | Out-Null

function Write-Log($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8
}

try {
    $root = $RootUrl.TrimEnd("/")
    Write-Log ("scan refresh begin root={0} timeout_sec={1}" -f $root, $TimeoutSec)
    $response = Invoke-RestMethod `
        -UseBasicParsing `
        -Method Post `
        -Uri "$root/api/autotrade/refresh-scan" `
        -TimeoutSec $TimeoutSec

    $payload = if ($response.data) { $response.data } else { $response }
    $state = $payload.state
    $scan = $payload.scan_refresh
    Write-Log (
        "scan refresh done ok={0} refreshed={1} state_scan_fresh={2} snapshot={3} error={4}" -f
        $response.ok,
        $scan.refreshed,
        $state.real_scan_fresh,
        $state.snapshot_scanned_at,
        $scan.error
    )
    $response | ConvertTo-Json -Depth 12
} catch {
    Write-Log ("scan refresh failed: {0}" -f $_.Exception.Message)
    Write-Output ("blocked: {0}" -f $_.Exception.Message)
    exit 1
}
