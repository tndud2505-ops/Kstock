param(
    [string]$ProjectRoot = "",
    [string]$GatewayUrl = "http://127.0.0.1:18765",
    [switch]$EnableLiveOrders,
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
        [System.Windows.Forms.MessageBox]::Show($Message, "Kiwoom Gateway Login", "OK", "Error") | Out-Null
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
        Import-KeyValueEnvFile -Path (Join-Path $ProjectRoot "kiwoom.gateway.env") -Quiet | Out-Null
    }
    if (-not $PSBoundParameters.ContainsKey("GatewayUrl") -and -not [string]::IsNullOrWhiteSpace([string]$env:KIWOM_SESSION_GATEWAY_URL)) {
        $GatewayUrl = [string]$env:KIWOM_SESSION_GATEWAY_URL
    }
    $GatewayUrl = $GatewayUrl.TrimEnd("/")
    $gatewayUri = [Uri]$GatewayUrl
    $gatewayPort = $gatewayUri.Port
    if ($gatewayPort -le 0) {
        $gatewayPort = 18765
    }

    $startGatewayScript = Join-Path $ProjectRoot "scripts\start_kiwoom_session_gateway.ps1"
    if (-not (Test-Path -LiteralPath $startGatewayScript)) {
        throw "start_kiwoom_session_gateway.ps1 was not found: $startGatewayScript"
    }

    $gatewayArgs = @{
        ProjectRoot = $ProjectRoot
        HostAddress = $gatewayUri.Host
        Port = $gatewayPort
    }
    if ($EnableLiveOrders) {
        $gatewayArgs.EnableLiveOrders = $true
    }
    & $startGatewayScript @gatewayArgs
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($exitCode -ne 0) {
        throw "Gateway login server failed to start. exit_code=$exitCode"
    }

    if (-not $NoBrowser) {
        & (Join-Path $ProjectRoot "scripts\open_kiwoom_app_window.ps1") `
            -AppUrl "$GatewayUrl/session" `
            -ProfileName "KiwoomGatewayLogin" `
            -WindowName "Kiwoom Gateway Login"
    }
    exit 0
} catch {
    $message = $_.Exception.Message
    $logPath = Join-Path $ProjectRoot "tmp\gateway_login_app_launcher.log"
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $logPath) | Out-Null
    Add-Content -LiteralPath $logPath -Value ("[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message)
    Show-LaunchError $message
    Write-Error $message
    exit 1
}
