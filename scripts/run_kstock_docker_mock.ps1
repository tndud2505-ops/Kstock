param(
    [switch]$KeepUp
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $projectRoot
try {
    if (-not $env:KSTOCK_KIWOOM_REST_ENV_FILE) {
        $env:KSTOCK_KIWOOM_REST_ENV_FILE = Join-Path $projectRoot "kiwoom.rest.env"
    }
    if (-not (Test-Path -LiteralPath $env:KSTOCK_KIWOOM_REST_ENV_FILE)) {
        throw "Mock credential fixture is missing: $env:KSTOCK_KIWOOM_REST_ENV_FILE"
    }

    $compose = @("docker", "compose", "-f", "compose.yaml", "-f", "compose.mock.yaml")
    & $compose[0] $compose[1..($compose.Length - 1)] config --quiet
    if ($LASTEXITCODE -ne 0) { throw "Mock Compose configuration failed." }

    & $compose[0] $compose[1..($compose.Length - 1)] up -d --wait
    if ($LASTEXITCODE -ne 0) { throw "Mock Docker stack failed to become healthy." }

    $liveOrders = (& $compose[0] $compose[1..($compose.Length - 1)] exec -T trading-api sh -c 'printenv KIWOOM_REST_TRADING_LIVE_ORDERS').Trim()
    if ($liveOrders -ne "0") { throw "Mock stack live-order gate is not disabled." }

    & $compose[0] $compose[1..($compose.Length - 1)] ps
    & $compose[0] $compose[1..($compose.Length - 1)] logs --no-color --tail=80 morning-pipeline trading-api trading-scheduler
    if ($LASTEXITCODE -ne 0) { throw "Could not read mock Docker logs." }
}
finally {
    if (-not $KeepUp) {
        & $compose[0] $compose[1..($compose.Length - 1)] down --remove-orphans
    }
    Pop-Location
}
