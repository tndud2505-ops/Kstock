param(
    [string]$ProjectRoot = "",
    [string]$DataRoot = "",
    [string]$ComparisonReceipt = "",
    [string]$PublicApiBase = "",
    [string]$RuntimeApiBase = "",
    [ValidateSet("preview", "production")]
    [string]$DeploymentMode = "production",
    [ValidateSet("ui", "release")]
    [string]$BuildProfile = "release",
    [ValidateSet("auto", "ui-fast", "full")]
    [string]$ValidationProfile = "auto",
    [switch]$StaticOnly,
    [switch]$RefreshStaticSnapshots,
    [int]$StockDetailLimit = 0,
    [int]$ChartPeriod = 120,
    [int]$MinScanRows = 0,
    [ValidateRange(0.0, 1.0)]
    [double]$MinimumCoverageRatio = 0.0,
    [switch]$AllowPartialStockDetails,
    [switch]$AllowStaleScanSnapshot
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

if (-not $PublicApiBase) {
    throw "PublicApiBase is required. Example: -PublicApiBase https://api.example.com"
}

if ($DataRoot -and $RefreshStaticSnapshots.IsPresent) {
    throw "DataRoot is a read-only build input; do not combine it with RefreshStaticSnapshots."
}
if (-not $DataRoot) { $DataRoot = Join-Path $ProjectRoot "public-web\public\data" }
$DataRoot = (Resolve-Path -LiteralPath $DataRoot).Path
$scanSnapshotPath = Join-Path $DataRoot "scan-snapshot.json"
$scanSnapshot = Get-Content -LiteralPath $scanSnapshotPath -Raw -Encoding UTF8 | ConvertFrom-Json
$expectedStockCount = @($scanSnapshot.rows).Count
if ($expectedStockCount -le 0) {
    throw "The active scanner snapshot is empty: $scanSnapshotPath"
}
if ($StockDetailLimit -le 0) { $StockDetailLimit = $expectedStockCount }
$coverageFloor = [Math]::Max(1, [Math]::Ceiling($expectedStockCount * $MinimumCoverageRatio))
if ($MinScanRows -le 0 -or $MinScanRows -ge $expectedStockCount) { $MinScanRows = $coverageFloor }

$publicWebRoot = Join-Path $ProjectRoot "public-web"
if (-not (Test-Path -LiteralPath (Join-Path $publicWebRoot "package.json"))) {
    throw "public-web package.json was not found: $publicWebRoot"
}

$ensureDepsScript = Join-Path $ProjectRoot "scripts\ensure_public_web_dependencies.ps1"
$exportSnapshotsScript = Join-Path $ProjectRoot "scripts\export_public_pages_static_snapshots.py"
$sealDistScript = Join-Path $ProjectRoot "scripts\seal_public_pages_dist.py"
$profileResolverScript = Join-Path $ProjectRoot "scripts\resolve_public_release_validation_profile.py"
$qualityScript = Join-Path $ProjectRoot "scripts\verify_public_data_quality.py"
$quarantineDistScript = Join-Path $ProjectRoot "scripts\quarantine_public_pages_dist.py"
$qualityReportPath = Join-Path $ProjectRoot "tmp\public_pages_quality_report.json"
if (-not (Test-Path -LiteralPath $ensureDepsScript)) {
    throw "ensure_public_web_dependencies.ps1 was not found: $ensureDepsScript"
}
if ($RefreshStaticSnapshots.IsPresent -and -not (Test-Path -LiteralPath $exportSnapshotsScript)) {
    throw "export_public_pages_static_snapshots.py was not found: $exportSnapshotsScript"
}
if (-not (Test-Path -LiteralPath $qualityScript -PathType Leaf)) {
    throw "verify_public_data_quality.py was not found: $qualityScript"
}
if (-not (Test-Path -LiteralPath $quarantineDistScript -PathType Leaf)) {
    throw "quarantine_public_pages_dist.py was not found: $quarantineDistScript"
}
if (-not (Test-Path -LiteralPath $sealDistScript -PathType Leaf)) {
    throw "seal_public_pages_dist.py was not found: $sealDistScript"
}
if (-not (Test-Path -LiteralPath $profileResolverScript -PathType Leaf)) {
    throw "resolve_public_release_validation_profile.py was not found: $profileResolverScript"
}

$pythonPath = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) {
    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $pythonCommand) {
        throw "Python is required to seal the public release bundle."
    }
    $pythonPath = [string]$pythonCommand.Source
}

if ($RefreshStaticSnapshots.IsPresent) {
    & $pythonPath $exportSnapshotsScript `
        --project-root $ProjectRoot `
        --api-base $PublicApiBase `
        --deployment-mode $DeploymentMode `
        --stock-detail-limit $StockDetailLimit `
        --chart-period $ChartPeriod `
        --min-scan-rows $MinScanRows `
        --expected-stock-count $expectedStockCount `
        --minimum-coverage-ratio $MinimumCoverageRatio `
        --timeout 1800 `
        --max-workers 8 `
        --progress-every 100 `
        --allow-in-place-fallback
    $exportExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($exportExitCode -ne 0) {
        throw "Public static snapshot export failed. exit_code=$exportExitCode"
    }
}

$profileArgs = @($profileResolverScript, "--project-root", $ProjectRoot,
    "--requested-profile", $ValidationProfile, "--data-root", $DataRoot, "--json")
if ($ComparisonReceipt) { $profileArgs += @("--receipt", $ComparisonReceipt) }
$profileOutput = & $pythonPath @profileArgs
$profileExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($profileExitCode -ne 0) {
    throw "Public release validation profile resolution failed. exit_code=$profileExitCode"
}
$profileDecision = $profileOutput | Select-Object -Last 1 | ConvertFrom-Json
$effectiveValidationProfile = [string]$profileDecision.effective_profile
if ($ValidationProfile -eq "ui-fast" -and $effectiveValidationProfile -eq "full") {
    $sensitivePaths = @($profileDecision.sensitive_paths)
    Write-Warning (
        "Sensitive public data/calculation paths changed; validation profile was promoted from ui-fast to full. count={0} sample={1}" -f `
            $sensitivePaths.Count, (($sensitivePaths | Select-Object -First 8) -join ",")
    )
}

$qualityArgs = @(
    $qualityScript,
    "--data-root", $DataRoot,
    "--release-profile", $effectiveValidationProfile,
    "--minimum-stock-coverage-ratio", [string]$MinimumCoverageRatio,
    "--report-path", $qualityReportPath
)
if ($AllowStaleScanSnapshot.IsPresent) {
    $qualityArgs += "--ignore-freshness"
}
if ($effectiveValidationProfile -eq "full") {
    $qualityArgs += @(
        "--max-stock-count", [string]$expectedStockCount,
        "--min-scan-rows", [string]$MinScanRows
    )
}
& $pythonPath @qualityArgs
$validatorExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($validatorExitCode -ne 0) {
    throw "Public static data contract validation failed. exit_code=$validatorExitCode"
}

& $ensureDepsScript -ProjectRoot $ProjectRoot
$exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($exitCode -ne 0) {
    throw "Public web dependencies are not ready. exit_code=$exitCode"
}

Push-Location $publicWebRoot
$previousViteApiBase = $env:VITE_API_BASE
$previousQualityReport = $env:KSTOCK_QUALITY_REPORT
$previousDataRoot = $env:KSTOCK_PUBLIC_DATA_ROOT
try {
    $env:KSTOCK_QUALITY_REPORT = $qualityReportPath
    $env:KSTOCK_PUBLIC_DATA_ROOT = $DataRoot
    if ($StaticOnly.IsPresent) {
        $env:VITE_API_BASE = ""
    } elseif ($RuntimeApiBase) {
        $env:VITE_API_BASE = $RuntimeApiBase
    } else {
        $env:VITE_API_BASE = $PublicApiBase
    }
    npm run build:$BuildProfile
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($exitCode -ne 0) {
        throw "Public web build failed. exit_code=$exitCode"
    }
} finally {
    if ($null -eq $previousViteApiBase) {
        Remove-Item Env:VITE_API_BASE -ErrorAction SilentlyContinue
    } else {
        $env:VITE_API_BASE = $previousViteApiBase
    }
    if ($null -eq $previousQualityReport) {
        Remove-Item Env:KSTOCK_QUALITY_REPORT -ErrorAction SilentlyContinue
    } else {
        $env:KSTOCK_QUALITY_REPORT = $previousQualityReport
    }
    if ($null -eq $previousDataRoot) {
        Remove-Item Env:KSTOCK_PUBLIC_DATA_ROOT -ErrorAction SilentlyContinue
    } else {
        $env:KSTOCK_PUBLIC_DATA_ROOT = $previousDataRoot
    }
    Pop-Location
}

$distPath = Join-Path $publicWebRoot "dist"
& $pythonPath $quarantineDistScript `
    --dist-root $distPath `
    --quality-report $qualityReportPath
$quarantineExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($quarantineExitCode -ne 0) {
    throw "Public release dist quarantine failed. exit_code=$quarantineExitCode"
}

if ($BuildProfile -eq "release") {
    $receiptPath = Join-Path $distPath ".kstock-release-receipt.json"
    $gitCommit = [string](& git -C $ProjectRoot rev-parse HEAD 2>$null | Select-Object -First 1)
    # Managed review worktrees may be detached; rev-parse returns HEAD in that case.
    $gitBranch = [string](& git -C $ProjectRoot rev-parse --abbrev-ref HEAD 2>$null | Select-Object -First 1)
    $sealArgs = @(
        $sealDistScript,
        "--dist-root", $distPath,
        "--data-root", (Join-Path $distPath "data"),
        "--source-data-root", $DataRoot,
        "--quality-report", $qualityReportPath,
        "--receipt", $receiptPath,
        "--git-commit", $gitCommit.Trim(),
        "--git-branch", $gitBranch.Trim(),
        "--deployment-mode", $DeploymentMode,
        "--validation-profile", $effectiveValidationProfile
    )
    if ($StaticOnly.IsPresent) {
        $sealArgs += "--static-only"
    }
    & $pythonPath @sealArgs
    $sealExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($sealExitCode -ne 0) {
        throw "Public release bundle sealing failed. exit_code=$sealExitCode"
    }
}

Write-Host ("Public Pages bundle ready: {0} validation={1}" -f (Join-Path $publicWebRoot "dist"), $effectiveValidationProfile)
