param(
    [string]$ProjectRoot = "",
    [string]$PublicApiBase = "",
    [string]$ProjectName = "kiwom-public-web",
    [string]$PagesOrigin = "",
    [string]$Branch = "",
    [string]$ProductionBranch = "main",
    [ValidateSet("preview", "production")]
    [string]$DeploymentMode = "production",
    [ValidateSet("auto", "ui-fast", "full")]
    [string]$ValidationProfile = "auto",
    [string]$CompatibilityDate = "",
    [string]$CommitHash = "",
    [string]$CommitMessage = "",
    [string]$CloudflareApiToken = "",
    [string]$RuntimeApiBase = "",
    [switch]$CreateProjectIfMissing,
    [switch]$SkipApiChecks,
    [switch]$StaticOnly,
    [switch]$RefreshStaticSnapshots,
    [int]$StockDetailLimit = 0,
    [int]$ChartPeriod = 120,
    [int]$MinScanRows = 0,
    [switch]$AllowSmallStaticSnapshots,
    [switch]$AllowPartialStockDetails,
    [switch]$AllowStaleScanSnapshot,
    [switch]$CommitDirty,
    [switch]$SkipCaching,
    [switch]$UploadSourceMaps,
    [switch]$DryRun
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

$scanSnapshotPath = Join-Path $ProjectRoot "public-web\public\data\scan-snapshot.json"
$scanSnapshot = Get-Content -LiteralPath $scanSnapshotPath -Raw -Encoding UTF8 | ConvertFrom-Json
$expectedStockCount = @($scanSnapshot.rows).Count
if ($expectedStockCount -le 0) {
    throw "The active scanner snapshot is empty: $scanSnapshotPath"
}
if ($StockDetailLimit -le 0) { $StockDetailLimit = $expectedStockCount }
$coverageFloor = 1
if ($MinScanRows -le 0 -or $MinScanRows -ge $expectedStockCount) { $MinScanRows = $coverageFloor }

$publicWebRoot = Join-Path $ProjectRoot "public-web"
$preflightScript = Join-Path $ProjectRoot "scripts\check_public_pages_preflight.ps1"
$ensureProjectScript = Join-Path $ProjectRoot "scripts\ensure_public_pages_project.ps1"
$corsCheckScript = Join-Path $ProjectRoot "scripts\test_public_api_cors.ps1"
$sealDistScript = Join-Path $ProjectRoot "scripts\seal_public_pages_dist.py"
$profileResolverScript = Join-Path $ProjectRoot "scripts\resolve_public_release_validation_profile.py"
$distPath = Join-Path $publicWebRoot "dist"
$receiptPath = Join-Path $distPath ".kstock-release-receipt.json"

if (-not (Test-Path -LiteralPath $preflightScript)) {
    throw "check_public_pages_preflight.ps1 was not found: $preflightScript"
}
if (-not (Test-Path -LiteralPath $ensureProjectScript)) {
    throw "ensure_public_pages_project.ps1 was not found: $ensureProjectScript"
}
if (-not (Test-Path -LiteralPath $corsCheckScript)) {
    throw "test_public_api_cors.ps1 was not found: $corsCheckScript"
}
if (-not (Test-Path -LiteralPath $sealDistScript -PathType Leaf)) {
    throw "seal_public_pages_dist.py was not found: $sealDistScript"
}
if (-not (Test-Path -LiteralPath $profileResolverScript -PathType Leaf)) {
    throw "resolve_public_release_validation_profile.py was not found: $profileResolverScript"
}
if ($RefreshStaticSnapshots.IsPresent) {
    throw "RefreshStaticSnapshots belongs to build_public_pages_bundle.ps1. Build and seal before deploy."
}

function Get-GitText([string[]]$Arguments) {
    $output = & git -C $ProjectRoot @Arguments 2>$null
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($exitCode -eq 0) {
        return [string](($output | Out-String).TrimEnd())
    }

    $adminRoot = Join-Path $ProjectRoot ".git\worktrees"
    if (Test-Path -LiteralPath $adminRoot) {
        foreach ($candidate in (Get-ChildItem -LiteralPath $adminRoot -Directory -ErrorAction SilentlyContinue)) {
            $output = & git "--git-dir=$($candidate.FullName)" "--work-tree=$ProjectRoot" @Arguments 2>$null
            $candidateExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
            if ($candidateExitCode -eq 0) {
                return [string](($output | Out-String).TrimEnd())
            }
        }
    }

    return ""
}

$currentBranch = Get-GitText @("rev-parse", "--abbrev-ref", "HEAD")
if (-not $currentBranch -or $currentBranch -eq "HEAD") {
    throw "Public Pages deploy requires a named current Git branch."
}
if (-not $Branch) {
    $Branch = if ($DeploymentMode -eq "production") { "main" } else { $currentBranch }
} elseif ($DeploymentMode -ne "production" -and $Branch -cne $currentBranch) {
    throw "Requested deploy branch must match the current Git branch. requested=$Branch current=$currentBranch"
}
$dirtyState = Get-GitText @("status", "--porcelain")
if ($dirtyState) {
    throw "Public Pages deploy requires a clean worktree. Commit generated public data before sealing and upload."
}
if ($DeploymentMode -eq "production") {
    if ($Branch -cne "main") {
        throw "Production deploys require Branch=main."
    }
    if ($ProductionBranch -cne "main") {
        throw "Production deploys require ProductionBranch=main."
    }
} elseif (-not $Branch -or $Branch -eq "main") {
    throw "Preview deploys require a non-main branch."
}
if (-not $CommitHash) {
    $CommitHash = Get-GitText @("rev-parse", "HEAD")
}
$headCommit = Get-GitText @("rev-parse", "HEAD")
if (-not $headCommit -or $CommitHash -cne $headCommit) {
    throw "Public Pages deploy commit must equal the checked-out HEAD. requested=$CommitHash head=$headCommit"
}
$originMain = ""
if ($DeploymentMode -eq "production") {
    & git -C $ProjectRoot fetch --quiet origin main
    $fetchExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($fetchExitCode -ne 0) {
        throw "Production deploy could not refresh origin/main lineage."
    }
    $originMain = Get-GitText @("rev-parse", "--verify", "refs/remotes/origin/main")
    if (-not $originMain) {
        throw "Production deploy could not resolve origin/main lineage."
    }
    if ($headCommit -cne $originMain) {
        throw "Production deploy HEAD must exactly match origin/main after push. head=$headCommit origin_main=$originMain"
    }
}
if (-not $CommitMessage) {
    $CommitMessage = Get-GitText @("log", "-1", "--pretty=%s")
}
if (-not $PagesOrigin) {
    $PagesOrigin = "https://{0}.pages.dev" -f $ProjectName
}

if (-not (Test-Path -LiteralPath $distPath -PathType Container) -or -not (Test-Path -LiteralPath $receiptPath -PathType Leaf)) {
    throw "Public Pages deploy requires a sealed release build: $receiptPath"
}

$pythonPath = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) {
    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $pythonCommand) {
        throw "Python is required to verify the sealed public release bundle."
    }
    $pythonPath = [string]$pythonCommand.Source
}
& $pythonPath $sealDistScript `
    --verify `
    --dist-root $distPath `
    --data-root (Join-Path $distPath "data") `
    --receipt $receiptPath `
    --git-commit $CommitHash
$sealVerifyExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($sealVerifyExitCode -ne 0) {
    throw "Public Pages sealed release verification failed. exit_code=$sealVerifyExitCode"
}
$releaseReceipt = Get-Content -LiteralPath $receiptPath -Raw -Encoding UTF8 | ConvertFrom-Json
if ([string]$releaseReceipt.git_branch -cne $currentBranch) {
    throw "Sealed release source branch mismatch. receipt=$($releaseReceipt.git_branch) current=$currentBranch"
}
if ([string]$releaseReceipt.deployment_mode -cne $DeploymentMode) {
    throw "Sealed release deployment mode mismatch. receipt=$($releaseReceipt.deployment_mode) requested=$DeploymentMode"
}
if ([bool]$releaseReceipt.static_only -ne [bool]$StaticOnly.IsPresent) {
    throw "Sealed release runtime mode mismatch. Rebuild with the requested StaticOnly mode."
}

$profileOutput = & $pythonPath $profileResolverScript `
    --project-root $ProjectRoot `
    --requested-profile $ValidationProfile `
    --json
$profileExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($profileExitCode -ne 0) {
    throw "Public release validation profile resolution failed. exit_code=$profileExitCode"
}
$profileDecision = $profileOutput | Select-Object -Last 1 | ConvertFrom-Json
$effectiveValidationProfile = [string]$profileDecision.effective_profile
if ($ValidationProfile -eq "ui-fast" -and $effectiveValidationProfile -eq "full") {
    Write-Warning (
        "Sensitive public data/calculation paths changed; validation profile was promoted from ui-fast to full. paths={0}" -f `
            (@($profileDecision.sensitive_paths) -join ",")
    )
}
$sealedValidationProfile = [string]$releaseReceipt.validation_profile
if ($sealedValidationProfile -notin @("ui-fast", "full")) {
    throw "Sealed release validation profile is missing or unsupported."
}
if ($effectiveValidationProfile -eq "full" -and $sealedValidationProfile -ne "full") {
    throw "Public data changed after the comparison base; rebuild with full validation before deploy."
}
$smokeReceiptPath = Join-Path $ProjectRoot "tmp\kstock_sealed_dist_smoke_receipt.json"
if (-not (Test-Path -LiteralPath $smokeReceiptPath -PathType Leaf)) {
    throw "Public Pages deploy requires a sealed-dist browser smoke receipt: $smokeReceiptPath"
}
$smokeReceipt = Get-Content -LiteralPath $smokeReceiptPath -Raw -Encoding UTF8 | ConvertFrom-Json
$requiredBrowserProfile = if ($sealedValidationProfile -eq "full") { "full" } else { "ui-fast" }
if (
    $smokeReceipt.used_sealed_dist -ne $true -or
    [string]$smokeReceipt.release_git_commit -cne [string]$releaseReceipt.git_commit -or
    [string]$smokeReceipt.release_dist_sha256 -cne [string]$releaseReceipt.dist_sha256 -or
    [string]$smokeReceipt.release_data_sha256 -cne [string]$releaseReceipt.data_sha256 -or
    [string]$smokeReceipt.browser_profile -cne $requiredBrowserProfile -or
    $null -eq $smokeReceipt.browser_verification
) {
    throw "Sealed-dist browser smoke receipt does not match the release commit/dist/data/profile."
}
$rsLeadLagSmoke = $smokeReceipt.browser_verification.checks.rs_lead_lag_surface
if (
    $null -eq $rsLeadLagSmoke -or
    [string]$rsLeadLagSmoke.model -cne "industry_lead_lag_v1" -or
    [string]$rsLeadLagSmoke.status -cne "ready" -or
    [string]$rsLeadLagSmoke.industry_selection -cne "aria-pressed" -or
    [string]$rsLeadLagSmoke.leader_selection -cne "separate_table_aria-pressed" -or
    [string]$rsLeadLagSmoke.settings_contract -cne "shared_panel" -or
    $rsLeadLagSmoke.independent_lower_table -ne $true -or
    $rsLeadLagSmoke.follower_name_first -ne $true -or
    $rsLeadLagSmoke.stock_chart_role_summary -ne $true -or
    $rsLeadLagSmoke.legacy_copy_absent -ne $true -or
    $rsLeadLagSmoke.mobile_overflow -ne $false
) {
    throw "Public Pages deploy requires the canonical industry_lead_lag_v1 RS browser contract. Re-run the sealed-dist site harness."
}

$deployArgs = @(
    "wrangler",
    "pages",
    "deploy",
    "dist",
    "--project-name",
    $ProjectName
)

if ($Branch) {
    $deployArgs += @("--branch", $Branch)
}
if ($CommitHash) {
    $deployArgs += @("--commit-hash", $CommitHash)
}
if ($CommitMessage) {
    $deployArgs += @("--commit-message", $CommitMessage)
}
if ($SkipCaching.IsPresent) {
    $deployArgs += "--skip-caching"
}
if ($UploadSourceMaps.IsPresent) {
    $deployArgs += @("--upload-source-maps", "true")
}

$tokenWasSet = $false
$previousToken = $null
if ($CloudflareApiToken) {
    $previousToken = $env:CLOUDFLARE_API_TOKEN
    $env:CLOUDFLARE_API_TOKEN = $CloudflareApiToken
    $tokenWasSet = $true
}

try {
    if (-not $SkipApiChecks.IsPresent) {
        if ($RefreshStaticSnapshots.IsPresent -or -not $StaticOnly.IsPresent) {
            $healthUrl = "{0}/health" -f $PublicApiBase.TrimEnd("/")
            try {
                $healthResponse = Invoke-WebRequest -Uri $healthUrl -UseBasicParsing -TimeoutSec 15
            } catch {
                throw "Public API health check failed: $healthUrl"
            }
            if ([int]$healthResponse.StatusCode -lt 200 -or [int]$healthResponse.StatusCode -ge 300) {
                throw "Public API health check returned non-success status: $healthUrl status=$($healthResponse.StatusCode)"
            }
        }

        if (-not $StaticOnly.IsPresent) {
            & $corsCheckScript -ApiBase $PublicApiBase -Origin $PagesOrigin
            $corsExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
            if ($corsExitCode -ne 0) {
                throw "Public API CORS check failed. exit_code=$corsExitCode"
            }
        }
    }

    $commandPreview = "npx " + ($deployArgs -join " ")
    if ($DryRun.IsPresent) {
        Write-Host ("Dry run deploy command: {0}" -f $commandPreview)
        Write-Host ("Pages bundle path: {0}" -f $distPath)
        Write-Host ("Derived branch: {0}" -f $Branch)
        Write-Host ("Derived commit hash: {0}" -f $CommitHash)
        Write-Host ("Derived commit message: {0}" -f $CommitMessage)
        Write-Host ("Pages origin for CORS check: {0}" -f $PagesOrigin)
        Write-Host ("Refresh static snapshots: {0}" -f [bool]$RefreshStaticSnapshots.IsPresent)
        Write-Host ("Static-only runtime: {0}" -f [bool]$StaticOnly.IsPresent)
        Write-Host ("Deployment mode: {0}" -f $DeploymentMode)
        return
    }

    if ($CreateProjectIfMissing.IsPresent) {
        & $ensureProjectScript `
            -ProjectRoot $ProjectRoot `
            -ProjectName $ProjectName `
            -ProductionBranch $ProductionBranch `
            -CompatibilityDate $CompatibilityDate `
            -CloudflareApiToken $CloudflareApiToken `
            -CreateIfMissing
        $ensureExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
        if ($ensureExitCode -ne 0) {
            throw "Cloudflare project ensure failed. exit_code=$ensureExitCode"
        }
    } else {
        & $preflightScript -ProjectRoot $ProjectRoot -ProjectName $ProjectName -CloudflareApiToken $CloudflareApiToken
        $preflightExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
        if ($preflightExitCode -ne 0) {
            throw "Cloudflare preflight failed. exit_code=$preflightExitCode"
        }
    }

    Push-Location $publicWebRoot
    try {
        $deployOutput = @(& npx @deployArgs 2>&1)
        $deployOutput | ForEach-Object { Write-Host ([string]$_) }
        $deployExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
        if ($deployExitCode -ne 0) {
            throw "Cloudflare Pages deploy failed. exit_code=$deployExitCode"
        }
    } finally {
        Pop-Location
    }

    $deployOutputText = ($deployOutput | Out-String)
    $deploymentUrls = [regex]::Matches($deployOutputText, 'https://[a-zA-Z0-9.-]+\.pages\.dev') | ForEach-Object { $_.Value }
    $deploymentUrl = [string]($deploymentUrls | Select-Object -Last 1)
    if (-not $deploymentUrl) {
        $deploymentUrl = $PagesOrigin.TrimEnd("/")
    }
    $releaseMarkerUrl = $deploymentUrl.TrimEnd("/") + "/release-marker.json"
    $deployedMarker = $null
    for ($attempt = 1; $attempt -le 5; $attempt++) {
        try {
            $deployedMarker = Invoke-RestMethod -Uri $releaseMarkerUrl -TimeoutSec 15
            if ($null -ne $deployedMarker) { break }
        } catch {
            if ($attempt -lt 5) { Start-Sleep -Seconds 3 }
        }
    }
    if ($null -eq $deployedMarker) {
        throw "Cloudflare Pages release marker could not be verified: $releaseMarkerUrl"
    }
    if (
        [string]$deployedMarker.git_commit -cne [string]$releaseReceipt.git_commit -or
        [string]$deployedMarker.data_sha256 -cne [string]$releaseReceipt.data_sha256 -or
        [string]$deployedMarker.asset_sha256 -cne [string]$releaseReceipt.asset_sha256 -or
        [string]$deployedMarker.validation_profile -cne [string]$releaseReceipt.validation_profile
    ) {
        throw "Cloudflare Pages release marker does not match the sealed commit/data/assets/profile."
    }
    # asset_files is the compiled entry inventory only (normally a handful of
    # HTML/JS/CSS files), not the per-stock data tree. Verify all of it.
    foreach ($asset in @($releaseReceipt.asset_files)) {
        $assetPath = [string]$asset.path
        if (-not $assetPath -or -not $asset.sha256) {
            throw "Sealed release asset descriptor is incomplete."
        }
        $encodedPath = (($assetPath -split "/") | ForEach-Object { [Uri]::EscapeDataString($_) }) -join "/"
        # Cloudflare Pages canonically redirects /index.html to /. Verify the
        # same entry asset at its canonical URL so Windows PowerShell 5 does
        # not fail on a valid HTTP 308 response.
        $assetUrl = if ($assetPath -ceq "index.html") {
            $deploymentUrl.TrimEnd("/") + "/"
        } else {
            $deploymentUrl.TrimEnd("/") + "/" + $encodedPath
        }
        $tempAssetPath = [System.IO.Path]::GetTempFileName()
        try {
            Invoke-WebRequest -Uri $assetUrl -OutFile $tempAssetPath -TimeoutSec 30 | Out-Null
            $actualBytes = (Get-Item -LiteralPath $tempAssetPath).Length
            $actualSha256 = (Get-FileHash -LiteralPath $tempAssetPath -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($actualBytes -ne [long]$asset.bytes -or $actualSha256 -cne [string]$asset.sha256) {
                throw "Deployed asset does not match sealed dist: $assetPath"
            }
        } finally {
            Remove-Item -LiteralPath $tempAssetPath -Force -ErrorAction SilentlyContinue
        }
    }
    $lastDeployedReceiptPath = Join-Path $ProjectRoot "tmp\public_pages_last_deployed_release.json"
    $lastDeployedReceipt = [ordered]@{}
    foreach ($property in $releaseReceipt.PSObject.Properties) {
        $lastDeployedReceipt[$property.Name] = $property.Value
    }
    $lastDeployedReceipt["deployment_url"] = $deploymentUrl
    $lastDeployedReceipt["release_marker_url"] = $releaseMarkerUrl
    $lastDeployedReceipt["verified_at"] = (Get-Date).ToUniversalTime().ToString("o")
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $lastDeployedReceiptPath) | Out-Null
    [System.IO.File]::WriteAllText(
        $lastDeployedReceiptPath,
        (($lastDeployedReceipt | ConvertTo-Json -Depth 8) + [Environment]::NewLine),
        (New-Object System.Text.UTF8Encoding($false))
    )
} finally {
    if ($tokenWasSet) {
        if ($null -eq $previousToken) {
            Remove-Item Env:CLOUDFLARE_API_TOKEN -ErrorAction SilentlyContinue
        } else {
            $env:CLOUDFLARE_API_TOKEN = $previousToken
        }
    }
}

Write-Host ("Cloudflare Pages deploy submitted for project: {0}" -f $ProjectName)
