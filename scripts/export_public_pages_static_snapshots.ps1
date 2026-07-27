param(
    [string]$ProjectRoot = "",
    [string]$ApiBase = "http://127.0.0.1:8100",
    [ValidateSet("preview", "production")]
    [string]$DeploymentMode = "production",
    [int]$StockDetailLimit = 2000,
    [int]$ChartPeriod = 120,
    [int]$MinScanRows = 900,
    [int]$ExpectedStockCount = 948,
    [switch]$SkipApiEnsure,
    [switch]$AllowPartialStockDetails,
    [switch]$AllowStaleScanSnapshot
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$publicRoot = Join-Path $ProjectRoot "public-web\public"
$publicDataRoot = Join-Path $publicRoot "data"
$runId = [System.Guid]::NewGuid().ToString("N")
$stagingDataRoot = Join-Path $publicRoot (".data-staging-" + $runId)
$backupDataRoot = Join-Path $publicRoot (".data-backup-" + $runId)
$stockDataRoot = Join-Path $stagingDataRoot "stocks"
$ensurePublicApiScript = Join-Path $ProjectRoot "scripts\ensure_public_api_server.ps1"
$publicWebValidatorScript = Join-Path $ProjectRoot ".workbench\sites\kiwom-public-web\validators\validate_public_web_service.ps1"
$tmpRoot = Join-Path $ProjectRoot "tmp"
$statusPath = Join-Path $tmpRoot "public_web_refresh.last.json"
$scannerMaxAgeHours = 72
$longtermMaxAgeDays = 7
$anomalyMaxAgeHours = 96
$anomalyMaxAsOfAgeDays = 10
$anomalyExpectedUniverseCount = 2000
$anomalyMinShortCoverageRatio = 0.90

if ($DeploymentMode -eq "production") {
    if ($MinScanRows -lt 900) {
        throw "Production exports require MinScanRows >= 900."
    }
    if ($StockDetailLimit -ne 2000) {
        throw "Production exports require StockDetailLimit=2000."
    }
    if ($ExpectedStockCount -ne 948) {
        throw "Production exports require ExpectedStockCount=948."
    }
    if ($AllowPartialStockDetails.IsPresent) {
        throw "Production exports require AllowPartialStockDetails=0."
    }
}
if ($AllowStaleScanSnapshot.IsPresent) {
    throw "AllowStaleScanSnapshot is not supported. Scanner and longterm freshness are hard deployment gates."
}
if ($ChartPeriod -lt 20) {
    throw "ChartPeriod must be at least 20."
}

function Write-Utf8Json([string]$Path, [object]$Payload) {
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, ($Payload | ConvertTo-Json -Depth 50), $utf8NoBom)
}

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
        if ($open -gt 0 -and $high -gt 0 -and $low -gt 0 -and $close -gt 0 -and $high -ge [Math]::Max($open, $close) -and $high -ge $low -and $low -le [Math]::Min($open, $close) -and $volume -ge 0) {
            $validDates.Add($candleDate)
        }
    }
    return $validDates
}

function Get-ValidCandleCount([object[]]$Candles) {
    return @(Get-ValidCandleDates -Candles $Candles).Count
}

function Assert-StockDetailPayload([string]$Path, [string]$Code, [object]$ExpectedRow) {
    $payload = Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($field in @("code", "name", "group_key", "signal_state", "pattern_name", "primary_chart_state", "scanned_at")) {
        if (-not (Test-RequiredProperty -Payload $payload -Field $field)) {
            throw "Static stock detail $Code is missing required field '$field'."
        }
    }
    foreach ($field in @("total_score", "rs_score", "quality_score", "pattern_score")) {
        if (-not (Test-RequiredProperty -Payload $payload -Field $field) -or -not (Test-JsonNumber $payload.$field)) {
            throw "Static stock detail $Code field '$field' must be numeric."
        }
    }
    if (@($payload.signal_reasons | Where-Object { -not [string]::IsNullOrWhiteSpace([string]$_) }).Count -lt 1) {
        throw "Static stock detail $Code must include at least one signal reason."
    }
    if ([string]$payload.code -ne $Code) {
        throw "Static stock detail code mismatch. expected=$Code actual=$($payload.code)"
    }
    foreach ($field in @("code", "name", "group_key", "signal_state", "pattern_name", "primary_chart_state", "scanned_at")) {
        if ([string]$payload.$field -cne [string]$ExpectedRow.$field) {
            throw "Static stock detail $Code does not match scanner field '$field'."
        }
    }
    foreach ($field in @("total_score", "rs_score", "quality_score", "pattern_score")) {
        if ([Math]::Abs(([double]$payload.$field) - ([double]$ExpectedRow.$field)) -gt 0.000001) {
            throw "Static stock detail $Code does not match scanner numeric field '$field'."
        }
    }
}

function Assert-StockChartPayload([string]$Path, [string]$Code, [DateTimeOffset]$ScannerAsOf) {
    $payload = Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($field in @("code", "name", "period", "candles")) {
        if (-not (Test-RequiredProperty -Payload $payload -Field $field)) {
            throw "Static stock chart $Code is missing required field '$field'."
        }
    }
    if ([string]$payload.code -ne $Code) {
        throw "Static stock chart code mismatch. expected=$Code actual=$($payload.code)"
    }
    $candles = @($payload.candles)
    $validDates = @(Get-ValidCandleDates -Candles $candles)
    $validCandleCount = $validDates.Count
    if ($validCandleCount -lt 20) {
        throw "Static stock chart $Code must include at least 20 valid candles. valid=$validCandleCount"
    }
    if ($validCandleCount -ne $candles.Count) {
        throw "Static stock chart $Code contains invalid candles. total=$($candles.Count) valid=$validCandleCount"
    }
    $uniqueDateCount = @($validDates | ForEach-Object { $_.ToString("yyyy-MM-dd") } | Select-Object -Unique).Count
    if ($uniqueDateCount -ne $validCandleCount) {
        throw "Static stock chart $Code contains duplicate candle dates."
    }
    for ($index = 1; $index -lt $validDates.Count; $index++) {
        if ($validDates[$index] -le $validDates[$index - 1]) {
            throw "Static stock chart $Code candle dates must be strictly ascending."
        }
    }
    $latestCandleDate = $validDates[-1].Date
    $scannerDate = $ScannerAsOf.Date
    $chartAgeDays = ($scannerDate - $latestCandleDate).TotalDays
    if ($chartAgeDays -gt 7 -or $chartAgeDays -lt -1) {
        throw "Static stock chart $Code latest candle is inconsistent with scanner data. latest=$($latestCandleDate.ToString('yyyy-MM-dd')) scanner=$($scannerDate.ToString('yyyy-MM-dd'))"
    }
}

function ConvertTo-RequiredTimestamp([string]$Value, [string]$Label) {
    $parsed = [DateTimeOffset]::MinValue
    $valid = [DateTimeOffset]::TryParse(
        $Value,
        [System.Globalization.CultureInfo]::InvariantCulture,
        [System.Globalization.DateTimeStyles]::RoundtripKind,
        [ref]$parsed
    )
    if (-not $valid) {
        throw "$Label must be an ISO-8601 timestamp. value=$Value"
    }
    return $parsed
}

function Assert-FreshTimestamp([string]$Value, [string]$Label, [double]$MaxAgeHours) {
    $timestamp = ConvertTo-RequiredTimestamp -Value $Value -Label $Label
    $now = [DateTimeOffset]::Now
    if ($timestamp -gt $now.AddMinutes(5)) {
        throw "$Label is unexpectedly in the future. value=$Value"
    }
    $ageHours = ($now - $timestamp).TotalHours
    if ($ageHours -ge $MaxAgeHours) {
        throw "$Label is stale. age_hours=$([Math]::Round($ageHours, 2)) max_exclusive=$MaxAgeHours"
    }
}

function Assert-ExactPropertySet([object]$Payload, [string[]]$ExpectedFields, [string]$Label) {
    if ($null -eq $Payload) {
        throw "$Label must be an object."
    }
    $actualFields = @($Payload.PSObject.Properties.Name)
    foreach ($field in $ExpectedFields) {
        if ($actualFields -notcontains $field) {
            throw "$Label is missing required field '$field'."
        }
    }
    foreach ($field in $actualFields) {
        if ($ExpectedFields -notcontains $field) {
            throw "$Label contains unsupported field '$field'."
        }
    }
}

function Assert-AnomalySummaryPayload([object]$Payload) {
    Assert-ExactPropertySet `
        -Payload $Payload `
        -ExpectedFields @("snapshot", "loan_pressure", "short_pressure") `
        -Label "anomaly summary"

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
    Assert-ExactPropertySet -Payload $snapshot -ExpectedFields $snapshotFields -Label "anomaly snapshot"

    foreach ($field in @("as_of_date", "collected_at", "source_note", "source", "freshness_status", "calculation_version")) {
        if (-not (Test-RequiredProperty -Payload $snapshot -Field $field)) {
            throw "anomaly snapshot field '$field' is required."
        }
    }
    if ([string]$snapshot.source -cne "kiwoom_rest") {
        throw "anomaly snapshot source must be kiwoom_rest. actual=$($snapshot.source)"
    }
    if ([string]$snapshot.freshness_status -cne "fresh") {
        throw "anomaly snapshot freshness_status must be fresh. actual=$($snapshot.freshness_status)"
    }
    if ([string]$snapshot.calculation_version -cne "kiwoom-rest-anomaly-v1") {
        throw "anomaly snapshot calculation_version is unsupported. actual=$($snapshot.calculation_version)"
    }
    $sourceApiIds = @($snapshot.source_api_ids | ForEach-Object { ([string]$_).Trim() })
    if ([string]::Join("|", $sourceApiIds) -cne "ka90012|ka20068|ka10014") {
        throw "anomaly snapshot source_api_ids do not match the verified REST collector."
    }

    foreach ($field in @("universe_count", "collected_count", "excluded_count")) {
        if (-not (Test-JsonNumber $snapshot.$field) -or [double]$snapshot.$field -lt 0) {
            throw "anomaly snapshot field '$field' must be a non-negative number."
        }
        if ([double]$snapshot.$field -ne [Math]::Truncate([double]$snapshot.$field)) {
            throw "anomaly snapshot field '$field' must be a whole number."
        }
    }
    $universeCount = [int]$snapshot.universe_count
    $collectedCount = [int]$snapshot.collected_count
    $excludedCount = [int]$snapshot.excluded_count
    if ($universeCount -le 0 -or $collectedCount -le 0) {
        throw "anomaly snapshot must contain a positive universe and collected count."
    }
    if (($collectedCount + $excludedCount) -ne $universeCount) {
        throw "anomaly snapshot counts must reconcile. universe=$universeCount collected=$collectedCount excluded=$excludedCount"
    }
    if ($universeCount -ne $anomalyExpectedUniverseCount) {
        throw "anomaly snapshot universe_count must equal $anomalyExpectedUniverseCount. actual=$universeCount"
    }
    $shortCoverageRatio = [double]$collectedCount / [double]$universeCount
    if ($shortCoverageRatio -lt $anomalyMinShortCoverageRatio) {
        throw "anomaly snapshot short-sale coverage below threshold. actual=$shortCoverageRatio required=$anomalyMinShortCoverageRatio"
    }

    Assert-FreshTimestamp `
        -Value ([string]$snapshot.collected_at) `
        -Label "anomaly snapshot" `
        -MaxAgeHours $anomalyMaxAgeHours

    $asOfDate = [DateTime]::MinValue
    $asOfReady = [DateTime]::TryParseExact(
        [string]$snapshot.as_of_date,
        "yyyy-MM-dd",
        [System.Globalization.CultureInfo]::InvariantCulture,
        [System.Globalization.DateTimeStyles]::None,
        [ref]$asOfDate
    )
    if (-not $asOfReady) {
        throw "anomaly as_of_date must use yyyy-MM-dd. actual=$($snapshot.as_of_date)"
    }
    $asOfAgeDays = ([DateTimeOffset]::Now.Date - $asOfDate.Date).TotalDays
    if ($asOfAgeDays -lt -1) {
        throw "anomaly as_of_date is unexpectedly in the future. actual=$($snapshot.as_of_date)"
    }
    if ($asOfAgeDays -gt $anomalyMaxAsOfAgeDays) {
        throw "anomaly as_of_date is stale. age_days=$asOfAgeDays max=$anomalyMaxAsOfAgeDays"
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
            throw "anomaly summary $($contract.Name) must include at least one real row."
        }
        $codes = New-Object System.Collections.Generic.HashSet[string]
        foreach ($row in $rows) {
            Assert-ExactPropertySet -Payload $row -ExpectedFields $contract.Fields -Label "anomaly $($contract.Name) row"
            $code = ([string]$row.code).Trim()
            if ($code -notmatch '^[0-9]{6}$' -or -not $codes.Add($code)) {
                throw "anomaly summary $($contract.Name) contains an invalid or duplicate stock code: $code"
            }
            foreach ($field in @("name", "status", "summary_line")) {
                if (-not (Test-RequiredProperty -Payload $row -Field $field)) {
                    throw "anomaly summary $($contract.Name) row field '$field' is required."
                }
            }
            foreach ($field in $contract.NumericFields) {
                $value = $row.$field
                if ($null -ne $value -and -not (Test-JsonNumber $value)) {
                    throw "anomaly summary $($contract.Name) row field '$field' must be numeric or null."
                }
            }
        }
    }
}

function Assert-SafeSwapDirectory([string]$Path) {
    $fullPublicRoot = [System.IO.Path]::GetFullPath($publicRoot).TrimEnd([System.IO.Path]::DirectorySeparatorChar)
    $fullPath = [System.IO.Path]::GetFullPath($Path).TrimEnd([System.IO.Path]::DirectorySeparatorChar)
    $parent = [System.IO.Path]::GetDirectoryName($fullPath).TrimEnd([System.IO.Path]::DirectorySeparatorChar)
    $leaf = [System.IO.Path]::GetFileName($fullPath)
    if (-not $parent.Equals($fullPublicRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing directory operation outside public root: $fullPath"
    }
    if ($leaf -notmatch '^\.data-(?:staging|backup)-[a-f0-9]{32}$') {
        throw "Refusing directory operation for unexpected swap path: $fullPath"
    }
}

function Remove-SafeSwapDirectory([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Container)) {
        return
    }
    Assert-SafeSwapDirectory -Path $Path
    Remove-Item -LiteralPath $Path -Recurse -Force
}

function Recover-PublicDataSwapState {
    $backupDirectories = @(
        Get-ChildItem -LiteralPath $publicRoot -Directory -Filter ".data-backup-*" -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTime -Descending
    )
    if (-not (Test-Path -LiteralPath $publicDataRoot -PathType Container) -and $backupDirectories.Count -gt 0) {
        $restorePath = $backupDirectories[0].FullName
        Assert-SafeSwapDirectory -Path $restorePath
        [System.IO.Directory]::Move($restorePath, $publicDataRoot)
        $backupDirectories = @($backupDirectories | Where-Object { $_.FullName -ne $restorePath })
    }
    foreach ($directory in $backupDirectories) {
        Remove-SafeSwapDirectory -Path $directory.FullName
    }
    foreach ($directory in @(Get-ChildItem -LiteralPath $publicRoot -Directory -Filter ".data-staging-*" -ErrorAction SilentlyContinue)) {
        Remove-SafeSwapDirectory -Path $directory.FullName
    }
}

function Publish-StagedData {
    $movedCurrent = $false
    try {
        if (Test-Path -LiteralPath $publicDataRoot -PathType Container) {
            Assert-SafeSwapDirectory -Path $backupDataRoot
            [System.IO.Directory]::Move($publicDataRoot, $backupDataRoot)
            $movedCurrent = $true
        }
        Assert-SafeSwapDirectory -Path $stagingDataRoot
        [System.IO.Directory]::Move($stagingDataRoot, $publicDataRoot)
    } catch {
        if ($movedCurrent -and -not (Test-Path -LiteralPath $publicDataRoot) -and (Test-Path -LiteralPath $backupDataRoot)) {
            [System.IO.Directory]::Move($backupDataRoot, $publicDataRoot)
        }
        throw
    }

}

function ConvertFrom-ApiEnvelope([object]$Payload, [string]$Path) {
    if ($null -eq $Payload) {
        throw "Empty JSON payload from $Path"
    }

    $propertyNames = @($Payload.PSObject.Properties.Name)
    if ($propertyNames -contains "ok" -and $Payload.ok -eq $false) {
        $message = if ($propertyNames -contains "message") { [string]$Payload.message } else { "ok=false" }
        throw "Public API returned failure for $Path. $message"
    }

    if ($propertyNames -contains "data") {
        return $Payload.data
    }
    return $Payload
}

function Save-JsonEndpoint([string]$Path, [string]$OutputPath) {
    $url = $ApiBase.TrimEnd("/") + $Path
    $downloadPath = Join-Path $tmpRoot ("snapshot-" + [System.Guid]::NewGuid().ToString("N") + ".json")
    $response = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 600 -OutFile $downloadPath
    $statusCode = 0
    if ($null -ne $response.PSObject.Properties["StatusCode"] -and $null -ne $response.StatusCode) {
        $statusCode = [int]$response.StatusCode
    } elseif ($null -ne $response.BaseResponse -and $null -ne $response.BaseResponse.StatusCode) {
        $statusCode = [int]$response.BaseResponse.StatusCode
    }
    if ($statusCode -gt 0 -and ($statusCode -lt 200 -or $statusCode -ge 300)) {
        Remove-Item -LiteralPath $downloadPath -Force -ErrorAction SilentlyContinue
        throw ("Static snapshot export failed for {0}. status={1}" -f $Path, $statusCode)
    }
    try {
        $content = [System.IO.File]::ReadAllText($downloadPath, [System.Text.Encoding]::UTF8)
        $payload = $content | ConvertFrom-Json
        $data = ConvertFrom-ApiEnvelope -Payload $payload -Path $Path
        $parent = Split-Path -Parent $OutputPath
        New-Item -ItemType Directory -Force -Path $parent | Out-Null
        $jsonText = $data | ConvertTo-Json -Depth 100 -Compress
        $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::WriteAllText($OutputPath, $jsonText, $utf8NoBom)
        return [ordered]@{
            path = $Path
            output = $OutputPath
            bytes = (Get-Item -LiteralPath $OutputPath).Length
        }
    } finally {
        Remove-Item -LiteralPath $downloadPath -Force -ErrorAction SilentlyContinue
    }
}

function Merge-LongTermResearchMetrics([string]$SummaryPath, [string]$ProjectRoot) {
    if (-not (Test-Path -LiteralPath $SummaryPath)) {
        return [ordered]@{
            applied = $false
            reason = "summary_missing"
            enriched_candidates = 0
        }
    }

    $researchPath = Join-Path $ProjectRoot "cache\longterm_research.json"
    if (-not (Test-Path -LiteralPath $researchPath)) {
        return [ordered]@{
            applied = $false
            reason = "research_cache_missing"
            enriched_candidates = 0
        }
    }

    $summary = Get-Content -LiteralPath $SummaryPath -Encoding UTF8 -Raw | ConvertFrom-Json
    $research = Get-Content -LiteralPath $researchPath -Encoding UTF8 -Raw | ConvertFrom-Json
    $researchFreshnessStatus = ([string]$research.freshness_status).Trim().ToLowerInvariant()
    if ($researchFreshnessStatus -ne "fresh") {
        throw "Longterm research cache must have freshness_status=fresh before metric merge. actual=$researchFreshnessStatus"
    }
    $researchSnapshotText = [string]$research.snapshot_scanned_at
    Assert-FreshTimestamp -Value $researchSnapshotText -Label "longterm research cache data_as_of" -MaxAgeHours ($longtermMaxAgeDays * 24)
    $summarySnapshot = ConvertTo-RequiredTimestamp -Value ([string]$summary.snapshot_scanned_at) -Label "longterm summary data_as_of"
    $researchSnapshot = ConvertTo-RequiredTimestamp -Value $researchSnapshotText -Label "longterm research cache data_as_of"
    if ([Math]::Abs(($summarySnapshot - $researchSnapshot).TotalMinutes) -gt 5) {
        throw "Longterm research cache snapshot does not match the exported longterm summary."
    }
    $summaryCandidates = @($summary.candidates)
    $researchCandidates = @($research.candidates)
    if ($summaryCandidates.Count -eq 0 -or $researchCandidates.Count -eq 0) {
        return [ordered]@{
            applied = $false
            reason = "candidate_payload_missing"
            enriched_candidates = 0
        }
    }

    $candidateMap = @{}
    foreach ($candidate in $researchCandidates) {
        if ($null -eq $candidate) {
            continue
        }
        $code = [string]$candidate.code
        $code = $code.Trim()
        if (-not $code) {
            continue
        }
        $candidateMap[$code] = $candidate
    }

    $enrichedCandidates = 0
    foreach ($candidate in $summaryCandidates) {
        if ($null -eq $candidate) {
            continue
        }
        $code = [string]$candidate.code
        $code = $code.Trim()
        if (-not $code -or -not $candidateMap.ContainsKey($code)) {
            continue
        }

        $source = $candidateMap[$code]
        $before = [string]::Join(
            "|",
            @(
                [string]$candidate.return_3m_pct,
                [string]$candidate.return_6m_pct,
                [string]$candidate.return_12m_pct,
                [string]$candidate.recommendation_group,
                [string]$candidate.data_quality
            )
        )

        foreach ($field in @("return_3m_pct", "return_6m_pct", "return_12m_pct", "recommendation_group", "data_quality", "risk_flags", "score_entry_blockers")) {
            $sourceValue = $source.$field
            if ($null -ne $sourceValue) {
                $candidate.$field = $sourceValue
            }
        }
        if ($null -eq $candidate.recommendation_group) {
            foreach ($fallbackField in @("sector", "group_key")) {
                $sourceValue = $source.$fallbackField
                if ($null -ne $sourceValue -and [string]::IsNullOrWhiteSpace([string]$sourceValue) -eq $false) {
                    $candidate.recommendation_group = $sourceValue
                    break
                }
            }
        }

        $after = [string]::Join(
            "|",
            @(
                [string]$candidate.return_3m_pct,
                [string]$candidate.return_6m_pct,
                [string]$candidate.return_12m_pct,
                [string]$candidate.recommendation_group,
                [string]$candidate.data_quality
            )
        )
        if ($before -ne $after) {
            $enrichedCandidates += 1
        }
    }

    Write-Utf8Json -Path $SummaryPath -Payload $summary
    return [ordered]@{
        applied = $true
        reason = "research_cache_merge"
        enriched_candidates = $enrichedCandidates
        source = $researchPath
    }
}

function Get-SafeStockCode([object]$Row) {
    if ($null -eq $Row) {
        return $null
    }
    $code = [string]$Row.code
    $code = $code.Trim()
    if (-not $code) {
        return $null
    }
    if ($code -notmatch "^[0-9]{6}$") {
        throw "Unsafe stock code in public scanner snapshot: $code"
    }
    return $code
}

New-Item -ItemType Directory -Force -Path $publicRoot | Out-Null
Recover-PublicDataSwapState
New-Item -ItemType Directory -Force -Path $tmpRoot | Out-Null

$status = [ordered]@{
    ok = $false
    status = "running"
    started_at = (Get-Date).ToString("o")
    finished_at = $null
    api_base = $ApiBase
    deployment_mode = $DeploymentMode
    project_root = $ProjectRoot
    script_path = $PSCommandPath
    staging_data_root = $stagingDataRoot
}
Write-Utf8Json -Path $statusPath -Payload $status

$apiUri = [Uri]$ApiBase
$isLocalApi = $apiUri.Host -in @("127.0.0.1", "localhost", "::1")
try {
    New-Item -ItemType Directory -Force -Path $stagingDataRoot | Out-Null
    if (Test-Path -LiteralPath $publicDataRoot -PathType Container) {
        Get-ChildItem -LiteralPath $publicDataRoot -Force | ForEach-Object {
            Copy-Item -LiteralPath $_.FullName -Destination $stagingDataRoot -Recurse -Force
        }
    }
    $simulationDataRoot = Join-Path $stagingDataRoot "simulation"
    if (Test-Path -LiteralPath $simulationDataRoot -PathType Container) {
        Remove-Item -LiteralPath $simulationDataRoot -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path $simulationDataRoot | Out-Null
    New-Item -ItemType Directory -Force -Path $stockDataRoot | Out-Null
    Get-ChildItem -LiteralPath $stockDataRoot -Filter "*.json" -File -ErrorAction SilentlyContinue | ForEach-Object {
        Remove-Item -LiteralPath $_.FullName -Force
    }

    if (-not $SkipApiEnsure.IsPresent -and $isLocalApi) {
        if (-not (Test-Path -LiteralPath $ensurePublicApiScript)) {
            throw "ensure_public_api_server.ps1 was not found: $ensurePublicApiScript"
        }

        $hostAddress = $apiUri.Host
        $port = if ($apiUri.Port -gt 0) { $apiUri.Port } else { 80 }
        & powershell -NoProfile -ExecutionPolicy Bypass -File $ensurePublicApiScript -ProjectRoot $ProjectRoot -HostAddress $hostAddress -Port $port
        $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
        if ($exitCode -ne 0) {
            throw "Public API ensure failed. exit_code=$exitCode"
        }
    }

    $exports = @()
    $scanOutput = Join-Path $stagingDataRoot "scan-snapshot.json"
    $scanExport = Save-JsonEndpoint -Path "/api/scan/snapshot" -OutputPath $scanOutput
    $scanExport.output = "data/scan-snapshot.json"
    $exports += $scanExport
    $anomalyOutput = Join-Path $stagingDataRoot "anomaly-summary.json"
    $anomalyExport = Save-JsonEndpoint -Path "/api/anomaly/summary" -OutputPath $anomalyOutput
    $anomalySummary = Get-Content -LiteralPath $anomalyOutput -Raw -Encoding UTF8 | ConvertFrom-Json
    Assert-AnomalySummaryPayload -Payload $anomalySummary
    $anomalyExport.output = "data/anomaly-summary.json"
    $exports += $anomalyExport
    $simulationExport = Save-JsonEndpoint -Path "/api/simulation/shortterm/summary" -OutputPath (Join-Path $stagingDataRoot "shortterm-simulation-summary.json")
    $simulationExport.output = "data/shortterm-simulation-summary.json"
    $exports += $simulationExport
    $simulationSummary = Get-Content -LiteralPath (Join-Path $stagingDataRoot "shortterm-simulation-summary.json") -Raw -Encoding UTF8 | ConvertFrom-Json
    $simulationReplayTemp = Join-Path $tmpRoot "shortterm-simulation-replay.json"
    $simulationReplayExport = Save-JsonEndpoint -Path "/api/simulation/shortterm/replay-base" -OutputPath $simulationReplayTemp
    $simulationReplay = Get-Content -LiteralPath $simulationReplayTemp -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($field in @("snapshot_scanned_at", "simulation_filter_version", "included_bullish_count")) {
        if ([string]$simulationSummary.meta.$field -ne [string]$simulationReplay.meta.$field) {
            throw "Static simulation summary/replay mismatch: $field"
        }
    }
    $simulationReplayToken = ([string]$simulationReplay.meta.snapshot_scanned_at) -replace '[^0-9A-Za-z_-]+', '-'
    $simulationReplayToken = $simulationReplayToken.Trim('-')
    if ([string]::IsNullOrWhiteSpace($simulationReplayToken)) {
        throw "Static simulation replay snapshot timestamp is missing."
    }
    $simulationReplayFile = "shortterm-replay-$simulationReplayToken.json"
    $simulationReplayPath = Join-Path $simulationDataRoot $simulationReplayFile
    Move-Item -LiteralPath $simulationReplayTemp -Destination $simulationReplayPath -Force
    $simulationReplayExport.output = "data/simulation/$simulationReplayFile"
    $simulationReplayExport.bytes = (Get-Item -LiteralPath $simulationReplayPath).Length
    $exports += $simulationReplayExport
    $simulationReplayRowCount = @($simulationReplay.replays | ForEach-Object { @($_.rows).Count } | Measure-Object -Sum).Sum
    $simulationReplayManifest = [ordered]@{
        path = $simulationReplayExport.output
        bytes = $simulationReplayExport.bytes
        schema_version = $simulationReplay.schema_version
        snapshot_scanned_at = $simulationReplay.meta.snapshot_scanned_at
        simulation_filter_version = $simulationReplay.meta.simulation_filter_version
        included_bullish_count = $simulationReplay.meta.included_bullish_count
        symbol_count = @($simulationReplay.symbol_meta).Count
        replay_count = @($simulationReplay.replays).Count
        replay_row_count = [int]$simulationReplayRowCount
    }
    $longtermSummaryOutput = Join-Path $stagingDataRoot "longterm-summary.json"
    $longtermSummaryExport = Save-JsonEndpoint -Path "/api/longterm/summary" -OutputPath $longtermSummaryOutput
    $longtermSummaryExport.output = "data/longterm-summary.json"
    $longtermSummaryMetrics = Merge-LongTermResearchMetrics -SummaryPath $longtermSummaryOutput -ProjectRoot $ProjectRoot
    $longtermSummaryExport.bytes = (Get-Item -LiteralPath $longtermSummaryOutput).Length
    $exports += $longtermSummaryExport
    foreach ($endpoint in @(
        [pscustomobject]@{ Path = "/api/longterm/taxonomy"; File = "longterm-taxonomy.json" },
        [pscustomobject]@{ Path = "/api/longterm/theme-map"; File = "longterm-theme-map.json" },
        [pscustomobject]@{ Path = "/api/longterm/evidence"; File = "longterm-evidence.json" }
    )) {
        $endpointExport = Save-JsonEndpoint -Path $endpoint.Path -OutputPath (Join-Path $stagingDataRoot $endpoint.File)
        $endpointExport.output = "data/$($endpoint.File)"
        $exports += $endpointExport
    }

    $stockExports = @()
    $stockWarnings = @()
    $successfulDetailCount = 0
    $successfulChartCount = 0
    $scanSnapshot = Get-Content -LiteralPath $scanOutput -Encoding UTF8 -Raw | ConvertFrom-Json
    $rows = @($scanSnapshot.rows)
    if ($rows.Count -lt $MinScanRows) {
        throw ("Static scanner snapshot is too small for launch. rows={0} min={1}" -f $rows.Count, $MinScanRows)
    }
    if ($rows.Count -ne $ExpectedStockCount) {
        throw ("Static scanner snapshot must include the full stock set. rows={0} expected={1}" -f $rows.Count, $ExpectedStockCount)
    }
    $scanSnapshotMeta = $scanSnapshot.snapshot
    $scanSnapshotIsStale = $false
    if ($null -ne $scanSnapshotMeta -and $null -ne $scanSnapshotMeta.snapshot_is_stale) {
        $scanSnapshotIsStale = [bool]$scanSnapshotMeta.snapshot_is_stale
    }
    if ($scanSnapshotIsStale) {
        throw "Static scanner snapshot is marked stale by the public API."
    }
    if (-not (Test-RequiredProperty -Payload $scanSnapshotMeta -Field "total_scanned") -or [int]$scanSnapshotMeta.total_scanned -ne $rows.Count) {
        throw ("Static scanner snapshot total_scanned must equal rows. rows={0} total_scanned={1}" -f $rows.Count, $scanSnapshotMeta.total_scanned)
    }
    $scannerAsOfText = [string]$scanSnapshotMeta.scanned_at
    Assert-FreshTimestamp -Value $scannerAsOfText -Label "scanner data_as_of" -MaxAgeHours $scannerMaxAgeHours
    $scannerAsOf = ConvertTo-RequiredTimestamp -Value $scannerAsOfText -Label "scanner data_as_of"

    $longtermSummary = Get-Content -LiteralPath $longtermSummaryOutput -Encoding UTF8 -Raw | ConvertFrom-Json
    $longtermFreshnessStatus = ([string]$longtermSummary.freshness_status).Trim().ToLowerInvariant()
    if ($longtermFreshnessStatus -ne "fresh") {
        throw "Static longterm summary must have freshness_status=fresh. actual=$longtermFreshnessStatus"
    }
    $longtermAsOfText = [string]$longtermSummary.snapshot_scanned_at
    Assert-FreshTimestamp -Value $longtermAsOfText -Label "longterm data_as_of" -MaxAgeHours ($longtermMaxAgeDays * 24)

    $codes = New-Object System.Collections.Generic.List[string]
    $codeSet = New-Object System.Collections.Generic.HashSet[string]
    $scanRowByCode = @{}
    foreach ($row in $rows) {
        foreach ($field in @("code", "name", "group_key", "signal_state", "pattern_name", "primary_chart_state", "scanned_at")) {
            if (-not (Test-RequiredProperty -Payload $row -Field $field)) {
                throw "Static scanner snapshot row is missing required field '$field'."
            }
        }
        foreach ($field in @("total_score", "rs_score", "quality_score", "pattern_score")) {
            if (-not (Test-RequiredProperty -Payload $row -Field $field) -or -not (Test-JsonNumber $row.$field)) {
                throw "Static scanner snapshot row field '$field' must be numeric."
            }
        }
        if (@($row.signal_reasons | Where-Object { -not [string]::IsNullOrWhiteSpace([string]$_) }).Count -lt 1) {
            throw "Static scanner snapshot row must include at least one signal reason."
        }
        $code = Get-SafeStockCode -Row $row
        if (-not $codeSet.Add($code)) {
            throw "Static scanner snapshot contains duplicate stock code: $code"
        }
        $codes.Add($code)
        $scanRowByCode[$code] = $row
    }
    if ($codes.Count -ne $rows.Count) {
        throw ("Static scanner snapshot code count mismatch. rows={0} codes={1}" -f $rows.Count, $codes.Count)
    }
    if ($StockDetailLimit -lt $codes.Count) {
        throw ("StockDetailLimit cannot cover all scanner rows. rows={0} limit={1}" -f $codes.Count, $StockDetailLimit)
    }
    if ($isLocalApi) {
        $dailyCacheRoot = Join-Path $ProjectRoot "cache\daily"
        $missingDailyCaches = @($codes | Where-Object { -not (Test-Path -LiteralPath (Join-Path $dailyCacheRoot ("{0}.pkl" -f $_)) -PathType Leaf) })
        if ($missingDailyCaches.Count -gt 0) {
            throw "Local public export requires pre-fetched Gateway daily caches. missing=$($missingDailyCaches.Count)"
        }
    }

    foreach ($code in $codes) {
        try {
            $detailPath = Join-Path $stockDataRoot "$code.json"
            $chartPath = Join-Path $stockDataRoot "$code-chart.json"
            $detailExport = Save-JsonEndpoint -Path "/api/stocks/$code" -OutputPath $detailPath
            Assert-StockDetailPayload -Path $detailPath -Code $code -ExpectedRow $scanRowByCode[$code]
            $successfulDetailCount += 1
            $chartExport = Save-JsonEndpoint -Path "/api/stocks/$code/chart?period=$ChartPeriod" -OutputPath $chartPath
            Assert-StockChartPayload -Path $chartPath -Code $code -ScannerAsOf $scannerAsOf
            $successfulChartCount += 1
            $stockExports += [ordered]@{
                code = $code
                detail = "data/stocks/$code.json"
                chart = "data/stocks/$code-chart.json"
                detail_bytes = $detailExport.bytes
                chart_bytes = $chartExport.bytes
            }
        } catch {
            $message = "Stock fallback export failed for $code. $($_.Exception.Message)"
            if ($AllowPartialStockDetails.IsPresent) {
                $stockWarnings += $message
                Write-Warning $message
            } else {
                throw $message
            }
        }
    }

    $detailFileCount = @(Get-ChildItem -LiteralPath $stockDataRoot -File -Filter "*.json" | Where-Object { $_.Name -match '^[0-9]{6}\.json$' }).Count
    $chartFileCount = @(Get-ChildItem -LiteralPath $stockDataRoot -File -Filter "*.json" | Where-Object { $_.Name -match '^[0-9]{6}-chart\.json$' }).Count
    foreach ($countCheck in @(
        [pscustomobject]@{ Name = "stock_exports"; Count = $stockExports.Count },
        [pscustomobject]@{ Name = "successful_detail_count"; Count = $successfulDetailCount },
        [pscustomobject]@{ Name = "chart_count"; Count = $successfulChartCount },
        [pscustomobject]@{ Name = "detail_file_count"; Count = $detailFileCount },
        [pscustomobject]@{ Name = "chart_file_count"; Count = $chartFileCount }
    )) {
        if ($countCheck.Count -ne $rows.Count) {
            throw ("Static export count mismatch. scan_rows={0} {1}={2}" -f $rows.Count, $countCheck.Name, $countCheck.Count)
        }
    }

    $generatedAt = (Get-Date).ToString("o")
    $dataAsOf = [ordered]@{
        scanner = $scannerAsOfText
        longterm = $longtermAsOfText
        anomaly = [string]$anomalySummary.snapshot.collected_at
    }
    $warningCount = $stockWarnings.Count
    $deploymentContract = [ordered]@{
        version = 1
        expected_stock_count = $ExpectedStockCount
        min_scan_rows = $MinScanRows
        stock_detail_limit = $StockDetailLimit
        allow_partial_stock_details = $false
        scanner_max_age_hours = 72
        longterm_max_age_days = 7
        anomaly_max_age_hours = 96
        anomaly_max_as_of_age_days = 10
        total_stock_count = $codes.Count
        successful_detail_count = $successfulDetailCount
        chart_count = $successfulChartCount
        generated_at = $generatedAt
        data_as_of = $dataAsOf
        warning_count = $warningCount
    }
    $manifest = [ordered]@{
        schema_version = 2
        generated_at = $generatedAt
        data_as_of = $dataAsOf
        total_stock_count = $codes.Count
        successful_detail_count = $successfulDetailCount
        chart_count = $successfulChartCount
        warning_count = $warningCount
        api_base = if ($isLocalApi) { "local-public-api" } else { $ApiBase }
        mode = "public-api-export"
        deployment_mode = $DeploymentMode
        scan_rows = $rows.Count
        min_scan_rows = $MinScanRows
        stock_detail_limit = $StockDetailLimit
        chart_period = $ChartPeriod
        scan_snapshot_scanned_at = $scannerAsOfText
        longterm_snapshot_scanned_at = $longtermAsOfText
        scan_snapshot_is_stale = $scanSnapshotIsStale
        exports = $exports
        simulation_replay = $simulationReplayManifest
        longterm_summary_metrics = $longtermSummaryMetrics
        stock_exports = $stockExports
        warnings = $stockWarnings
        preserved_files = @()
        deployment_contract = $deploymentContract
    }
    $manifestPath = Join-Path $stagingDataRoot "manifest.json"
    Write-Utf8Json -Path $manifestPath -Payload $manifest

    if (-not (Test-Path -LiteralPath $publicWebValidatorScript -PathType Leaf)) {
        throw "validate_public_web_service.ps1 was not found: $publicWebValidatorScript"
    }
    & powershell -NoProfile -ExecutionPolicy Bypass -File $publicWebValidatorScript `
        -ProjectRoot $ProjectRoot `
        -DataRoot $stagingDataRoot `
        -StaticDataOnly `
        -MinScanRows $MinScanRows `
        -ExpectedStockCount $ExpectedStockCount
    $validatorExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($validatorExitCode -ne 0) {
        throw "Staged public static data validation failed. exit_code=$validatorExitCode"
    }

    Publish-StagedData

    $status.ok = $true
    $status.status = "ok"
    $status.finished_at = (Get-Date).ToString("o")
    $status.published_data_root = $publicDataRoot
    $status.export_result = $manifest
    Write-Utf8Json -Path $statusPath -Payload $status

    if (Test-Path -LiteralPath $backupDataRoot -PathType Container) {
        try {
            Remove-SafeSwapDirectory -Path $backupDataRoot
        } catch {
            Write-Warning "Published static data but could not remove backup directory: $backupDataRoot"
        }
    }

    $manifest | ConvertTo-Json -Depth 30
} catch {
    $status.ok = $false
    $status.status = "failed"
    $status.finished_at = (Get-Date).ToString("o")
    $status.error = $_.Exception.Message
    Write-Utf8Json -Path $statusPath -Payload $status
    if (-not (Test-Path -LiteralPath $publicDataRoot) -and (Test-Path -LiteralPath $backupDataRoot -PathType Container)) {
        [System.IO.Directory]::Move($backupDataRoot, $publicDataRoot)
    }
    if (Test-Path -LiteralPath $stagingDataRoot -PathType Container) {
        Remove-SafeSwapDirectory -Path $stagingDataRoot
    }
    throw
}
