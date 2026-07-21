[CmdletBinding()]
param(
    [string]$ProjectRoot = "",
    [int]$ChangedFiles = 0,
    [switch]$HighRisk,
    [switch]$RollbackNeeded,
    [switch]$VerificationWorthSaving,
    [switch]$RepeatedWorkflow,
    [switch]$RepeatedFailurePattern,
    [switch]$CreateDraft,
    [string]$Slug = "",
    [string]$Date = (Get-Date -Format "yyyy-MM-dd"),
    [string]$Title,
    [ValidateSet("text", "json")]
    [string]$Format = "text"
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    $ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
}

function Get-RecommendationPath {
    param(
        [string]$Kind,
        [string]$ArtifactSlug,
        [string]$ArtifactDate,
        [string]$RootPath
    )

    switch ($Kind) {
        "result" {
            return Join-Path $RootPath (".workbench\results\{0}-{1}.md" -f $ArtifactDate, $ArtifactSlug)
        }
        "review" {
            return Join-Path $RootPath (".workbench\reviews\{0}-{1}-review.md" -f $ArtifactDate, $ArtifactSlug)
        }
        "skill-candidate" {
            return Join-Path $RootPath (".workbench\skill-candidates\{0}.md" -f $ArtifactSlug)
        }
        "routing-candidate" {
            return Join-Path $RootPath (".workbench\routing\routing-candidates\{0}.md" -f $ArtifactSlug)
        }
        default {
            return $null
        }
    }
}

$projectRootPath = [System.IO.Path]::GetFullPath($ProjectRoot)
$reasons = New-Object System.Collections.Generic.List[string]
$secondaryKinds = New-Object System.Collections.Generic.List[string]
$score = 0

if ($ChangedFiles -ge 5) {
    $score += 4
    $reasons.Add(("changed_files={0} is broad enough to justify a saved review" -f $ChangedFiles))
}
elseif ($ChangedFiles -ge 3) {
    $score += 2
    $reasons.Add(("changed_files={0} is large enough to consider a saved review" -f $ChangedFiles))
}

if ($HighRisk) {
    $score += 4
    $reasons.Add("high-risk change should leave a review trail")
}

if ($RollbackNeeded) {
    $score += 2
    $reasons.Add("rollback path matters for this change")
}

if ($VerificationWorthSaving) {
    $score += 2
    $reasons.Add("verification evidence looks worth saving")
}

if ($RepeatedWorkflow) {
    $score += 4
    $reasons.Add("workflow repeated enough to consider a reusable skill candidate")
}

if ($RepeatedFailurePattern) {
    $score += 4
    $reasons.Add("failure pattern repeated enough to consider a routing candidate")
}

$recommendedKind = "none"
if ($RepeatedFailurePattern) {
    $recommendedKind = "routing-candidate"
}
elseif ($RepeatedWorkflow) {
    $recommendedKind = "skill-candidate"
}
elseif ($HighRisk -or $RollbackNeeded -or $ChangedFiles -ge 3) {
    $recommendedKind = "review"
}
elseif ($VerificationWorthSaving) {
    $recommendedKind = "result"
}

if ($recommendedKind -eq "review" -and $VerificationWorthSaving) {
    $secondaryKinds.Add("result")
}

$action = "skip"
if ($recommendedKind -ne "none") {
    if ($score -ge 4) {
        $action = "auto_create"
    }
    elseif ($score -ge 2) {
        $action = "ask_user"
    }
}

$userPrompt = ""
switch ($recommendedKind) {
    "review" {
        $userPrompt = "This change looks worth a `.workbench/reviews/` note. Create it?"
    }
    "result" {
        $userPrompt = "This verification looks worth saving in `.workbench/results/`. Create it?"
    }
    "skill-candidate" {
        $userPrompt = "This workflow looks reusable. Capture it as a `.workbench/skill-candidates/` draft?"
    }
    "routing-candidate" {
        $userPrompt = "This repeated failure pattern looks reusable. Capture it as a `.workbench/routing/routing-candidates/` draft?"
    }
}

$createdPath = $null
if ($CreateDraft -and $action -eq "auto_create" -and $recommendedKind -ne "none") {
    if ([string]::IsNullOrWhiteSpace($Slug)) {
        throw "Slug is required when -CreateDraft is used for an auto-created workbench artifact."
    }

    $helperScript = Join-Path $projectRootPath "scripts\new_workbench_artifact.ps1"
    if (-not (Test-Path -LiteralPath $helperScript)) {
        $helperScript = Join-Path $PSScriptRoot "new_workbench_artifact.ps1"
    }
    if (-not (Test-Path -LiteralPath $helperScript)) {
        throw "new_workbench_artifact.ps1 was not found."
    }

    $helperArgs = @(
        "-File", $helperScript,
        "-ProjectRoot", $projectRootPath,
        "-Kind", $recommendedKind,
        "-Slug", $Slug,
        "-Date", $Date
    )
    if (-not [string]::IsNullOrWhiteSpace($Title)) {
        $helperArgs += @("-Title", $Title)
    }

    $null = & powershell.exe -NoProfile -ExecutionPolicy Bypass @helperArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to create workbench artifact with new_workbench_artifact.ps1."
    }

    $createdPath = Get-RecommendationPath -Kind $recommendedKind -ArtifactSlug $Slug -ArtifactDate $Date -RootPath $projectRootPath
}

$payload = [ordered]@{
    action = $action
    recommended_kind = $recommendedKind
    secondary_kinds = @($secondaryKinds)
    score = $score
    reasons = @($reasons)
    user_prompt = $userPrompt
    created_path = $createdPath
}

if ($Format -eq "json") {
    $payload | ConvertTo-Json -Depth 4 -Compress
    exit 0
}

Write-Output ("action={0}" -f $payload.action)
Write-Output ("recommended_kind={0}" -f $payload.recommended_kind)
Write-Output ("score={0}" -f $payload.score)
if ($payload.secondary_kinds.Count -gt 0) {
    Write-Output ("secondary_kinds={0}" -f ($payload.secondary_kinds -join ","))
}
if ($payload.reasons.Count -gt 0) {
    foreach ($reason in $payload.reasons) {
        Write-Output ("reason={0}" -f $reason)
    }
}
if (-not [string]::IsNullOrWhiteSpace($payload.user_prompt)) {
    Write-Output ("user_prompt={0}" -f $payload.user_prompt)
}
if ($payload.created_path) {
    Write-Output ("created_path={0}" -f $payload.created_path)
}
