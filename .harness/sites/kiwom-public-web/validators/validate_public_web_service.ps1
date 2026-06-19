param(
    [switch]$Json
)

$ErrorActionPreference = "Stop"

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..\..\..")
$publicWeb = Join-Path $repoRoot "public-web"
$uiShared = Join-Path $repoRoot "ui-shared"

$failures = New-Object System.Collections.Generic.List[string]
$warnings = New-Object System.Collections.Generic.List[string]

function Add-Failure([string]$Message) {
    $script:failures.Add($Message) | Out-Null
}

function Add-Warning([string]$Message) {
    $script:warnings.Add($Message) | Out-Null
}

function Test-RequiredFile([string]$RelativePath) {
    $path = Join-Path $repoRoot $RelativePath
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        Add-Failure "missing required file: $RelativePath"
    }
}

$requiredFiles = @(
    "public-web\package.json",
    "public-web\README.md",
    "public-web\index.html",
    "public-web\wrangler.toml",
    "public-web\public\_redirects",
    "public-web\public\sitemap.xml",
    "public-web\scripts\verify-adsense-readiness.mjs",
    "public-web\src\main.tsx",
    "public-web\src\app\App.tsx",
    "public-web\src\app\AppLayout.tsx",
    "public-web\src\api\client.ts",
    "public-web\src\api\signalsApi.ts",
    "public-web\src\api\longtermApi.ts",
    "public-web\src\api\stocksApi.ts",
    "public-web\src\pages\public\ScannerPage.tsx",
    "public-web\src\pages\public\LongTermPage.tsx",
    "public-web\src\pages\public\StockDetailPage.tsx",
    "public-web\src\pages\public\NewsPage.tsx",
    "public-web\src\pages\public\MethodologyPage.tsx",
    "public-web\src\pages\public\DisclaimerPage.tsx",
    "public-web\src\pages\public\NotFoundPage.tsx",
    "ui-shared\components\ScannerPublicOverview.tsx",
    "ui-shared\components\ScannerResultsTable.tsx"
)

foreach ($file in $requiredFiles) {
    Test-RequiredFile $file
}

$packageJsonPath = Join-Path $publicWeb "package.json"
if (Test-Path -LiteralPath $packageJsonPath -PathType Leaf) {
    try {
        $packageJson = Get-Content -LiteralPath $packageJsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if (-not $packageJson.scripts.build) {
            Add-Failure "public-web package.json must define a build script"
        }
    } catch {
        Add-Failure "public-web package.json is not valid JSON: $($_.Exception.Message)"
    }
}

$wranglerPath = Join-Path $publicWeb "wrangler.toml"
if (Test-Path -LiteralPath $wranglerPath -PathType Leaf) {
    $wrangler = Get-Content -LiteralPath $wranglerPath -Raw -Encoding UTF8
    if ($wrangler -notmatch 'pages_build_output_dir\s*=\s*"\./dist"') {
        Add-Failure "public-web wrangler.toml must set pages_build_output_dir to ./dist"
    }
}

$appPath = Join-Path $publicWeb "src\app\App.tsx"
if (Test-Path -LiteralPath $appPath -PathType Leaf) {
    $app = Get-Content -LiteralPath $appPath -Raw -Encoding UTF8
    foreach ($route in @('"/news"', '"/scanner"', '"/longterm"', '"/methodology"', '"/stocks/:code"', '"/disclaimer"')) {
        if ($app -notlike "*$route*") {
            Add-Failure "public App.tsx is missing route token $route"
        }
    }
    foreach ($token in @("../pages/public/ScannerPage", "../pages/public/LongTermPage", "../pages/public/StockDetailPage", "../pages/public/NewsPage", "../pages/public/MethodologyPage", "../pages/public/DisclaimerPage")) {
        if ($app -notlike "*$token*") {
            Add-Failure "public App.tsx must import split route module $token"
        }
    }
    foreach ($forbiddenRoute in @('"/autotrade"', '"/account"', '"/order"', '"/gateway"', '"/research-lab"')) {
        if ($app -like "*$forbiddenRoute*") {
            Add-Failure "public App.tsx must not expose operator route $forbiddenRoute"
        }
    }
}

$apiDir = Join-Path $publicWeb "src\api"
if (Test-Path -LiteralPath $apiDir -PathType Container) {
    $forbiddenApiTokens = @(
        "accountApi",
        "autotradeApi",
        "researchLabApi",
        "/api/account",
        "/api/autotrade",
        "/api/gateway",
        "/api/order",
        "/api/buy",
        "/api/sell",
        "/api/risk",
        "/api/strategy"
    )

    Get-ChildItem -LiteralPath $apiDir -Recurse -Include *.ts,*.tsx | ForEach-Object {
        $content = Get-Content -LiteralPath $_.FullName -Raw -Encoding UTF8
        foreach ($token in $forbiddenApiTokens) {
            if ($content -like "*$token*") {
                $relative = Resolve-Path -LiteralPath $_.FullName -Relative
                Add-Failure "public API client contains forbidden operator token '$token': $relative"
            }
        }
    }
}

$publicApiWrapperPath = Join-Path $repoRoot "public_api.py"
if (Test-Path -LiteralPath $publicApiWrapperPath -PathType Leaf) {
    $publicApiWrapper = Get-Content -LiteralPath $publicApiWrapperPath -Raw -Encoding UTF8
    foreach ($token in @("_workspace_signature_request_allowed", "KIWOM_PUBLIC_API_EXPOSE_WORKSPACE_SIGNATURE")) {
        if ($publicApiWrapper -notlike "*$token*") {
            Add-Failure "public_api.py must gate workspace signature exposure with $token"
        }
    }
    foreach ($forbiddenHeader in @("X-KIWOM-Workspace-Root", "X-KIWOM-Workspace-Pid")) {
        if ($publicApiWrapper -like "*$forbiddenHeader*") {
            Add-Failure "public_api.py must not expose sensitive public response header $forbiddenHeader"
        }
    }
}

$scannerOverviewPath = Join-Path $uiShared "components\ScannerPublicOverview.tsx"
if (Test-Path -LiteralPath $scannerOverviewPath -PathType Leaf) {
    $overview = Get-Content -LiteralPath $scannerOverviewPath -Raw -Encoding UTF8
    foreach ($token in @("SignalSnapshotStrip", "ScannerResultsTable", "EmptyState")) {
        if ($overview -notlike "*$token*") {
            Add-Warning "ScannerPublicOverview no longer composes expected shared token $token"
        }
    }
}

$clientPath = Join-Path $publicWeb "src\api\client.ts"
if (Test-Path -LiteralPath $clientPath -PathType Leaf) {
    $client = Get-Content -LiteralPath $clientPath -Raw -Encoding UTF8
    if ($client -like '*"Content-Type": "application/json"*') {
        Add-Failure "public-web API client must not send JSON Content-Type on every GET request"
    }
}

$dataDir = Join-Path $publicWeb "public\data"
$manifestPath = Join-Path $dataDir "manifest.json"
$scanSnapshotPath = Join-Path $dataDir "scan-snapshot.json"
if (Test-Path -LiteralPath $scanSnapshotPath -PathType Leaf) {
    try {
        $scanSnapshot = Get-Content -LiteralPath $scanSnapshotPath -Raw -Encoding UTF8 | ConvertFrom-Json
        $scanRows = @($scanSnapshot.rows)
        if ($scanRows.Count -lt 2000) {
            Add-Failure "static scanner snapshot must include launch-scale rows. rows=$($scanRows.Count) min=2000"
        }
        if ($null -ne $scanSnapshot.snapshot.total_scanned -and [int]$scanSnapshot.snapshot.total_scanned -ge 2000 -and $scanRows.Count -lt 2000) {
            Add-Failure "static scanner snapshot metadata is launch-scale but rows are incomplete. rows=$($scanRows.Count) total_scanned=$($scanSnapshot.snapshot.total_scanned)"
        }
        foreach ($row in ($scanRows | Select-Object -First 10)) {
            foreach ($field in @("code", "name", "group_key", "total_score")) {
                if ($null -eq $row.$field -or [string]$row.$field -eq "") {
                    Add-Failure "static scanner snapshot row missing required field '$field'"
                    break
                }
            }
        }
    } catch {
        Add-Failure "static scanner snapshot is not valid JSON: $($_.Exception.Message)"
    }
}

if (Test-Path -LiteralPath $manifestPath -PathType Leaf) {
    try {
        $manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if (-not $manifest.stock_exports -or $manifest.stock_exports.Count -lt 1) {
            Add-Failure "static manifest must include stock_exports for stock detail fallback files"
        } else {
            foreach ($stock in $manifest.stock_exports) {
                foreach ($field in @("detail", "chart")) {
                    $relative = ([string]$stock.$field).TrimStart("/")
                    if (-not (Test-Path -LiteralPath (Join-Path (Join-Path $publicWeb "public") $relative) -PathType Leaf)) {
                        Add-Failure "manifest stock export missing $field file: $relative"
                    }
                }
            }
        }
    } catch {
        Add-Failure "static manifest is not valid JSON: $($_.Exception.Message)"
    }
}

$longtermSummaryPath = Join-Path $dataDir "longterm-summary.json"
$longtermEvidencePath = Join-Path $dataDir "longterm-evidence.json"
$longtermThemeMapPath = Join-Path $dataDir "longterm-theme-map.json"
if ((Test-Path -LiteralPath $longtermSummaryPath -PathType Leaf) -and (Test-Path -LiteralPath $longtermEvidencePath -PathType Leaf)) {
    try {
        $summary = Get-Content -LiteralPath $longtermSummaryPath -Raw -Encoding UTF8 | ConvertFrom-Json
        $evidence = Get-Content -LiteralPath $longtermEvidencePath -Raw -Encoding UTF8 | ConvertFrom-Json
        $candidates = @($summary.candidates)
        $reviewCounts = @{}
        $scoreCounts = @{}
        foreach ($candidate in $candidates) {
            $reviewBucket = [string]$candidate.review_bucket
            $scoreState = [string]$candidate.score_state
            if ($reviewBucket) {
                $currentReviewCount = 0
                if ($reviewCounts.ContainsKey($reviewBucket)) { $currentReviewCount = [int]$reviewCounts[$reviewBucket] }
                $reviewCounts[$reviewBucket] = 1 + $currentReviewCount
            }
            if ($scoreState) {
                $currentScoreCount = 0
                if ($scoreCounts.ContainsKey($scoreState)) { $currentScoreCount = [int]$scoreCounts[$scoreState] }
                $scoreCounts[$scoreState] = 1 + $currentScoreCount
            }
        }
        if ([int]$evidence.counts.candidates -ne $candidates.Count) {
            Add-Failure "longterm evidence candidate count does not match summary candidates"
        }
        foreach ($key in @("core_review", "watch_review", "risk_review", "data_check")) {
            $expectedCount = 0
            if ($reviewCounts.ContainsKey($key)) { $expectedCount = [int]$reviewCounts[$key] }
            if ([int]$evidence.counts.$key -ne $expectedCount) {
                Add-Failure "longterm evidence review count mismatch: $key"
            }
        }
        foreach ($key in @("score_input_ready", "official_but_not_ready", "watch_only")) {
            $expectedCount = 0
            if ($scoreCounts.ContainsKey($key)) { $expectedCount = [int]$scoreCounts[$key] }
            if ([int]$evidence.counts.$key -ne $expectedCount) {
                Add-Failure "longterm evidence score-state count mismatch: $key"
            }
        }
    } catch {
        Add-Failure "longterm fallback data is not valid JSON: $($_.Exception.Message)"
    }
}

if ((Test-Path -LiteralPath $longtermSummaryPath -PathType Leaf) -and (Test-Path -LiteralPath $longtermThemeMapPath -PathType Leaf)) {
    try {
        $summary = Get-Content -LiteralPath $longtermSummaryPath -Raw -Encoding UTF8 | ConvertFrom-Json
        $themeMap = Get-Content -LiteralPath $longtermThemeMapPath -Raw -Encoding UTF8 | ConvertFrom-Json
        $themeIds = New-Object System.Collections.Generic.HashSet[string]
        @($summary.themes) | ForEach-Object { if ($_.theme_id) { [void]$themeIds.Add([string]$_.theme_id) } }
        @($themeMap.themes) | ForEach-Object { if ($_.theme_id) { [void]$themeIds.Add([string]$_.theme_id) } }
        foreach ($candidate in @($summary.candidates)) {
            foreach ($themeId in @($candidate.linked_themes)) {
                if (-not $themeIds.Contains([string]$themeId)) {
                    Add-Failure "longterm candidate references missing theme id: $themeId"
                }
            }
        }
    } catch {
        Add-Failure "longterm theme fallback data is not valid JSON: $($_.Exception.Message)"
    }
}

$result = [ordered]@{
    ok = ($failures.Count -eq 0)
    failures = @($failures)
    warnings = @($warnings)
    checked_at = (Get-Date).ToString("s")
    scope = "kiwom-public-web"
}

if ($Json) {
    $result | ConvertTo-Json -Depth 5
} else {
    if ($failures.Count -eq 0) {
        Write-Host "kiwom-public-web validator passed"
    } else {
        Write-Host "kiwom-public-web validator failed"
        $failures | ForEach-Object { Write-Host "FAIL: $_" }
    }
    if ($warnings.Count -gt 0) {
        $warnings | ForEach-Object { Write-Host "WARN: $_" }
    }
}

if ($failures.Count -gt 0) {
    exit 1
}
