param(
    [string]$ProjectRoot = "",
    [string]$ApiBase = "http://127.0.0.1:8100",
    [int]$StockDetailLimit = 24,
    [int]$ChartPeriod = 120,
    [int]$MinScanRows = 900,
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

$publicDataRoot = Join-Path $ProjectRoot "public-web\public\data"
$stockDataRoot = Join-Path $publicDataRoot "stocks"
$ensurePublicApiScript = Join-Path $ProjectRoot "scripts\ensure_public_api_server.ps1"
$tmpRoot = Join-Path $ProjectRoot "tmp"
$statusPath = Join-Path $tmpRoot "public_web_refresh.last.json"

function Write-Utf8Json([string]$Path, [object]$Payload) {
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, ($Payload | ConvertTo-Json -Depth 50), $utf8NoBom)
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

    $summary | ConvertTo-Json -Depth 100 -Compress | Set-Content -LiteralPath $SummaryPath -Encoding UTF8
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
    if ($code -notmatch "^[A-Za-z0-9._-]+$") {
        throw "Unsafe stock code in public scanner snapshot: $code"
    }
    return $code
}

New-Item -ItemType Directory -Force -Path $publicDataRoot | Out-Null
New-Item -ItemType Directory -Force -Path $stockDataRoot | Out-Null
New-Item -ItemType Directory -Force -Path $tmpRoot | Out-Null
Get-ChildItem -LiteralPath $stockDataRoot -Filter "*.json" -File -ErrorAction SilentlyContinue | ForEach-Object {
    Remove-Item -LiteralPath $_.FullName -Force
}

$status = [ordered]@{
    ok = $false
    status = "running"
    started_at = (Get-Date).ToString("o")
    finished_at = $null
    api_base = $ApiBase
    project_root = $ProjectRoot
    script_path = $PSCommandPath
}
Write-Utf8Json -Path $statusPath -Payload $status

$apiUri = [Uri]$ApiBase
$isLocalApi = $apiUri.Host -in @("127.0.0.1", "localhost", "::1")
try {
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
    $scanOutput = Join-Path $publicDataRoot "scan-snapshot.json"
    $exports += Save-JsonEndpoint -Path "/api/scan/snapshot" -OutputPath $scanOutput
    $exports += Save-JsonEndpoint -Path "/api/simulation/shortterm/summary" -OutputPath (Join-Path $publicDataRoot "shortterm-simulation-summary.json")
    $simulationWarmupOutput = Join-Path $tmpRoot "shortterm-simulation-base-warm.json"
    $simulationBaseWarmup = Save-JsonEndpoint -Path "/api/simulation/shortterm/summary?window=6m&industry=all&top_n=3" -OutputPath $simulationWarmupOutput
    Remove-Item -LiteralPath $simulationWarmupOutput -Force -ErrorAction SilentlyContinue
    $longtermSummaryOutput = Join-Path $publicDataRoot "longterm-summary.json"
    $exports += Save-JsonEndpoint -Path "/api/longterm/summary" -OutputPath $longtermSummaryOutput
    $longtermSummaryMetrics = Merge-LongTermResearchMetrics -SummaryPath $longtermSummaryOutput -ProjectRoot $ProjectRoot
    $exports += Save-JsonEndpoint -Path "/api/longterm/taxonomy" -OutputPath (Join-Path $publicDataRoot "longterm-taxonomy.json")
    $exports += Save-JsonEndpoint -Path "/api/longterm/theme-map" -OutputPath (Join-Path $publicDataRoot "longterm-theme-map.json")
    $exports += Save-JsonEndpoint -Path "/api/longterm/evidence" -OutputPath (Join-Path $publicDataRoot "longterm-evidence.json")

    $stockExports = @()
    $stockWarnings = @()
    $scanSnapshot = Get-Content -LiteralPath $scanOutput -Encoding UTF8 -Raw | ConvertFrom-Json
    $rows = @($scanSnapshot.rows)
    if ($MinScanRows -gt 0 -and $rows.Count -lt $MinScanRows) {
        throw ("Static scanner snapshot is too small for launch. rows={0} min={1}" -f $rows.Count, $MinScanRows)
    }
    $scanSnapshotMeta = $scanSnapshot.snapshot
    $scanSnapshotIsStale = $false
    if ($null -ne $scanSnapshotMeta -and $null -ne $scanSnapshotMeta.snapshot_is_stale) {
        $scanSnapshotIsStale = [bool]$scanSnapshotMeta.snapshot_is_stale
    }
    if ($scanSnapshotIsStale -and -not $AllowStaleScanSnapshot.IsPresent) {
        $snapshotScannedAt = if ($null -ne $scanSnapshotMeta) { [string]$scanSnapshotMeta.scanned_at } else { "" }
        throw ("Static scanner snapshot is stale. scanned_at={0}. Refresh the operator scan first or pass -AllowStaleScanSnapshot for inspection-only exports." -f $snapshotScannedAt)
    }
    if ($scanSnapshot.snapshot -and $null -ne $scanSnapshot.snapshot.total_scanned) {
        $totalScanned = [int]$scanSnapshot.snapshot.total_scanned
        if ($totalScanned -ge $MinScanRows -and $rows.Count -lt $MinScanRows) {
            throw ("Static scanner snapshot row count does not match scan scale. rows={0} total_scanned={1}" -f $rows.Count, $totalScanned)
        }
    }
    $codes = New-Object System.Collections.Generic.List[string]
    foreach ($row in $rows) {
        $code = Get-SafeStockCode -Row $row
        if ($code -and -not $codes.Contains($code)) {
            $codes.Add($code)
        }
    }

    foreach ($code in $codes) {
        try {
            $detailExport = Save-JsonEndpoint -Path "/api/stocks/$code" -OutputPath (Join-Path $stockDataRoot "$code.json")
            $chartExport = Save-JsonEndpoint -Path "/api/stocks/$code/chart?period=$ChartPeriod" -OutputPath (Join-Path $stockDataRoot "$code-chart.json")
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
        if ($stockExports.Count -ge $StockDetailLimit) {
            break
        }
    }

    $manifest = [ordered]@{
        generated_at = (Get-Date).ToString("o")
        api_base = if ($isLocalApi) { "local-public-api" } else { $ApiBase }
        mode = "public-api-export"
        scan_rows = $rows.Count
        min_scan_rows = $MinScanRows
        stock_detail_limit = $StockDetailLimit
        chart_period = $ChartPeriod
        scan_snapshot_scanned_at = if ($null -ne $scanSnapshotMeta) { [string]$scanSnapshotMeta.scanned_at } else { $null }
        scan_snapshot_is_stale = $scanSnapshotIsStale
        exports = $exports
        simulation_base_warmup = $simulationBaseWarmup
        longterm_summary_metrics = $longtermSummaryMetrics
        stock_exports = $stockExports
        warnings = $stockWarnings
    }
    $manifestPath = Join-Path $publicDataRoot "manifest.json"
    $manifestJson = $manifest | ConvertTo-Json -Depth 30
    $manifestUtf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($manifestPath, $manifestJson, $manifestUtf8NoBom)

    $status.ok = $true
    $status.status = "ok"
    $status.finished_at = (Get-Date).ToString("o")
    $status.export_result = $manifest
    Write-Utf8Json -Path $statusPath -Payload $status

    $manifest | ConvertTo-Json -Depth 30
} catch {
    $status.ok = $false
    $status.status = "failed"
    $status.finished_at = (Get-Date).ToString("o")
    $status.error = $_.Exception.Message
    Write-Utf8Json -Path $statusPath -Payload $status
    throw
}
