param(
    [string]$ProjectRoot = "",
    [string]$AppUrl = "http://127.0.0.1:8100/docs",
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
        [System.Windows.Forms.MessageBox]::Show($Message, "Kiwoom Public API", "OK", "Error") | Out-Null
    } catch {
    }
}

try {
    if (-not $ProjectRoot) {
        $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
    } else {
        $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
    }

    $ensureScript = Join-Path $ProjectRoot "scripts\ensure_public_api_server.ps1"
    if (-not (Test-Path -LiteralPath $ensureScript)) {
        throw "ensure_public_api_server.ps1 was not found: $ensureScript"
    }

    & $ensureScript -ProjectRoot $ProjectRoot
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($exitCode -ne 0) {
        throw "Public API server failed to start. exit_code=$exitCode"
    }

    if (-not $NoBrowser) {
        & (Join-Path $ProjectRoot "scripts\open_kiwoom_app_window.ps1") `
            -AppUrl $AppUrl `
            -ProfileName "KiwoomPublicApi" `
            -WindowName "Kiwoom Public API"
    }
    exit 0
} catch {
    $message = $_.Exception.Message
    $logPath = Join-Path $ProjectRoot "tmp\public_api_app_launcher.log"
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $logPath) | Out-Null
    Add-Content -LiteralPath $logPath -Value ("[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message)
    Show-LaunchError $message
    Write-Error $message
    exit 1
}
