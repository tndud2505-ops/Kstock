param(
    [switch]$Json,
    [string]$ProjectRoot = "",
    [string]$DataRoot = "",
    [switch]$StaticDataOnly,
    [switch]$FastFreshnessGate,
    [int]$MinScanRows = 900,
    [int]$ExpectedStockCount = 948
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..\..\..\..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$repoRoot = $ProjectRoot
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

function Complete-Validation([int]$ExitCode) {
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

    exit $ExitCode
}

function Test-RequiredFile([string]$RelativePath) {
    $path = Join-Path $repoRoot $RelativePath
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        Add-Failure "missing required file: $RelativePath"
    }
}

if (-not $StaticDataOnly.IsPresent) {

$requiredFiles = @(
    "public-web\package.json",
    "public-web\README.md",
    "public-web\index.html",
    "public-web\wrangler.toml",
    "public-web\public\ads.txt",
    "public-web\public\_redirects",
    "public-web\public\404.html",
    "public-web\public\sitemap.xml",
    "public-web\scripts\generate-route-shells.mjs",
    "public-web\scripts\verify-adsense-readiness.mjs",
    "public-web\src\main.tsx",
    "public-web\src\app\App.tsx",
    "public-web\src\app\AppLayout.tsx",
    "public-web\src\app\PageMeta.tsx",
    "public-web\src\api\client.ts",
    "public-web\src\api\signalsApi.ts",
    "public-web\src\api\simulationApi.ts",
    "public-web\src\api\longtermApi.ts",
    "public-web\src\api\anomalyApi.ts",
    "public-web\src\api\stocksApi.ts",
    "public-web\src\pages\public\ScannerPage.tsx",
    "public-web\src\pages\public\SimulationPage.tsx",
    "public-web\src\pages\public\LongTermPage.tsx",
    "public-web\src\pages\public\StockDetailPage.tsx",
    "public-web\src\pages\public\AnomalyPage.tsx",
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

$indexHtmlPath = Join-Path $publicWeb "index.html"
$adsTxtPath = Join-Path $publicWeb "public\ads.txt"
$adsenseScriptPrefix = "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js"
if ((Test-Path -LiteralPath $indexHtmlPath -PathType Leaf) -and (Test-Path -LiteralPath $adsTxtPath -PathType Leaf)) {
    $indexHtml = Get-Content -LiteralPath $indexHtmlPath -Raw -Encoding UTF8
    $adsTxt = Get-Content -LiteralPath $adsTxtPath -Raw -Encoding UTF8

    $metaMatches = [System.Text.RegularExpressions.Regex]::Matches(
        $indexHtml,
        '<meta\s+name="google-adsense-account"\s+content="(?<client>ca-pub-\d{12,24})"\s*/?>',
        [System.Text.RegularExpressions.RegexOptions]::IgnoreCase
    )
    if ($metaMatches.Count -eq 0) {
        Add-Failure "AdSense meta tag is missing from public-web\index.html"
    } elseif ($metaMatches.Count -gt 1) {
        Add-Failure "AdSense meta tag must appear exactly once in public-web\index.html"
    }

    $scriptMatches = [System.Text.RegularExpressions.Regex]::Matches(
        $indexHtml,
        [System.Text.RegularExpressions.Regex]::Escape($adsenseScriptPrefix),
        [System.Text.RegularExpressions.RegexOptions]::IgnoreCase
    )
    if ($scriptMatches.Count -gt 0) {
        Add-Failure "AdSense global script must be absent during review"
    }

    $adsTxtMatches = [System.Text.RegularExpressions.Regex]::Matches(
        $adsTxt,
        '(?mi)^google\.com,\s*(?<publisher>pub-\d{12,24}),\s*DIRECT,\s*f08c47fec0942fa0\s*$'
    )
    if ($adsTxtMatches.Count -ne 1) {
        Add-Failure "ads.txt must contain exactly one Google AdSense publisher line"
    }

    if ($metaMatches.Count -eq 1 -and $adsTxtMatches.Count -eq 1) {
        $metaClient = [string]$metaMatches[0].Groups["client"].Value
        $adsPublisher = [string]$adsTxtMatches[0].Groups["publisher"].Value
        $metaPublisher = $metaClient -replace '^ca-', ''
        if ($metaPublisher -ne $adsPublisher) {
            Add-Failure "AdSense meta client id does not match ads.txt publisher id"
        }
    }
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
    if ($app -notmatch '<Route\s+index\s+element=') {
        Add-Failure "public App.tsx must expose the scanner at the canonical root route"
    }
    foreach ($route in @('"/rs"', '"/simulation"', '"/longterm"', '"/longterm/:industry"', '"/anomaly"', '"/methodology"', '"/stocks/:code"', '"/disclaimer"')) {
        if ($app -notlike "*$route*") {
            Add-Failure "public App.tsx is missing route token $route"
        }
    }
    foreach ($token in @("../pages/public/ScannerPage", "../pages/public/RsLeaderboardPage", "../pages/public/SimulationPage", "../pages/public/LongTermPage", "../pages/public/AnomalyPage", "../pages/public/StockDetailPage", "../pages/public/MethodologyPage", "../pages/public/DisclaimerPage")) {
        if ($app -notlike "*$token*") {
            Add-Failure "public App.tsx must import split route module $token"
        }
    }
    foreach ($forbiddenRoute in @('"/news"', '"/scanner"', '"/manual"', '"/autotrade"', '"/account"', '"/order"', '"/gateway"', '"/research-lab"')) {
        if ($app -like "*$forbiddenRoute*") {
            Add-Failure "public App.tsx must not expose operator route $forbiddenRoute"
        }
    }
    foreach ($forbiddenImport in @("../pages/public/NewsPage")) {
        if ($app -like "*$forbiddenImport*") {
            Add-Failure "public App.tsx must not import hidden route module $forbiddenImport"
        }
    }
}

$layoutPath = Join-Path $publicWeb "src\app\AppLayout.tsx"
if (Test-Path -LiteralPath $layoutPath -PathType Leaf) {
    $layout = Get-Content -LiteralPath $layoutPath -Raw -Encoding UTF8
    if ($layout -notlike '*/anomaly*') {
        Add-Failure "public AppLayout.tsx must link public path /anomaly"
    }
    foreach ($hiddenPath in @('/news')) {
        if ($layout -like "*$hiddenPath*") {
            Add-Failure "public AppLayout.tsx must not link hidden path $hiddenPath"
        }
    }
}

$pageMetaPath = Join-Path $publicWeb "src\app\PageMeta.tsx"
if (Test-Path -LiteralPath $pageMetaPath -PathType Leaf) {
    $pageMeta = Get-Content -LiteralPath $pageMetaPath -Raw -Encoding UTF8
    foreach ($token in @("canonicalPath", "robots")) {
        if ($pageMeta -notlike "*$token*") {
            Add-Failure "PageMeta.tsx must expose $token"
        }
    }
}

$stockWorkspacePath = Join-Path $uiShared "components\PublicStockDetailWorkspace.tsx"
if (Test-Path -LiteralPath $stockWorkspacePath -PathType Leaf) {
    $stockWorkspace = Get-Content -LiteralPath $stockWorkspacePath -Raw -Encoding UTF8
    $genericEventText = -join @(44288, 47144, 32, 51060, 48292, 53944, 32, 54869, 51064, 46, 32, 52628, 44032, 32, 54869, 51064, 32, 54596, 50836, 46 | ForEach-Object { [char]$_ })
    if ($stockWorkspace -notlike "*$genericEventText*") {
        Add-Failure "public stock detail must suppress generic event copy: $genericEventText"
    }
    if ($stockWorkspace -notlike '*summary && summary !== headline*') {
        Add-Failure "public stock detail must omit empty or duplicate event summaries"
    }
}

$redirectsPath = Join-Path $publicWeb "public\_redirects"
if (Test-Path -LiteralPath $redirectsPath -PathType Leaf) {
    $redirectLines = @(
        Get-Content -LiteralPath $redirectsPath -Encoding UTF8 |
            ForEach-Object { $_.Trim() } |
            Where-Object { $_ -and -not $_.StartsWith("#") }
    )
    foreach ($expectedRedirect in @('/scanner / 301', '/manual /methodology 301')) {
        if ($redirectLines -notcontains $expectedRedirect) {
            Add-Failure "public _redirects is missing exact redirect: $expectedRedirect"
        }
    }
    if ($redirectLines | Where-Object { $_ -match '^/\*\s+' }) {
        Add-Failure "public _redirects must not contain an SPA catch-all"
    }
}

$notFoundHtmlPath = Join-Path $publicWeb "public\404.html"
if (Test-Path -LiteralPath $notFoundHtmlPath -PathType Leaf) {
    $notFoundHtml = Get-Content -LiteralPath $notFoundHtmlPath -Raw -Encoding UTF8
    if ($notFoundHtml -notmatch '<meta\s+name="robots"\s+content="noindex,nofollow"\s*/?>') {
        Add-Failure "public 404.html must declare noindex,nofollow"
    }
    if ($notFoundHtml -like "*$adsenseScriptPrefix*") {
        Add-Failure "public 404.html must not load AdSense"
    }
}

$sitemapPath = Join-Path $publicWeb "public\sitemap.xml"
if (Test-Path -LiteralPath $sitemapPath -PathType Leaf) {
    try {
        [xml]$sitemap = Get-Content -LiteralPath $sitemapPath -Raw -Encoding UTF8
        $sitemapUrls = @($sitemap.urlset.url | ForEach-Object { [string]$_.loc })
        foreach ($requiredUrl in @(
            'https://kstockclock.com/',
            'https://kstockclock.com/simulation',
            'https://kstockclock.com/rs',
            'https://kstockclock.com/longterm',
            'https://kstockclock.com/anomaly',
            'https://kstockclock.com/methodology'
        )) {
            if ($sitemapUrls -notcontains $requiredUrl) {
                Add-Failure "public sitemap is missing canonical URL: $requiredUrl"
            }
        }
        foreach ($forbiddenFragment in @('/scanner', '/manual', '/news', '/stocks/')) {
            if ($sitemapUrls | Where-Object { $_ -like "*$forbiddenFragment*" }) {
                Add-Failure "public sitemap must not include $forbiddenFragment"
            }
        }
    } catch {
        Add-Failure "public sitemap.xml is not valid XML: $($_.Exception.Message)"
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
}

$dataDir = if ($DataRoot) {
    [System.IO.Path]::GetFullPath($DataRoot)
} else {
    Join-Path $publicWeb "public\data"
}
$manifestPath = Join-Path $dataDir "manifest.json"
$scanSnapshotPath = Join-Path $dataDir "scan-snapshot.json"
$longtermSummaryPath = Join-Path $dataDir "longterm-summary.json"
$anomalySummaryPath = Join-Path $dataDir "anomaly-summary.json"
$longtermEvidencePath = Join-Path $dataDir "longterm-evidence.json"
$longtermThemeMapPath = Join-Path $dataDir "longterm-theme-map.json"
$stockDataRoot = Join-Path $dataDir "stocks"
$scannerMaxAgeHours = 72
$longtermMaxAgeDays = 7
$anomalyMaxAgeHours = 96
$anomalyMaxAsOfAgeDays = 10
$productionStockDetailLimit = $ExpectedStockCount

function Test-RequiredProperty([object]$Payload, [string]$Field) {
    if ($null -eq $Payload) {
        return $false
    }
    $property = $Payload.PSObject.Properties[$Field]
    if ($null -eq $property -or $null -eq $property.Value) {
        return $false
    }
    if ($property.Value -is [string] -and [string]::IsNullOrWhiteSpace([string]$property.Value)) {
        return $false
    }
    return $true
}

function Read-JsonFile([string]$Path, [string]$Label) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        Add-Failure "missing required static JSON file: $Label"
        return $null
    }
    try {
        return Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        Add-Failure "$Label is not valid JSON: $($_.Exception.Message)"
        return $null
    }
}

function ConvertTo-ContractTimestamp([string]$Value, [string]$Label) {
    $parsed = [DateTimeOffset]::MinValue
    $valid = [DateTimeOffset]::TryParse(
        $Value,
        [System.Globalization.CultureInfo]::InvariantCulture,
        [System.Globalization.DateTimeStyles]::RoundtripKind,
        [ref]$parsed
    )
    if (-not $valid) {
        Add-Failure "$Label must be an ISO-8601 timestamp"
        return $null
    }
    return $parsed
}

function Test-JsonNumber([object]$Value) {
    if ($null -eq $Value -or $Value -is [bool]) {
        return $false
    }
    try {
        $number = [Convert]::ToDouble($Value, [System.Globalization.CultureInfo]::InvariantCulture)
        return (-not [double]::IsNaN($number)) -and (-not [double]::IsInfinity($number))
    } catch {
        return $false
    }
}

function Test-ExactAnomalyFields([object]$Payload, [string[]]$ExpectedFields, [string]$Scope) {
    if ($null -eq $Payload) {
        Add-Failure "anomaly summary $Scope must be an object"
        return
    }
    $actualFields = @($Payload.PSObject.Properties.Name)
    foreach ($field in $ExpectedFields) {
        if ($actualFields -notcontains $field) {
            Add-Failure "anomaly summary $Scope is missing required field '$field'"
        }
    }
    foreach ($field in $actualFields) {
        if ($ExpectedFields -notcontains $field) {
            Add-Failure "anomaly summary contains unsupported $Scope field '$field'"
        }
    }
}

function Test-AnomalySummaryContract([object]$Payload, [int]$ExpectedUniverseCount) {
    if ($null -eq $Payload) {
        return
    }
    Test-ExactAnomalyFields `
        -Payload $Payload `
        -ExpectedFields @("snapshot", "loan_pressure", "short_pressure") `
        -Scope "root"

    $snapshot = $Payload.snapshot
    $snapshotFields = @(
        "as_of_date",
        "collected_at",
        "source_note",
        "source",
        "source_api_ids",
        "freshness_status",
        "universe_count",
        "collected_count",
        "excluded_count",
        "calculation_version"
    )
    Test-ExactAnomalyFields -Payload $snapshot -ExpectedFields $snapshotFields -Scope "snapshot"
    if ($null -eq $snapshot) {
        return
    }

    foreach ($field in @("as_of_date", "collected_at", "source_note", "source", "freshness_status", "calculation_version")) {
        if (-not (Test-RequiredProperty -Payload $snapshot -Field $field)) {
            Add-Failure "anomaly snapshot field '$field' is required"
        }
    }
    if ([string]$snapshot.source -cne "kiwoom_rest") {
        Add-Failure "anomaly snapshot source must be kiwoom_rest. actual=$($snapshot.source)"
    }
    if ([string]$snapshot.freshness_status -cne "fresh") {
        Add-Failure "anomaly snapshot freshness_status must be fresh. actual=$($snapshot.freshness_status)"
    }
    if ([string]$snapshot.calculation_version -cne "kiwoom-rest-anomaly-v1") {
        Add-Failure "anomaly snapshot calculation_version is unsupported. actual=$($snapshot.calculation_version)"
    }
    $sourceApiIds = @($snapshot.source_api_ids | ForEach-Object { ([string]$_).Trim() })
    if ([string]::Join("|", $sourceApiIds) -cne "ka90012|ka20068|ka10014") {
        Add-Failure "anomaly snapshot source_api_ids do not match the verified REST collector"
    }

    $countsReady = $true
    foreach ($field in @("universe_count", "collected_count", "excluded_count")) {
        if (-not (Test-JsonNumber -Value $snapshot.$field) -or [double]$snapshot.$field -lt 0) {
            Add-Failure "anomaly snapshot field '$field' must be a non-negative number"
            $countsReady = $false
        }
    }
    if ($countsReady) {
        $universeCount = [int]$snapshot.universe_count
        $collectedCount = [int]$snapshot.collected_count
        $excludedCount = [int]$snapshot.excluded_count
        if ($universeCount -le 0 -or $collectedCount -le 0) {
            Add-Failure "anomaly snapshot must contain a positive universe and collected count"
        }
        if (($collectedCount + $excludedCount) -ne $universeCount) {
            Add-Failure "anomaly snapshot counts must reconcile. universe=$universeCount collected=$collectedCount excluded=$excludedCount"
        }
        if ($ExpectedUniverseCount -gt 0 -and $universeCount -ne $ExpectedUniverseCount) {
            Add-Failure "anomaly snapshot universe must match scanner rows. universe=$universeCount scanner_rows=$ExpectedUniverseCount"
        }
    }

    $collectedAt = ConvertTo-ContractTimestamp -Value ([string]$snapshot.collected_at) -Label "anomaly snapshot collected_at"
    $now = [DateTimeOffset]::Now
    if ($null -ne $collectedAt) {
        if ($collectedAt -gt $now.AddMinutes(5)) {
            Add-Failure "anomaly snapshot collected_at is unexpectedly in the future"
        } elseif (($now - $collectedAt).TotalHours -ge $anomalyMaxAgeHours) {
            Add-Failure "anomaly snapshot is stale. age_hours=$([Math]::Round(($now - $collectedAt).TotalHours, 2)) max_exclusive=$anomalyMaxAgeHours"
        }
    }

    $asOfDate = [DateTime]::MinValue
    $asOfReady = [DateTime]::TryParseExact(
        [string]$snapshot.as_of_date,
        "yyyy-MM-dd",
        [System.Globalization.CultureInfo]::InvariantCulture,
        [System.Globalization.DateTimeStyles]::None,
        [ref]$asOfDate
    )
    if (-not $asOfReady) {
        Add-Failure "anomaly as_of_date must use yyyy-MM-dd"
    } else {
        $asOfAgeDays = ($now.Date - $asOfDate.Date).TotalDays
        if ($asOfAgeDays -lt -1) {
            Add-Failure "anomaly as_of_date is unexpectedly in the future"
        } elseif ($asOfAgeDays -gt $anomalyMaxAsOfAgeDays) {
            Add-Failure "anomaly as_of_date is stale. age_days=$asOfAgeDays max=$anomalyMaxAsOfAgeDays"
        }
    }

    $rowContracts = @(
        [pscustomobject]@{
            Name = "loan_pressure"
            Fields = @("code", "name", "loan_balance", "loan_change_5d_pct", "loan_repayment_qty", "price_change_5d_pct", "status", "summary_line")
            NumericFields = @("loan_balance", "loan_change_5d_pct", "loan_repayment_qty", "price_change_5d_pct")
        },
        [pscustomobject]@{
            Name = "short_pressure"
            Fields = @("code", "name", "short_trade_qty", "short_trade_ratio", "volume_ratio", "price_change_5d_pct", "status", "summary_line")
            NumericFields = @("short_trade_qty", "short_trade_ratio", "volume_ratio", "price_change_5d_pct")
        }
    )
    foreach ($contract in $rowContracts) {
        $rows = @($Payload.($contract.Name))
        if ($rows.Count -eq 0) {
            Add-Failure "anomaly summary $($contract.Name) must include at least one real row"
            continue
        }
        $codes = New-Object System.Collections.Generic.HashSet[string]
        foreach ($row in $rows) {
            Test-ExactAnomalyFields -Payload $row -ExpectedFields $contract.Fields -Scope $contract.Name
            $code = ([string]$row.code).Trim()
            if ($code -notmatch '^[0-9]{6}$' -or -not $codes.Add($code)) {
                Add-Failure "anomaly summary $($contract.Name) contains an invalid or duplicate stock code: $code"
            }
            foreach ($field in @("name", "status", "summary_line")) {
                if (-not (Test-RequiredProperty -Payload $row -Field $field)) {
                    Add-Failure "anomaly summary $($contract.Name) row field '$field' is required"
                }
            }
            foreach ($field in $contract.NumericFields) {
                $value = $row.$field
                if ($null -ne $value -and -not (Test-JsonNumber -Value $value)) {
                    Add-Failure "anomaly summary $($contract.Name) row field '$field' must be numeric or null"
                }
            }
        }
    }
}

function Test-SimulationSummaryContract(
    [object]$Payload,
    [int]$ExpectedUniverseCount,
    [object]$ExpectedUniverseCodes,
    [string]$ExpectedSnapshotScannedAt
) {
    if ($null -eq $Payload) {
        return
    }
    foreach ($field in @("filters", "coverage", "models", "trade_rows", "methodology", "meta")) {
        if (-not (Test-RequiredProperty -Payload $Payload -Field $field)) {
            Add-Failure "short-term simulation is missing required field '$field'"
        }
    }

    $filters = $Payload.filters
    $coverage = $Payload.coverage
    $methodology = $Payload.methodology
    $meta = $Payload.meta
    if ([string]$filters.window -cne "1m") {
        Add-Failure "short-term simulation default window must be 1m. actual=$($filters.window)"
    }
    $dateOptions = @($filters.date_options)
    if ($dateOptions.Count -lt 1 -or $dateOptions.Count -gt 21) {
        Add-Failure "short-term simulation default window must contain 1..21 trading dates. actual=$($dateOptions.Count)"
    }
    if ($methodology.fees_slippage_included -ne $false) {
        Add-Failure "short-term simulation must disclose fees_slippage_included=false"
    }
    if ([string]$methodology.price_basis -cne "next_session_open") {
        Add-Failure "short-term simulation price_basis must be next_session_open"
    }
    if ([string]$methodology.selection_mode -cne "date_local_full_universe") {
        Add-Failure "short-term simulation must rerank the full common universe on each date"
    }
    if ([string]$methodology.membership_mode -cne "current_core_replayed") {
        Add-Failure "short-term simulation must disclose current-core survivorship bias"
    }

    $metaContract = [ordered]@{
        universe_id = "public_scan_common_equity_v1"
        membership_mode = "current_core_replayed"
        selection_mode = "date_local_full_universe"
        signal_price_cutoff = "close"
        execution_price_basis = "next_session_open"
        anomaly_history_mode = "unavailable_not_scored"
        simulation_logic_version = "shortterm-pit-next-open-v1"
        rs_scoring_version = "group-laggard-follow-pit-v1"
    }
    foreach ($entry in $metaContract.GetEnumerator()) {
        if ([string]$meta.($entry.Key) -cne [string]$entry.Value) {
            Add-Failure "short-term simulation meta.$($entry.Key) mismatch. actual=$($meta.($entry.Key)) expected=$($entry.Value)"
        }
    }
    if ([string]$meta.base_id -notmatch '^[0-9a-f]{64}$') {
        Add-Failure "short-term simulation meta.base_id must be a SHA-256 identifier"
    }
    if ([int]$meta.universe_count -ne $ExpectedUniverseCount) {
        Add-Failure "short-term simulation meta.universe_count must equal scanner rows"
    }
    if ([string]$meta.membership_fingerprint -notmatch '^[0-9a-f]{64}$') {
        Add-Failure "short-term simulation meta.membership_fingerprint must be a SHA-256 identifier"
    }
    if ([string]$meta.snapshot_scanned_at -cne $ExpectedSnapshotScannedAt) {
        Add-Failure "short-term simulation snapshot timestamp must match scanner data_as_of"
    }
    if (
        [double]$filters.score_weights.rs -ne 50.0 -or
        [double]$filters.score_weights.chart -ne 35.0 -or
        [double]$filters.score_weights.quality -ne 15.0
    ) {
        Add-Failure "short-term simulation static summary must use the fixed 50/35/15 baseline"
    }

    foreach ($field in @("source_symbols", "simulated_symbols", "recommendation_episodes", "completed_trades", "excluded_symbols")) {
        if (-not (Test-JsonNumber -Value $coverage.$field) -or [double]$coverage.$field -lt 0) {
            Add-Failure "short-term simulation coverage.$field must be a non-negative number"
        }
    }
    if ([int]$coverage.source_symbols -ne $ExpectedUniverseCount) {
        Add-Failure "short-term simulation source universe must equal scanner rows. source=$($coverage.source_symbols) scanner_rows=$ExpectedUniverseCount"
    }
    if ([int]$coverage.simulated_symbols -ne $ExpectedUniverseCount) {
        Add-Failure "short-term simulation must replay every common-universe symbol. simulated=$($coverage.simulated_symbols) scanner_rows=$ExpectedUniverseCount"
    }
    if ([int]$meta.included_row_count -ne $ExpectedUniverseCount) {
        Add-Failure "short-term simulation metadata must include every common-universe row. included=$($meta.included_row_count) scanner_rows=$ExpectedUniverseCount"
    }

    $tradeRows = @($Payload.trade_rows)
    if ($tradeRows.Count -ne [int]$coverage.completed_trades) {
        Add-Failure "short-term simulation trade rows must reconcile with completed_trades"
    }
    foreach ($trade in $tradeRows) {
        $code = ([string]$trade.code).Trim()
        if ($code -notmatch '^[0-9]{6}$') {
            Add-Failure "short-term simulation contains invalid stock code: $code"
        } elseif ($null -eq $ExpectedUniverseCodes -or -not $ExpectedUniverseCodes.Contains($code)) {
            Add-Failure "short-term simulation trade is outside the common scanner universe: $code"
        }
        foreach ($field in @("signal_date", "entry_date", "exit_date")) {
            if ([string]$trade.$field -notmatch '^[0-9]{8}$') {
                Add-Failure "short-term simulation trade field '$field' must use YYYYMMDD"
            }
        }
        if ([string]$trade.signal_date -ge [string]$trade.entry_date) {
            Add-Failure "short-term simulation entry must occur after its signal date. code=$code signal=$($trade.signal_date) entry=$($trade.entry_date)"
        }
        if ([string]$trade.exit_date -lt [string]$trade.entry_date) {
            Add-Failure "short-term simulation exit precedes entry. code=$code"
        }
    }
}

function Get-ValidCandleDates([object[]]$Candles) {
    $validDates = New-Object System.Collections.Generic.List[datetime]
    foreach ($candle in @($Candles)) {
        if (-not (Test-RequiredProperty -Payload $candle -Field "date")) {
            continue
        }
        $candleDate = [DateTime]::MinValue
        $dateReady = [DateTime]::TryParseExact(
            ([string]$candle.date).Trim(),
            [string[]]@("yyyy-MM-dd", "yyyyMMdd", "yyyy/MM/dd", "yyyy.MM.dd", "yyyy-MM-dd HH:mm:ss", "yyyy-MM-ddTHH:mm:ss"),
            [System.Globalization.CultureInfo]::InvariantCulture,
            [System.Globalization.DateTimeStyles]::None,
            [ref]$candleDate
        )
        if (-not $dateReady) {
            $dateReady = [DateTime]::TryParse(
                ([string]$candle.date).Trim(),
                [System.Globalization.CultureInfo]::InvariantCulture,
                [System.Globalization.DateTimeStyles]::AllowWhiteSpaces,
                [ref]$candleDate
            )
        }
        if (-not $dateReady) {
            continue
        }
        $numericFieldsReady = $true
        foreach ($field in @("open", "high", "low", "close", "volume")) {
            if (-not (Test-RequiredProperty -Payload $candle -Field $field) -or -not (Test-JsonNumber $candle.$field)) {
                $numericFieldsReady = $false
                break
            }
        }
        if (-not $numericFieldsReady) {
            continue
        }

        $open = [double]$candle.open
        $high = [double]$candle.high
        $low = [double]$candle.low
        $close = [double]$candle.close
        $volume = [double]$candle.volume
        if ($open -le 0 -or $high -le 0 -or $low -le 0 -or $close -le 0) {
            continue
        }
        if ($high -lt [Math]::Max($open, $close) -or $high -lt $low) {
            continue
        }
        if ($low -gt [Math]::Min($open, $close) -or $volume -lt 0) {
            continue
        }
        $validDates.Add($candleDate)
    }
    return $validDates
}

function Get-ValidCandleCount([object[]]$Candles) {
    return @(Get-ValidCandleDates -Candles $Candles).Count
}

function Get-ProhibitedJsonString([object]$Value, [string]$JsonPath = '$') {
    if ($null -eq $Value) {
        return
    }
    if ($Value -is [string]) {
        $trimmed = ([string]$Value).Trim()
        $exactPlaceholderPattern = '^(?:--|\uBBF8\uC815|\uC784\uC2DC|\uC900\uBE44\s*\uC911|\uD655\uC778\s*\uC911|tbd|todo|placeholder|temporary|sample\s+data|not\s+ready)$'
        $embeddedPlaceholderPattern = '(?:\uC900\uBE44\s*\uC548\uB428|\uC900\uBE44\uB418\uC9C0\s*\uC54A\uC74C|coming\s+soon|under\s+construction)'
        if ($trimmed -match $exactPlaceholderPattern -or $trimmed -match $embeddedPlaceholderPattern) {
            $JsonPath
        }
        return
    }
    if ($Value -is [System.Collections.IDictionary]) {
        foreach ($key in $Value.Keys) {
            Get-ProhibitedJsonString -Value $Value[$key] -JsonPath "$JsonPath.$key"
        }
        return
    }
    if ($Value -is [System.Collections.IEnumerable]) {
        $index = 0
        foreach ($item in $Value) {
            Get-ProhibitedJsonString -Value $item -JsonPath "$JsonPath[$index]"
            $index += 1
        }
        return
    }
    if ($Value -is [pscustomobject]) {
        foreach ($property in $Value.PSObject.Properties) {
            Get-ProhibitedJsonString -Value $property.Value -JsonPath "$JsonPath.$($property.Name)"
        }
    }
}

foreach ($requiredStaticFile in @(
    "manifest.json",
    "scan-snapshot.json",
    "shortterm-simulation-summary.json",
    "longterm-summary.json",
    "longterm-taxonomy.json",
    "longterm-theme-map.json",
    "longterm-evidence.json",
    "anomaly-summary.json"
)) {
    if (-not (Test-Path -LiteralPath (Join-Path $dataDir $requiredStaticFile) -PathType Leaf)) {
        Add-Failure "missing required static JSON file: $requiredStaticFile"
    }
}

$manifest = Read-JsonFile -Path $manifestPath -Label "manifest.json"
$scanSnapshot = Read-JsonFile -Path $scanSnapshotPath -Label "scan-snapshot.json"
$simulationReplaySummary = Read-JsonFile -Path (Join-Path $dataDir "shortterm-simulation-summary.json") -Label "shortterm-simulation-summary.json"
$longtermSummary = Read-JsonFile -Path $longtermSummaryPath -Label "longterm-summary.json"
$anomalySummary = Read-JsonFile -Path $anomalySummaryPath -Label "anomaly-summary.json"
$scanRows = if ($null -ne $scanSnapshot) { @($scanSnapshot.rows) } else { @() }
$productionStockDetailLimit = $scanRows.Count
Test-AnomalySummaryContract -Payload $anomalySummary -ExpectedUniverseCount $scanRows.Count
$simulationReplayManifest = if ($null -ne $manifest) { $manifest.simulation_replay } else { $null }
if ($null -ne $simulationReplayManifest) {
    Add-Failure "manifest must not publish the full simulation replay base"
}
$simulationDataDirectory = Join-Path $dataDir "simulation"
if (Test-Path -LiteralPath $simulationDataDirectory -PathType Container) {
    if (@(Get-ChildItem -LiteralPath $simulationDataDirectory -File -Filter "*.json" -ErrorAction SilentlyContinue).Count -gt 0) {
        Add-Failure "static data must not contain full simulation replay JSON"
    }
}
$manifestStockExports = if ($null -ne $manifest) { @($manifest.stock_exports) } else { @() }
$scanCodes = New-Object System.Collections.Generic.HashSet[string]
$scanRowByCode = @{}

if ($scanRows.Count -lt $MinScanRows) {
    Add-Failure "static scanner snapshot must include launch-scale rows. rows=$($scanRows.Count) min=$MinScanRows"
}
if ($scanRows.Count -gt $ExpectedStockCount) {
    Add-Failure "static scanner snapshot exceeds the common stock-set cap. rows=$($scanRows.Count) cap=$ExpectedStockCount"
}
if ($null -ne $scanSnapshot) {
    if (-not (Test-RequiredProperty -Payload $scanSnapshot.snapshot -Field "total_scanned") -or [int]$scanSnapshot.snapshot.total_scanned -ne $scanRows.Count) {
        Add-Failure "static scanner snapshot total_scanned must equal rows. rows=$($scanRows.Count) total_scanned=$($scanSnapshot.snapshot.total_scanned)"
    }
    if ($scanSnapshot.snapshot.snapshot_is_stale -eq $true) {
        Add-Failure "static scanner snapshot is marked stale by the public API"
    }
    foreach ($row in $scanRows) {
        $rowReady = $true
        foreach ($field in @("code", "name", "group_key", "signal_state", "pattern_name", "primary_chart_state", "scanned_at")) {
            if (-not (Test-RequiredProperty -Payload $row -Field $field)) {
                Add-Failure "static scanner snapshot row missing required field '$field'"
                $rowReady = $false
                break
            }
        }
        if (-not $rowReady) {
            continue
        }
        foreach ($field in @("total_score", "rs_score", "quality_score", "pattern_score")) {
            if (-not (Test-RequiredProperty -Payload $row -Field $field) -or -not (Test-JsonNumber $row.$field)) {
                Add-Failure "static scanner snapshot row field '$field' must be numeric"
                $rowReady = $false
            }
        }
        if (@($row.signal_reasons | Where-Object { -not [string]::IsNullOrWhiteSpace([string]$_) }).Count -lt 1) {
            Add-Failure "static scanner snapshot row must include at least one signal reason"
            $rowReady = $false
        }
        if (-not $rowReady) {
            continue
        }
        $code = ([string]$row.code).Trim()
        if ($code -notmatch '^[0-9]{6}$') {
            Add-Failure "static scanner snapshot contains invalid stock code: $code"
        } elseif (-not $scanCodes.Add($code)) {
            Add-Failure "static scanner snapshot contains duplicate stock code: $code"
        } else {
            $scanRowByCode[$code] = $row
        }
    }
    if ($scanCodes.Count -ne $scanRows.Count) {
        Add-Failure "static scanner snapshot stock codes must be unique. rows=$($scanRows.Count) unique_codes=$($scanCodes.Count)"
    }
}
Test-SimulationSummaryContract `
    -Payload $simulationReplaySummary `
    -ExpectedUniverseCount $scanRows.Count `
    -ExpectedUniverseCodes $scanCodes `
    -ExpectedSnapshotScannedAt ([string]$scanSnapshot.snapshot.scanned_at)

$scannerAsOfText = if ($null -ne $scanSnapshot) { [string]$scanSnapshot.snapshot.scanned_at } else { "" }
$longtermAsOfText = if ($null -ne $longtermSummary) { [string]$longtermSummary.snapshot_scanned_at } else { "" }
$anomalyAsOfText = if ($null -ne $anomalySummary) { [string]$anomalySummary.snapshot.collected_at } else { "" }
if ($null -ne $longtermSummary) {
    $longtermFreshnessStatus = ([string]$longtermSummary.freshness_status).Trim().ToLowerInvariant()
    if ($longtermFreshnessStatus -ne "fresh") {
        Add-Failure "static longterm summary must have freshness_status=fresh. actual=$longtermFreshnessStatus"
    }
}
$scannerAsOf = ConvertTo-ContractTimestamp -Value $scannerAsOfText -Label "scanner data_as_of"
$longtermAsOf = ConvertTo-ContractTimestamp -Value $longtermAsOfText -Label "longterm data_as_of"
$now = [DateTimeOffset]::Now
$freshnessGateFailed = $false
if ($null -ne $scannerAsOf) {
    if ($scannerAsOf -gt $now.AddMinutes(5)) {
        Add-Failure "scanner data_as_of is unexpectedly in the future"
    } elseif (($now - $scannerAsOf).TotalHours -ge $scannerMaxAgeHours) {
        Add-Failure "scanner data is stale. age_hours=$([Math]::Round(($now - $scannerAsOf).TotalHours, 2)) max_exclusive=$scannerMaxAgeHours"
        $freshnessGateFailed = $true
    }
}
if ($null -ne $longtermAsOf) {
    if ($longtermAsOf -gt $now.AddMinutes(5)) {
        Add-Failure "longterm data_as_of is unexpectedly in the future"
    } elseif (($now - $longtermAsOf).TotalDays -ge $longtermMaxAgeDays) {
        Add-Failure "longterm data is stale. age_days=$([Math]::Round(($now - $longtermAsOf).TotalDays, 2)) max_exclusive=$longtermMaxAgeDays"
        $freshnessGateFailed = $true
    }
}

if ($FastFreshnessGate.IsPresent -and $freshnessGateFailed) {
    Complete-Validation -ExitCode 1
}

if ($null -ne $manifest) {
    foreach ($field in @(
        "schema_version",
        "common_universe_id",
        "common_universe_count",
        "simulation_provenance",
        "generated_at",
        "data_as_of",
        "total_stock_count",
        "successful_detail_count",
        "chart_count",
        "warning_count",
        "scan_rows",
        "min_scan_rows",
        "stock_detail_limit",
        "chart_period",
        "scan_snapshot_scanned_at",
        "longterm_snapshot_scanned_at",
        "stock_exports",
        "warnings",
        "preserved_files",
        "deployment_contract"
    )) {
        if (-not (Test-RequiredProperty -Payload $manifest -Field $field)) {
            Add-Failure "static manifest missing required deployment field '$field'"
        }
    }

    $manifestGeneratedAt = ConvertTo-ContractTimestamp -Value ([string]$manifest.generated_at) -Label "manifest.generated_at"
    if ($null -ne $manifestGeneratedAt) {
        if ($manifestGeneratedAt -gt $now.AddMinutes(5)) {
            Add-Failure "manifest.generated_at is unexpectedly in the future"
        }
        if ($null -ne $scannerAsOf -and $manifestGeneratedAt -lt $scannerAsOf) {
            Add-Failure "manifest.generated_at must not precede scanner data_as_of"
        }
        if ($null -ne $longtermAsOf -and $manifestGeneratedAt -lt $longtermAsOf) {
            Add-Failure "manifest.generated_at must not precede longterm data_as_of"
        }
        $anomalyAsOf = ConvertTo-ContractTimestamp -Value $anomalyAsOfText -Label "anomaly data_as_of"
        if ($null -ne $anomalyAsOf -and $manifestGeneratedAt -lt $anomalyAsOf) {
            Add-Failure "manifest.generated_at must not precede anomaly data_as_of"
        }
    }
    $warningCount = @($manifest.warnings).Count
    $manifestComparisons = [ordered]@{
        schema_version = 2
        scan_rows = $scanRows.Count
        total_stock_count = $scanRows.Count
        successful_detail_count = $manifestStockExports.Count
        chart_count = $manifestStockExports.Count
        warning_count = $warningCount
        min_scan_rows = $MinScanRows
        stock_detail_limit = $productionStockDetailLimit
    }
    foreach ($entry in $manifestComparisons.GetEnumerator()) {
        if ([int]$manifest.($entry.Key) -ne [int]$entry.Value) {
            Add-Failure "static manifest $($entry.Key) mismatch. actual=$($manifest.($entry.Key)) expected=$($entry.Value)"
        }
    }
    if ([string]$manifest.scan_snapshot_scanned_at -ne $scannerAsOfText) {
        Add-Failure "static manifest scan_snapshot_scanned_at does not match scanner data_as_of"
    }
    if ([string]$manifest.longterm_snapshot_scanned_at -ne $longtermAsOfText) {
        Add-Failure "static manifest longterm_snapshot_scanned_at does not match longterm data_as_of"
    }
    if ([string]$manifest.data_as_of.scanner -ne $scannerAsOfText -or [string]$manifest.data_as_of.longterm -ne $longtermAsOfText) {
        Add-Failure "static manifest data_as_of does not match exported scanner and longterm timestamps"
    }
    if ([string]$manifest.data_as_of.anomaly -ne $anomalyAsOfText) {
        Add-Failure "static manifest data_as_of does not match exported anomaly timestamp"
    }
    if ([int]$manifest.chart_period -lt 20) {
        Add-Failure "static manifest chart_period must be at least 20"
    }
    if ([string]$manifest.common_universe_id -cne "public_scan_common_equity_v1") {
        Add-Failure "static manifest common_universe_id is unsupported"
    }
    if ([int]$manifest.common_universe_count -ne $scanRows.Count) {
        Add-Failure "static manifest common_universe_count must equal scanner rows"
    }
    $simulationProvenance = $manifest.simulation_provenance
    if ($null -ne $simulationProvenance -and $null -ne $simulationReplaySummary) {
        $simulationMeta = $simulationReplaySummary.meta
        $simulationFilters = $simulationReplaySummary.filters
        foreach ($field in @(
            "base_id",
            "simulation_logic_version",
            "rs_scoring_version",
            "universe_id",
            "universe_count",
            "membership_fingerprint",
            "membership_mode",
            "selection_mode",
            "anomaly_history_mode",
            "snapshot_scanned_at"
        )) {
            if ([string]$simulationProvenance.$field -cne [string]$simulationMeta.$field) {
                Add-Failure "manifest simulation_provenance.$field must match the simulation summary"
            }
        }
        if ([string]$simulationProvenance.window -cne [string]$simulationFilters.window) {
            Add-Failure "manifest simulation_provenance.window must match the simulation summary"
        }
        foreach ($field in @("rs", "chart", "quality")) {
            if ([double]$simulationProvenance.score_weights.$field -ne [double]$simulationFilters.score_weights.$field) {
                Add-Failure "manifest simulation_provenance.score_weights.$field must match the simulation summary"
            }
        }
    }
    $contract = $manifest.deployment_contract
    if ($null -ne $contract) {
        $contractComparisons = [ordered]@{
            version = 2
            common_universe_count = $scanRows.Count
            expected_stock_count = $scanRows.Count
            max_stock_count = $ExpectedStockCount
            min_scan_rows = $MinScanRows
            stock_detail_limit = $productionStockDetailLimit
            scanner_max_age_hours = $scannerMaxAgeHours
            longterm_max_age_days = $longtermMaxAgeDays
            anomaly_max_age_hours = $anomalyMaxAgeHours
            anomaly_max_as_of_age_days = $anomalyMaxAsOfAgeDays
            total_stock_count = [int]$manifest.total_stock_count
            successful_detail_count = [int]$manifest.successful_detail_count
            chart_count = [int]$manifest.chart_count
            warning_count = [int]$manifest.warning_count
        }
        foreach ($entry in $contractComparisons.GetEnumerator()) {
            if ([int]$contract.($entry.Key) -ne [int]$entry.Value) {
                Add-Failure "deployment_contract.$($entry.Key) mismatch. actual=$($contract.($entry.Key)) expected=$($entry.Value)"
            }
        }
        if ($contract.allow_partial_stock_details -ne $false) {
            Add-Failure "deployment_contract.allow_partial_stock_details must be false"
        }
        if ([string]$contract.common_universe_id -cne "public_scan_common_equity_v1") {
            Add-Failure "deployment_contract.common_universe_id is unsupported"
        }
        if ([string]$contract.expected_stock_count_mode -cne "exact") {
            Add-Failure "deployment_contract.expected_stock_count_mode must be exact"
        }
        $simulationPolicy = $contract.simulation_policy
        $expectedSimulationPolicy = [ordered]@{
            window = "1m"
            selection_mode = "date_local_full_universe"
            membership_mode = "current_core_replayed"
            anomaly_history_mode = "unavailable_not_scored"
            execution_price_basis = "next_session_open"
        }
        foreach ($entry in $expectedSimulationPolicy.GetEnumerator()) {
            if ([string]$simulationPolicy.($entry.Key) -cne [string]$entry.Value) {
                Add-Failure "deployment_contract.simulation_policy.$($entry.Key) mismatch"
            }
        }
        if ($simulationPolicy.fees_slippage_included -ne $false) {
            Add-Failure "deployment_contract.simulation_policy.fees_slippage_included must be false"
        }
        if ($simulationPolicy.live_weight_promotion_eligible -ne $false) {
            Add-Failure "deployment_contract.simulation_policy.live_weight_promotion_eligible must be false"
        }
        if ([string]$contract.generated_at -ne [string]$manifest.generated_at) {
            Add-Failure "deployment_contract.generated_at must match manifest.generated_at"
        }
        if ([string]$contract.data_as_of.scanner -ne $scannerAsOfText -or [string]$contract.data_as_of.longterm -ne $longtermAsOfText) {
            Add-Failure "deployment_contract.data_as_of must match exported data timestamps"
        }
        if ([string]$contract.data_as_of.anomaly -ne $anomalyAsOfText) {
            Add-Failure "deployment_contract.data_as_of must match exported anomaly timestamp"
        }
    }
}

$detailFiles = @()
$chartFiles = @()
if (-not (Test-Path -LiteralPath $stockDataRoot -PathType Container)) {
    Add-Failure "static stock data directory is missing: $stockDataRoot"
} else {
    $allStockJsonFiles = @(Get-ChildItem -LiteralPath $stockDataRoot -File -Filter "*.json")
    $detailFiles = @($allStockJsonFiles | Where-Object { $_.Name -match '^[0-9]{6}\.json$' })
    $chartFiles = @($allStockJsonFiles | Where-Object { $_.Name -match '^[0-9]{6}-chart\.json$' })
    $unexpectedStockFiles = @($allStockJsonFiles | Where-Object { $_.Name -notmatch '^[0-9]{6}(?:-chart)?\.json$' })
    if ($unexpectedStockFiles.Count -gt 0) {
        Add-Failure "static stock data contains unexpected JSON files. count=$($unexpectedStockFiles.Count)"
    }
}

foreach ($countCheck in @(
    [pscustomobject]@{ Name = "stock_exports"; Count = $manifestStockExports.Count },
    [pscustomobject]@{ Name = "detail files"; Count = $detailFiles.Count },
    [pscustomobject]@{ Name = "chart files"; Count = $chartFiles.Count }
)) {
    if ($countCheck.Count -ne $scanRows.Count) {
        Add-Failure "static $($countCheck.Name) count must equal scan_rows. actual=$($countCheck.Count) scan_rows=$($scanRows.Count)"
    }
}

$manifestCodes = New-Object System.Collections.Generic.HashSet[string]
foreach ($stock in $manifestStockExports) {
    $code = ([string]$stock.code).Trim()
    if ($code -notmatch '^[0-9]{6}$') {
        Add-Failure "static manifest contains invalid stock export code: $code"
        continue
    }
    if (-not $manifestCodes.Add($code)) {
        Add-Failure "static manifest contains duplicate stock export code: $code"
        continue
    }
    if (-not $scanCodes.Contains($code)) {
        Add-Failure "static manifest stock export is not present in scanner rows: $code"
    }

    $expectedDetailRelative = "data/stocks/$code.json"
    $expectedChartRelative = "data/stocks/$code-chart.json"
    if (([string]$stock.detail).Replace("\", "/").TrimStart("/") -ne $expectedDetailRelative) {
        Add-Failure "manifest detail path mismatch for $code"
    }
    if (([string]$stock.chart).Replace("\", "/").TrimStart("/") -ne $expectedChartRelative) {
        Add-Failure "manifest chart path mismatch for $code"
    }

    $detailPath = Join-Path $stockDataRoot "$code.json"
    $chartPath = Join-Path $stockDataRoot "$code-chart.json"
    $detail = Read-JsonFile -Path $detailPath -Label "stocks/$code.json"
    $chart = Read-JsonFile -Path $chartPath -Label "stocks/$code-chart.json"
    if ($null -ne $detail) {
        foreach ($field in @("code", "name", "group_key", "signal_state", "pattern_name", "primary_chart_state", "scanned_at")) {
            if (-not (Test-RequiredProperty -Payload $detail -Field $field)) {
                Add-Failure "static stock detail $code missing required field '$field'"
            }
        }
        foreach ($field in @("total_score", "rs_score", "quality_score", "pattern_score")) {
            if (-not (Test-RequiredProperty -Payload $detail -Field $field) -or -not (Test-JsonNumber $detail.$field)) {
                Add-Failure "static stock detail $code field '$field' must be numeric"
            }
        }
        if (@($detail.signal_reasons | Where-Object { -not [string]::IsNullOrWhiteSpace([string]$_) }).Count -lt 1) {
            Add-Failure "static stock detail $code must include at least one signal reason"
        }
        if ([string]$detail.code -ne $code) {
            Add-Failure "static stock detail code mismatch for $code"
        }
        $expectedRow = $scanRowByCode[$code]
        if ($null -ne $expectedRow) {
            foreach ($field in @("code", "name", "group_key", "signal_state", "pattern_name", "primary_chart_state", "scanned_at")) {
                if ([string]$detail.$field -cne [string]$expectedRow.$field) {
                    Add-Failure "static stock detail $code does not match scanner field '$field'"
                }
            }
            foreach ($field in @("total_score", "rs_score", "quality_score", "pattern_score")) {
                if ((Test-JsonNumber $detail.$field) -and (Test-JsonNumber $expectedRow.$field) -and [Math]::Abs(([double]$detail.$field) - ([double]$expectedRow.$field)) -gt 0.000001) {
                    Add-Failure "static stock detail $code does not match scanner numeric field '$field'"
                }
            }
        }
    }
    if ($null -ne $chart) {
        foreach ($field in @("code", "name", "period", "candles")) {
            if (-not (Test-RequiredProperty -Payload $chart -Field $field)) {
                Add-Failure "static stock chart $code missing required field '$field'"
            }
        }
        if ([string]$chart.code -ne $code) {
            Add-Failure "static stock chart code mismatch for $code"
        }
        $candles = @($chart.candles)
        $validDates = @(Get-ValidCandleDates -Candles $candles)
        $validCandleCount = $validDates.Count
        if ($validCandleCount -lt 20) {
            Add-Failure "static stock chart $code must include at least 20 valid candles. valid=$validCandleCount"
        }
        if ($validCandleCount -ne $candles.Count) {
            Add-Failure "static stock chart $code contains invalid candles. total=$($candles.Count) valid=$validCandleCount"
        }
        $uniqueDateCount = @($validDates | ForEach-Object { $_.ToString("yyyy-MM-dd") } | Select-Object -Unique).Count
        if ($uniqueDateCount -ne $validCandleCount) {
            Add-Failure "static stock chart $code contains duplicate candle dates"
        }
        $datesAscending = $true
        for ($index = 1; $index -lt $validDates.Count; $index++) {
            if ($validDates[$index] -le $validDates[$index - 1]) {
                $datesAscending = $false
                break
            }
        }
        if (-not $datesAscending) {
            Add-Failure "static stock chart $code candle dates must be strictly ascending"
        }
        if ($null -ne $scannerAsOf -and $validDates.Count -gt 0) {
            $chartAgeDays = ($scannerAsOf.Date - $validDates[-1].Date).TotalDays
            if ($chartAgeDays -gt 7 -or $chartAgeDays -lt -1) {
                Add-Failure "static stock chart $code latest candle is inconsistent with scanner data"
            }
        }
    }
}
if ($manifestCodes.Count -ne $scanCodes.Count) {
    Add-Failure "static manifest stock codes must equal scanner stock codes. manifest=$($manifestCodes.Count) scanner=$($scanCodes.Count)"
}

$longtermEvidence = Read-JsonFile -Path $longtermEvidencePath -Label "longterm-evidence.json"
if ($null -ne $longtermSummary -and $null -ne $longtermEvidence) {
    $candidates = @($longtermSummary.candidates)
    $reviewCounts = @{}
    $scoreCounts = @{}
    foreach ($candidate in $candidates) {
        $reviewBucket = [string]$candidate.review_bucket
        $scoreState = [string]$candidate.score_state
        if ($reviewBucket) {
            $reviewCounts[$reviewBucket] = 1 + [int]$(if ($reviewCounts.ContainsKey($reviewBucket)) { $reviewCounts[$reviewBucket] } else { 0 })
        }
        if ($scoreState) {
            $scoreCounts[$scoreState] = 1 + [int]$(if ($scoreCounts.ContainsKey($scoreState)) { $scoreCounts[$scoreState] } else { 0 })
        }
    }
    if ([int]$longtermEvidence.counts.candidates -ne $candidates.Count) {
        Add-Failure "longterm evidence candidate count does not match summary candidates"
    }
    foreach ($key in @("core_review", "watch_review", "risk_review", "data_check")) {
        $expectedCount = if ($reviewCounts.ContainsKey($key)) { [int]$reviewCounts[$key] } else { 0 }
        if ([int]$longtermEvidence.counts.$key -ne $expectedCount) {
            Add-Failure "longterm evidence review count mismatch: $key"
        }
    }
    foreach ($key in @("score_input_ready", "official_but_not_ready", "watch_only")) {
        $expectedCount = if ($scoreCounts.ContainsKey($key)) { [int]$scoreCounts[$key] } else { 0 }
        if ([int]$longtermEvidence.counts.$key -ne $expectedCount) {
            Add-Failure "longterm evidence score-state count mismatch: $key"
        }
    }
}

$longtermThemeMap = Read-JsonFile -Path $longtermThemeMapPath -Label "longterm-theme-map.json"
if ($null -ne $longtermSummary -and $null -ne $longtermThemeMap) {
    $themeIds = New-Object System.Collections.Generic.HashSet[string]
    @($longtermSummary.themes) | ForEach-Object { if ($_.theme_id) { [void]$themeIds.Add([string]$_.theme_id) } }
    @($longtermThemeMap.themes) | ForEach-Object { if ($_.theme_id) { [void]$themeIds.Add([string]$_.theme_id) } }
    foreach ($candidate in @($longtermSummary.candidates)) {
        foreach ($themeId in @($candidate.linked_themes)) {
            if (-not $themeIds.Contains([string]$themeId)) {
                Add-Failure "longterm candidate references missing theme id: $themeId"
            }
        }
    }
}

if (Test-Path -LiteralPath $dataDir -PathType Container) {
    foreach ($jsonFile in (Get-ChildItem -LiteralPath $dataDir -Recurse -File -Filter "*.json")) {
        try {
            $jsonPayload = Get-Content -LiteralPath $jsonFile.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
            $placeholderFindings = @(Get-ProhibitedJsonString -Value $jsonPayload)
            if ($placeholderFindings.Count -gt 0) {
                Add-Failure "prohibited placeholder value in static JSON: $($jsonFile.FullName) path=$($placeholderFindings[0])"
            }
        } catch {
            Add-Failure "static JSON parse failed: $($jsonFile.FullName) $($_.Exception.Message)"
        }
    }
}

if ($failures.Count -gt 0) {
    Complete-Validation -ExitCode 1
}

Complete-Validation -ExitCode 0
