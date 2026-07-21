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

function Get-TemplateFields {
    param([string]$TemplatePath)

    if (-not (Test-Path -LiteralPath $TemplatePath)) {
        throw "Missing template: $TemplatePath"
    }

    $fields = New-Object System.Collections.Generic.List[string]
    foreach ($line in Get-Content -LiteralPath $TemplatePath -Encoding utf8) {
        if ($line -match '^- (?<Field>[^:]+):') {
            $fields.Add($Matches.Field.Trim())
        }
    }
    return $fields
}

function New-SkillCandidateContent {
    param(
        [string]$TemplatePath,
        [string]$Heading,
        [hashtable]$FieldMap
    )

    $lines = New-Object System.Collections.Generic.List[string]
    $lines.Add("# $Heading")
    $lines.Add("")
    foreach ($field in Get-TemplateFields -TemplatePath $TemplatePath) {
        $value = ""
        if ($FieldMap.ContainsKey($field)) {
            $value = $FieldMap[$field]
        }
        $lines.Add(("- {0}: {1}" -f $field, $value))
    }
    return ($lines -join [Environment]::NewLine) + [Environment]::NewLine
}

function ConvertTo-NativeMap {
    param([object]$Value)

    if ($null -eq $Value) {
        return $null
    }

    if ($Value -is [System.Collections.IDictionary]) {
        $map = [ordered]@{}
        foreach ($key in $Value.Keys) {
            $map[$key] = ConvertTo-NativeMap -Value $Value[$key]
        }
        return $map
    }

    if (($Value -isnot [string]) -and ($Value -is [System.Collections.IEnumerable])) {
        $items = @()
        foreach ($item in $Value) {
            $items += ,(ConvertTo-NativeMap -Value $item)
        }
        return @($items)
    }

    if ($Value.PSObject -and $Value.PSObject.Properties.Count -gt 0) {
        $map = [ordered]@{}
        foreach ($property in $Value.PSObject.Properties) {
            $map[$property.Name] = ConvertTo-NativeMap -Value $property.Value
        }
        return $map
    }

    return $Value
}

function Test-MapContainsKey {
    param(
        [object]$Map,
        [string]$Key
    )

    if ($null -eq $Map) {
        return $false
    }
    if ($Map -is [System.Collections.IDictionary]) {
        return $Map.Contains($Key)
    }
    if ($Map.PSObject) {
        return $null -ne $Map.PSObject.Properties[$Key]
    }
    return $false
}

$projectRootPath = [System.IO.Path]::GetFullPath($ProjectRoot)
$artifactSlug = Convert-ToArtifactSlug -Value $Slug
$ChangeSummary = Expand-StructuredList -Items $ChangeSummary
$Validation = Expand-StructuredList -Items $Validation
$RemainingRisk = Expand-StructuredList -Items $RemainingRisk
$FollowUp = Expand-StructuredList -Items $FollowUp
$RelatedFiles = Expand-StructuredList -Items $RelatedFiles
$MissingTests = Expand-StructuredList -Items $MissingTests
$PromotionReason = Expand-StructuredList -Items $PromotionReason
$reviewPath = Join-Path $projectRootPath (".workbench\reviews\{0}-{1}-review.md" -f $Date, $artifactSlug)
$resultPath = Join-Path $projectRootPath (".workbench\results\{0}-{1}.md" -f $Date, $artifactSlug)
$dailyHistoryPath = Join-Path $projectRootPath ("docs\daily_history\{0}.md" -f $Date)
$agentStatePath = Join-Path $projectRootPath "docs\strategy_memory\agent_state.json"
$promotionLedgerPath = Join-Path $projectRootPath ".workbench\memory\promotion-ledger.json"
$recommenderScript = Join-Path $projectRootPath "scripts\recommend_workbench_capture.ps1"
if (-not (Test-Path -LiteralPath $recommenderScript)) {
    $recommenderScript = Join-Path $PSScriptRoot "recommend_workbench_capture.ps1"
}
if (-not (Test-Path -LiteralPath $recommenderScript)) {
    throw "recommend_workbench_capture.ps1 was not found."
}
if (-not [string]::IsNullOrWhiteSpace($PromotionKey)) {
    if ([string]::IsNullOrWhiteSpace($PromotionTargetType)) {
        throw "PromotionTargetType is required when PromotionKey is provided."
    }
    if ([string]::IsNullOrWhiteSpace($PromotionTargetPath)) {
        throw "PromotionTargetPath is required when PromotionKey is provided."
    }
}

$effectivePromotionThreshold = 0
$promotionCandidateKind = $null
if (-not [string]::IsNullOrWhiteSpace($PromotionKey)) {
    switch ($PromotionPatternType) {
        "forbidden-pattern" {
            $promotionCandidateKind = "ban-harness-candidate"
        }
        default {
            $promotionCandidateKind = "skill-candidate"
        }
    }

    if ($PromotionThreshold -gt 0) {
        $effectivePromotionThreshold = $PromotionThreshold
    }
    elseif ($PromotionPatternType -in @("blocked-pattern", "forbidden-pattern")) {
        $effectivePromotionThreshold = 3
    }
    elseif ($PromotionTargetType -in @("global-skill", "agents-rule")) {
        $effectivePromotionThreshold = 2
    }
    else {
        $effectivePromotionThreshold = 3
    }
}

$verificationWorthSaving = $Validation.Count -gt 0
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
if ($verificationWorthSaving) {
    $recommendArgs += "-VerificationWorthSaving"
}

$recommendation = (& powershell.exe -NoProfile -ExecutionPolicy Bypass @recommendArgs) | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) {
    throw "Failed to evaluate recommend_workbench_capture.ps1."
}

$shouldCreateReview = $SaveReview -or (
    ([string]$recommendation.action -eq "auto_create") -and
    ([string]$recommendation.recommended_kind -eq "review")
)
$shouldCreateResult = $SaveResult -or (
    ([string]$recommendation.action -eq "auto_create") -and
    (
        ([string]$recommendation.recommended_kind -eq "result") -or
        (@($recommendation.secondary_kinds) -contains "result")
    )
)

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
        $(if ($verificationWorthSaving) { "- the validation evidence is useful for later regression checks" } else { "- no saved-result justification recorded" }),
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

$promotionOccurrenceCount = 0
$promotionCandidateCreated = $false
$promotionCandidatePath = $null
if (-not [string]::IsNullOrWhiteSpace($PromotionKey)) {
    Ensure-ParentDirectory -Path $promotionLedgerPath
    $promotionLedger = @{}
    if (Test-Path -LiteralPath $promotionLedgerPath) {
        $rawLedger = Get-Content -LiteralPath $promotionLedgerPath -Raw -Encoding utf8
        if (-not [string]::IsNullOrWhiteSpace($rawLedger)) {
            $ledgerObject = ConvertTo-NativeMap -Value ($rawLedger | ConvertFrom-Json)
            if ($null -ne $ledgerObject) {
                $promotionLedger = $ledgerObject
            }
        }
    }

    if (-not (Test-MapContainsKey -Map $promotionLedger -Key $PromotionKey)) {
        $promotionLedger[$PromotionKey] = [ordered]@{
            occurrence_count = 0
            target_type = $PromotionTargetType
            target_path = $PromotionTargetPath
            pattern_type = $PromotionPatternType
            candidate_kind = $promotionCandidateKind
            effective_threshold = $effectivePromotionThreshold
            reason = ""
            evidence_titles = @()
            evidence_dates = @()
            candidate_path = $null
            promotion_trigger_met = $false
        }
    }

    $entry = ConvertTo-NativeMap -Value $promotionLedger[$PromotionKey]
    if ($null -eq $entry) {
        $entry = [ordered]@{}
    }
    if (-not (Test-MapContainsKey -Map $entry -Key "evidence_titles")) {
        $entry["evidence_titles"] = @()
    }
    if (-not (Test-MapContainsKey -Map $entry -Key "evidence_dates")) {
        $entry["evidence_dates"] = @()
    }

    $entry["target_type"] = $PromotionTargetType
    $entry["target_path"] = $PromotionTargetPath
    $entry["pattern_type"] = $PromotionPatternType
    $entry["candidate_kind"] = $promotionCandidateKind
    $entry["effective_threshold"] = $effectivePromotionThreshold
    if ($PromotionReason.Count -gt 0) {
        $entry["reason"] = ($PromotionReason -join "; ")
    }
    $entry["occurrence_count"] = [int]$entry["occurrence_count"] + 1
    $promotionOccurrenceCount = [int]$entry["occurrence_count"]

    $titleHistory = @()
    foreach ($item in @($entry["evidence_titles"])) {
        $titleHistory += [string]$item
    }
    if ($titleHistory -notcontains $Title) {
        $titleHistory += $Title
    }
    $entry["evidence_titles"] = @($titleHistory)

    $dateHistory = @()
    foreach ($item in @($entry["evidence_dates"])) {
        $dateHistory += [string]$item
    }
    if ($dateHistory -notcontains $Date) {
        $dateHistory += $Date
    }
    $entry["evidence_dates"] = @($dateHistory)

    if ($promotionOccurrenceCount -ge $effectivePromotionThreshold) {
        $entry["promotion_trigger_met"] = $true

        $candidateSlug = Convert-ToArtifactSlug -Value $PromotionKey
        switch ($promotionCandidateKind) {
            "ban-harness-candidate" {
                $promotionCandidatePath = Join-Path $projectRootPath (".workbench\ban-harness-candidates\{0}.md" -f $candidateSlug)
                $templatePath = Join-Path $projectRootPath ".workbench\ban-harness-candidates\TEMPLATE.md"
                $fieldMap = @{
                    "Status" = "candidate"
                    "Created" = $Date
                    "Reason" = $(if ($PromotionReason.Count -gt 0) { $PromotionReason -join "; " } else { "Repeated forbidden pattern captured through post-review artifacts." })
                    "Name" = $candidateSlug
                    "Forbidden pattern" = ('Repeated forbidden pattern key {0}' -f $PromotionKey)
                    "Trigger condition" = ("The same forbidden pattern is recorded three or more times across reviews or daily capture notes.")
                    "Non-trigger condition" = "One-off operator reminders or isolated mistakes that did not repeat."
                    "Guardrail procedure" = "Create or tighten a validator, explicit block path, or operator-facing hard-stop so the forbidden path fails loudly by default."
                    "Required checks" = "Review evidence, affected code paths, and the validator or guardrail target that should block the pattern."
                    "Expected failure message" = "The forbidden path should surface an explicit block reason instead of silently proceeding."
                    "Evidence" = ("Captured reviews: {0}" -f ((@($entry["evidence_titles"])) -join "; "))
                    "Promotion recommendation" = "auto-propose"
                    "Promotion trigger met" = "yes"
                    "Proposed target" = ("{0}: {1}" -f $PromotionTargetType, $PromotionTargetPath)
                    "Promotion status" = "not promoted"
                }
            }
            default {
                $promotionCandidatePath = Join-Path $projectRootPath (".workbench\skill-candidates\{0}.md" -f $candidateSlug)
                $templatePath = Join-Path $projectRootPath ".workbench\skill-candidates\TEMPLATE.md"
                $fieldMap = @{
                    "Status" = "candidate"
                    "Created" = $Date
                    "Reason" = $(if ($PromotionReason.Count -gt 0) { $PromotionReason -join "; " } else { "Repeated feedback captured through post-review artifacts." })
                    "Name" = $candidateSlug
                    "Trigger condition" = ('Repeated review feedback with key {0} reached the {1}-occurrence promotion threshold.' -f $PromotionKey, $effectivePromotionThreshold)
                    "Non-trigger condition" = "One-off wording edits or isolated presentation tweaks that do not repeat across reviews."
                    "Procedure" = $(if ($PromotionPatternType -eq "blocked-pattern") {
                        "Review the repeated blocker, write the unblock rule into the intended durable layer, and make the next agent start from that rule by default."
                    } else {
                        "Review the repeated feedback, update the intended promotion layer, and verify the next communication artifact follows the promoted rule by default."
                    })
                    "Required inputs" = "Captured review summaries, validation evidence, and promotion target classification."
                    "Expected outputs" = $(if ($PromotionPatternType -eq "blocked-pattern") {
                        "A reusable unblock rule promoted into the correct layer and fewer repeated stuck states."
                    } else {
                        "A reusable rule promoted into the correct layer and fewer repeated operator-facing feedback loops."
                    })
                    "Validator" = "Post-review capture evidence plus rendered artifact checks."
                    "Evidence" = ("Captured reviews: {0}" -f ((@($entry["evidence_titles"])) -join "; "))
                    "Promotion recommendation" = "auto-propose"
                    "Promotion trigger met" = "yes"
                    "Proposed target" = ("{0}: {1}" -f $PromotionTargetType, $PromotionTargetPath)
                    "Promotion status" = "not promoted"
                }
            }
        }
        if (-not (Test-Path -LiteralPath $promotionCandidatePath)) {
            $candidateContent = New-SkillCandidateContent -TemplatePath $templatePath -Heading $candidateSlug -FieldMap $fieldMap
            Set-Content -LiteralPath $promotionCandidatePath -Value $candidateContent -Encoding utf8
            $promotionCandidateCreated = $true
        }
        $entry["candidate_path"] = $promotionCandidatePath
    }
    else {
        $entry["promotion_trigger_met"] = $false
    }

    $promotionLedger[$PromotionKey] = $entry
    $promotionLedger | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $promotionLedgerPath -Encoding utf8

    if ($dailyHistoryUpdated) {
        $promotionLines = New-Object System.Collections.Generic.List[string]
        $promotionLines.Add(('- Promotion feedback key `{0}` occurrence count: {1}' -f $PromotionKey, $promotionOccurrenceCount))
        $promotionLines.Add(('- Promotion threshold used: {0}' -f $effectivePromotionThreshold))
        $promotionLines.Add(('- Promotion pattern type: `{0}`' -f $PromotionPatternType))
        $promotionLines.Add(('- Promotion candidate kind: `{0}`' -f $promotionCandidateKind))
        $promotionLines.Add(('- Promotion target classification: `{0}` -> `{1}`' -f $PromotionTargetType, $PromotionTargetPath))
        if ($promotionCandidateCreated -and $promotionCandidatePath) {
            $promotionLines.Add(('- Auto-created promotion candidate at `{0}`.' -f (Get-RelativeDisplayPath -RootPath $projectRootPath -TargetPath $promotionCandidatePath)))
        }
        Add-Content -LiteralPath $dailyHistoryPath -Value (($promotionLines -join [Environment]::NewLine) + [Environment]::NewLine) -Encoding utf8
    }
}

$payload = [ordered]@{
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
    promotion_candidate_kind = $promotionCandidateKind
    promotion_effective_threshold = $(if ([string]::IsNullOrWhiteSpace($PromotionKey)) { $null } else { $effectivePromotionThreshold })
    promotion_ledger_path = $(if ([string]::IsNullOrWhiteSpace($PromotionKey)) { $null } else { $promotionLedgerPath })
    promotion_occurrence_count = $promotionOccurrenceCount
    promotion_candidate_created = $promotionCandidateCreated
    promotion_candidate_path = $promotionCandidatePath
}

if ($Format -eq "json") {
    $payload | ConvertTo-Json -Depth 5 -Compress
    exit 0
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
