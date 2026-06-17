param(
    [string]$DiscordAgentRoot = "",
    [string]$ProjectRoot = "",
    [string]$RootUrl = "http://127.0.0.1:8000",
    [switch]$Json
)

$ErrorActionPreference = "Continue"
if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

function Resolve-DiscordAgentRoot {
    param([string]$Root)
    if (-not [string]::IsNullOrWhiteSpace($Root)) {
        return (Resolve-Path -LiteralPath $Root).Path
    }
    $candidates = @(
        "C:\DeVelop\Discord_Remote_Agent",
        "C:\DeVelop\discord_agent"
    )
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath (Join-Path $candidate "win-start.bat")) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }
    return $candidates[0]
}

$DiscordAgentRoot = Resolve-DiscordAgentRoot $DiscordAgentRoot

function ConvertTo-CompactJson($value, [int]$Depth = 10) {
    return ($value | ConvertTo-Json -Depth $Depth -Compress)
}

function Invoke-Step($name, [scriptblock]$Body) {
    try {
        $value = & $Body
        return [ordered]@{ name = $name; ok = $true; value = $value; error = $null }
    } catch {
        return [ordered]@{ name = $name; ok = $false; value = $null; error = $_.Exception.Message }
    }
}

function Invoke-CommandCapture([string]$FilePath, [string[]]$Arguments, [string]$WorkingDirectory, [int]$TimeoutSec = 60) {
    $stdoutPath = [System.IO.Path]::GetTempFileName()
    $stderrPath = [System.IO.Path]::GetTempFileName()
    try {
        $proc = Start-Process -FilePath $FilePath `
            -ArgumentList $Arguments `
            -WorkingDirectory $WorkingDirectory `
            -NoNewWindow `
            -PassThru `
            -RedirectStandardOutput $stdoutPath `
            -RedirectStandardError $stderrPath
        if (-not $proc.WaitForExit($TimeoutSec * 1000)) {
            try { $proc.Kill() } catch {}
            throw ("command timed out: {0}" -f $FilePath)
        }
        return [ordered]@{
            exit_code = $proc.ExitCode
            stdout = ((Get-Content -Raw -LiteralPath $stdoutPath -ErrorAction SilentlyContinue) | ForEach-Object { $_.Trim() })
            stderr = ((Get-Content -Raw -LiteralPath $stderrPath -ErrorAction SilentlyContinue) | ForEach-Object { $_.Trim() })
        }
    } finally {
        Remove-Item -LiteralPath $stdoutPath, $stderrPath -Force -ErrorAction SilentlyContinue
    }
}

function Get-DiscordRegistrations {
    $dbPath = Join-Path $DiscordAgentRoot "data.db"
    if (-not (Test-Path $dbPath)) {
        throw "discord_agent data.db not found"
    }
    $nodeCode = @"
const Database = require('better-sqlite3');
const db = new Database('data.db', { readonly: true });
const sql = [
  'SELECT p.channel_id, p.guild_id, p.project_path, p.auto_approve, ca.agent_type, s.session_id, s.status, s.last_activity',
  'FROM projects p',
  'LEFT JOIN channel_agents ca ON ca.channel_id = p.channel_id',
  'LEFT JOIN sessions s ON s.channel_id = p.channel_id',
  'ORDER BY p.project_path, p.channel_id'
].join(' ');
const rows = db.prepare(sql).all();
console.log(JSON.stringify(rows));
"@
    $stderrPath = [System.IO.Path]::GetTempFileName()
    try {
        Push-Location $DiscordAgentRoot
        try {
            $output = & node.exe -e $nodeCode 2> $stderrPath
            $exitCode = $LASTEXITCODE
        } finally {
            Pop-Location
        }
        if ($exitCode -ne 0) {
            $stderr = (Get-Content -Raw -LiteralPath $stderrPath -ErrorAction SilentlyContinue).Trim()
            throw $stderr
        }
        return ((($output | Out-String).Trim()) | ConvertFrom-Json)
    } finally {
        Remove-Item -LiteralPath $stderrPath -Force -ErrorAction SilentlyContinue
    }
}

function Get-KiwomOpsDoctor {
    $scriptPath = Join-Path $ProjectRoot "scripts\discord_autotrade_ops.ps1"
    if (-not (Test-Path $scriptPath)) {
        throw "discord_autotrade_ops.ps1 not found"
    }
    $result = Invoke-CommandCapture -FilePath "powershell.exe" -Arguments @(
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        $scriptPath,
        "-Command",
        "doctor",
        "-Json"
    ) -WorkingDirectory $ProjectRoot -TimeoutSec 120
    if ($result.exit_code -ne 0) {
        if (-not $result.stdout) {
            throw $result.stderr
        }
    }
    return ($result.stdout | ConvertFrom-Json)
}

function Get-BotStatus {
    $launcher = Join-Path $DiscordAgentRoot "win-start.bat"
    if (-not (Test-Path $launcher)) {
        throw "win-start.bat not found"
    }
    return Invoke-CommandCapture -FilePath "cmd.exe" -Arguments @("/c", $launcher, "--status") -WorkingDirectory $DiscordAgentRoot -TimeoutSec 30
}

function Test-FileExists($path) {
    return [ordered]@{ path = $path; exists = (Test-Path $path) }
}

$steps = [ordered]@{}
$steps.discord_agent_root = Invoke-Step "discord_agent_root" { Test-FileExists $DiscordAgentRoot }
$steps.kiwom_project_root = Invoke-Step "kiwom_project_root" { Test-FileExists $ProjectRoot }
$steps.bot_status = Invoke-Step "bot_status" { Get-BotStatus }
$steps.discord_registrations = Invoke-Step "discord_registrations" { Get-DiscordRegistrations }
$steps.kiwom_ops_doctor = Invoke-Step "kiwom_ops_doctor" { Get-KiwomOpsDoctor }
$steps.runbook = Invoke-Step "runbook" { Test-FileExists (Join-Path $ProjectRoot "docs\process\DISCORD_REMOTE_AUTOTRADE_RUNBOOK.md") }
$steps.ops_script = Invoke-Step "ops_script" { Test-FileExists (Join-Path $ProjectRoot "scripts\discord_autotrade_ops.ps1") }

$registrations = @()
if ($steps.discord_registrations.ok -and $steps.discord_registrations.value) {
    $registrations = @($steps.discord_registrations.value | Where-Object {
        ([string]$_.project_path).ToLowerInvariant() -eq $ProjectRoot.ToLowerInvariant()
    })
}

$kiwomRegistrations = @($registrations | Where-Object { $_.agent_type -eq "kiwoom" })
$attachedSessions = @($kiwomRegistrations | Where-Object {
    $_.session_id -and $_.status -and @("closed", "error", "stopped") -notcontains ([string]$_.status).ToLowerInvariant()
})

$safeStartAvailable = $false
$strictTradeReady = $false
$buyWindowOpen = $false
$kiwomSafeStartReady = $false
$kiwomRuntimeReady = $false
$gatewayNeedsArm = $false
if ($steps.kiwom_ops_doctor.ok -and $steps.kiwom_ops_doctor.value -and $steps.kiwom_ops_doctor.value.snapshot) {
    $snapshot = $steps.kiwom_ops_doctor.value.snapshot
    $details = $steps.kiwom_ops_doctor.value.details
    if ($snapshot.autotrade -and $null -ne $snapshot.autotrade.buy_window_open) {
        $buyWindowOpen = [bool]$snapshot.autotrade.buy_window_open
    }
    if ($snapshot.autotrade -and $null -ne $snapshot.autotrade.start_available) {
        $safeStartAvailable = [bool]$snapshot.autotrade.start_available
        $safeStartAvailable = $safeStartAvailable -and $buyWindowOpen
    }
    if ($details -and $null -ne $details.trade_ready) {
        $strictTradeReady = [bool]$details.trade_ready
    } elseif ($null -ne $snapshot.autotrade.real_live_ready) {
        $strictTradeReady = [bool]$snapshot.autotrade.real_live_ready
    } elseif ($null -ne $snapshot.autotrade.live_trading_available) {
        $strictTradeReady = [bool]$snapshot.autotrade.live_trading_available
    } else {
        $strictTradeReady = [bool]$snapshot.autotrade.live_ready
    }
    $kiwomSafeStartReady = [bool](
        $snapshot.account.connected -and
        $snapshot.account.password_configured -and
        $snapshot.account.financial_snapshot_ready -and
        $safeStartAvailable
    )
    $kiwomRuntimeReady = [bool](
        $snapshot.account.connected -and
        $snapshot.account.password_configured -and
        $snapshot.account.financial_snapshot_ready -and
        $strictTradeReady
    )
    $gatewayNeedsArm = [bool](
        $snapshot.gateway -and
        ([string]$snapshot.gateway.source -eq "external_session_gateway") -and
        [bool]$snapshot.gateway.connected -and
        (-not [bool]$snapshot.gateway.order_submit) -and
        $snapshot.account.connected -and
        ($snapshot.account.server_mode -eq "real") -and
        ($snapshot.account.auth_status -eq "ready") -and
        $snapshot.account.password_configured -and
        $snapshot.account.financial_snapshot_ready
    )
}

$botRunning = $false
if ($steps.bot_status.ok -and $steps.bot_status.value.stdout) {
    $botRunning = ([string]$steps.bot_status.value.stdout) -match "Running"
}

$registeredForKiwoom = $kiwomRegistrations.Count -gt 0
$sessionAttached = $attachedSessions.Count -gt 0
$idleOrFreshStartSessions = @($kiwomRegistrations | Where-Object {
    (-not $_.session_id) -and (
        (-not $_.status) -or
        @("idle", "online", "running") -contains ([string]$_.status).ToLowerInvariant()
    )
})
$codexChannelReady = $sessionAttached -or ($idleOrFreshStartSessions.Count -gt 0)
$ok = $botRunning -and $registeredForKiwoom -and $codexChannelReady -and $kiwomRuntimeReady -and $steps.runbook.value.exists -and $steps.ops_script.value.exists

$result = [ordered]@{
    ok = $ok
    generated_at = (Get-Date).ToString("o")
    discord_agent_root = $DiscordAgentRoot
    project_root = $ProjectRoot
    bot_running = $botRunning
    registered_kiwoom_channels = $kiwomRegistrations.Count
    codex_session_attached = $sessionAttached
    codex_channel_ready = $codexChannelReady
    attached_kiwoom_sessions = $attachedSessions.Count
    kiwom_runtime_ready = $kiwomRuntimeReady
    kiwom_safe_start_ready = $kiwomSafeStartReady
    kiwom_buy_window_open = $buyWindowOpen
    safe_start_available = $safeStartAvailable
    strict_trade_ready = $strictTradeReady
    safe_commands = @("status", "prepare", "safe-start", "arm-live-orders", "stop", "audit", "restart-server", "doctor")
    steps = $steps
    next_actions = @(
        if (-not $botRunning) { "Start Discord remote agent with $DiscordAgentRoot\win-start.bat" }
        if (-not $registeredForKiwoom) { "In Discord, run /register $ProjectRoot and /agent set type:kiwoom" }
        if ($registeredForKiwoom -and -not $codexChannelReady) { "Send a new message in the registered Discord channel to attach a Codex session before remote operations." }
        if ($gatewayNeedsArm) { "Run scripts\discord_autotrade_ops.ps1 -Command arm-live-orders after confirming the real account session is ready and the engine is stopped." }
        if (-not $kiwomRuntimeReady -and $kiwomSafeStartReady) { "Use safe-start during the allowed window; the API start path will refresh stale scan/live sync automatically before trading." }
        if (-not $kiwomRuntimeReady -and -not $kiwomSafeStartReady -and -not $gatewayNeedsArm) { "Run scripts\discord_autotrade_ops.ps1 -Command prepare and inspect blockers" }
    )
}

if ($Json) {
    Write-Output (ConvertTo-CompactJson $result 14)
    if ($ok) { exit 0 } else { exit 1 }
}

Write-Output ("ok: {0}" -f $result.ok)
Write-Output ("bot_running: {0}" -f $result.bot_running)
Write-Output ("registered_kiwoom_channels: {0}" -f $result.registered_kiwoom_channels)
Write-Output ("codex_session_attached: {0}" -f $result.codex_session_attached)
Write-Output ("codex_channel_ready: {0}" -f $result.codex_channel_ready)
Write-Output ("kiwom_runtime_ready: {0}" -f $result.kiwom_runtime_ready)
Write-Output ("kiwom_safe_start_ready: {0}" -f $result.kiwom_safe_start_ready)
Write-Output ("safe_start_available: {0}" -f $result.safe_start_available)
Write-Output ("strict_trade_ready: {0}" -f $result.strict_trade_ready)
Write-Output ("safe_commands: {0}" -f ($result.safe_commands -join ", "))
if ($result.next_actions.Count -gt 0) {
    Write-Output "next_actions:"
    foreach ($action in $result.next_actions) {
        Write-Output ("- {0}" -f $action)
    }
}
if ($ok) { exit 0 } else { exit 1 }
