param(
    [string]$ProjectRoot = "",
    [string]$PublicApiBase = "",
    [string]$ProjectName = "kiwom-public-web",
    [string]$PagesOrigin = "",
    [string]$Branch = "",
    [string]$ProductionBranch = "main",
    [ValidateSet("preview", "production")]
    [string]$DeploymentMode = "production",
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
if ($MinScanRows -le 0) { $MinScanRows = $expectedStockCount }
if ($DeploymentMode -eq "production") {
    if ($StockDetailLimit -ne $expectedStockCount) {
        throw "Production deploys require StockDetailLimit to equal the active scanner count."
    }
    if ($AllowPartialStockDetails.IsPresent) {
        throw "Production deploys require AllowPartialStockDetails=0."
    }
}
if ($AllowSmallStaticSnapshots.IsPresent) {
    throw "AllowSmallStaticSnapshots is not supported. Full static data is a hard deploy gate."
}
if ($AllowStaleScanSnapshot.IsPresent) {
    throw "AllowStaleScanSnapshot is not supported. Freshness is a hard deploy gate."
}

$publicWebRoot = Join-Path $ProjectRoot "public-web"
$buildScript = Join-Path $ProjectRoot "scripts\build_public_pages_bundle.ps1"
$preflightScript = Join-Path $ProjectRoot "scripts\check_public_pages_preflight.ps1"
$ensureProjectScript = Join-Path $ProjectRoot "scripts\ensure_public_pages_project.ps1"
$corsCheckScript = Join-Path $ProjectRoot "scripts\test_public_api_cors.ps1"
$publicWebValidatorScript = Join-Path $ProjectRoot ".workbench\sites\kiwom-public-web\validators\validate_public_web_service.ps1"
$distPath = Join-Path $publicWebRoot "dist"

if (-not (Test-Path -LiteralPath $buildScript)) {
    throw "build_public_pages_bundle.ps1 was not found: $buildScript"
}
if (-not (Test-Path -LiteralPath $preflightScript)) {
    throw "check_public_pages_preflight.ps1 was not found: $preflightScript"
}
if (-not (Test-Path -LiteralPath $ensureProjectScript)) {
    throw "ensure_public_pages_project.ps1 was not found: $ensureProjectScript"
}
if (-not (Test-Path -LiteralPath $corsCheckScript)) {
    throw "test_public_api_cors.ps1 was not found: $corsCheckScript"
}
if (-not (Test-Path -LiteralPath $publicWebValidatorScript)) {
    throw "validate_public_web_service.ps1 was not found: $publicWebValidatorScript"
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
    $Branch = $currentBranch
} elseif ($Branch -cne $currentBranch) {
    throw "Requested deploy branch must match the current Git branch. requested=$Branch current=$currentBranch"
}
$dirtyState = Get-GitText @("status", "--porcelain")
if ($dirtyState -and -not $CommitDirty.IsPresent) {
    throw "Public Pages deploy requires a clean worktree unless -CommitDirty is explicitly supplied."
}
if ($dirtyState -and $CommitDirty.IsPresent) {
    $dirtyLines = @($dirtyState -split "`r?`n" | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
    $unsafeDirtyPaths = @()
    foreach ($dirtyLine in $dirtyLines) {
        if ($dirtyLine.Length -lt 4 -or $dirtyLine.Substring(3).Contains(" -> ")) {
            $unsafeDirtyPaths += $dirtyLine
            continue
        }
        $dirtyPath = $dirtyLine.Substring(3).Trim('"') -replace '\\', '/'
        if (-not $dirtyPath.StartsWith("public-web/public/data/", [System.StringComparison]::OrdinalIgnoreCase)) {
            $unsafeDirtyPaths += $dirtyPath
        }
    }
    if ($unsafeDirtyPaths.Count -gt 0) {
        throw (
            "-CommitDirty permits only generated public-web/public/data changes. unsafe={0}" -f `
                (($unsafeDirtyPaths | Sort-Object -Unique) -join ",")
        )
    }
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
if (-not $CommitMessage) {
    $CommitMessage = Get-GitText @("log", "-1", "--pretty=%s")
}
if (-not $PagesOrigin) {
    $PagesOrigin = "https://{0}.pages.dev" -f $ProjectName
}

$buildArgs = @{
    ProjectRoot = $ProjectRoot
    PublicApiBase = $PublicApiBase
    DeploymentMode = $DeploymentMode
    StockDetailLimit = $StockDetailLimit
    ChartPeriod = $ChartPeriod
    MinScanRows = $MinScanRows
}
if ($RefreshStaticSnapshots.IsPresent) {
    $buildArgs.RefreshStaticSnapshots = $true
}
if ($StaticOnly.IsPresent) {
    $buildArgs.StaticOnly = $true
} elseif ($RuntimeApiBase) {
    $buildArgs.RuntimeApiBase = $RuntimeApiBase
}
if ($AllowPartialStockDetails.IsPresent) {
    $buildArgs.AllowPartialStockDetails = $true
}
& $buildScript @buildArgs
$buildExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($buildExitCode -ne 0) {
    throw "Public Pages bundle build failed. exit_code=$buildExitCode"
}

& powershell -NoProfile -ExecutionPolicy Bypass -File $publicWebValidatorScript `
    -ProjectRoot $ProjectRoot `
    -MinScanRows $MinScanRows `
    -ExpectedStockCount $expectedStockCount
$publicWebValidatorExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($publicWebValidatorExitCode -ne 0) {
    throw "Public web validator failed. exit_code=$publicWebValidatorExitCode"
}

if (-not (Test-Path -LiteralPath $distPath)) {
    throw "public-web dist was not found after build: $distPath"
}

$scanSnapshotPath = Join-Path $publicWebRoot "public\data\scan-snapshot.json"
if (-not (Test-Path -LiteralPath $scanSnapshotPath -PathType Leaf)) {
    throw "static scanner snapshot was not found: $scanSnapshotPath"
}
try {
    $scanSnapshot = Get-Content -LiteralPath $scanSnapshotPath -Encoding UTF8 -Raw | ConvertFrom-Json
    $scanRows = @($scanSnapshot.rows)
} catch {
    throw "static scanner snapshot is not valid JSON: $($_.Exception.Message)"
}
if ($scanRows.Count -lt $MinScanRows -or $scanRows.Count -gt $expectedStockCount) {
    throw ("Static scanner snapshot is outside the common-core deploy range. rows={0} min={1} max={2}." -f $scanRows.Count, $MinScanRows, $expectedStockCount)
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
if ($CommitDirty.IsPresent) {
    $deployArgs += @("--commit-dirty", "true")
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
        & npx @deployArgs
        $deployExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
        if ($deployExitCode -ne 0) {
            throw "Cloudflare Pages deploy failed. exit_code=$deployExitCode"
        }
    } finally {
        Pop-Location
    }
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
