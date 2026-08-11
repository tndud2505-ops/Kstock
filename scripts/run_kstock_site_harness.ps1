param(
    [string]$ProjectRoot = "",
    [string]$HostAddress = "127.0.0.1",
    [int]$Port = 4175,
    [string]$Route = "/methodology?view=loan",
    [string]$PublicApiBase = "http://127.0.0.1:8100",
    [string]$DeployedBundleBase = "https://www.kstockclock.com",
    [switch]$RefreshStaticSnapshots,
    [switch]$SkipDeployedBundleSync,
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
$bundleSyncScript = Join-Path $ProjectRoot "scripts\sync_kstock_public_bundle.py"
$qualityScript = Join-Path $ProjectRoot "scripts\verify_public_data_quality.py"
$browserVerifyScript = Join-Path $ProjectRoot "scripts\verify_kstock_public_site_browser.py"
$previewScript = Join-Path $ProjectRoot "scripts\preview_public_pages_bundle.ps1"
$openScript = Join-Path $ProjectRoot "scripts\open_kiwoom_app_window.ps1"
foreach ($requiredScript in @($buildScript, $fastExportScript, $bundleSyncScript, $qualityScript, $browserVerifyScript, $previewScript, $openScript)) {
    if (-not (Test-Path -LiteralPath $requiredScript -PathType Leaf)) {
        throw "Required KSTOCK site harness script was not found: $requiredScript"
    }
}

$pythonPath = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) {
    throw "KSTOCK site harness requires the workspace Python: $pythonPath"
}

$publicDataRoot = Join-Path $ProjectRoot "public-web\public\data"
$bundleSource = "existing_local_bundle"
$bundleSyncWarning = $null
if (-not $RefreshStaticSnapshots.IsPresent -and -not $SkipDeployedBundleSync.IsPresent) {
    $bundleSyncOutput = & $pythonPath $bundleSyncScript `
        --source-base $DeployedBundleBase `
        --data-root $publicDataRoot
    $bundleSyncExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($bundleSyncExitCode -eq 0) {
        $bundleSource = "verified_deployed_bundle"
    } else {
        $bundleSyncWarning = [string]($bundleSyncOutput | Select-Object -Last 1)
        $priorValidation = & $pythonPath $qualityScript --data-root $publicDataRoot
        $priorValidationExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
        if ($priorValidationExitCode -ne 0) {
            throw "KSTOCK deployed bundle sync failed and no prior verified local bundle is available. sync=$bundleSyncWarning"
        }
        $bundleSource = "prior_verified_local_bundle"
    }
}

$scanSnapshotPath = Join-Path $ProjectRoot "public-web\public\data\scan-snapshot.json"
$scanSnapshot = Get-Content -LiteralPath $scanSnapshotPath -Raw -Encoding UTF8 | ConvertFrom-Json
$activeStockCount = @($scanSnapshot.rows).Count
if ($activeStockCount -le 0) {
    throw "KSTOCK active scanner snapshot is empty: $scanSnapshotPath"
}

if ($RefreshStaticSnapshots.IsPresent) {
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
    $bundleSource = "local_public_api_export"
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

$manifest = Get-Content -LiteralPath (Join-Path $publicDataRoot "manifest.json") -Raw -Encoding UTF8 | ConvertFrom-Json
$simulationSummary = Get-Content -LiteralPath (Join-Path $publicDataRoot "shortterm-simulation-summary.json") -Raw -Encoding UTF8 | ConvertFrom-Json
$candidateWeightPolicy = Get-Content -LiteralPath (Join-Path $publicDataRoot "candidate-weight-policy.json") -Raw -Encoding UTF8 | ConvertFrom-Json
$parameterDefaults = Get-Content -LiteralPath (Join-Path $publicDataRoot "parameter-defaults.json") -Raw -Encoding UTF8 | ConvertFrom-Json
$staticPolicy = [ordered]@{
    common_universe_id = [string]$manifest.common_universe_id
    common_universe_count = [int]$manifest.common_universe_count
    simulation_base_id = [string]$simulationSummary.meta.base_id
    simulation_window = [string]$simulationSummary.filters.window
    weight_selection_window = [string]$candidateWeightPolicy.window
    weight_policy_id = [string]$candidateWeightPolicy.policy_id
    research_artifact_base_id = [string]$candidateWeightPolicy.meta.base_id
    research_artifact_universe_count = [int]$candidateWeightPolicy.meta.universe_count
    research_artifact_generated_at = [string]$candidateWeightPolicy.generated_at
    site_initial_profile_id = [string]$parameterDefaults.selection.effective_profile_id
    site_shortterm_profile_fingerprint = [string]$parameterDefaults.selection.shortterm_profile_fingerprint
    site_parameter_artifact_sha256 = [string]$manifest.deployment_contract.parameter_profile.public_artifact_sha256
    site_initial_profile_status = [string]$parameterDefaults.selection.status
    site_initial_weights = $parameterDefaults.shortterm.score.outer
    research_candidate_weights = $candidateWeightPolicy.selected_weights
    research_weight_timing = $candidateWeightPolicy.research_timing
    selection_mode = [string]$simulationSummary.meta.selection_mode
    membership_mode = [string]$simulationSummary.meta.membership_mode
    anomaly_history_mode = [string]$simulationSummary.meta.anomaly_history_mode
    execution_price_basis = [string]$simulationSummary.meta.execution_price_basis
    fees_slippage_included = [bool]$simulationSummary.methodology.fees_slippage_included
    research_only = [bool]$candidateWeightPolicy.research_only
    live_authority = [bool]$candidateWeightPolicy.live_authority
    evidence_status = [string]$candidateWeightPolicy.evidence_status
    raw_replay_published = ($null -ne $manifest.simulation_replay -or $null -ne $manifest.simulation_feature_tape_set)
}

if ([string]$candidateWeightPolicy.window -cne "3m" -or $candidateWeightPolicy.research_only -ne $true) {
    throw "KSTOCK static candidate weight policy must be a research-only 3m artifact."
}
if ($candidateWeightPolicy.live_authority -ne $false -or [string]$candidateWeightPolicy.candidate_score_source -cne "public_3m_research_replay") {
    throw "KSTOCK static candidate weight policy must not grant live trading authority."
}
if ([string]$candidateWeightPolicy.meta.base_id -notmatch '^[0-9a-f]{64}$' -or [int]$candidateWeightPolicy.meta.universe_count -le 0) {
    throw "KSTOCK static candidate weight policy research evidence is invalid."
}
$researchTiming = $candidateWeightPolicy.research_timing
if ($null -eq $researchTiming -or [int]$researchTiming.combination_count -ne [int]$candidateWeightPolicy.evaluated_count) {
    throw "KSTOCK research timing combination count is invalid."
}
if ([string]$researchTiming.status -ceq "complete") {
    if (
        [string]$researchTiming.clock -cne "monotonic" -or
        [int]$researchTiming.completed_count -ne [int]$candidateWeightPolicy.evaluated_count -or
        @($researchTiming.combinations).Count -ne [int]$candidateWeightPolicy.evaluated_count
    ) {
        throw "KSTOCK completed research timing is incomplete."
    }
} elseif ([string]$researchTiming.status -ceq "not_recorded_legacy_artifact") {
    if ([int]$researchTiming.completed_count -ne 0 -or @($researchTiming.combinations).Count -ne 0) {
        throw "KSTOCK legacy research timing marker is invalid."
    }
} else {
    throw "KSTOCK research timing status is invalid."
}
foreach ($field in @("rs", "pattern", "quality")) {
    if ($null -eq $parameterDefaults.shortterm.score.outer.$field) {
        throw "KSTOCK site initial parameter profile is missing weight: $field"
    }
}
$parameterProfile = $manifest.deployment_contract.parameter_profile
$parameterArtifactPath = Join-Path $publicDataRoot "parameter-defaults.json"
$parameterArtifactHash = (Get-FileHash -LiteralPath $parameterArtifactPath -Algorithm SHA256).Hash.ToLowerInvariant()
if ([string]$parameterProfile.effective_profile_id -cne [string]$parameterDefaults.selection.effective_profile_id) {
    throw "KSTOCK manifest/site effective parameter profile mismatch."
}
if ([string]$parameterProfile.shortterm_profile_fingerprint -cne [string]$parameterDefaults.selection.shortterm_profile_fingerprint) {
    throw "KSTOCK manifest/site shortterm profile fingerprint mismatch."
}
if ([string]$parameterProfile.public_artifact_sha256 -cne $parameterArtifactHash) {
    throw "KSTOCK manifest/site parameter artifact hash mismatch."
}
if ($null -ne $manifest.simulation_feature_tape_set) {
    if (
        [int]$manifest.simulation_feature_tape_set.universe_count -ne [int]$manifest.common_universe_count -or
        [string]$manifest.simulation_feature_tape_set.membership_fingerprint -cne [string]$simulationSummary.meta.membership_fingerprint -or
        $manifest.simulation_feature_tape_set.orders_authorized -ne $false
    ) {
        throw "KSTOCK partitioned simulation set must match the full public universe."
    }
} elseif ($null -eq $manifest.simulation_replay -or [string]$manifest.simulation_replay.base_id -cne [string]$simulationSummary.meta.base_id) {
    throw "KSTOCK static bundle must publish the verified full-universe simulation replay."
}
$runtimePolicy = $null
if ($VerifyRuntimeSimulation.IsPresent) {
    $runtimeWeights = $parameterDefaults.shortterm.score.outer
    $runtimeSummaryUri = ($PublicApiBase.TrimEnd("/") + "/api/simulation/shortterm/summary?window=1m&industry=all&top_n=5&score_preset=custom&rs_weight={0}&chart_weight={1}&quality_weight={2}") -f `
        ([Convert]::ToString([double]$runtimeWeights.rs, [Globalization.CultureInfo]::InvariantCulture)), `
        ([Convert]::ToString([double]$runtimeWeights.pattern, [Globalization.CultureInfo]::InvariantCulture)), `
        ([Convert]::ToString([double]$runtimeWeights.quality, [Globalization.CultureInfo]::InvariantCulture))
    $runtimeSummaryEnvelope = Invoke-RestMethod -Uri $runtimeSummaryUri -TimeoutSec 600
    $runtimeSummary = if ($null -ne $runtimeSummaryEnvelope.data) { $runtimeSummaryEnvelope.data } else { $runtimeSummaryEnvelope }
    if ([string]$runtimeSummary.meta.base_id -cne [string]$simulationSummary.meta.base_id) {
        throw "KSTOCK static/runtime daily simulation base_id mismatch."
    }
    if ([string]$runtimeSummary.filters.window -cne "1m" -or [string]$runtimeSummary.filters.score_preset -cne "custom") {
        throw "KSTOCK runtime simulation must use the current 1m effective profile."
    }
    if ([int]$runtimeSummary.meta.universe_count -ne [int]$manifest.common_universe_count) {
        throw "KSTOCK runtime daily simulation universe count does not match the public bundle."
    }
    foreach ($field in @("rs", "pattern", "quality")) {
        $summaryField = if ($field -ceq "pattern") { "chart" } else { $field }
        if ([double]$runtimeSummary.filters.score_weights.$summaryField -ne [double]$runtimeWeights.$field) {
            throw "KSTOCK runtime simulation effective profile mismatch: $field"
        }
    }
    $runtimePolicy = [ordered]@{
        base_id = [string]$runtimeSummary.meta.base_id
        display_window = [string]$runtimeSummary.filters.window
        universe_count = [int]$runtimeSummary.meta.universe_count
        membership_fingerprint = [string]$runtimeSummary.meta.membership_fingerprint
        effective_profile_id = [string]$parameterDefaults.selection.effective_profile_id
        effective_weights = $runtimeWeights
        research_grid_requested = $false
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

$browserVerificationOutput = & $pythonPath $browserVerifyScript `
    --base-url $previewUrl `
    --data-root $publicDataRoot
$browserVerificationExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($browserVerificationExitCode -ne 0) {
    $browserVerificationError = [string]($browserVerificationOutput | Select-Object -Last 1)
    throw "KSTOCK browser behavior verification failed. exit_code=$browserVerificationExitCode detail=$browserVerificationError"
}
$browserVerification = $browserVerificationOutput | Select-Object -Last 1 | ConvertFrom-Json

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
    bundle_source = $bundleSource
    bundle_sync_warning = $bundleSyncWarning
    verified_routes = @($verifiedRoutes | Select-Object -Unique)
    browser_verification = $browserVerification
    static_policy = $staticPolicy
    runtime_policy = $runtimePolicy
}

$statePath = Join-Path $ProjectRoot "tmp\kstock_site_harness.json"
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $statePath) | Out-Null
$stateJson = $state | ConvertTo-Json -Depth 8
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
