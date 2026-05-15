param(
    [string]$DiscordAgentRoot = "C:\DeVelop\discord_agent",
    [string]$ProjectRoot = "C:\DeVelop\KIWOM",
    [string]$RootUrl = "http://127.0.0.1:8000",
    [switch]$Json
)

$ErrorActionPreference = "Continue"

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
    $tempScript = Join-Path $DiscordAgentRoot (".kiwom-discord-registrations-{0}.cjs" -f ([guid]::NewGuid().ToString("N")))
    try {
        Set-Content -LiteralPath $tempScript -Value $nodeCode -Encoding UTF8
        Push-Location $DiscordAgentRoot
        try {
            $output = & node.exe $tempScript 2>&1
            $exitCode = $LASTEXITCODE
        } finally {
            Pop-Location
        }
        if ($exitCode -ne 0) {
            throw (($output | Out-String).Trim())
        }
        return ((($output | Out-String).Trim()) | ConvertFrom-Json)
    } finally {
        Remove-Item -LiteralPath $tempScript -Force -ErrorAction SilentlyContinue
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

$kiwomReady = $false
if ($steps.kiwom_ops_doctor.ok -and $steps.kiwom_ops_doctor.value -and $steps.kiwom_ops_doctor.value.snapshot) {
    $snapshot = $steps.kiwom_ops_doctor.value.snapshot
    $details = $steps.kiwom_ops_doctor.value.details
    $realTradingReady = $false
    if ($details -and $null -ne $details.trade_ready) {
        $realTradingReady = [bool]$details.trade_ready
    } elseif ($null -ne $snapshot.autotrade.real_live_ready) {
        $realTradingReady = [bool]$snapshot.autotrade.real_live_ready
    } elseif ($null -ne $snapshot.autotrade.live_trading_available) {
        $realTradingReady = [bool]$snapshot.autotrade.live_trading_available
    } else {
        $realTradingReady = [bool]$snapshot.autotrade.live_ready
    }
    $kiwomReady = [bool](
        $snapshot.account.connected -and
        $snapshot.account.password_configured -and
        $snapshot.account.financial_snapshot_ready -and
        $realTradingReady
    )
}

$botRunning = $false
if ($steps.bot_status.ok -and $steps.bot_status.value.stdout) {
    $botRunning = ([string]$steps.bot_status.value.stdout) -match "Running"
}

$registeredForKiwoom = $kiwomRegistrations.Count -gt 0
$sessionAttached = $attachedSessions.Count -gt 0
$ok = $botRunning -and $registeredForKiwoom -and $sessionAttached -and $kiwomReady -and $steps.runbook.value.exists -and $steps.ops_script.value.exists

$result = [ordered]@{
    ok = $ok
    generated_at = (Get-Date).ToString("o")
    discord_agent_root = $DiscordAgentRoot
    project_root = $ProjectRoot
    bot_running = $botRunning
    registered_kiwoom_channels = $kiwomRegistrations.Count
    codex_session_attached = $sessionAttached
    attached_kiwoom_sessions = $attachedSessions.Count
    kiwom_runtime_ready = $kiwomReady
    safe_commands = @("status", "prepare", "safe-start", "stop", "audit", "restart-server", "doctor")
    steps = $steps
    next_actions = @(
        if (-not $botRunning) { "Start discord_agent with C:\DeVelop\discord_agent\win-start.bat" }
        if (-not $registeredForKiwoom) { "In Discord, run /register C:\DeVelop\KIWOM and /agent set type:kiwoom" }
        if ($registeredForKiwoom -and -not $sessionAttached) { "Reconnect the registered Discord channel to a live Codex session before remote operations." }
        if (-not $kiwomReady) { "Run scripts\discord_autotrade_ops.ps1 -Command prepare and inspect blockers" }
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
Write-Output ("kiwom_runtime_ready: {0}" -f $result.kiwom_runtime_ready)
Write-Output ("safe_commands: {0}" -f ($result.safe_commands -join ", "))
if ($result.next_actions.Count -gt 0) {
    Write-Output "next_actions:"
    foreach ($action in $result.next_actions) {
        Write-Output ("- {0}" -f $action)
    }
}
if ($ok) { exit 0 } else { exit 1 }
