param(
    [string]$ProjectRoot = "",
    [string]$HostAddress = "127.0.0.1",
    [int]$Port = 4175,
    [string]$Route = "/methodology?view=loan",
    [string]$PublicApiBase = "http://127.0.0.1:8100",
    [switch]$RefreshStaticSnapshots,
    [switch]$VerifyRuntimeSimulation,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"

function Test-KStockPreview([string]$Url) {
    try {
        $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 5
        return (
            $response.StatusCode -ge 200 -and
            $response.StatusCode -lt 500 -and
            $response.Content -like "*<title>K Stock</title>*"
        )
    } catch {
        return $false
    }
}

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

if (-not $Route.StartsWith("/")) {
    $Route = "/$Route"
}

$buildScript = Join-Path $ProjectRoot "scripts\build_public_pages_bundle.ps1"
$fastExportScript = Join-Path $ProjectRoot "scripts\export_public_pages_static_snapshots.py"
$previewScript = Join-Path $ProjectRoot "scripts\preview_public_pages_bundle.ps1"
$openScript = Join-Path $ProjectRoot "scripts\open_kiwoom_app_window.ps1"
foreach ($requiredScript in @($buildScript, $fastExportScript, $previewScript, $openScript)) {
    if (-not (Test-Path -LiteralPath $requiredScript -PathType Leaf)) {
        throw "Required KSTOCK site harness script was not found: $requiredScript"
    }
}

$scanSnapshotPath = Join-Path $ProjectRoot "public-web\public\data\scan-snapshot.json"
$scanSnapshot = Get-Content -LiteralPath $scanSnapshotPath -Raw -Encoding UTF8 | ConvertFrom-Json
$activeStockCount = @($scanSnapshot.rows).Count
if ($activeStockCount -le 0) {
    throw "KSTOCK active scanner snapshot is empty: $scanSnapshotPath"
}

if ($RefreshStaticSnapshots.IsPresent) {
    $pythonPath = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) {
        throw "KSTOCK fast static exporter requires the workspace Python: $pythonPath"
    }
    $fastExportOutput = & $pythonPath $fastExportScript `
        --project-root $ProjectRoot `
        --api-base $PublicApiBase `
        --deployment-mode preview `
        --stock-detail-limit $activeStockCount `
        --chart-period 120 `
        --min-scan-rows $activeStockCount `
        --expected-stock-count $activeStockCount `
        --max-workers 8 `
        --progress-every 100 `
        --allow-in-place-fallback
    $fastExportExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($fastExportExitCode -ne 0) {
        $lastExportLine = [string]($fastExportOutput | Select-Object -Last 1)
        throw "KSTOCK fast static export failed. exit_code=$fastExportExitCode detail=$lastExportLine"
    }
}

# Build the same static bundle that is eligible for deployment, without deploying it.
$buildArgs = @{
    ProjectRoot = $ProjectRoot
    PublicApiBase = $PublicApiBase
    DeploymentMode = "preview"
    StaticOnly = $true
    StockDetailLimit = $activeStockCount
    MinScanRows = $activeStockCount
}
& $buildScript @buildArgs
$buildExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($buildExitCode -ne 0) {
    throw "KSTOCK pre-deploy bundle build failed. exit_code=$buildExitCode"
}

$publicDataRoot = Join-Path $ProjectRoot "public-web\public\data"
$manifest = Get-Content -LiteralPath (Join-Path $publicDataRoot "manifest.json") -Raw -Encoding UTF8 | ConvertFrom-Json
$simulationSummary = Get-Content -LiteralPath (Join-Path $publicDataRoot "shortterm-simulation-summary.json") -Raw -Encoding UTF8 | ConvertFrom-Json
$candidateWeightPolicy = Get-Content -LiteralPath (Join-Path $publicDataRoot "candidate-weight-policy.json") -Raw -Encoding UTF8 | ConvertFrom-Json
$staticPolicy = [ordered]@{
    common_universe_id = [string]$manifest.common_universe_id
    common_universe_count = [int]$manifest.common_universe_count
    simulation_base_id = [string]$simulationSummary.meta.base_id
    simulation_window = [string]$simulationSummary.filters.window
    weight_selection_window = [string]$candidateWeightPolicy.window
    weight_policy_id = [string]$candidateWeightPolicy.policy_id
    selected_weights = $candidateWeightPolicy.selected_weights
    selection_mode = [string]$simulationSummary.meta.selection_mode
    membership_mode = [string]$simulationSummary.meta.membership_mode
    anomaly_history_mode = [string]$simulationSummary.meta.anomaly_history_mode
    execution_price_basis = [string]$simulationSummary.meta.execution_price_basis
    fees_slippage_included = [bool]$simulationSummary.methodology.fees_slippage_included
    research_only = [bool]$candidateWeightPolicy.research_only
    live_authority = [bool]$candidateWeightPolicy.live_authority
    evidence_status = [string]$candidateWeightPolicy.evidence_status
    raw_replay_published = ($null -ne $manifest.simulation_replay)
}

if ([string]$candidateWeightPolicy.window -cne "3m" -or $candidateWeightPolicy.research_only -ne $true) {
    throw "KSTOCK static candidate weight policy must be a research-only 3m artifact."
}
if ($candidateWeightPolicy.live_authority -ne $false -or [string]$candidateWeightPolicy.candidate_score_source -cne "public_3m_research_replay") {
    throw "KSTOCK static candidate weight policy must not grant live trading authority."
}
if ([string]$candidateWeightPolicy.meta.base_id -cne [string]$simulationSummary.meta.base_id) {
    throw "KSTOCK static candidate weight policy/simulation base_id mismatch."
}
if ([int]$candidateWeightPolicy.meta.universe_count -ne [int]$manifest.common_universe_count) {
    throw "KSTOCK static candidate weight policy does not match the common universe count."
}
$runtimePolicy = $null
if ($VerifyRuntimeSimulation.IsPresent) {
    $runtimeSummaryEnvelope = Invoke-RestMethod `
        -Uri ($PublicApiBase.TrimEnd("/") + "/api/simulation/shortterm/summary?window=1m&industry=all&top_n=5") `
        -TimeoutSec 600
    $runtimeGridEnvelope = Invoke-RestMethod `
        -Uri ($PublicApiBase.TrimEnd("/") + "/api/simulation/shortterm/weight-grid?window=3m") `
        -TimeoutSec 1800
    $runtimeSummary = if ($null -ne $runtimeSummaryEnvelope.data) { $runtimeSummaryEnvelope.data } else { $runtimeSummaryEnvelope }
    $runtimeGrid = if ($null -ne $runtimeGridEnvelope.data) { $runtimeGridEnvelope.data } else { $runtimeGridEnvelope }
    if ([string]$runtimeSummary.meta.base_id -cne [string]$runtimeGrid.meta.base_id) {
        throw "KSTOCK runtime simulation summary/grid base_id mismatch."
    }
    if ([string]$runtimeSummary.filters.window -cne "1m" -or [string]$runtimeGrid.window -cne "3m") {
        throw "KSTOCK runtime must use 1m display summary and 3m automatic weight selection."
    }
    if ($runtimeGrid.promotion_eligible -ne $false) {
        throw "KSTOCK runtime simulation must disclose that current-core replay is not promotion eligible."
    }
    if ([string]$runtimeGrid.meta.base_id -cne [string]$candidateWeightPolicy.meta.base_id) {
        throw "KSTOCK static/runtime 3m weight policy base_id mismatch."
    }
    if ([int]$runtimeGrid.meta.universe_count -ne [int]$manifest.common_universe_count) {
        throw "KSTOCK runtime 3m weight universe count does not match the common universe."
    }
    if ([string]$runtimeGrid.meta.membership_fingerprint -cne [string]$candidateWeightPolicy.meta.membership_fingerprint) {
        throw "KSTOCK static/runtime 3m membership fingerprint mismatch."
    }
    $runtimeSelected = @(
        $runtimeGrid.results | Sort-Object `
            @{ Expression = { [double]$_.metrics.cumulative_return_pct }; Descending = $true }, `
            @{ Expression = { [double]$_.metrics.max_drawdown_pct }; Descending = $true }, `
            @{ Expression = { [double]$_.metrics.average_trade_return_pct }; Descending = $true }, `
            @{ Expression = { [double]$_.metrics.win_rate_pct }; Descending = $true }, `
            @{ Expression = { [double]$_.metrics.trade_count }; Descending = $true }
    ) | Select-Object -First 1
    if ($null -eq $runtimeSelected) {
        throw "KSTOCK runtime 3m weight grid is empty."
    }
    foreach ($field in @("rs", "pattern", "quality")) {
        if ([double]$runtimeSelected.weights.$field -ne [double]$candidateWeightPolicy.selected_weights.$field) {
            throw "KSTOCK static/runtime selected weight mismatch: $field"
        }
    }
    $runtimePolicy = [ordered]@{
        base_id = [string]$runtimeGrid.meta.base_id
        display_window = [string]$runtimeSummary.filters.window
        weight_selection_window = [string]$runtimeGrid.window
        universe_count = [int]$runtimeGrid.meta.universe_count
        membership_fingerprint = [string]$runtimeGrid.meta.membership_fingerprint
        selected_weights = $runtimeSelected.weights
        promotion_eligible = [bool]$runtimeGrid.promotion_eligible
        grid_result_count = @($runtimeGrid.results).Count
    }
}
$previewUrl = "http://{0}:{1}" -f $HostAddress, $Port
$listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
$reusedPreview = $false
$previewProcessId = $null
if ($listener) {
    if (-not (Test-KStockPreview -Url $previewUrl)) {
        throw "Port $Port is already in use by a non-KSTOCK service."
    }
    $reusedPreview = $true
    $previewProcessId = [int]$listener.OwningProcess
} else {
    $previewOutput = & $previewScript -ProjectRoot $ProjectRoot -HostAddress $HostAddress -Port $Port
    $previewExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($previewExitCode -ne 0) {
        throw "KSTOCK preview failed to start. exit_code=$previewExitCode"
    }
    $previewResult = $previewOutput | Select-Object -Last 1 | ConvertFrom-Json
    $previewUrl = [string]$previewResult.PreviewUrl
    $previewProcessId = [int]$previewResult.ProcessId
}

if (-not (Test-KStockPreview -Url $previewUrl)) {
    throw "KSTOCK preview identity check failed: $previewUrl"
}

$reviewUrl = "$previewUrl$Route"
$verifiedRoutes = @(
    $Route,
    "/simulation",
    "/methodology?view=simulation",
    "/rs",
    "/longterm",
    "/anomaly"
)
foreach ($verifiedRoute in ($verifiedRoutes | Select-Object -Unique)) {
    $verifiedUrl = "$previewUrl$verifiedRoute"
    $routeResponse = Invoke-WebRequest -Uri $verifiedUrl -UseBasicParsing -TimeoutSec 10
    if ($routeResponse.StatusCode -ne 200) {
        throw "KSTOCK review route did not return HTTP 200: $verifiedUrl"
    }
}

$gitBranch = ""
$gitCommit = ""
$workspaceDirty = $false
try {
    $gitBranch = [string](& git -C $ProjectRoot branch --show-current 2>$null | Select-Object -First 1)
    $gitCommit = [string](& git -C $ProjectRoot rev-parse --short HEAD 2>$null | Select-Object -First 1)
    $workspaceDirty = @(& git -C $ProjectRoot status --porcelain 2>$null).Count -gt 0
} catch {
}

$state = [ordered]@{
    harness = "KSTOCK_PREDEPLOY_SITE"
    source = "public-web"
    deployed = $false
    build_source = "current_workspace"
    preview_url = $previewUrl
    review_url = $reviewUrl
    default_route = $Route
    process_id = $previewProcessId
    reused_preview = $reusedPreview
    git_branch = $gitBranch.Trim()
    git_commit = $gitCommit.Trim()
    workspace_dirty = $workspaceDirty
    built_at = (Get-Date).ToString("o")
    verified_routes = @($verifiedRoutes | Select-Object -Unique)
    static_policy = $staticPolicy
    runtime_policy = $runtimePolicy
}

$statePath = Join-Path $ProjectRoot "tmp\kstock_site_harness.json"
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $statePath) | Out-Null
$stateJson = $state | ConvertTo-Json -Depth 4
[System.IO.File]::WriteAllText($statePath, $stateJson + [Environment]::NewLine, (New-Object System.Text.UTF8Encoding($false)))

if (-not $NoBrowser) {
    & $openScript `
        -AppUrl $reviewUrl `
        -ProfileName "KStockPredeploySite" `
        -WindowName "KSTOCK pre-deploy site"
    $openExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($openExitCode -ne 0) {
        throw "KSTOCK preview browser failed to open. exit_code=$openExitCode"
    }
}

$stateJson
