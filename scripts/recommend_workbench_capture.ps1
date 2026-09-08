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
# Legacy size/repetition inputs remain accepted; they do not justify paperwork.
$recommendedKind = "none"
if ($HighRisk -or $RollbackNeeded) {
    $recommendedKind = "review"
    $reasons.Add("safety or recovery evidence should leave a review trail")
}
elseif ($VerificationWorthSaving) {
    $recommendedKind = "result"
    $reasons.Add("the caller identified reusable verification evidence")
}
$action = $(if ($recommendedKind -eq "none") { "skip" } else { "auto_create" })
# Retained output fields for callers; no score thresholds or approval prompt.
$score = 0
$userPrompt = ""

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
