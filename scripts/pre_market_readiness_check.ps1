$ErrorActionPreference = "Stop"

$root = "http://127.0.0.1:8000"
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$logPath = Join-Path $projectRoot ("tmp\pre_market_readiness_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
New-Item -ItemType Directory -Force -Path (Split-Path $logPath) | Out-Null
$script:failures = @()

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

function Has-Value($value) {
    if ($null -eq $value) { return $false }
    if ($value -is [string]) { return -not [string]::IsNullOrWhiteSpace($value) }
    return $true
}

function Add-Failure($message) {
    $script:failures += $message
    Write-Log ("FAIL {0}" -f $message)
}

try {
    Write-Log "readiness check start"
    $health = Get-Json "$root/health"
    Write-Log ("health ok={0} snapshot_loaded={1} snapshot_items={2}" -f $health.ok, $health.snapshot_loaded, $health.snapshot_items)
    if (-not $health.ok) { Add-Failure "health.ok=false" }
    if (-not $health.snapshot_loaded) { Add-Failure "snapshot_loaded=false" }
    if (($health.snapshot_items -as [int]) -le 0) { Add-Failure "snapshot_items<=0" }

    $signature = Get-Json "$root/__workspace_signature"
    Write-Log ("workspace_signature owner={0} version={1} pid={2}" -f $signature.owner, $signature.signature_version, $signature.pid)
    if (-not (Has-Value $signature.workspace_signature)) { Add-Failure "__workspace_signature.workspace_signature missing" }
    if ($signature.owner -ne "kiwoom-workspace-api") { Add-Failure "__workspace_signature.owner unexpected" }

    $auth = (Get-Json "$root/api/account/auth-status").data
    Write-Log ("auth connected={0} auth_status={1} server_mode={2} account={3} password_configured={4}" -f $auth.connected, $auth.auth_status, $auth.server_mode, $auth.resolved_account_no, $auth.password_configured)
    if (-not $auth.connected) { Add-Failure "account auth disconnected" }
    if ($auth.server_mode -ne "real") { Add-Failure "server_mode is not real" }
    if (-not (Has-Value $auth.resolved_account_no)) { Add-Failure "resolved_account_no missing" }
    if (-not $auth.password_configured) { Add-Failure "password_configured=false" }
    if ($auth.auth_status -ne "ready") { Add-Failure ("auth_status={0}" -f $auth.auth_status) }
    if (Has-Value $auth.last_error) { Write-Log ("WARN auth last_error={0}" -f $auth.last_error) }

    try {
        $refresh = Post-Json "$root/api/account/refresh" @{}
        $refreshOk = if ($refresh.ok -ne $null) { $refresh.ok } else { $true }
        Write-Log ("refresh posted ok={0}" -f $refreshOk)
        if (-not $refreshOk) { Add-Failure "account refresh returned ok=false" }
    } catch {
        Write-Log ("refresh failed: {0}" -f $_.Exception.Message)
        Add-Failure ("account refresh request failed: {0}" -f $_.Exception.Message)
    }

    $overview = (Get-Json "$root/api/account/overview").data
    Write-Log ("overview auth_status={0} deposit={1} orderable={2} total_eval={3}" -f $overview.auth_status, $overview.deposit, $overview.orderable_cash, $overview.total_eval_amount)
    if ($overview.auth_status -ne "ready") { Add-Failure ("overview auth_status={0}" -f $overview.auth_status) }
    if (-not (Has-Value $overview.deposit)) { Add-Failure "overview.deposit missing" }
    if (-not (Has-Value $overview.orderable_cash)) { Add-Failure "overview.orderable_cash missing" }
    if (-not (Has-Value $overview.withdrawable_cash)) { Add-Failure "overview.withdrawable_cash missing" }
    if (-not (Has-Value $overview.total_eval_amount)) { Add-Failure "overview.total_eval_amount missing" }

    $state = (Get-Json "$root/api/autotrade/state").data
    Write-Log ("state engine={0} mode={1} real_mode_available={2} live_trading_available={3} start_available={4} buy_gate_reason={5}" -f $state.engine_state, $state.mode, $state.real_mode_available, $state.live_trading_available, $state.start_available, $state.buy_gate_reason)
    if (-not $state.live_trading_available) { Add-Failure "live_trading_available=false" }
    if (-not $state.start_available) { Write-Log ("INFO start_available=false reason={0}" -f $state.start_reason) }

    $summary = (Get-Json "$root/api/autotrade/summary?limit=10").data
    $summaryCandidates = $summary.total_candidates
    if ($null -eq $summaryCandidates -and $summary.state) { $summaryCandidates = $summary.state.candidate_count }
    if ($null -eq $summaryCandidates -and $summary.candidate_pool) { $summaryCandidates = @($summary.candidate_pool).Count }
    if ($null -eq $summaryCandidates -and $summary.candidates) { $summaryCandidates = @($summary.candidates).Count }

    $summaryActionable = $summary.actionable_count
    if ($null -eq $summaryActionable -and $summary.state -and $summary.state.last_cycle_summary) {
        $summaryActionable = $summary.state.last_cycle_summary.actionable_count
    }
    if ($null -eq $summaryActionable -and $summary.candidate_pool) {
        $summaryActionable = @($summary.candidate_pool | Where-Object {
            $_.preflight_ready -and (($_.runtime_execution_status -eq "now") -or ($_.execution_status -eq "now"))
        }).Count
    }

    $summaryPositions = $summary.position_count
    if ($null -eq $summaryPositions -and $summary.positions) { $summaryPositions = @($summary.positions).Count }
    if ($null -eq $summaryPositions -and $summary.state) { $summaryPositions = $summary.state.positions_open }

    $summaryPendingOrders = $summary.pending_orders_count
    if ($null -eq $summaryPendingOrders -and $summary.state) { $summaryPendingOrders = $summary.state.pending_orders_count }
    if ($null -eq $summaryPendingOrders -and $summary.live_pending_orders) { $summaryPendingOrders = @($summary.live_pending_orders).Count }

    Write-Log ("summary candidates={0} actionable={1} positions={2} orders={3}" -f $summaryCandidates, $summaryActionable, $summaryPositions, $summaryPendingOrders)
    if ($script:failures.Count -gt 0) {
        Write-Log ("readiness check failed count={0}" -f $script:failures.Count)
        exit 1
    }
    Write-Log "readiness check passed"
} catch {
    Write-Log ("readiness check fatal: {0}" -f $_.Exception.Message)
    exit 1
}
