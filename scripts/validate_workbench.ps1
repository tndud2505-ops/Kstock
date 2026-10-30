[CmdletBinding()]
param(
    [string]$ProjectRoot = ""
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    $ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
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

function Test-TemplateFieldsPresent {
    param(
        [string]$DocumentPath,
        [System.Collections.Generic.List[string]]$Fields
    )

    $missing = New-Object System.Collections.Generic.List[string]
    $content = Get-Content -LiteralPath $DocumentPath -Raw -Encoding utf8
    foreach ($field in $Fields) {
        $pattern = "(?m)^- " + [regex]::Escape($field) + ":\s*"
        if ($content -notmatch $pattern) {
            $missing.Add($field)
        }
    }
    return $missing
}

function Get-DocPathReferences {
    param([string]$DocumentPath)

    $content = Get-Content -LiteralPath $DocumentPath -Raw -Encoding utf8
    $matches = [regex]::Matches($content, '`(?<Path>(?:\.workbench|\.agents/skills)[^`]*)`')
    $paths = New-Object System.Collections.Generic.List[string]
    foreach ($match in $matches) {
        $paths.Add($match.Groups["Path"].Value)
    }
    return $paths
}

function Test-JsonFile {
    param([string]$Path)

    try {
        $null = Get-Content -LiteralPath $Path -Raw -Encoding utf8 | ConvertFrom-Json
        return $true
    }
    catch {
        return $false
    }
}

$projectRootPath = [System.IO.Path]::GetFullPath($ProjectRoot)
$errors = New-Object System.Collections.Generic.List[string]
$warnings = New-Object System.Collections.Generic.List[string]

# Missing core entrypoints can indicate a wrong checkout. Support notes are advisory.
$requiredRelativePaths = @("AI_CONTEXT.md", "docs/project-map.md", "docs/process/operating-system.md")
foreach ($relativePath in $requiredRelativePaths) {
    if (-not (Test-Path -LiteralPath (Join-Path $projectRootPath $relativePath))) {
        $errors.Add("Missing required path: $relativePath")
    }
}

$optionalRelativePaths = @(
    ".workbench",
    ".workbench/README.md",
    ".workbench/validators",
    ".workbench/validators/README.md",
    ".workbench/validators/build.md",
    ".workbench/validators/test.md",
    ".workbench/validators/smoke.md",
    ".workbench/validators/doc-review.md",
    ".workbench/validators/post-review-capture.md",
    ".workbench/validators/triage.md",
    ".workbench/results",
    ".workbench/results/README.md",
    ".workbench/results/TEMPLATE.md",
    ".workbench/reviews",
    ".workbench/reviews/README.md",
    ".workbench/reviews/TEMPLATE.md",
    ".workbench/skill-candidates",
    ".workbench/skill-candidates/README.md",
    ".workbench/skill-candidates/TEMPLATE.md",
    ".workbench/ban-harness-candidates",
    ".workbench/ban-harness-candidates/README.md",
    ".workbench/ban-harness-candidates/TEMPLATE.md",
    ".workbench/routing",
    ".workbench/routing/README.md",
    ".workbench/routing/routing-candidates",
    ".workbench/routing/routing-candidates/README.md",
    ".workbench/routing/routing-candidates/TEMPLATE.md",
    ".workbench/events",
    ".workbench/events/README.md",
    ".workbench/memory",
    ".workbench/memory/README.md",
    ".agents/skills",
    ".agents/skills/README.md"
)

foreach ($relativePath in $optionalRelativePaths) {
    $resolvedPath = Join-Path $projectRootPath ($relativePath -replace "/", "\")
    if (-not (Test-Path $resolvedPath)) {
        $warnings.Add("Missing optional path: $relativePath")
    }
}

$docRelativePaths = @(
    "AI_CONTEXT.md",
    "docs/project-map.md",
    "docs/process/operating-system.md"
)

foreach ($docRelativePath in $docRelativePaths) {
    $docPath = Join-Path $projectRootPath ($docRelativePath -replace "/", "\")
    if (-not (Test-Path $docPath)) {
        continue
    }

    foreach ($reference in Get-DocPathReferences -DocumentPath $docPath) {
        $resolvedReference = Join-Path $projectRootPath ($reference -replace "/", "\")
        if (-not (Test-Path $resolvedReference)) {
            $warnings.Add("$docRelativePath references a missing support path: $reference")
        }
    }
}

$skillTemplatePath = Join-Path $projectRootPath ".workbench\skill-candidates\TEMPLATE.md"
$banHarnessTemplatePath = Join-Path $projectRootPath ".workbench\ban-harness-candidates\TEMPLATE.md"
$routingTemplatePath = Join-Path $projectRootPath ".workbench\routing\routing-candidates\TEMPLATE.md"

if (Test-Path $skillTemplatePath) {
    $skillFields = Get-TemplateFields -TemplatePath $skillTemplatePath
    $skillCandidateDir = Join-Path $projectRootPath ".workbench\skill-candidates"
    if (Test-Path $skillCandidateDir) {
        foreach ($file in Get-ChildItem -LiteralPath $skillCandidateDir -File -Filter *.md) {
            if ($file.Name -in @("README.md", "TEMPLATE.md")) {
                continue
            }
            $missingFields = Test-TemplateFieldsPresent -DocumentPath $file.FullName -Fields $skillFields
            foreach ($field in $missingFields) {
                $warnings.Add("$($file.Name) is missing suggested field: $field")
            }
        }
    }
}

if (Test-Path $routingTemplatePath) {
    $routingFields = Get-TemplateFields -TemplatePath $routingTemplatePath
    $routingCandidateDir = Join-Path $projectRootPath ".workbench\routing\routing-candidates"
    if (Test-Path $routingCandidateDir) {
        foreach ($file in Get-ChildItem -LiteralPath $routingCandidateDir -File -Filter *.md) {
            if ($file.Name -in @("README.md", "TEMPLATE.md")) {
                continue
            }
            $missingFields = Test-TemplateFieldsPresent -DocumentPath $file.FullName -Fields $routingFields
            foreach ($field in $missingFields) {
                $warnings.Add("$($file.Name) is missing suggested field: $field")
            }
        }
    }
}

if (Test-Path $banHarnessTemplatePath) {
    $banHarnessFields = Get-TemplateFields -TemplatePath $banHarnessTemplatePath
    $banHarnessDir = Join-Path $projectRootPath ".workbench\ban-harness-candidates"
    if (Test-Path $banHarnessDir) {
        foreach ($file in Get-ChildItem -LiteralPath $banHarnessDir -File -Filter *.md) {
            if ($file.Name -in @("README.md", "TEMPLATE.md")) {
                continue
            }
            $missingFields = Test-TemplateFieldsPresent -DocumentPath $file.FullName -Fields $banHarnessFields
            foreach ($field in $missingFields) {
                $warnings.Add("$($file.Name) is missing suggested field: $field")
            }
        }
    }
}

$promotionLedgerPath = Join-Path $projectRootPath ".workbench\memory\promotion-ledger.json"
if (Test-Path -LiteralPath $promotionLedgerPath) {
    if (-not (Test-JsonFile -Path $promotionLedgerPath)) {
        $errors.Add(".workbench/memory/promotion-ledger.json is not valid JSON")
    }
}

foreach ($warningMessage in $warnings) {
    Write-Output "WARNING: $warningMessage"
}

if ($errors.Count -gt 0) {
    foreach ($errorMessage in $errors) {
        Write-Output "ERROR: $errorMessage"
    }
    exit 1
}

Write-Output "Workbench validation passed for $projectRootPath"
