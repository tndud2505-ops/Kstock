param(
    [string]$ProjectRoot = "",
    [string]$HostAddress = "127.0.0.1",
    [int]$Port = 4275,
    [string]$Route = "/anomaly",
    [string]$PublicApiBase = "http://127.0.0.1:8100",
    [string]$DeployedBundleBase = "https://www.kstockclock.com",
    [switch]$PublishCompletedUi,
    [switch]$RefreshStaticSnapshots,
    [switch]$SkipDeployedBundleSync,
    [ValidateSet("ui-fast", "full", "none")]
    [string]$BrowserProfile = "ui-fast",
    [ValidateRange(0.0, 1.0)]
    [double]$MinimumCoverageRatio = 0.0,
    [Alias("SkipBuild")]
    [switch]$UseSealedDist,
    [Alias("NoBrowser")]
    [switch]$NoOpenBrowser
)

$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

function Test-KStockPreview([string]$Url) {
    try {
        $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 5
        return (
            $response.StatusCode -ge 200 -and
            $response.StatusCode -lt 500 -and
            $response.Content -match '(?is)<title>[^<]*K Stock</title>' -and
            $response.Content -match '(?is)<div\s+id=["'']root["'']\s*>\s*</div>'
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
$browserVerifyScript = Join-Path $ProjectRoot "scripts\verify_kstock_public_site_browser.py"
$previewScript = Join-Path $ProjectRoot "scripts\preview_public_pages_bundle.ps1"
$sealDistScript = Join-Path $ProjectRoot "scripts\seal_public_pages_dist.py"
$previewMarkerVerifyScript = Join-Path $ProjectRoot "scripts\verify_sealed_public_preview.py"
$openScript = Join-Path $ProjectRoot "scripts\open_kiwoom_app_window.ps1"
foreach ($requiredScript in @($buildScript, $fastExportScript, $bundleSyncScript, $browserVerifyScript, $previewScript, $sealDistScript, $previewMarkerVerifyScript, $openScript)) {
    if (-not (Test-Path -LiteralPath $requiredScript -PathType Leaf)) {
        throw "Required KSTOCK site harness script was not found: $requiredScript"
    }
}

$pythonPath = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) {
    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $pythonCommand) {
        throw "KSTOCK site harness requires Python."
    }
    $pythonPath = [string]$pythonCommand.Source
}

if ($PublishCompletedUi.IsPresent) {
    if ($UseSealedDist.IsPresent -or $RefreshStaticSnapshots.IsPresent) {
        throw "Completed UI publication cannot refresh data or reuse an unverified prior build."
    }
    & $pythonPath (Join-Path $ProjectRoot "scripts\run_public_ui_release.py") --project-root $ProjectRoot
    if ($LASTEXITCODE -ne 0) { throw "Completed UI publication failed. exit_code=$LASTEXITCODE" }
    return
}
if ($UseSealedDist.IsPresent -and $RefreshStaticSnapshots.IsPresent) {
    throw "UseSealedDist cannot refresh snapshots or rebuild the release."
}

$distRoot = Join-Path $ProjectRoot "public-web\dist"
$releaseReceiptPath = Join-Path $distRoot ".kstock-release-receipt.json"
$smokeReceiptPath = Join-Path $ProjectRoot "tmp\kstock_sealed_dist_smoke_receipt.json"
# Invalidate only the previous browser result; retain the sealed release itself.
Remove-Item -LiteralPath $smokeReceiptPath -Force -ErrorAction SilentlyContinue
$publicDataRoot = if ($UseSealedDist.IsPresent) { Join-Path $distRoot "data" } else { Join-Path $ProjectRoot "public-web\public\data" }
$releaseReceipt = $null
$bundleSource = if ($UseSealedDist.IsPresent) { "sealed_release_dist" } else { "existing_local_bundle" }
$bundleSyncWarning = $null
if ($UseSealedDist.IsPresent) {
    if (-not (Test-Path -LiteralPath $releaseReceiptPath -PathType Leaf)) {
        throw "UseSealedDist requires a release receipt: $releaseReceiptPath"
    }
    & $pythonPath $sealDistScript `
        --verify `
        --dist-root $distRoot `
        --data-root $publicDataRoot `
        --receipt $releaseReceiptPath
    $sealExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($sealExitCode -ne 0) {
        throw "KSTOCK sealed dist verification failed. exit_code=$sealExitCode"
    }
    $releaseReceipt = Get-Content -LiteralPath $releaseReceiptPath -Raw -Encoding UTF8 | ConvertFrom-Json
} elseif (-not $RefreshStaticSnapshots.IsPresent -and -not $SkipDeployedBundleSync.IsPresent) {
    # Browser scope must not decide whether the data is current. Quick reviews
    # also consume the manifest-verified, freshness-checked public bundle.
    $bundleSyncOutput = & $pythonPath $bundleSyncScript `
        --source-base $DeployedBundleBase `
        --data-root $publicDataRoot
    $bundleSyncExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($bundleSyncExitCode -eq 0) {
        $bundleSource = "verified_deployed_bundle"
    } else {
        $bundleSyncWarning = [string]($bundleSyncOutput | Select-Object -Last 1)
        Write-Warning "Public bundle sync failed. exit_code=$bundleSyncExitCode detail=$bundleSyncWarning; checking the existing local bundle."
        $bundleSource = "prior_local_bundle_pending_single_build_validation"
    }
}

$scanSnapshotPath = Join-Path $publicDataRoot "scan-snapshot.json"
$scanSnapshot = Get-Content -LiteralPath $scanSnapshotPath -Raw -Encoding UTF8 | ConvertFrom-Json
$activeStockCount = @($scanSnapshot.rows).Count
if ($activeStockCount -le 0) {
    throw "KSTOCK active scanner snapshot is empty: $scanSnapshotPath"
}

if ($RefreshStaticSnapshots.IsPresent) {
    $minimumScanRows = [Math]::Max(1, [Math]::Ceiling($activeStockCount * $MinimumCoverageRatio))
    $fastExportOutput = & $pythonPath $fastExportScript `
        --project-root $ProjectRoot `
        --api-base $PublicApiBase `
        --deployment-mode preview `
        --stock-detail-limit $activeStockCount `
        --chart-period 120 `
        --min-scan-rows $minimumScanRows `
        --expected-stock-count $activeStockCount `
        --minimum-coverage-ratio $MinimumCoverageRatio `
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

if (-not $UseSealedDist.IsPresent) {
    # Build once. Deployment smoke reuses this sealed dist through -UseSealedDist.
    $buildArgs = @{
        ProjectRoot = $ProjectRoot
        PublicApiBase = $PublicApiBase
        DeploymentMode = "preview"
        StaticOnly = $true
        StockDetailLimit = $activeStockCount
        MinScanRows = [Math]::Max(1, [Math]::Ceiling($activeStockCount * $MinimumCoverageRatio))
        MinimumCoverageRatio = $MinimumCoverageRatio
        ValidationProfile = if ($RefreshStaticSnapshots.IsPresent -or $bundleSyncWarning) { "full" } else { "auto" }
    }
    & $buildScript @buildArgs
    $buildExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($buildExitCode -ne 0) {
        throw "KSTOCK pre-deploy bundle build failed. exit_code=$buildExitCode"
    }
    $releaseReceipt = Get-Content -LiteralPath $releaseReceiptPath -Raw -Encoding UTF8 | ConvertFrom-Json
}

# Browser fixtures always describe the bytes served from this sealed build.
$publicDataRoot = Join-Path $distRoot "data"
$scanSnapshot = Get-Content -LiteralPath (Join-Path $publicDataRoot "scan-snapshot.json") -Raw -Encoding UTF8 | ConvertFrom-Json
$activeStockCount = @($scanSnapshot.rows).Count
$staticPolicy = $null
$runtimePolicy = $null
if ([string]$releaseReceipt.validation_profile -eq "full") {
    $manifest = Get-Content -LiteralPath (Join-Path $publicDataRoot "manifest.json") -Raw -Encoding UTF8 | ConvertFrom-Json
    $parameterDefaults = Get-Content -LiteralPath (Join-Path $publicDataRoot "parameter-defaults.json") -Raw -Encoding UTF8 | ConvertFrom-Json
    $acceptedStockCount = @($manifest.stock_exports).Count
    $stockCoverageRatio = if ($activeStockCount -gt 0) { $acceptedStockCount / $activeStockCount } else { 0.0 }
    $staticPolicy = [ordered]@{
        common_universe_id = [string]$manifest.common_universe_id
        common_universe_count = [int]$manifest.common_universe_count
        accepted_stock_count = $acceptedStockCount
        rejected_stock_count = [Math]::Max(0, $activeStockCount - $acceptedStockCount)
        stock_coverage_ratio = $stockCoverageRatio
        minimum_coverage_ratio = $MinimumCoverageRatio
        quality_warning_count = [int]$manifest.warning_count
        site_initial_profile_id = [string]$parameterDefaults.selection.effective_profile_id
        site_initial_weights = $parameterDefaults.shortterm.score.outer
        public_simulation_removed = $true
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

# A KSTOCK title is not enough: another checkout can own the same port.
# Verify the existing sealed asset identity for new builds as well as reuse.
& $pythonPath $previewMarkerVerifyScript `
    --base-url $previewUrl `
    --receipt $releaseReceiptPath
$previewMarkerExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($previewMarkerExitCode -ne 0) {
    throw "KSTOCK served preview does not match this sealed build. Use a free port or the matching preview. exit_code=$previewMarkerExitCode"
}

$reviewUrl = "$previewUrl$Route"
$fixtureCode = [string](@($scanSnapshot.rows)[0].code)
if ($UseSealedDist.IsPresent) {
    $sealedManifestPath = Join-Path $publicDataRoot "manifest.json"
    $sealedManifest = Get-Content -LiteralPath $sealedManifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $fixtureCode = [string](@($sealedManifest.stock_exports)[0].code)
    if (-not $fixtureCode) {
        throw "Sealed release manifest has no accepted stock fixture: $sealedManifestPath"
    }
}
$verifiedRoutes = if ($BrowserProfile -eq "full") {
    @($Route, "/rs", "/longterm", "/anomaly", "/stocks/$fixtureCode")
} elseif ($BrowserProfile -eq "ui-fast") {
    @("/", $Route, "/rs", "/longterm", "/anomaly", "/stocks/$fixtureCode")
} else {
    @($Route)
}
foreach ($verifiedRoute in ($verifiedRoutes | Select-Object -Unique)) {
    $verifiedUrl = "$previewUrl$verifiedRoute"
    $routeResponse = Invoke-WebRequest -Uri $verifiedUrl -UseBasicParsing -TimeoutSec 10
    if ($routeResponse.StatusCode -ne 200) {
        throw "KSTOCK review route did not return HTTP 200: $verifiedUrl"
    }
}

$browserVerification = $null
if ($BrowserProfile -ne "none") {
    $browserVerificationOutput = & $pythonPath $browserVerifyScript `
        --base-url $previewUrl `
        --data-root $publicDataRoot `
        --profile $BrowserProfile
    $browserVerificationExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($browserVerificationExitCode -ne 0) {
        $browserVerificationError = [string]($browserVerificationOutput | Select-Object -Last 1)
        throw "KSTOCK browser behavior verification failed. exit_code=$browserVerificationExitCode detail=$browserVerificationError"
    }
    $browserVerification = $browserVerificationOutput | Select-Object -Last 1 | ConvertFrom-Json
    if ($browserVerification.ok -ne $true -or [string]$browserVerification.profile -cne $BrowserProfile) {
        throw "KSTOCK browser verification did not succeed for the requested profile."
    }
}

# A browser result cannot authorize bytes changed while the browser was running.
& $pythonPath $sealDistScript --verify --dist-root $distRoot --data-root (Join-Path $distRoot "data") --receipt $releaseReceiptPath
if ($LASTEXITCODE -ne 0) { throw "KSTOCK sealed dist changed during browser verification." }
$verifiedReceipt = Get-Content -LiteralPath $releaseReceiptPath -Raw -Encoding UTF8 | ConvertFrom-Json
foreach ($field in @("git_commit", "dist_sha256", "data_sha256", "asset_sha256", "validation_profile")) {
    if ([string]$verifiedReceipt.$field -cne [string]$releaseReceipt.$field) {
        throw "KSTOCK release binding changed during browser verification: $field"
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
    git_branch = ([string]$gitBranch).Trim()
    git_commit = ([string]$gitCommit).Trim()
    workspace_dirty = $workspaceDirty
    built_at = (Get-Date).ToString("o")
    bundle_source = $bundleSource
    bundle_sync_warning = $bundleSyncWarning
    verified_routes = @($verifiedRoutes | Select-Object -Unique)
    browser_verification = $browserVerification
    browser_profile = $BrowserProfile
    used_sealed_dist = [bool]$UseSealedDist.IsPresent
    release_git_commit = [string]$releaseReceipt.git_commit
    release_dist_sha256 = [string]$releaseReceipt.dist_sha256
    release_data_sha256 = [string]$releaseReceipt.data_sha256
    static_policy = $staticPolicy
    runtime_policy = $runtimePolicy
}

$statePath = Join-Path $ProjectRoot "tmp\kstock_site_harness.json"
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $statePath) | Out-Null
$stateJson = $state | ConvertTo-Json -Depth 8
[System.IO.File]::WriteAllText($statePath, $stateJson + [Environment]::NewLine, (New-Object System.Text.UTF8Encoding($false)))
if ($BrowserProfile -ne "none") {
    [System.IO.File]::WriteAllText($smokeReceiptPath, $stateJson + [Environment]::NewLine, (New-Object System.Text.UTF8Encoding($false)))
}

if (-not $NoOpenBrowser) {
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
