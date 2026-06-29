[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("result", "review", "skill-candidate", "routing-candidate", "ban-harness-candidate")]
    [string]$Kind,
    [Parameter(Mandatory = $true)]
    [string]$Slug,
    [string]$ProjectRoot = "",
    [string]$Date = (Get-Date -Format "yyyy-MM-dd"),
    [string]$Title,
    [switch]$Force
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

function Get-TemplateFields {
    param([string]$TemplatePath)

    if (-not (Test-Path $TemplatePath)) {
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

function Convert-SlugToTitle {
    param([string]$Value)

    $words = ($Value -split "-") | Where-Object { $_ }
    if (-not $words) {
        return $Value
    }
    return (($words | ForEach-Object {
        if ($_.Length -eq 1) {
            $_.ToUpperInvariant()
        }
        else {
            $_.Substring(0, 1).ToUpperInvariant() + $_.Substring(1)
        }
    }) -join " ")
}

function New-DefaultFieldMap {
    param(
        [string]$ArtifactKind,
        [string]$ArtifactSlug,
        [string]$ArtifactDate
    )

    if ($ArtifactKind -eq "skill-candidate") {
        return @{
            "Status" = "candidate"
            "Created" = $ArtifactDate
            "Reason" = ""
            "Name" = $ArtifactSlug
            "Trigger condition" = ""
            "Non-trigger condition" = ""
            "Procedure" = ""
            "Required inputs" = ""
            "Expected outputs" = ""
            "Validator" = ""
            "Evidence" = ""
            "Promotion recommendation" = "none"
            "Promotion trigger met" = "no"
            "Proposed target" = ""
            "Promotion status" = "not promoted"
        }
    }

    if ($ArtifactKind -eq "ban-harness-candidate") {
        return @{
            "Status" = "candidate"
            "Created" = $ArtifactDate
            "Reason" = ""
            "Name" = $ArtifactSlug
            "Forbidden pattern" = ""
            "Trigger condition" = ""
            "Non-trigger condition" = ""
            "Guardrail procedure" = ""
            "Required checks" = ""
            "Expected failure message" = ""
            "Evidence" = ""
            "Promotion recommendation" = "none"
            "Promotion trigger met" = "no"
            "Proposed target" = ""
            "Promotion status" = "not promoted"
        }
    }

    return @{
        "Status" = "candidate"
        "Created" = $ArtifactDate
        "Reason" = ""
        "Target skill" = ""
        "Trigger keywords" = ""
        "Trigger contexts" = ""
        "Non-trigger contexts" = ""
        "Evidence" = ""
        "Expected behavior" = ""
        "Validation method" = ""
        "Promotion recommendation" = "none"
        "Promotion trigger met" = "no"
        "Proposed target" = ""
        "Approval status" = "not approved"
    }
}

function New-CandidateContent {
    param(
        [string]$TemplatePath,
        [string]$Heading,
        [hashtable]$DefaultMap
    )

    $lines = New-Object System.Collections.Generic.List[string]
    $lines.Add("# $Heading")
    $lines.Add("")
    foreach ($field in Get-TemplateFields -TemplatePath $TemplatePath) {
        $value = ""
        if ($DefaultMap.ContainsKey($field)) {
            $value = $DefaultMap[$field]
        }
        $lines.Add(("- {0}: {1}" -f $field, $value))
    }
    return ($lines -join [Environment]::NewLine) + [Environment]::NewLine
}

function New-ResultContent {
    param(
        [string]$TemplatePath,
        [string]$ArtifactDate,
        [string]$TaskTitle
    )

    $content = Get-Content -LiteralPath $TemplatePath -Raw -Encoding utf8
    $content = [regex]::Replace($content, '(?m)^- Date:\s*$', "- Date: $ArtifactDate")
    $content = [regex]::Replace($content, '(?m)^- Task:\s*$', "- Task: $TaskTitle")
    return $content
}

$projectRootPath = [System.IO.Path]::GetFullPath($ProjectRoot)
$artifactSlug = Convert-ToArtifactSlug -Value $Slug
$taskTitle = if ($Title) { $Title } else { Convert-SlugToTitle -Value $artifactSlug }

switch ($Kind) {
    "result" {
        $targetRelativePath = ".workbench/results/$Date-$artifactSlug.md"
        $templateRelativePath = ".workbench/results/TEMPLATE.md"
    }
    "review" {
        $targetRelativePath = ".workbench/reviews/$Date-$artifactSlug-review.md"
        $templateRelativePath = ".workbench/reviews/TEMPLATE.md"
    }
    "skill-candidate" {
        $targetRelativePath = ".workbench/skill-candidates/$artifactSlug.md"
        $templateRelativePath = ".workbench/skill-candidates/TEMPLATE.md"
    }
    "ban-harness-candidate" {
        $targetRelativePath = ".workbench/ban-harness-candidates/$artifactSlug.md"
        $templateRelativePath = ".workbench/ban-harness-candidates/TEMPLATE.md"
    }
    "routing-candidate" {
        $targetRelativePath = ".workbench/routing/routing-candidates/$artifactSlug.md"
        $templateRelativePath = ".workbench/routing/routing-candidates/TEMPLATE.md"
    }
}

$targetPath = Join-Path $projectRootPath ($targetRelativePath -replace "/", "\")
$templatePath = Join-Path $projectRootPath ($templateRelativePath -replace "/", "\")

if ((Test-Path $targetPath) -and (-not $Force)) {
    throw "Target already exists: $targetPath"
}

$parentDir = Split-Path -Parent $targetPath
if (-not (Test-Path $parentDir)) {
    New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
}

switch ($Kind) {
    "result" {
        $content = New-ResultContent -TemplatePath $templatePath -ArtifactDate $Date -TaskTitle $taskTitle
    }
    "review" {
        $content = Get-Content -LiteralPath $templatePath -Raw -Encoding utf8
    }
    "skill-candidate" {
        $defaults = New-DefaultFieldMap -ArtifactKind $Kind -ArtifactSlug $artifactSlug -ArtifactDate $Date
        $content = New-CandidateContent -TemplatePath $templatePath -Heading $artifactSlug -DefaultMap $defaults
    }
    "ban-harness-candidate" {
        $defaults = New-DefaultFieldMap -ArtifactKind $Kind -ArtifactSlug $artifactSlug -ArtifactDate $Date
        $content = New-CandidateContent -TemplatePath $templatePath -Heading $artifactSlug -DefaultMap $defaults
    }
    "routing-candidate" {
        $defaults = New-DefaultFieldMap -ArtifactKind $Kind -ArtifactSlug $artifactSlug -ArtifactDate $Date
        $content = New-CandidateContent -TemplatePath $templatePath -Heading $artifactSlug -DefaultMap $defaults
    }
}

Set-Content -LiteralPath $targetPath -Value $content -Encoding utf8
Write-Output "Created workbench artifact: $targetPath"
