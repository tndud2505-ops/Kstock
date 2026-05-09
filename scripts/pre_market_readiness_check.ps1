$ErrorActionPreference = "Stop"

$root = "http://127.0.0.1:8000"
$logPath = "C:\DeVelop\KIWOM\tmp\pre_market_readiness_2026-05-08.log"
New-Item -ItemType Directory -Force -Path (Split-Path $logPath) | Out-Null

function Write-Log($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $logPath -Value $line
}

function Get-Json($url) {
    return Invoke-RestMethod -UseBasicParsing -Uri $url -TimeoutSec 15
}

function Post-Json($url, $body) {
    $json = $body | ConvertTo-Json -Compress
    return Invoke-RestMethod -UseBasicParsing -Method Post -Uri $url -ContentType "application/json" -Body $json -TimeoutSec 30
}

try {
    Write-Log "readiness check start"
    $health = Get-Json "$root/health"
    Write-Log ("health ok={0} snapshot_loaded={1} snapshot_items={2}" -f $health.ok, $health.snapshot_loaded, $health.snapshot_items)

    $auth = (Get-Json "$root/api/account/auth-status").data
    Write-Log ("auth connected={0} auth_status={1} account={2} password_configured={3}" -f $auth.connected, $auth.auth_status, $auth.resolved_account_no, $auth.password_configured)

    try {
        $refresh = Post-Json "$root/api/account/refresh" @{}
        $refreshOk = if ($refresh.ok -ne $null) { $refresh.ok } else { $true }
        Write-Log ("refresh posted ok={0}" -f $refreshOk)
    } catch {
        Write-Log ("refresh failed: {0}" -f $_.Exception.Message)
    }

    $overview = (Get-Json "$root/api/account/overview").data
    Write-Log ("overview auth_status={0} deposit={1} orderable={2} total_eval={3}" -f $overview.auth_status, $overview.deposit, $overview.orderable_cash, $overview.total_eval_amount)

    $state = (Get-Json "$root/api/autotrade/state").data
    Write-Log ("state engine={0} mode={1} start_available={2} buy_gate_reason={3}" -f $state.engine_state, $state.mode, $state.start_available, $state.buy_gate_reason)

    $summary = (Get-Json "$root/api/autotrade/summary?limit=10").data
    Write-Log ("summary candidates={0} actionable={1} positions={2} orders={3}" -f $summary.total_candidates, $summary.actionable_count, $summary.position_count, $summary.pending_orders_count)
    Write-Log "readiness check done"
} catch {
    Write-Log ("readiness check fatal: {0}" -f $_.Exception.Message)
    exit 1
}
