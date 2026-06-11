param(
    [string]$ProjectRoot = "",
    [string]$ApiHost = "127.0.0.1",
    [int]$ApiPort = 8111,
    [string]$PagesOrigin = "https://kiwom-public-web.pages.dev"
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$runScript = Join-Path $ProjectRoot "scripts\run_public_api_server.ps1"
$corsScript = Join-Path $ProjectRoot "scripts\test_public_api_cors.ps1"
$buildScript = Join-Path $ProjectRoot "scripts\build_public_pages_bundle.ps1"
$publicWebRoot = Join-Path $ProjectRoot "public-web"
$stdoutLog = Join-Path $ProjectRoot "tmp\public_stack_verify_stdout.log"
$stderrLog = Join-Path $ProjectRoot "tmp\public_stack_verify_stderr.log"

foreach ($path in @($runScript, $corsScript, $buildScript)) {
    if (-not (Test-Path -LiteralPath $path)) {
        throw "required script was not found: $path"
    }
}

function Resolve-FreePort([int]$PreferredPort, [int]$SearchSpan = 20) {
    for ($candidate = $PreferredPort; $candidate -lt ($PreferredPort + $SearchSpan); $candidate++) {
        $listener = Get-NetTCPConnection -LocalPort $candidate -State Listen -ErrorAction SilentlyContinue
        if (-not $listener) {
            return $candidate
        }
    }
    throw "No free port was found starting from $PreferredPort."
}

$resolvedPort = Resolve-FreePort -PreferredPort $ApiPort
$apiBase = "http://{0}:{1}" -f $ApiHost, $resolvedPort

$proc = $null
$cleanupPort = $resolvedPort
try {
    $proc = Start-Process `
        -FilePath "powershell.exe" `
        -ArgumentList @(
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            $runScript,
            "-ProjectRoot",
            $ProjectRoot,
            "-HostAddress",
            $ApiHost,
            "-Port",
            [string]$resolvedPort,
            "-AllowedOrigins",
            $PagesOrigin
        ) `
        -WindowStyle Hidden `
        -RedirectStandardOutput $stdoutLog `
        -RedirectStandardError $stderrLog `
        -PassThru

    $deadline = (Get-Date).AddSeconds(30)
    $healthy = $false
    while ((Get-Date) -lt $deadline) {
        try {
            $health = Invoke-RestMethod -Uri "$apiBase/health" -TimeoutSec 5
            if ($health.ok -eq $true) {
                $healthy = $true
                break
            }
        } catch {
        }
        Start-Sleep -Seconds 2
    }
    if (-not $healthy) {
        throw "public API did not become healthy on $apiBase"
    }

    $signature = Invoke-RestMethod -Uri "$apiBase/__workspace_signature" -TimeoutSec 5
    $corsJson = powershell -ExecutionPolicy Bypass -File $corsScript -ApiBase $apiBase -Origin $PagesOrigin
    $cors = $corsJson | ConvertFrom-Json
    $scan = Invoke-RestMethod -Uri "$apiBase/api/scan/snapshot" -TimeoutSec 20
    $longterm = Invoke-RestMethod -Uri "$apiBase/api/longterm/summary" -TimeoutSec 20

    & powershell -ExecutionPolicy Bypass -File $buildScript -ProjectRoot $ProjectRoot -PublicApiBase $apiBase
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($exitCode -ne 0) {
        throw "public Pages bundle build failed. exit_code=$exitCode"
    }

    $distAssets = Get-ChildItem (Join-Path $publicWebRoot "dist\assets") -Filter "*.js" -ErrorAction Stop
    $apiBaseEmbedded = $false
    foreach ($asset in $distAssets) {
        if (Select-String -Path $asset.FullName -Pattern ([regex]::Escape($apiBase)) -Quiet) {
            $apiBaseEmbedded = $true
            break
        }
    }

    [pscustomobject]@{
        api_base = $apiBase
        pages_origin = $PagesOrigin
        workspace_owner = $signature.owner
        workspace_port = $signature.port
        requested_port = $ApiPort
        resolved_port = $resolvedPort
        cors_origin_matched = [bool]$cors.OriginMatched
        scan_rows = @($scan.data.rows).Count
        longterm_candidates = @($longterm.data.candidates).Count
        dist_index_exists = Test-Path -LiteralPath (Join-Path $publicWebRoot "dist\index.html")
        dist_api_base_embedded = $apiBaseEmbedded
    } | ConvertTo-Json -Depth 5
} finally {
    if ($proc -and -not $proc.HasExited) {
        try {
            Stop-Process -Id $proc.Id -Force -ErrorAction Stop
        } catch {
        }
    }
    $listener = Get-NetTCPConnection -LocalPort $cleanupPort -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique
    foreach ($listenerPid in @($listener)) {
        try {
            Stop-Process -Id $listenerPid -Force -ErrorAction Stop
        } catch {
        }
    }
}
