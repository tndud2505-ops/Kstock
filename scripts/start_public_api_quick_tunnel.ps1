param(
    [string]$ProjectRoot = "",
    [string]$HostAddress = "127.0.0.1",
    [int]$Port = 8100,
    [string]$CloudflaredPath = "",
    [string]$PagesOrigin = "https://kiwom-public-web.pages.dev",
    [string]$BranchPagesOrigin = "https://web-service.kiwom-public-web.pages.dev",
    [string]$ExtraAllowedOrigins = "",
    [switch]$InstallCloudflared,
    [int]$WaitSeconds = 45
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$ensureCloudflaredScript = Join-Path $ProjectRoot "scripts\ensure_cloudflared.ps1"
$ensurePublicApiScript = Join-Path $ProjectRoot "scripts\ensure_public_api_server.ps1"
$tmpRoot = Join-Path $ProjectRoot "tmp"
$stdoutLog = Join-Path $tmpRoot "public_api_quick_tunnel_stdout.log"
$stderrLog = Join-Path $tmpRoot "public_api_quick_tunnel_stderr.log"
$statePath = Join-Path $tmpRoot "public_api_quick_tunnel.json"
$localApiBase = "http://{0}:{1}" -f $HostAddress, $Port

if (-not (Test-Path -LiteralPath $ensureCloudflaredScript)) {
    throw "ensure_cloudflared.ps1 was not found: $ensureCloudflaredScript"
}
if (-not (Test-Path -LiteralPath $ensurePublicApiScript)) {
    throw "ensure_public_api_server.ps1 was not found: $ensurePublicApiScript"
}

New-Item -ItemType Directory -Force -Path $tmpRoot | Out-Null

function Get-AllowedOriginsText {
    $origins = @()
    foreach ($value in @($PagesOrigin, $BranchPagesOrigin)) {
        $item = [string]$value
        if (-not [string]::IsNullOrWhiteSpace($item)) {
            $origins += $item.Trim()
        }
    }
    foreach ($item in ([string]$ExtraAllowedOrigins -split ",")) {
        if (-not [string]::IsNullOrWhiteSpace($item)) {
            $origins += $item.Trim()
        }
    }
    return (($origins | Select-Object -Unique) -join ",")
}

function Test-ProcessAlive([int]$ProcessId) {
    if ($ProcessId -le 0) {
        return $false
    }
    return $null -ne (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue)
}

function Test-QuickTunnelUrl([string]$BaseUrl) {
    if ([string]::IsNullOrWhiteSpace($BaseUrl)) {
        return $false
    }
    try {
        $response = Invoke-WebRequest -Uri ($BaseUrl.TrimEnd("/") + "/health") -UseBasicParsing -TimeoutSec 10
        return [int]$response.StatusCode -ge 200 -and [int]$response.StatusCode -lt 300
    } catch {
        return $false
    }
}

function Get-QuickTunnelProcesses {
    $cloudflaredExe = [string]$CloudflaredPath
    $commandNeedle = ("--url {0}" -f $localApiBase)
    try {
        return @(
            Get-CimInstance Win32_Process -ErrorAction Stop |
                Where-Object {
                    $_.Name -eq "cloudflared.exe" -and
                    [string]$_.ExecutablePath -eq $cloudflaredExe -and
                    [string]$_.CommandLine -like ("*{0}*" -f $commandNeedle)
                }
        )
    } catch {
        return @()
    }
}

function Stop-ExistingQuickTunnel([string]$Reason) {
    foreach ($proc in (Get-QuickTunnelProcesses)) {
        try {
            Stop-Process -Id ([int]$proc.ProcessId) -Force -ErrorAction Stop
        } catch {
        }
    }

    if (-not (Test-Path -LiteralPath $statePath)) {
        return
    }

    try {
        $state = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
    } catch {
        Remove-Item -LiteralPath $statePath -Force -ErrorAction SilentlyContinue
        return
    }

    $processId = 0
    try { $processId = [int]$state.pid } catch { $processId = 0 }
    if ($processId -gt 0 -and (Test-ProcessAlive -ProcessId $processId)) {
        try {
            Stop-Process -Id $processId -Force -ErrorAction Stop
        } catch {
        }
    }

    Remove-Item -LiteralPath $statePath -Force -ErrorAction SilentlyContinue
}

function Get-ExistingQuickTunnelState {
    if (-not (Test-Path -LiteralPath $statePath)) {
        return $null
    }

    try {
        $state = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
    } catch {
        Remove-Item -LiteralPath $statePath -Force -ErrorAction SilentlyContinue
        return $null
    }

    $processId = 0
    try { $processId = [int]$state.pid } catch { $processId = 0 }
    $url = [string]$state.url
    if ($processId -gt 0 -and (Test-ProcessAlive -ProcessId $processId) -and (Test-QuickTunnelUrl -BaseUrl $url)) {
        return $state
    }

    Stop-ExistingQuickTunnel -Reason "stale_state"
    return $null
}

function Extract-QuickTunnelUrl {
    if (-not (Test-Path -LiteralPath $stderrLog)) {
        return ""
    }

    # TryCloudflare quick tunnels expose a random public URL on trycloudflare.com.
    $matches = Select-String -LiteralPath $stderrLog -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' -AllMatches -ErrorAction SilentlyContinue
    foreach ($match in @($matches)) {
        foreach ($value in $match.Matches.Value) {
            if (-not [string]::IsNullOrWhiteSpace($value)) {
                return [string]$value
            }
        }
    }

    return ""
}

if (-not $CloudflaredPath) {
    $ensureArgs = @{
        ProjectRoot = $ProjectRoot
    }
    if ($InstallCloudflared.IsPresent) {
        $ensureArgs.InstallIfMissing = $true
    }
    $CloudflaredPath = [string](& $ensureCloudflaredScript @ensureArgs | Select-Object -Last 1)
}

if (-not (Test-Path -LiteralPath $CloudflaredPath)) {
    throw "cloudflared executable was not found: $CloudflaredPath"
}

$allowedOrigins = Get-AllowedOriginsText
& $ensurePublicApiScript -ProjectRoot $ProjectRoot -HostAddress $HostAddress -Port $Port -AllowedOrigins $allowedOrigins
$apiEnsureExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($apiEnsureExitCode -ne 0) {
    throw "Public API ensure failed. exit_code=$apiEnsureExitCode"
}

$existingState = Get-ExistingQuickTunnelState
if ($null -ne $existingState) {
    $existingState | ConvertTo-Json -Depth 6
    return
}

Stop-ExistingQuickTunnel -Reason "restart"
Remove-Item -LiteralPath $stdoutLog -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $stderrLog -Force -ErrorAction SilentlyContinue

$proc = Start-Process `
    -FilePath $CloudflaredPath `
    -ArgumentList @("tunnel", "--url", $localApiBase, "--no-autoupdate") `
    -WorkingDirectory $ProjectRoot `
    -WindowStyle Hidden `
    -RedirectStandardOutput $stdoutLog `
    -RedirectStandardError $stderrLog `
    -PassThru

$deadline = (Get-Date).AddSeconds($WaitSeconds)
$quickTunnelUrl = ""
while ((Get-Date) -lt $deadline) {
    if ($proc.HasExited) {
        $stderrText = ""
        if (Test-Path -LiteralPath $stderrLog) {
            $stderrText = (Get-Content -LiteralPath $stderrLog -Raw)
        }
        throw ("Quick tunnel exited before URL was ready. exit_code={0}. {1}" -f [int]$proc.ExitCode, $stderrText.Trim())
    }

    $quickTunnelUrl = Extract-QuickTunnelUrl
    if ($quickTunnelUrl) {
        break
    }
    Start-Sleep -Seconds 1
}

if (-not $quickTunnelUrl) {
    try {
        Stop-Process -Id $proc.Id -Force -ErrorAction Stop
    } catch {
    }
    throw "Quick tunnel URL was not discovered from cloudflared logs."
}

$healthDeadline = (Get-Date).AddSeconds(20)
while ((Get-Date) -lt $healthDeadline) {
    if (Test-QuickTunnelUrl -BaseUrl $quickTunnelUrl) {
        break
    }
    Start-Sleep -Seconds 1
}

if (-not (Test-QuickTunnelUrl -BaseUrl $quickTunnelUrl)) {
    try {
        Stop-Process -Id $proc.Id -Force -ErrorAction Stop
    } catch {
    }
    throw ("Quick tunnel health check failed: {0}/health" -f $quickTunnelUrl.TrimEnd("/"))
}

$payload = [ordered]@{
    mode = "quick_tunnel"
    url = $quickTunnelUrl
    health_url = ($quickTunnelUrl.TrimEnd("/") + "/health")
    pid = [int]$proc.Id
    local_api_base = $localApiBase
    pages_origin = $PagesOrigin
    branch_pages_origin = $BranchPagesOrigin
    allowed_origins = $allowedOrigins
    cloudflared_path = $CloudflaredPath
    stdout_log = $stdoutLog
    stderr_log = $stderrLog
    started_at = (Get-Date).ToString("o")
}

$payloadText = $payload | ConvertTo-Json -Depth 6
Set-Content -LiteralPath $statePath -Value $payloadText -Encoding ASCII
$payloadText
