param(
    [string]$ProjectRoot = "",
    [string]$GatewayUrl = $env:KIWOM_SESSION_GATEWAY_URL,
    [string]$AppUrl = "http://127.0.0.1:8000/autotrade",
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
        [System.Windows.Forms.MessageBox]::Show($Message, "Kiwoom Trading Center", "OK", "Error") | Out-Null
    } catch {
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
        Import-KeyValueEnvFile -Path (Join-Path $ProjectRoot "kiwoom.runtime.env") -Quiet | Out-Null
    }
    if (-not $PSBoundParameters.ContainsKey("GatewayUrl") -and -not [string]::IsNullOrWhiteSpace([string]$env:KIWOM_SESSION_GATEWAY_URL)) {
        $GatewayUrl = [string]$env:KIWOM_SESSION_GATEWAY_URL
    }
    if ([string]::IsNullOrWhiteSpace($GatewayUrl)) {
        $GatewayUrl = "http://127.0.0.1:18765"
    }
    $GatewayUrl = $GatewayUrl.TrimEnd("/")

    $ensureScript = Join-Path $ProjectRoot "scripts\ensure_api_server.ps1"
    if (-not (Test-Path -LiteralPath $ensureScript)) {
        throw "ensure_api_server.ps1 was not found: $ensureScript"
    }

    & $ensureScript -ProjectRoot $ProjectRoot -GatewayUrl $GatewayUrl -RequireExternalGateway
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($exitCode -ne 0) {
        throw "Trading server failed to start. exit_code=$exitCode"
    }

    if (-not $NoBrowser) {
        & (Join-Path $ProjectRoot "scripts\open_kiwoom_app_window.ps1") `
            -AppUrl $AppUrl `
            -ProfileName "KiwoomTradingCenter" `
            -WindowName "Kiwoom Trading Center"
    }
    exit 0
} catch {
    $message = $_.Exception.Message
    $logPath = Join-Path $ProjectRoot "tmp\trading_center_app_launcher.log"
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $logPath) | Out-Null
    Add-Content -LiteralPath $logPath -Value ("[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message)
    Show-LaunchError $message
    Write-Error $message
    exit 1
}
