param(
    [string]$ProjectRoot = "",
    [string]$PublicApiUrl = "http://127.0.0.1:8100",
    [string]$AppUrl = "http://127.0.0.1:5174/scanner",
    [switch]$NoBrowser,
    [switch]$ShowErrorDialog
)

$ErrorActionPreference = "Stop"

function Show-LaunchError([string]$Message) {
    if (-not $ShowErrorDialog) {
        return
    }
    try {
        Add-Type -AssemblyName System.Windows.Forms
        [System.Windows.Forms.MessageBox]::Show($Message, "Kiwoom Public Web", "OK", "Error") | Out-Null
    } catch {
    }
}

function Test-WebReady([string]$Url, [int]$TimeoutSec = 3) {
    try {
        $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec $TimeoutSec
        return ($response.StatusCode -ge 200 -and $response.StatusCode -lt 500)
    } catch {
        return $false
    }
}

try {
    if (-not $ProjectRoot) {
        $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
    } else {
        $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
    }
    $envImportScript = Join-Path $ProjectRoot "scripts\import_key_value_env.ps1"
    if (Test-Path -LiteralPath $envImportScript) {
        . $envImportScript
        Import-KeyValueEnvFile -Path (Join-Path $ProjectRoot "public_api.env") -Quiet | Out-Null
    }

    $publicWebRoot = Join-Path $ProjectRoot "public-web"
    $ensureScript = Join-Path $ProjectRoot "scripts\ensure_public_api_server.ps1"
    $ensureDepsScript = Join-Path $ProjectRoot "scripts\ensure_public_web_dependencies.ps1"
    $npmCmd = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if (-not $npmCmd) {
        $npmCmd = Get-Command npm -ErrorAction SilentlyContinue
    }
    if (-not $npmCmd) {
        throw "npm was not found. Install Node.js before starting the public web app."
    }
    if (-not (Test-Path -LiteralPath $ensureScript)) {
        throw "ensure_public_api_server.ps1 was not found: $ensureScript"
    }
    if (-not (Test-Path -LiteralPath $ensureDepsScript)) {
        throw "ensure_public_web_dependencies.ps1 was not found: $ensureDepsScript"
    }
    if (-not (Test-Path -LiteralPath (Join-Path $publicWebRoot "package.json"))) {
        throw "public-web package.json was not found: $publicWebRoot"
    }

    $resolvedPublicApiHost = [string]$env:KIWOM_PUBLIC_API_HOST
    if ([string]::IsNullOrWhiteSpace($resolvedPublicApiHost)) {
        $resolvedPublicApiHost = "127.0.0.1"
    } elseif ($resolvedPublicApiHost -eq "0.0.0.0") {
        $resolvedPublicApiHost = "127.0.0.1"
    }
    $resolvedPublicApiPort = [string]$env:KIWOM_PUBLIC_API_PORT
    if ([string]::IsNullOrWhiteSpace($resolvedPublicApiPort)) {
        $resolvedPublicApiPort = "8100"
    }
    if (-not $PSBoundParameters.ContainsKey("PublicApiUrl")) {
        $PublicApiUrl = ("http://{0}:{1}" -f $resolvedPublicApiHost, $resolvedPublicApiPort)
    }

    $ensureArgs = @{
        ProjectRoot = $ProjectRoot
    }
    if (-not [string]::IsNullOrWhiteSpace([string]$env:KIWOM_PUBLIC_API_HOST)) {
        $ensureArgs.HostAddress = [string]$env:KIWOM_PUBLIC_API_HOST
    }
    if (-not [string]::IsNullOrWhiteSpace([string]$env:KIWOM_PUBLIC_API_PORT)) {
        $ensureArgs.Port = [int][string]$env:KIWOM_PUBLIC_API_PORT
    }
    if (-not [string]::IsNullOrWhiteSpace([string]$env:KIWOM_PUBLIC_API_ALLOWED_ORIGINS)) {
        $ensureArgs.AllowedOrigins = [string]$env:KIWOM_PUBLIC_API_ALLOWED_ORIGINS
    }

    & $ensureScript @ensureArgs
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($exitCode -ne 0) {
        throw "Public API server failed to start. exit_code=$exitCode"
    }

    & $ensureDepsScript -ProjectRoot $ProjectRoot
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($exitCode -ne 0) {
        throw "Public web dependencies are not ready. exit_code=$exitCode"
    }

    if (-not (Test-WebReady -Url $AppUrl)) {
        $stdoutLog = Join-Path $ProjectRoot "tmp\public_web_stdout.log"
        $stderrLog = Join-Path $ProjectRoot "tmp\public_web_stderr.log"
        $command = "`$env:VITE_API_BASE='$PublicApiUrl'; npm run dev -- --host 127.0.0.1 --port 5174"
        Start-Process `
            -FilePath "powershell.exe" `
            -ArgumentList @("-NoProfile", "-Command", $command) `
            -WorkingDirectory $publicWebRoot `
            -WindowStyle Hidden `
            -RedirectStandardOutput $stdoutLog `
            -RedirectStandardError $stderrLog | Out-Null

        $deadline = (Get-Date).AddSeconds(25)
        while ((Get-Date) -lt $deadline) {
            if (Test-WebReady -Url $AppUrl) {
                break
            }
            Start-Sleep -Seconds 2
        }
        if (-not (Test-WebReady -Url $AppUrl)) {
            throw "Public web app did not become ready on $AppUrl"
        }
    }

    if (-not $NoBrowser) {
        & (Join-Path $ProjectRoot "scripts\open_kiwoom_app_window.ps1") `
            -AppUrl $AppUrl `
            -ProfileName "KiwoomPublicWeb" `
            -WindowName "Kiwoom Public Web"
    }
    exit 0
} catch {
    $message = $_.Exception.Message
    $logPath = Join-Path $ProjectRoot "tmp\public_web_app_launcher.log"
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $logPath) | Out-Null
    Add-Content -LiteralPath $logPath -Value ("[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message)
    Show-LaunchError $message
    Write-Error $message
    exit 1
}
