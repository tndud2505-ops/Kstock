[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Slug,
    [Parameter(Mandatory = $true)]
    [string]$Title,
    [string]$ProjectRoot = "",
    [string]$Date = (Get-Date -Format "yyyy-MM-dd"),
    [int]$ChangedFiles = 0,
    [switch]$HighRisk,
    [switch]$RollbackNeeded,
    [string[]]$ChangeSummary = @(),
    [string[]]$Validation = @(),
    [string[]]$RemainingRisk = @(),
    [string[]]$FollowUp = @(),
    [string[]]$RelatedFiles = @(),
    [string[]]$MissingTests = @(),
    [string]$RollbackPoint = "",
    [switch]$SaveReview,
    [switch]$SaveResult,
    [switch]$UpdateDailyHistory,
    [string]$PromotionKey = "",
    [ValidateSet("project-local-skill", "global-skill", "agents-rule", "strategy-memory")]
    [string]$PromotionTargetType = "",
    [string]$PromotionTargetPath = "",
    [ValidateSet("generic", "blocked-pattern", "forbidden-pattern")]
    [string]$PromotionPatternType = "generic",
    [string[]]$PromotionReason = @(),
    [int]$PromotionThreshold = 0,
    [ValidateSet("text", "json")]
    [string]$Format = "text"
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    $ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
}

function Convert-ToArtifactSlug {
    param([string]$Value)

    $trimmed = $Value.Trim().ToLowerInvariant()
    $normalized = [regex]::Replace($trimmed, "[^a-z0-9]+", "-")
    $normalized = $normalized.Trim("-")
    if ([string]::IsNullOrWhiteSpace($normalized)) {
        throw "Slug must contain at least one ASCII letter or digit."
    }
    return $normalized
}

function Ensure-ParentDirectory {
    param([string]$Path)

    $parent = Split-Path -Parent $Path
    if (-not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
}

function Join-BulletLines {
    param(
        [string[]]$Items,
        [string]$EmptyText = "- none"
    )

    $filtered = @($Items | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
    if ($filtered.Count -eq 0) {
        return $EmptyText
    }
    return (($filtered | ForEach-Object { "- $_" }) -join [Environment]::NewLine)
}

function Join-PlainLines {
    param(
        [string[]]$Items,
        [string]$EmptyText = "- none"
    )

    $filtered = @($Items | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
    if ($filtered.Count -eq 0) {
        return $EmptyText
    }
    return ($filtered -join [Environment]::NewLine)
}

function Expand-StructuredList {
    param([string[]]$Items)

    $expanded = New-Object System.Collections.Generic.List[string]
    foreach ($item in @($Items)) {
        if ([string]::IsNullOrWhiteSpace($item)) {
            continue
        }

        $normalized = $item -replace "`r`n", "`n"
        $parts = $normalized -split '\|\||`n'
        foreach ($part in $parts) {
            $trimmed = $part.Trim()
            if (-not [string]::IsNullOrWhiteSpace($trimmed)) {
                $expanded.Add($trimmed)
            }
        }
    }
    return @($expanded)
}

function Get-RelativeDisplayPath {
    param(
        [string]$RootPath,
        [string]$TargetPath
    )

    $rootUri = [System.Uri](([System.IO.Path]::GetFullPath($RootPath).TrimEnd('\')) + '\')
    $targetUri = [System.Uri]([System.IO.Path]::GetFullPath($TargetPath))
    $relative = $rootUri.MakeRelativeUri($targetUri).ToString()
    return [System.Uri]::UnescapeDataString($relative).Replace('/', '\')
}

$projectRootPath = [System.IO.Path]::GetFullPath($ProjectRoot)
$artifactSlug = Convert-ToArtifactSlug -Value $Slug
$ChangeSummary = Expand-StructuredList -Items $ChangeSummary
$Validation = Expand-StructuredList -Items $Validation
$RemainingRisk = Expand-StructuredList -Items $RemainingRisk
$FollowUp = Expand-StructuredList -Items $FollowUp
$RelatedFiles = Expand-StructuredList -Items $RelatedFiles
$MissingTests = Expand-StructuredList -Items $MissingTests
$reviewPath = Join-Path $projectRootPath (".workbench\reviews\{0}-{1}-review.md" -f $Date, $artifactSlug)
$resultPath = Join-Path $projectRootPath (".workbench\results\{0}-{1}.md" -f $Date, $artifactSlug)
$dailyHistoryPath = Join-Path $projectRootPath ("docs\daily_history\{0}.md" -f $Date)
$agentStatePath = Join-Path $projectRootPath "docs\strategy_memory\agent_state.json"
$recommenderScript = Join-Path $projectRootPath "scripts\recommend_workbench_capture.ps1"
if (-not (Test-Path -LiteralPath $recommenderScript)) {
    $recommenderScript = Join-Path $PSScriptRoot "recommend_workbench_capture.ps1"
}
if (-not (Test-Path -LiteralPath $recommenderScript)) {
    throw "recommend_workbench_capture.ps1 was not found."
}
# Promotion* inputs are compatibility-only. Repetition does not create rules.
$compatibilityWarnings = @()
if (@($PSBoundParameters.Keys | Where-Object { $_ -like "Promotion*" }).Count -gt 0) {
    $compatibilityWarnings += "Promotion* options are compatibility-only and were not applied. Existing promotion records are preserved; no repetition count or candidate draft was written."
}
$recommendArgs = @(
    "-File", $recommenderScript,
    "-ProjectRoot", $projectRootPath,
    "-ChangedFiles", $ChangedFiles,
    "-Format", "json"
)
if ($HighRisk) {
    $recommendArgs += "-HighRisk"
}
if ($RollbackNeeded) {
    $recommendArgs += "-RollbackNeeded"
}

$recommendation = (& powershell.exe -NoProfile -ExecutionPolicy Bypass @recommendArgs) | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) {
    throw "Failed to evaluate recommend_workbench_capture.ps1."
}

$shouldCreateReview = $SaveReview -or (
    ([string]$recommendation.action -eq "auto_create") -and
    ([string]$recommendation.recommended_kind -eq "review")
)
$shouldCreateResult = $SaveResult

$reviewCreated = $false
$resultCreated = $false
if ($shouldCreateReview) {
    Ensure-ParentDirectory -Path $reviewPath
    $reviewContent = @(
        "# Review",
        "",
        "## Change Summary",
        (Join-BulletLines -Items $ChangeSummary),
        "",
        "## Risk",
        (Join-BulletLines -Items $RemainingRisk -EmptyText "- no additional remaining risk recorded"),
        "",
        "## Validation",
        (Join-BulletLines -Items $Validation -EmptyText "- no validation lines recorded"),
        "",
        "## Missing Tests",
        (Join-BulletLines -Items $MissingTests -EmptyText "- no missing tests recorded"),
        "",
        "## Rollback Point",
        $(if ([string]::IsNullOrWhiteSpace($RollbackPoint)) { "No rollback point recorded." } else { $RollbackPoint }),
        "",
        "## Follow-Up Candidate",
        (Join-BulletLines -Items $FollowUp -EmptyText "- no follow-up candidate recorded")
    ) -join [Environment]::NewLine
    Set-Content -LiteralPath $reviewPath -Value ($reviewContent + [Environment]::NewLine) -Encoding utf8
    $reviewCreated = $true
}

if ($shouldCreateResult) {
    Ensure-ParentDirectory -Path $resultPath
    $resultContent = @(
        "# Validation Result",
        "",
        "- Date: $Date",
        "- Task: $Title",
        "- Scope:",
        (Join-BulletLines -Items $ChangeSummary -EmptyText "- post-review capture"),
        "- Commands run:",
        (Join-BulletLines -Items $Validation -EmptyText "- no validation commands recorded"),
        "- Result:",
        $(if ($Validation.Count -gt 0) { "- validation evidence captured and saved" } else { "- no validation evidence recorded" }),
        "- Why this result is worth saving:",
        "- explicitly selected with -SaveResult for reusable evidence",
        "- Remaining risk:",
        (Join-BulletLines -Items $RemainingRisk -EmptyText "- no remaining risk recorded"),
        "- Related files:",
        (Join-BulletLines -Items $RelatedFiles -EmptyText "- no related files recorded")
    ) -join [Environment]::NewLine
    Set-Content -LiteralPath $resultPath -Value ($resultContent + [Environment]::NewLine) -Encoding utf8
    $resultCreated = $true
}

$followupsAdded = New-Object System.Collections.Generic.List[string]
if ($FollowUp.Count -gt 0) {
    if (-not (Test-Path -LiteralPath $agentStatePath)) {
        throw "agent_state.json was not found: $agentStatePath"
    }

    $agentState = Get-Content -LiteralPath $agentStatePath -Raw -Encoding utf8 | ConvertFrom-Json
    if ($null -eq $agentState.watch_items_for_next_session) {
        $agentState | Add-Member -NotePropertyName watch_items_for_next_session -NotePropertyValue @()
    }

    $existingWatchItems = New-Object System.Collections.Generic.List[string]
    foreach ($item in @($agentState.watch_items_for_next_session)) {
        $existingWatchItems.Add([string]$item)
    }

    foreach ($item in @($FollowUp | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })) {
        if ($existingWatchItems -notcontains $item) {
            $existingWatchItems.Add($item)
            $followupsAdded.Add($item)
        }
    }

    $agentState.watch_items_for_next_session = @($existingWatchItems)
    $agentState.last_memory_update_date = $Date
    $agentState | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $agentStatePath -Encoding utf8
}

$dailyHistoryUpdated = $false
$historyHeading = "## $Title"
if ($UpdateDailyHistory) {
    Ensure-ParentDirectory -Path $dailyHistoryPath
    if (-not (Test-Path -LiteralPath $dailyHistoryPath)) {
        Set-Content -LiteralPath $dailyHistoryPath -Value ("# {0}{1}{1}" -f $Date, [Environment]::NewLine) -Encoding utf8
    }
    $existingHistory = Get-Content -LiteralPath $dailyHistoryPath -Raw -Encoding utf8
    if ($existingHistory -notmatch "(?m)^## " + [regex]::Escape($Title) + "$") {
        $historyLines = New-Object System.Collections.Generic.List[string]
        $historyLines.Add("")
        $historyLines.Add($historyHeading)
        $historyLines.Add("")
        if ($reviewCreated) {
            $historyLines.Add(("- Saved workbench review at `{0}`." -f (Get-RelativeDisplayPath -RootPath $projectRootPath -TargetPath $reviewPath)))
        }
        if ($resultCreated) {
            $historyLines.Add(("- Saved workbench result at `{0}`." -f (Get-RelativeDisplayPath -RootPath $projectRootPath -TargetPath $resultPath)))
        }
        foreach ($line in @($ChangeSummary | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })) {
            $historyLines.Add(("- Change summary: {0}" -f $line))
        }
        foreach ($line in @($Validation | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })) {
            $historyLines.Add(("- Validation: {0}" -f $line))
        }
        foreach ($line in @($RemainingRisk | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })) {
            $historyLines.Add(("- Remaining risk: {0}" -f $line))
        }
        foreach ($line in @($followupsAdded)) {
            $historyLines.Add(("- Added next-session follow-up to `docs\\strategy_memory\\agent_state.json`: {0}" -f $line))
        }

        Add-Content -LiteralPath $dailyHistoryPath -Value (($historyLines -join [Environment]::NewLine) + [Environment]::NewLine) -Encoding utf8
        $dailyHistoryUpdated = $true
    }
}

$payload = [ordered]@{
    warnings = @($compatibilityWarnings)
    recommendation_action = [string]$recommendation.action
    recommendation_kind = [string]$recommendation.recommended_kind
    review_created = $reviewCreated
    review_path = $(if ($reviewCreated) { $reviewPath } else { $null })
    result_created = $resultCreated
    result_path = $(if ($resultCreated) { $resultPath } else { $null })
    daily_history_requested = [bool]$UpdateDailyHistory
    daily_history_updated = $dailyHistoryUpdated
    daily_history_path = $dailyHistoryPath
    followups_added_count = $followupsAdded.Count
    followups_added = @($followupsAdded)
    promotion_key = $(if ([string]::IsNullOrWhiteSpace($PromotionKey)) { $null } else { $PromotionKey })
    promotion_target_type = $(if ([string]::IsNullOrWhiteSpace($PromotionTargetType)) { $null } else { $PromotionTargetType })
    promotion_target_path = $(if ([string]::IsNullOrWhiteSpace($PromotionTargetPath)) { $null } else { $PromotionTargetPath })
    promotion_pattern_type = $(if ([string]::IsNullOrWhiteSpace($PromotionKey)) { $null } else { $PromotionPatternType })
    promotion_candidate_kind = $null
    promotion_effective_threshold = $null
    promotion_ledger_path = $null
    promotion_occurrence_count = $null
    promotion_candidate_created = $false
    promotion_candidate_path = $null
    promotion_status = "manual_evidence_review"
}

if ($Format -eq "json") {
    $payload | ConvertTo-Json -Depth 5 -Compress
    exit 0
}

foreach ($warningMessage in $payload.warnings) {
    Write-Output "WARNING: $warningMessage"
}

Write-Output ("recommendation_action={0}" -f $payload.recommendation_action)
Write-Output ("recommendation_kind={0}" -f $payload.recommendation_kind)
Write-Output ("review_created={0}" -f $payload.review_created)
if ($payload.review_path) {
    Write-Output ("review_path={0}" -f $payload.review_path)
}
Write-Output ("result_created={0}" -f $payload.result_created)
if ($payload.result_path) {
    Write-Output ("result_path={0}" -f $payload.result_path)
}
Write-Output ("daily_history_updated={0}" -f $payload.daily_history_updated)
Write-Output ("daily_history_path={0}" -f $payload.daily_history_path)
Write-Output ("followups_added_count={0}" -f $payload.followups_added_count)
foreach ($item in @($payload.followups_added)) {
    Write-Output ("followup_added={0}" -f $item)
}
if ($payload.promotion_key) {
    Write-Output ("promotion_status={0}" -f $payload.promotion_status)
    Write-Output ("promotion_key={0}" -f $payload.promotion_key)
    Write-Output ("promotion_target_type={0}" -f $payload.promotion_target_type)
    Write-Output ("promotion_target_path={0}" -f $payload.promotion_target_path)
    Write-Output ("promotion_effective_threshold={0}" -f $payload.promotion_effective_threshold)
    Write-Output ("promotion_ledger_path={0}" -f $payload.promotion_ledger_path)
    Write-Output ("promotion_occurrence_count={0}" -f $payload.promotion_occurrence_count)
    Write-Output ("promotion_candidate_created={0}" -f $payload.promotion_candidate_created)
    if ($payload.promotion_candidate_path) {
        Write-Output ("promotion_candidate_path={0}" -f $payload.promotion_candidate_path)
    }
}
