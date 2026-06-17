param(
    [ValidateSet("status", "prepare", "safe-start", "stop", "pause-new-buys", "resume-new-buys", "audit", "restart-server", "doctor", "arm-live-orders")]
    [string]$Command = "status",
    [string]$RootUrl = "http://127.0.0.1:8000",
    [switch]$ForceSessionRestart,
    [int]$MaxOrderQty = 0,
    [double]$MaxOrderValue = 0,
    [switch]$Json
)

$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$tmpDir = Join-Path $projectRoot "tmp"
$debugDir = Join-Path $projectRoot "cache\debug"
$logPath = Join-Path $tmpDir ("discord_autotrade_ops_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
$eventPath = Join-Path $debugDir "discord_ops.jsonl"

New-Item -ItemType Directory -Force -Path $tmpDir | Out-Null
New-Item -ItemType Directory -Force -Path $debugDir | Out-Null

$sessionGuardScript = Join-Path $projectRoot "scripts\session_guard.ps1"
if (Test-Path -LiteralPath $sessionGuardScript) {
    . $sessionGuardScript
}

function ConvertTo-CompactJson($value, [int]$Depth = 10) {
    return ($value | ConvertTo-Json -Depth $Depth -Compress)
}

function Write-Log($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try {
            Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8
            return
        } catch {
            Start-Sleep -Milliseconds (50 * $attempt)
        }
    }
}

function Write-Event($command, $status, $details) {
    $payload = [ordered]@{
        ts = (Get-Date).ToString("o")
        source = "discord_autotrade_ops"
        command = $command
        status = $status
        details = $details
    }
    $line = ConvertTo-CompactJson $payload 12
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try {
            Add-Content -LiteralPath $eventPath -Value $line -Encoding UTF8
            return
        } catch {
            Start-Sleep -Milliseconds (50 * $attempt)
        }
    }
}

function Invoke-ApiGet($path, [int]$TimeoutSec = 15) {
    return Invoke-RestMethod -UseBasicParsing -Uri "$RootUrl$path" -TimeoutSec $TimeoutSec
}

function Invoke-Step($name, [scriptblock]$Body) {
    Write-Log ("step begin {0}" -f $name)
    try {
        $value = & $Body
        Write-Log ("step done {0}" -f $name)
        return [ordered]@{
            ok = $true
            value = $value
            error = $null
        }
    } catch {
        Write-Log ("step failed {0}: {1}" -f $name, $_.Exception.Message)
        return [ordered]@{
            ok = $false
            value = $null
            error = $_.Exception.Message
        }
    }
}

function Invoke-ApiPost($path, $body = @{}, [int]$TimeoutSec = 30) {
    $jsonBody = $body | ConvertTo-Json -Compress
    return Invoke-RestMethod -UseBasicParsing -Method Post -Uri "$RootUrl$path" -ContentType "application/json" -Body $jsonBody -TimeoutSec $TimeoutSec
}

function Read-ChildRedirect([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) {
        return ""
    }
    $raw = Get-Content -LiteralPath $Path -Raw -Encoding UTF8
    if ($null -eq $raw) {
        return ""
    }
    return ([string]$raw).Trim()
}

function Invoke-ChildScript($scriptPath, [string[]]$Arguments = @(), [int]$TimeoutSec = 300) {
    function Quote-Arg([string]$value) {
        if ($null -eq $value) {
            return '""'
        }
        return '"' + ($value -replace '"', '\"') + '"'
    }
    function Quote-CmdArg([string]$value) {
        if ($null -eq $value) {
            return '""'
        }
        return '"' + ($value -replace '"', '\"') + '"'
    }

    $argList = @(
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        $scriptPath
    ) + $Arguments
    $argString = (($argList | ForEach-Object { Quote-CmdArg ([string]$_) }) -join " ")
    $runId = [guid]::NewGuid().ToString("N")
    $cmdPath = Join-Path $tmpDir ("discord_child_{0}.cmd" -f $runId)
    $stdoutPath = Join-Path $tmpDir ("discord_child_stdout_{0}.log" -f $runId)
    $stderrPath = Join-Path $tmpDir ("discord_child_stderr_{0}.log" -f $runId)
    $cmdLines = @(
        "@echo off",
        ("powershell.exe {0} 1> {1} 2> {2}" -f $argString, (Quote-CmdArg $stdoutPath), (Quote-CmdArg $stderrPath)),
        "exit /b %ERRORLEVEL%"
    )
    Set-Content -LiteralPath $cmdPath -Value $cmdLines -Encoding ASCII

    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $cmdPath
    $psi.Arguments = ""
    $psi.WorkingDirectory = $projectRoot
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $false
    $psi.RedirectStandardError = $false

    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo = $psi
    try {
        [void]$proc.Start()
        if (-not $proc.WaitForExit($TimeoutSec * 1000)) {
            try { $proc.Kill() } catch {}
            throw ("script timed out: {0}" -f $scriptPath)
        }
        $proc.WaitForExit()
        $proc.Refresh()
        $exitCode = [int]$proc.ExitCode
        return [ordered]@{
            exit_code = $exitCode
            stdout = Read-ChildRedirect $stdoutPath
            stderr = Read-ChildRedirect $stderrPath
        }
    } finally {
        try { $proc.Dispose() } catch {}
        Remove-Item -LiteralPath $cmdPath, $stdoutPath, $stderrPath -Force -ErrorAction SilentlyContinue
    }
}

function Ensure-ApiServer() {
    $script = Join-Path $projectRoot "scripts\ensure_api_server.ps1"
    $result = Invoke-ChildScript -scriptPath $script -TimeoutSec 90
    Write-Log ("ensure_api_server exit_code={0}" -f $result.exit_code)
    return $result
}

function Get-Data($response) {
    if ($null -ne $response.data) {
        return $response.data
    }
    return $response
}

function Get-SafeStateSnapshot() {
    $health = $null
    $auth = $null
    $state = $null
    $summary = $null
    $gateway = $null
    $errors = @()

    try { $health = Invoke-ApiGet "/health" } catch { $errors += ("health: {0}" -f $_.Exception.Message) }
    try { $auth = Get-Data (Invoke-ApiGet "/api/account/auth-status") } catch { $errors += ("auth-status: {0}" -f $_.Exception.Message) }
    try { $state = Get-Data (Invoke-ApiGet "/api/autotrade/state") } catch { $errors += ("autotrade-state: {0}" -f $_.Exception.Message) }
    try { $summary = Get-Data (Invoke-ApiGet "/api/autotrade/summary?limit=10") } catch { $errors += ("autotrade-summary: {0}" -f $_.Exception.Message) }
    try { $gateway = Get-Data (Invoke-ApiGet "/api/gateway/status") } catch { $errors += ("gateway-status: {0}" -f $_.Exception.Message) }

    $liveBlockers = @()
    if ($state -and $state.real_readiness -and $state.real_readiness.live_blockers) {
        $liveBlockers = @($state.real_readiness.live_blockers)
    } elseif ($state -and $state.readiness -and $state.readiness.live_blockers) {
        $liveBlockers = @($state.readiness.live_blockers)
    }
    if ($state -and (-not $state.start_available) -and $state.start_reason) {
        $startReason = [string]$state.start_reason
        $buyWindowClosedOnly = (
            (-not [bool]$state.buy_window_open) -and
            [bool]$state.live_trading_available -and
            ($startReason -match "buy window|outside the buy window")
        )
        if (-not $buyWindowClosedOnly) {
            $liveBlockers += ("start blocked: {0}" -f $startReason)
        }
    }
    if ($auth -and (-not $auth.connected)) {
        $liveBlockers += "account disconnected"
    }
    if ($auth -and (($auth.server_mode -eq "simulation") -or ($auth.auth_status -eq "simulation"))) {
        $liveBlockers += "Kiwoom is connected to the simulation server. Close Kiwoom/OpenAPI and log in to the live server before real trading."
    }
    if ($auth -and (-not $auth.password_configured)) {
        $liveBlockers += "account password not configured"
    }
    if ($auth -and (-not $auth.financial_snapshot_ready)) {
        $liveBlockers += "financial snapshot not ready"
    }
    if ($health -and $health.snapshot_is_stale) {
        $liveBlockers += ("scan snapshot stale: {0} minutes old" -f $health.snapshot_age_minutes)
    }
    if ($state -and (-not [bool]$state.live_trading_available) -and $state.live_trading_reason) {
        $liveBlockers += [string]$state.live_trading_reason
    }
    $workingLiveOrdersCount = 0
    if ($state) {
        if ($null -ne $state.working_live_orders_count) {
            $workingLiveOrdersCount = [int]$state.working_live_orders_count
        } elseif ($null -ne $state.live_open_orders_count) {
            $workingLiveOrdersCount = [int]$state.live_open_orders_count
        }
    }
    if ($state -and ($workingLiveOrdersCount -gt 0)) {
        $liveBlockers += "live working orders remain"
    }
    if ($gateway -and ([string]$gateway.source -eq "external_session_gateway")) {
        if (-not [bool]$gateway.connected) {
            $liveBlockers += "external gateway disconnected"
        }
        $gatewayCapabilities = if ($gateway.capabilities) { $gateway.capabilities } else { $null }
        if ($gatewayCapabilities -and (-not [bool]$gatewayCapabilities.order_submit)) {
            $liveBlockers += "external gateway live order submission is not enabled"
        }
    }
    $pauseMarker = Join-Path $tmpDir "auto_prepare.paused"
    if (Test-Path -LiteralPath $pauseMarker) {
        $liveBlockers += "auto prepare paused"
    }

    return [ordered]@{
        generated_at = (Get-Date).ToString("o")
        health = if ($health) {
            [ordered]@{
                ok = $health.ok
                snapshot_loaded = $health.snapshot_loaded
                snapshot_items = $health.snapshot_items
                snapshot_data_status = $health.snapshot_data_status
                snapshot_age_minutes = $health.snapshot_age_minutes
                snapshot_is_stale = [bool]$health.snapshot_is_stale
            }
        } else { $null }
        account = if ($auth) {
            [ordered]@{
                connected = [bool]$auth.connected
                auth_status = $auth.auth_status
                server_mode = $auth.server_mode
                account = $auth.resolved_account_no
                password_configured = [bool]$auth.password_configured
                financial_snapshot_ready = [bool]$auth.financial_snapshot_ready
                orderable_cash = $auth.orderable_cash
                deposit = $auth.deposit
                last_error = $auth.last_error
            }
        } else { $null }
        autotrade = if ($state) {
            [ordered]@{
                engine_state = $state.engine_state
                mode = $state.mode
                live_ready = if ($state.readiness) { [bool]$state.readiness.live_ready } else { $false }
                real_live_ready = if ($state.real_readiness) { [bool]$state.real_readiness.live_ready } else { $false }
                live_trading_available = [bool]$state.live_trading_available
                live_trading_reason = $state.live_trading_reason
                start_available = [bool]$state.start_available
                start_reason = $state.start_reason
                buy_window_open = [bool]$state.buy_window_open
                buy_gate_reason = $state.buy_gate_reason
                candidate_count = $state.candidate_count
                pending_orders_count = $state.pending_orders_count
                working_live_orders_count = $state.working_live_orders_count
                live_positions_count = $state.live_positions_count
                live_open_orders_count = $state.live_open_orders_count
                real_live_blockers = if ($state.real_readiness -and $state.real_readiness.live_blockers) { @($state.real_readiness.live_blockers) } else { @() }
                last_cycle_at = $state.last_cycle_at
                last_cycle_status = $state.last_cycle_status
                last_cycle_error = $state.last_cycle_error
            }
        } else { $null }
        gateway = if ($gateway) {
            $gatewayCapabilities = if ($gateway.capabilities) { $gateway.capabilities } else { $null }
            [ordered]@{
                source = $gateway.source
                connected = [bool]$gateway.connected
                session_id = $gateway.session_id
                order_submit = if ($gatewayCapabilities) { [bool]$gatewayCapabilities.order_submit } else { $false }
            }
        } else { $null }
        summary = if ($summary) {
            [ordered]@{
                total_candidates = $summary.total_candidates
                actionable_count = $summary.actionable_count
                position_count = $summary.position_count
                pending_orders_count = $summary.pending_orders_count
            }
        } else { $null }
        blockers = @($liveBlockers | Where-Object { -not [string]::IsNullOrWhiteSpace([string]$_) } | Select-Object -Unique)
        errors = $errors
        logs = [ordered]@{
            command_log = $logPath
            command_events = $eventPath
            api_stdout = (Join-Path $tmpDir "api_server_stdout.log")
            api_stderr = (Join-Path $tmpDir "api_server_stderr.log")
            autotrade_loop = (Join-Path $debugDir "autotrade_loop.jsonl")
            autotrade_decision = (Join-Path $debugDir "autotrade_decision.jsonl")
            orders = (Join-Path $projectRoot "cache\orders.json")
        }
    }
}

function Get-AuditSnapshot() {
    $ordersPath = Join-Path $projectRoot "cache\orders.json"
    $loopPath = Join-Path $debugDir "autotrade_loop.jsonl"
    $decisionPath = Join-Path $debugDir "autotrade_decision.jsonl"
    $accountPath = Join-Path $debugDir "account_service.jsonl"
    $orders = @()
    $orderError = $null

    try {
        if (Test-Path $ordersPath) {
            $ordersDb = Get-Content -LiteralPath $ordersPath -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($ordersDb.orders) {
                $orders = @($ordersDb.orders)
            }
        }
    } catch {
        $orderError = $_.Exception.Message
    }

    $today = (Get-Date).ToString("yyyy-MM-dd")
    $todayOrders = @($orders | Where-Object {
        $ts = ""
        if ($_.ts) {
            $ts = [string]$_.ts
        } elseif ($_.created_at) {
            $ts = [string]$_.created_at
        }
        $ts.StartsWith($today)
    })

    return [ordered]@{
        generated_at = (Get-Date).ToString("o")
        orders_total = $orders.Count
        orders_today = $todayOrders.Count
        latest_orders = @($orders | Select-Object -Last 10)
        order_error = $orderError
        tails = [ordered]@{
            autotrade_loop = if (Test-Path $loopPath) { @(Get-Content -LiteralPath $loopPath -Tail 20 -Encoding UTF8) } else { @() }
            autotrade_decision = if (Test-Path $decisionPath) { @(Get-Content -LiteralPath $decisionPath -Tail 20 -Encoding UTF8) } else { @() }
            account_service = if (Test-Path $accountPath) { @(Get-Content -LiteralPath $accountPath -Tail 10 -Encoding UTF8) } else { @() }
        }
        logs = [ordered]@{
            orders = $ordersPath
            autotrade_loop = $loopPath
            autotrade_decision = $decisionPath
            account_service = $accountPath
        }
    }
}

function Get-LightAuditSnapshot() {
    $ordersPath = Join-Path $projectRoot "cache\orders.json"
    $ordersCount = 0
    $ordersToday = 0
    $orderError = $null
    try {
        if (Test-Path $ordersPath) {
            $ordersDb = Get-Content -LiteralPath $ordersPath -Raw -Encoding UTF8 | ConvertFrom-Json
            $orders = @()
            if ($ordersDb.orders) {
                $orders = @($ordersDb.orders)
            }
            $ordersCount = $orders.Count
            $today = (Get-Date).ToString("yyyy-MM-dd")
            $ordersToday = @($orders | Where-Object {
                $ts = ""
                if ($_.ts) {
                    $ts = [string]$_.ts
                } elseif ($_.created_at) {
                    $ts = [string]$_.created_at
                }
                $ts.StartsWith($today)
            }).Count
        }
    } catch {
        $orderError = $_.Exception.Message
    }
    return [ordered]@{
        generated_at = (Get-Date).ToString("o")
        orders_total = $ordersCount
        orders_today = $ordersToday
        order_error = $orderError
        logs = [ordered]@{
            orders = $ordersPath
            autotrade_loop = (Join-Path $debugDir "autotrade_loop.jsonl")
            autotrade_decision = (Join-Path $debugDir "autotrade_decision.jsonl")
            account_service = (Join-Path $debugDir "account_service.jsonl")
        }
    }
}

function Get-SchedulerSnapshot() {
    $taskText = ""
    try {
        $taskText = (schtasks /Query /TN "KIWOM Auto Prepare Elevated" /V /FO LIST 2>&1) -join "`n"
    } catch {
        $taskText = ("task query failed: {0}" -f $_.Exception.Message)
    }
    $automationRoot = Join-Path $env:USERPROFILE ".codex\automations"
    $automationFiles = @()
    if (Test-Path $automationRoot) {
        $automationFiles = @(Get-ChildItem -Path $automationRoot -Recurse -Filter "automation.toml" | ForEach-Object {
            [ordered]@{
                path = $_.FullName
                active = (Select-String -LiteralPath $_.FullName -Pattern 'status = "ACTIVE"' -Quiet)
            }
        })
    }
    return [ordered]@{
        auto_prepare_task = $taskText
        automations = $automationFiles
    }
}

function Get-ConfiguredLiveOrderCaps() {
    $qtySource = "default"
    $valueSource = "default"

    if ($MaxOrderQty -gt 0) {
        $resolvedQty = [int]$MaxOrderQty
        $qtySource = "argument"
    } elseif (-not [string]::IsNullOrWhiteSpace([string]$env:KIWOM_GATEWAY_MAX_ORDER_QTY)) {
        try {
            $resolvedQty = [int][string]$env:KIWOM_GATEWAY_MAX_ORDER_QTY
            $qtySource = "env"
        } catch {
            throw "KIWOM_GATEWAY_MAX_ORDER_QTY must be a positive integer."
        }
    } else {
        $resolvedQty = 10000
    }

    if ($MaxOrderValue -gt 0) {
        $resolvedValue = [double]$MaxOrderValue
        $valueSource = "argument"
    } elseif (-not [string]::IsNullOrWhiteSpace([string]$env:KIWOM_GATEWAY_MAX_ORDER_VALUE)) {
        try {
            $resolvedValue = [double][string]$env:KIWOM_GATEWAY_MAX_ORDER_VALUE
            $valueSource = "env"
        } catch {
            throw "KIWOM_GATEWAY_MAX_ORDER_VALUE must be a positive number."
        }
    } else {
        $resolvedValue = 1500000.0
    }

    if ($resolvedQty -le 0) {
        throw "positive max_order_qty is required before live order arm."
    }
    if ($resolvedValue -le 0) {
        throw "positive max_order_value is required before live order arm."
    }

    return [ordered]@{
        max_order_qty = $resolvedQty
        max_order_value = $resolvedValue
        max_order_qty_source = $qtySource
        max_order_value_source = $valueSource
    }
}

function Get-ArmLiveOrderEnsureAssessment($ensure, $snapshot, $gatewayStatus) {
    $runtimeApiHealthy = (
        $snapshot -and
        $snapshot.health -and
        [bool]$snapshot.health.ok -and
        $snapshot.account -and
        [bool]$snapshot.account.connected -and
        $gatewayStatus -and
        [bool]$gatewayStatus.connected -and
        ([string]$gatewayStatus.source -eq "external_session_gateway")
    )

    $softFailure = (($ensure.exit_code -ne 0) -and $runtimeApiHealthy)
    $ready = (($ensure.exit_code -eq 0) -or $softFailure)
    $reason = ""
    if ($softFailure) {
        $reason = "ensure_api_server nonzero was ignored because runtime API/gateway probes were already healthy"
    }

    return [ordered]@{
        ready = [bool]$ready
        soft_failed = [bool]$softFailure
        runtime_api_healthy = [bool]$runtimeApiHealthy
        reason = $reason
    }
}

function Write-Result($result) {
    if ($Json) {
        Write-Output (ConvertTo-CompactJson $result 14)
        return
    }
    Write-Output ("command: {0}" -f $result.command)
    Write-Output ("ok: {0}" -f $result.ok)
    if ($result.message) {
        Write-Output ("message: {0}" -f $result.message)
    }
    if ($result.snapshot) {
        $snapshot = $result.snapshot
        if ($snapshot.account) {
            Write-Output ("account: connected={0}, server={1}, status={2}, account={3}, password={4}, snapshot={5}, orderable={6}" -f $snapshot.account.connected, $snapshot.account.server_mode, $snapshot.account.auth_status, $snapshot.account.account, $snapshot.account.password_configured, $snapshot.account.financial_snapshot_ready, $snapshot.account.orderable_cash)
        }
        if ($snapshot.autotrade) {
            Write-Output ("autotrade: engine={0}, mode={1}, live_ready={2}, start_available={3}, reason={4}" -f $snapshot.autotrade.engine_state, $snapshot.autotrade.mode, $snapshot.autotrade.live_ready, $snapshot.autotrade.start_available, $snapshot.autotrade.start_reason)
        }
        if ($snapshot.blockers -and $snapshot.blockers.Count -gt 0) {
            Write-Output "blockers:"
            foreach ($blocker in $snapshot.blockers) {
                Write-Output ("- {0}" -f $blocker)
            }
        }
        if ($snapshot.errors -and $snapshot.errors.Count -gt 0) {
            Write-Output "errors:"
            foreach ($err in $snapshot.errors) {
                Write-Output ("- {0}" -f $err)
            }
        }
        if ($snapshot.logs) {
            Write-Output ("logs: {0}; {1}; {2}" -f $snapshot.logs.command_log, $snapshot.logs.autotrade_loop, $snapshot.logs.autotrade_decision)
        }
    }
}

Write-Log ("command begin {0}" -f $Command)

$status = "ok"
$message = ""
$details = [ordered]@{}

try {
    switch ($Command) {
        "status" {
            $snapshot = Get-SafeStateSnapshot
            $message = "status collected"
            $details = $snapshot
        }
        "prepare" {
            $enableScript = Join-Path $projectRoot "scripts\enable_kiwoom_auto_login.ps1"
            $enable = Invoke-ChildScript -scriptPath $enableScript -Arguments @("-StartNow") -TimeoutSec 60
            $ensure = Ensure-ApiServer
            $prepareScript = Join-Path $projectRoot "scripts\prepare_kiwoom_account_session.ps1"
            $prepare = Invoke-ChildScript -scriptPath $prepareScript -Arguments @("-MaxAttempts", "1", "-RetryDelaySec", "5", "-PersistCredentials") -TimeoutSec 180
            $snapshot = Get-SafeStateSnapshot
            $status = if (($enable.exit_code -eq 0) -and ($ensure.exit_code -eq 0) -and ($prepare.exit_code -eq 0) -and $snapshot.account -and $snapshot.account.auth_status -eq "ready") { "ok" } else { "blocked" }
            $message = ("prepare enable_exit={0}; prepare_exit={1}" -f $enable.exit_code, $prepare.exit_code)
            $details = [ordered]@{ enable_auto_login = $enable; ensure = $ensure; prepare = $prepare; snapshot = $snapshot }
        }
        "safe-start" {
            $ensure = Ensure-ApiServer
            $startScript = Join-Path $projectRoot "scripts\conditional_real_autotrade_start.ps1"
            $start = Invoke-ChildScript -scriptPath $startScript -TimeoutSec 180
            $snapshot = Get-SafeStateSnapshot
            $status = if (($ensure.exit_code -eq 0) -and ($start.exit_code -eq 0)) { "ok" } else { "blocked" }
            $message = ("safe-start exit_code={0}; never forced readiness" -f $start.exit_code)
            $details = [ordered]@{ ensure = $ensure; safe_start = $start; snapshot = $snapshot }
        }
        "stop" {
            $null = Ensure-ApiServer
            $stop = Get-Data (Invoke-ApiPost "/api/autotrade/stop" @{
                source = "discord_autotrade_ops"
                reason = "discord_stop_command"
            })
            $snapshot = Get-SafeStateSnapshot
            $message = "engine stop requested; submitted live orders are not cancelled by this command"
            $details = [ordered]@{ stop = $stop; snapshot = $snapshot }
        }
        "pause-new-buys" {
            $null = Ensure-ApiServer
            $pause = Get-Data (Invoke-ApiPost "/api/autotrade/new-buys-pause" @{
                enabled = $true
                reason = "discord_operator_risk_exit"
                source = "discord_autotrade_ops"
            })
            $snapshot = Get-SafeStateSnapshot
            $message = "new autotrade buys paused; sells, cancels, and monitoring remain available"
            $details = [ordered]@{ pause = $pause; snapshot = $snapshot }
        }
        "resume-new-buys" {
            $null = Ensure-ApiServer
            $resume = Get-Data (Invoke-ApiPost "/api/autotrade/new-buys-pause" @{
                enabled = $false
                reason = "discord_operator_resume"
                source = "discord_autotrade_ops"
            })
            $snapshot = Get-SafeStateSnapshot
            $message = "new autotrade buys resumed"
            $details = [ordered]@{ resume = $resume; snapshot = $snapshot }
        }
        "audit" {
            $snapshot = Get-SafeStateSnapshot
            $audit = Get-LightAuditSnapshot
            $message = "audit collected"
            $details = [ordered]@{ snapshot = $snapshot; audit = $audit }
        }
        "arm-live-orders" {
            $ensure = Ensure-ApiServer
            $snapshotBefore = Get-SafeStateSnapshot
            $gatewayStatus = $null
            $gatewayStatusError = $null
            try {
                $gatewayStatus = Get-Data (Invoke-ApiGet "/api/gateway/status")
            } catch {
                $gatewayStatusError = $_.Exception.Message
            }
            $caps = $null
            $arm = $null
            $ensureAssessment = Get-ArmLiveOrderEnsureAssessment -ensure $ensure -snapshot $snapshotBefore -gatewayStatus $gatewayStatus

            if (-not $ensureAssessment.ready) {
                $status = "blocked"
                $message = ("arm-live-orders blocked because API server ensure failed. exit_code={0}" -f $ensure.exit_code)
            } elseif ($gatewayStatusError) {
                $status = "blocked"
                $message = ("arm-live-orders blocked because gateway status probe failed. {0}" -f $gatewayStatusError)
            } elseif (-not $gatewayStatus -or -not [bool]$gatewayStatus.connected) {
                $status = "blocked"
                $message = "External Kiwoom Gateway is not connected."
            } elseif (-not $snapshotBefore.account -or -not [bool]$snapshotBefore.account.connected) {
                $status = "blocked"
                $message = "External Gateway account session is not connected."
            } elseif ($snapshotBefore.account.server_mode -ne "real") {
                $status = "blocked"
                $message = ("External Gateway is not on the real server. server_mode={0}" -f $snapshotBefore.account.server_mode)
            } elseif (($snapshotBefore.account.auth_status -ne "ready") -or (-not [bool]$snapshotBefore.account.financial_snapshot_ready)) {
                $status = "blocked"
                $message = "External Gateway account/authentication is not ready."
            } elseif ($snapshotBefore.autotrade -and ([string]$snapshotBefore.autotrade.engine_state -ne "STOPPED")) {
                $status = "blocked"
                $message = ("Stop the autotrade engine before arming live orders. engine_state={0}" -f $snapshotBefore.autotrade.engine_state)
            } else {
                $caps = Get-ConfiguredLiveOrderCaps
                $arm = Get-Data (Invoke-ApiPost "/api/gateway/live-orders/configure" @{
                    enable_live_orders = $true
                    max_order_qty = $caps.max_order_qty
                    max_order_value = $caps.max_order_value
                    confirm_live_orders = $true
                })
                $snapshotAfter = Get-SafeStateSnapshot
                $remainingReason = ""
                if ($snapshotAfter.autotrade -and $snapshotAfter.autotrade.live_trading_reason) {
                    $remainingReason = [string]$snapshotAfter.autotrade.live_trading_reason
                }
                $status = if ($arm -and ([string]$arm.status -eq "LIVE_ORDERS_ENABLED")) { "ok" } else { "blocked" }
                $message = "explicit live order arm requested; login server/session was not restarted"
                if ($ensureAssessment.soft_failed) {
                    $message = ("{0}; {1}" -f $message, $ensureAssessment.reason)
                }
                if ($remainingReason) {
                    $message = ("{0}; remaining real blockers: {1}" -f $message, $remainingReason)
                }
                $details = [ordered]@{
                    ensure = $ensure
                    ensure_assessment = $ensureAssessment
                    gateway_status = $gatewayStatus
                    caps = $caps
                    configure = $arm
                    snapshot = $snapshotAfter
                    snapshot_before = $snapshotBefore
                }
            }
            if (-not $details.Count) {
                $details = [ordered]@{
                    ensure = $ensure
                    ensure_assessment = $ensureAssessment
                    gateway_status = $gatewayStatus
                    snapshot = $snapshotBefore
                }
            }
        }
        "restart-server" {
            Write-Log "restart-server phase guard"
            $restartDecision = if (Get-Command Test-KiwomSessionRestartAllowed -ErrorAction SilentlyContinue) {
                Test-KiwomSessionRestartAllowed -RootUrl $RootUrl -Reason "discord_restart_server" -Force:$ForceSessionRestart
            } else {
                [ordered]@{ allowed = $true; forced = $false; message = "session guard unavailable"; state = $null }
            }
            if (-not [bool]$restartDecision.allowed) {
                $snapshot = Get-SafeStateSnapshot
                $status = "blocked"
                $message = "restart-server blocked to preserve the current Kiwoom session"
                $details = [ordered]@{ restart_decision = $restartDecision; snapshot = $snapshot }
            } else {
                $stopped = @()
                $errors = @()
                Write-Log "restart-server phase stop_api_processes"
                try {
                    $existing = Get-CimInstance Win32_Process -ErrorAction Stop | Where-Object {
                        $_.Name -like "python*.exe" -and $_.CommandLine -like "*api_server.py*"
                    }
                    foreach ($proc in $existing) {
                        try {
                            Stop-Process -Id $proc.ProcessId -Force -ErrorAction Stop
                            $stopped += $proc.ProcessId
                        } catch {
                            $errors += ("stop pid {0}: {1}" -f $proc.ProcessId, $_.Exception.Message)
                        }
                    }
                } catch {
                    $errors += ("probe: {0}" -f $_.Exception.Message)
                }
                Write-Log ("restart-server phase stop_api_processes done stopped={0}" -f ($stopped -join ","))
                Write-Log "restart-server phase stop_api_listener"
                try {
                    $listeners = @(Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction Stop | Select-Object -ExpandProperty OwningProcess -Unique)
                    foreach ($listenerPid in $listeners) {
                        if ($stopped -contains $listenerPid) {
                            continue
                        }
                        try {
                            Stop-Process -Id $listenerPid -Force -ErrorAction Stop
                            $stopped += $listenerPid
                        } catch {
                            $errors += ("stop listener pid {0}: {1}" -f $listenerPid, $_.Exception.Message)
                        }
                    }
                } catch {
                    $errors += ("port probe: {0}" -f $_.Exception.Message)
                }
                Write-Log ("restart-server phase stop_api_listener done stopped={0}" -f ($stopped -join ","))
                if (($stopped.Count -eq 0) -and ((($errors -join "`n") -match "Access is denied"))) {
                    try {
                        $markerPath = Join-Path $tmpDir "restart_api_server.request"
                        $markerPayload = [ordered]@{
                            requested_at = (Get-Date).ToString("o")
                            source = "discord_autotrade_ops"
                            reason = "discord_restart_server"
                            force_session_restart = [bool]$ForceSessionRestart
                        }
                        Set-Content -LiteralPath $markerPath -Value (ConvertTo-CompactJson $markerPayload 6) -Encoding UTF8
                        $taskOutput = schtasks /Run /TN "KIWOM Auto Prepare Elevated" 2>&1
                        $errors += ("elevated restart requested: {0}" -f (($taskOutput | Out-String).Trim()))
                        Start-Sleep -Seconds 8
                    } catch {
                        $errors += ("elevated restart request failed: {0}" -f $_.Exception.Message)
                    }
                }
                Start-Sleep -Seconds 2
                Write-Log "restart-server phase ensure_api_server"
                $ensure = Ensure-ApiServer
                Write-Log ("restart-server phase ensure_api_server done exit={0}" -f $ensure.exit_code)
                Write-Log "restart-server phase snapshot_after_restart"
                $snapshot = Get-SafeStateSnapshot
                Write-Log "restart-server phase snapshot_after_restart done"
                $status = if (($ensure.exit_code -eq 0) -and $snapshot.health -and $snapshot.health.ok) { "ok" } else { "blocked" }
                $stoppedText = $stopped -join ","
                $message = ("restart-server stopped={0} ensure_exit={1}" -f $stoppedText, $ensure.exit_code)
                $details = [ordered]@{ restart_decision = $restartDecision; stopped = $stopped; errors = $errors; ensure = $ensure; snapshot = $snapshot }
            }
        }
        "doctor" {
            $ensureStep = Invoke-Step "ensure_api_server" { Ensure-ApiServer }
            $snapshotStep = Invoke-Step "safe_state_snapshot" { Get-SafeStateSnapshot }
            $schedulerStep = Invoke-Step "scheduler_snapshot" { Get-SchedulerSnapshot }
            $auditStep = Invoke-Step "audit_snapshot" { Get-LightAuditSnapshot }
            $ensure = $ensureStep.value
            $snapshot = $snapshotStep.value
            $scheduler = $schedulerStep.value
            $audit = $auditStep.value
            $serverReady = (
                $ensureStep.ok -and
                $snapshotStep.ok -and
                ($ensure.exit_code -eq 0) -and
                $snapshot.health -and
                $snapshot.health.ok
            )
            $tradeReady = (
                $serverReady -and
                $snapshot.account -and
                $snapshot.account.connected -and
                $snapshot.account.password_configured -and
                $snapshot.account.financial_snapshot_ready -and
                $snapshot.autotrade -and
                $snapshot.autotrade.real_live_ready -and
                (@($snapshot.blockers).Count -eq 0)
            )
            $status = if ($serverReady -and $tradeReady) { "ok" } else { "blocked" }
            $message = if ($tradeReady) {
                "doctor collected server, account, automation, and audit state; trade_ready=true"
            } else {
                "doctor collected state; trade_ready=false, see blockers"
            }
            $details = [ordered]@{
                server_ready = [bool]$serverReady
                trade_ready = [bool]$tradeReady
                ensure = $ensure
                snapshot = $snapshot
                scheduler = $scheduler
                audit = $audit
                step_status = [ordered]@{
                    ensure_api_server = [ordered]@{ ok = $ensureStep.ok; error = $ensureStep.error }
                    safe_state_snapshot = [ordered]@{ ok = $snapshotStep.ok; error = $snapshotStep.error }
                    scheduler_snapshot = [ordered]@{ ok = $schedulerStep.ok; error = $schedulerStep.error }
                    audit_snapshot = [ordered]@{ ok = $auditStep.ok; error = $auditStep.error }
                }
            }
        }
    }

    $result = [ordered]@{
        command = $Command
        ok = ($status -eq "ok")
        status = $status
        message = $message
        snapshot = if ($details.snapshot) { $details.snapshot } else { $details }
        details = $details
    }
    Write-Event $Command $status $details
    Write-Log ("command done {0} status={1}" -f $Command, $status)
    Write-Result $result
    if ($status -eq "ok") { exit 0 }
    exit 1
} catch {
    $status = "error"
    $details = [ordered]@{ error = $_.Exception.Message }
    Write-Event $Command $status $details
    Write-Log ("command failed {0}: {1}" -f $Command, $_.Exception.Message)
    $result = [ordered]@{
        command = $Command
        ok = $false
        status = $status
        message = $_.Exception.Message
        snapshot = $null
        details = $details
    }
    Write-Result $result
    exit 1
}
