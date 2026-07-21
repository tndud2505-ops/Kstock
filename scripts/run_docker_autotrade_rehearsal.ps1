param(
    [switch]$NoBuild
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $projectRoot
try {
    if (-not $NoBuild) {
        docker compose build public-api
        if ($LASTEXITCODE -ne 0) { throw "Docker image build failed." }
    }

    docker compose run --rm --no-deps `
        -e KIWOM_RESEARCH_ONLY_API=1 `
        -e KIWOM_REST_TRADING_LIVE_ORDERS=0 `
        -e KIWOM_LINUX_AUTOTRADE_ENABLED=0 `
        -e KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE=0 `
        public-api `
        python -m unittest -v `
        tests.test_linux_autotrade_day_cycle `
        tests.test_linux_autotrade_scheduler `
        tests.test_linux_pipeline_health
    if ($LASTEXITCODE -ne 0) { throw "Docker autotrade rehearsal failed." }
} finally {
    Pop-Location
}
