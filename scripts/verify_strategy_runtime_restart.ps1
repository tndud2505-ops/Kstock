param(
    [string]$ApiUrl = "http://127.0.0.1:8000",
    [string]$GatewayUrl = $env:KIWOM_SESSION_GATEWAY_URL,
    [switch]$MockGateway,
    [switch]$AllowApiRestart,
    [string]$RestartCommand = ""
)

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$delegate = Join-Path $ProjectRoot "scripts\verify_gateway_restart_preserves_session.ps1"
if (-not (Test-Path -LiteralPath $delegate)) {
    Write-Error "verify_gateway_restart_preserves_session.ps1 was not found: $delegate"
    exit 2
}

if ($MockGateway) {
    & $delegate -ApiUrl $ApiUrl -GatewayUrl $GatewayUrl -MockGateway
    exit $LASTEXITCODE
}

if ($AllowApiRestart) {
    & $delegate -ApiUrl $ApiUrl -GatewayUrl $GatewayUrl -AllowApiRestart -RestartCommand $RestartCommand
    exit $LASTEXITCODE
}

& $delegate -ApiUrl $ApiUrl -GatewayUrl $GatewayUrl
exit $LASTEXITCODE
