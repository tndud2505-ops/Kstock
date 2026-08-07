param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("morning", "post_close", "deploy_cached", "open_check", "audit")]
    [string]$Event,
    [switch]$Deploy,
    [switch]$RequireLiveOrders
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$cacheOnly = $Event -eq "deploy_cached"
$pipelineEvent = if ($cacheOnly) { "manual" } else { $Event }
Push-Location $projectRoot
try {
    $configHome = if ($env:KSTOCK_CONFIG_HOME) {
        $env:KSTOCK_CONFIG_HOME
    } else {
        Join-Path ([Environment]::GetFolderPath("UserProfile")) ".config\kstock"
    }
    $runtimeEnvFile = if ($env:KSTOCK_RUNTIME_ENV_FILE) {
        $env:KSTOCK_RUNTIME_ENV_FILE
    } else {
        Join-Path $configHome "runtime.env"
    }
    if (-not $cacheOnly -and -not $env:KSTOCK_KIWOOM_REST_ENV_FILE) {
        if (-not (Test-Path -LiteralPath $runtimeEnvFile)) {
            throw "Missing $runtimeEnvFile; install external Kiwoom credentials first."
        }
        $runtimePathLine = Get-Content -LiteralPath $runtimeEnvFile |
            Where-Object { $_ -match "^KSTOCK_KIWOOM_REST_ENV_FILE=" } |
            Select-Object -First 1
        if (-not $runtimePathLine) {
            throw "KSTOCK_KIWOOM_REST_ENV_FILE is missing in $runtimeEnvFile"
        }
        $env:KSTOCK_KIWOOM_REST_ENV_FILE = ($runtimePathLine -split "=", 2)[1].Trim()
    }
    if (-not $cacheOnly) {
        & python scripts/manage_kiwoom_credentials.py verify `
            --secret-file $env:KSTOCK_KIWOOM_REST_ENV_FILE `
            --runtime-env-file $runtimeEnvFile `
            --project-root $projectRoot | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "External Kiwoom credential verification failed." }
    }

    $statusPath = if ($Event -eq "open_check") { "/app/tmp/linux_orchestrator.last.json" } else { "/app/tmp/real_kstock_harness.$Event.last.json" }
    $logPath = Join-Path $projectRoot "tmp\real_kstock_harness.$Event.log"
    New-Item -ItemType Directory -Force (Split-Path -Parent $logPath) | Out-Null

    if ($Event -eq "audit") {
        $previousErrorActionPreference = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            $auditArgs = @(
                "-T", "trading-api",
                "python", "scripts/audit_linux_kstock_runtime.py",
                "--project-root", "/app",
                "--public-api-base", "http://public-api:8100",
                "--trading-api-base", "http://trading-api:8200",
                "--output", $statusPath
            )
            if ($RequireLiveOrders) { $auditArgs += "--require-live-orders" }
            docker compose exec @auditArgs 2>&1 | Tee-Object -FilePath $logPath | Out-Null
            $dockerExit = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $previousErrorActionPreference
        }
        docker compose exec -T trading-api python scripts/summarize_linux_kstock_audit.py --report $statusPath
        Write-Output "report=$statusPath log=$logPath"
        if ($dockerExit -ne 0) { throw "AWS KSTOCK runtime audit failed. Existing services were not started or recreated. See $logPath" }
        exit 0
    }

    $restEnv = if ($env:KSTOCK_KIWOOM_REST_ENV_FILE) { $env:KSTOCK_KIWOOM_REST_ENV_FILE } else { "/app/kiwoom.rest.env" }
    $pipelineEnv = Join-Path $projectRoot "public_pipeline.env"
    if (-not (Test-Path -LiteralPath $pipelineEnv)) { throw "Missing $pipelineEnv. Copy public_pipeline.env.example and fill the server values." }

    function Get-EnvValue([string]$Path, [string]$Name) {
        $line = Get-Content -LiteralPath $Path | Where-Object { $_ -match "^$([regex]::Escape($Name))=" } | Select-Object -First 1
        if (-not $line) { return "" }
        return ($line -split "=", 2)[1].Trim()
    }

    if (-not $cacheOnly) {
        if (-not (Test-Path -LiteralPath $restEnv)) { throw "Missing $restEnv" }
        foreach ($names in @(@("KIWOOM_REST_APP_KEY", "KIWOM_REST_APP_KEY"), @("KIWOOM_REST_APP_SECRET", "KIWOM_REST_APP_SECRET"))) {
            $keyValue = Get-EnvValue $restEnv $names[0]
            if (-not $keyValue) { $keyValue = Get-EnvValue $restEnv $names[1] }
            if (-not $keyValue) { throw "$($names[0]) is missing in $restEnv" }
        }
        if (-not (Get-EnvValue $pipelineEnv "KIWOM_REST_EXPECTED_OUTBOUND_IP")) {
            throw "KIWOM_REST_EXPECTED_OUTBOUND_IP is missing in $pipelineEnv"
        }
    }
    if ($Deploy -and -not (Get-EnvValue $pipelineEnv "CLOUDFLARE_API_TOKEN")) {
        throw "CLOUDFLARE_API_TOKEN is missing in $pipelineEnv; actual Pages deployment is refused."
    }

    if ($Event -eq "open_check") {
        $previousErrorActionPreference = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            docker compose run --rm --no-deps public-api python scripts/check_linux_pipeline_health.py --status-path $statusPath --max-age-hours 4 2>&1 | Tee-Object -FilePath $logPath
            $dockerExit = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $previousErrorActionPreference
        }
        if ($dockerExit -ne 0) { throw "Real KSTOCK open check failed." }
        exit 0
    }

    if (-not $cacheOnly) {
        $previousErrorActionPreference = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            docker compose up -d --wait public-api 2>&1 | Tee-Object -FilePath $logPath
            $dockerExit = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $previousErrorActionPreference
        }
        if ($dockerExit -ne 0) { throw "Public API container did not become healthy." }
    } else {
        Set-Content -LiteralPath $logPath -Value "" -Encoding utf8
    }

    $pipelineArgs = @(
        "run", "--no-build", "--rm", "--no-deps",
        "-e", "KIWOM_REST_LIVE_ORDERS=0",
        "-e", "KIWOM_GATEWAY_ENABLE_LIVE_ORDERS=0",
        "-e", "KIWOOM_REST_TRADING_LIVE_ORDERS=0",
        "-e", "KIWOM_ALLOW_DOCKER_SECRET_FILE_MODE=1",
        "-e", "KIWOM_LINUX_AUTOTRADE_ENABLED=0",
        "-e", "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE=0",
        "morning-pipeline",
        "python", "scripts/run_linux_morning_pipeline.py",
        "--project-root", "/app",
        "--rest-env-file", "/app/kiwoom.rest.env",
        "--pipeline-env-file", "/app/public_pipeline.env",
        "--public-api-base", "http://127.0.0.1:8100",
        "--deployment-mode", "production",
        "--status-path", $statusPath,
        "--event", $pipelineEvent
    )
    $composeFileArgs = @()
    if ($cacheOnly) {
        $composeFileArgs = @("-f", "compose.public-release.yaml")
        $serviceIndex = [Array]::IndexOf($pipelineArgs, "morning-pipeline")
        if ($serviceIndex -lt 0) { throw "Cache-only Compose service replacement failed." }
        $pipelineArgs[$serviceIndex] = "public-release"
        $pipelineArgs += "--reuse-current-cache"
    }
    if (-not $Deploy) { $pipelineArgs += "--skip-deploy" }
    $previousErrorActionPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        docker compose @composeFileArgs @pipelineArgs 2>&1 | Tee-Object -FilePath $logPath -Append
        $dockerExit = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousErrorActionPreference
    }
    if ($dockerExit -ne 0) { throw "Real KSTOCK $Event pipeline failed. See $logPath" }
    Write-Output "Real KSTOCK $Event pipeline completed. Live orders were forced off."
} finally {
    Pop-Location
}
