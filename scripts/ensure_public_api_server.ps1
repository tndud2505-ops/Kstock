param(
    [string]$ProjectRoot = "",
    [string]$HostAddress = "127.0.0.1",
    [int]$Port = 8100,
    [string]$AllowedOrigins = "",
    [string]$PythonPath = ""
)

$ErrorActionPreference = "SilentlyContinue"

if (-not $ProjectRoot) {
    $projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $projectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

if (-not $PythonPath) {
    if (-not [string]::IsNullOrWhiteSpace($env:KIWOOM_PUBLIC_API_EXPECTED_PYTHON)) {
        $PythonPath = $env:KIWOOM_PUBLIC_API_EXPECTED_PYTHON
    } else {
        $PythonPath = Join-Path $projectRoot ".venv\Scripts\python.exe"
    }
}
$pythonPath = [System.IO.Path]::GetFullPath($PythonPath)
$publicApiEntry = Join-Path $projectRoot "public_api.py"
$platformPublicApiEntry = Join-Path $projectRoot "platform\api\public_api.py"
$stdoutLog = Join-Path $projectRoot "tmp\public_api_stdout.log"
$stderrLog = Join-Path $projectRoot "tmp\public_api_stderr.log"
$launchLog = Join-Path $projectRoot "tmp\ensure_public_api_server_launch.log"

New-Item -ItemType Directory -Force -Path (Join-Path $projectRoot "tmp") | Out-Null

function Write-LaunchLog($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $launchLog -Value $line
}

function Quote-CmdArg([string]$value) {
    if ($null -eq $value) {
        return '""'
    }
    return '"' + ($value -replace '"', '""') + '"'
}

function Start-PublicApiProcess() {
    $cmdPath = Join-Path $projectRoot "tmp\start_public_api_server.cmd"
    $cmdLines = @(
        "@echo off",
        "setlocal",
        ("cd /d {0}" -f (Quote-CmdArg $projectRoot)),
        ("set KIWOM_PUBLIC_API_HOST={0}" -f $HostAddress),
        ("set KIWOM_PUBLIC_API_PORT={0}" -f $Port),
        "set KIWOM_RESEARCH_ONLY_API=1",
        "set KIWOM_REST_LIVE_ORDERS=0",
        "set KIWOM_GATEWAY_ENABLE_LIVE_ORDERS=0",
        "set KIWOOM_REST_APP_KEY=",
        "set KIWOOM_REST_APP_SECRET=",
        "set CLOUDFLARE_API_TOKEN=",
        "set KIWOOM_REST_ENV_FILE=",
        ("set KIWOM_PUBLIC_API_EXPECTED_PYTHON={0}" -f $pythonPath)
    )
    if (-not [string]::IsNullOrWhiteSpace($AllowedOrigins)) {
        $cmdLines += ("set KIWOM_PUBLIC_API_ALLOWED_ORIGINS={0}" -f $AllowedOrigins)
    }
    $cmdLines += ("start """" /b {0} public_api.py 1>> {1} 2>> {2}" -f (Quote-CmdArg $pythonPath), (Quote-CmdArg $stdoutLog), (Quote-CmdArg $stderrLog))
    $cmdLines += "exit /b %ERRORLEVEL%"
    Set-Content -LiteralPath $cmdPath -Value $cmdLines -Encoding ASCII

    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = "cmd.exe"
    $psi.Arguments = "/c " + (Quote-CmdArg $cmdPath)
    $psi.WorkingDirectory = $projectRoot
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $false
    $psi.RedirectStandardError = $false

    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo = $psi
    try {
        [void]$proc.Start()
        if (-not $proc.WaitForExit(10000)) {
            try { $proc.Kill() } catch {}
            throw "public api launcher helper timed out"
        }
        $proc.Refresh()
        return [int]$proc.ExitCode
    } finally {
        $proc.Dispose()
    }
}

$script:LastPublicApiCompatibilityIssue = $null

function Get-PublicApiWorkspaceProcesses() {
    try {
        return @(
            Get-CimInstance Win32_Process -ErrorAction Stop | Where-Object {
                $_.Name -like "python*.exe" -and
                $_.CommandLine -like "*public_api.py*" -and
                (
                    ([string]$_.ExecutablePath -eq $pythonPath) -or
                    ([string]$_.ExecutablePath -like "$projectRoot\*") -or
                    ([string]$_.CommandLine -like "*$projectRoot*")
                )
            }
        )
    } catch {
        Write-LaunchLog ("existing public api process probe failed: {0}" -f $_.Exception.Message)
        return @()
    }
}

function Wait-ForHealth($timeoutSec = 20) {
    $deadline = (Get-Date).AddSeconds($timeoutSec)
    $uri = "http://{0}:{1}/health" -f $HostAddress, $Port
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -Uri $uri -UseBasicParsing -TimeoutSec 5
            if ($response.StatusCode -eq 200) {
                return $true
            }
        } catch {
        }
        Start-Sleep -Seconds 2
    }
    return $false
}

function Get-PublicApiWorkspaceSignature() {
    try {
        return Invoke-RestMethod -Uri ("http://{0}:{1}/__workspace_signature" -f $HostAddress, $Port) -UseBasicParsing -TimeoutSec 5
    } catch {
        return $null
    }
}

function Get-ExpectedPublicApiSignatureMetadata() {
    $expectedSignatureVersion = $null
    try {
        $signatureMatch = Select-String -LiteralPath $publicApiEntry -Pattern '_SIGNATURE_VERSION\s*=\s*"([^"]+)"' | Select-Object -First 1
        if ($null -ne $signatureMatch -and $signatureMatch.Matches.Count -gt 0) {
            $expectedSignatureVersion = [string]$signatureMatch.Matches[0].Groups[1].Value
        }
    } catch {
    }
    $wrapperSha256 = $null
    $platformSha256 = $null
    try {
        $wrapperSha256 = ((Get-FileHash -LiteralPath $publicApiEntry -Algorithm SHA256).Hash | ForEach-Object { $_.ToLowerInvariant() })
    } catch {
    }
    try {
        $platformSha256 = ((Get-FileHash -LiteralPath $platformPublicApiEntry -Algorithm SHA256).Hash | ForEach-Object { $_.ToLowerInvariant() })
    } catch {
    }
    return [pscustomobject]@{
        signature_version = $expectedSignatureVersion
        wrapper_sha256 = $wrapperSha256
        platform_api_sha256 = $platformSha256
    }
}

function Get-PublicApiCompatibilityIssue() {
    $signature = Get-PublicApiWorkspaceSignature
    $expectedSignature = Get-ExpectedPublicApiSignatureMetadata
    if ($null -eq $signature) {
        return [pscustomobject]@{
            code = "workspace_signature_unavailable"
            message = "public api workspace signature endpoint did not respond"
        }
    }
    if ($signature.owner -ne "kiwoom-workspace-public-api") {
        return [pscustomobject]@{
            code = "workspace_signature_mismatch"
            message = "public api workspace signature did not match expected workspace"
        }
    }
    if ([string]$signature.project_root -ne $projectRoot) {
        return [pscustomobject]@{
            code = "workspace_signature_mismatch"
            message = "public api project root did not match expected workspace"
        }
    }
    if ([string]$signature.api_entry -ne $publicApiEntry) {
        return [pscustomobject]@{
            code = "workspace_signature_mismatch"
            message = "public api entrypoint did not match expected workspace"
        }
    }
    if ([string]$signature.platform_api_entry -ne $platformPublicApiEntry) {
        return [pscustomobject]@{
            code = "workspace_signature_mismatch"
            message = "public api platform entrypoint did not match expected workspace"
        }
    }
    if (-not [string]::IsNullOrWhiteSpace([string]$expectedSignature.signature_version) -and [string]$signature.signature_version -ne [string]$expectedSignature.signature_version) {
        return [pscustomobject]@{
            code = "signature_version_mismatch"
            message = ("public api runtime signature version did not match source expected={0} current={1}" -f [string]$expectedSignature.signature_version, [string]$signature.signature_version)
        }
    }
    if (-not [string]::IsNullOrWhiteSpace([string]$expectedSignature.wrapper_sha256) -and [string]$signature.wrapper_sha256 -ne [string]$expectedSignature.wrapper_sha256) {
        return [pscustomobject]@{
            code = "source_hash_mismatch"
            message = ("public api wrapper sha256 did not match source expected={0} current={1}" -f [string]$expectedSignature.wrapper_sha256, [string]$signature.wrapper_sha256)
        }
    }
    if (-not [string]::IsNullOrWhiteSpace([string]$expectedSignature.platform_api_sha256) -and [string]$signature.platform_api_sha256 -ne [string]$expectedSignature.platform_api_sha256) {
        return [pscustomobject]@{
            code = "source_hash_mismatch"
            message = ("public api platform sha256 did not match source expected={0} current={1}" -f [string]$expectedSignature.platform_api_sha256, [string]$signature.platform_api_sha256)
        }
    }
    if ([string]$signature.python_executable -ne $pythonPath) {
        return [pscustomobject]@{
            code = "python_runtime_mismatch"
            message = ("public api python executable did not match workspace python expected={0} current={1}" -f $pythonPath, [string]$signature.python_executable)
        }
    }
    if ($signature.research_only -ne $true) {
        return [pscustomobject]@{
            code = "research_only_mode_required"
            message = "public api runtime must run with KIWOM_RESEARCH_ONLY_API=1"
        }
    }
    return $null
}

function Test-ReadyPublicApi() {
    $script:LastPublicApiCompatibilityIssue = $null
    $issue = Get-PublicApiCompatibilityIssue
    if ($null -ne $issue) {
        $script:LastPublicApiCompatibilityIssue = $issue
        Write-LaunchLog ([string]$issue.message)
        return $false
    }
    return $true
}

function Stop-IncompatiblePublicApiRuntime([string]$Reason) {
    $stopped = @()
    $warnings = @()
    $workspaceProcesses = @(Get-PublicApiWorkspaceProcesses)
    $workspacePids = @($workspaceProcesses | Select-Object -ExpandProperty ProcessId -Unique)
    $listeners = @(
        Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
            Where-Object { $_.OwningProcess -gt 0 } |
            Select-Object -ExpandProperty OwningProcess -Unique
    )
    $foreignListeners = @($listeners | Where-Object { $workspacePids -notcontains $_ })
    if ($foreignListeners.Count -gt 0) {
        Write-LaunchLog (
            "refusing to stop non-workspace port listener reason={0} listener_pids={1}" -f `
                $Reason, (($foreignListeners | Sort-Object -Unique) -join ",")
        )
        return $false
    }
    foreach ($listenerPid in ($listeners | Sort-Object -Unique)) {
        try {
            Stop-Process -Id $listenerPid -Force -ErrorAction Stop
            $stopped += $listenerPid
        } catch {
            $warnings += ("listener_pid={0}:{1}" -f $listenerPid, $_.Exception.Message)
        }
    }
    $deadline = (Get-Date).AddSeconds(10)
    while ((Get-Date) -lt $deadline) {
        $remaining = @(
            Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
                Where-Object { $_.OwningProcess -gt 0 }
        )
        if ($remaining.Count -eq 0) {
            break
        }
        Start-Sleep -Milliseconds 500
    }

    $remaining = @(
        Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
            Where-Object { $_.OwningProcess -gt 0 }
    )
    if ($warnings.Count -gt 0) {
        Write-LaunchLog ("incompatible public api stop warnings reason={0} warnings={1}" -f $Reason, ($warnings -join " | "))
    }
    if ($remaining.Count -gt 0) {
        Write-LaunchLog ("failed to clear incompatible public api reason={0} remaining_listener_pids={1}" -f $Reason, (($remaining | Select-Object -ExpandProperty OwningProcess -Unique) -join ","))
        return $false
    }
    Write-LaunchLog ("stopped incompatible public api reason={0} pids={1}" -f $Reason, (($stopped | Sort-Object -Unique) -join ","))
    return $true
}

if (Wait-ForHealth -timeoutSec 5) {
    if (Test-ReadyPublicApi) {
        Write-Host ("Public API ready on http://{0}:{1}" -f $HostAddress, $Port)
        exit 0
    }
    $issue = $script:LastPublicApiCompatibilityIssue
    if ($null -ne $issue) {
        Write-LaunchLog ("public api runtime is incompatible; attempting replacement reason={0}" -f [string]$issue.code)
        if (-not (Stop-IncompatiblePublicApiRuntime -Reason ([string]$issue.code))) {
            Write-Error ([string]$issue.message)
            exit 1
        }
    }
}

if (-not (Test-Path -LiteralPath $pythonPath)) {
    Write-Error ("Workspace python was not found: {0}" -f $pythonPath)
    exit 1
}
if (-not (Test-Path -LiteralPath $publicApiEntry)) {
    Write-Error ("public_api.py was not found: {0}" -f $publicApiEntry)
    exit 1
}

try {
    $startExitCode = Start-PublicApiProcess
    if ($startExitCode -ne 0) {
        throw ("public api launcher helper exit_code={0}" -f $startExitCode)
    }
    Write-LaunchLog ("started public api process via cmd helper port={0}" -f $Port)
} catch {
    Write-LaunchLog ("public api process start failed: {0}" -f $_.Exception.Message)
    Write-Error $_.Exception.Message
    exit 1
}

if (-not (Wait-ForHealth -timeoutSec 20)) {
    Write-LaunchLog "public api health check timed out after process start"
    Write-Error ("Public API did not become healthy on http://{0}:{1}" -f $HostAddress, $Port)
    exit 1
}

if (-not (Test-ReadyPublicApi)) {
    $issue = $script:LastPublicApiCompatibilityIssue
    if ($null -ne $issue) {
        Write-Error ([string]$issue.message)
    } else {
        Write-Error "Public API compatibility verification failed."
    }
    exit 1
}

Write-Host ("Public API ready on http://{0}:{1}" -f $HostAddress, $Port)
exit 0
