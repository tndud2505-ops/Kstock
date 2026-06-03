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
    $matches = [regex]::Matches($content, '`(?<Path>(?:\.harness|\.agents/skills)[^`]*)`')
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

$requiredRelativePaths = @(
    ".harness",
    ".harness/README.md",
    ".harness/validators",
    ".harness/validators/README.md",
    ".harness/validators/build.md",
    ".harness/validators/test.md",
    ".harness/validators/smoke.md",
    ".harness/validators/doc-review.md",
    ".harness/validators/post-review-capture.md",
    ".harness/validators/triage.md",
    ".harness/results",
    ".harness/results/README.md",
    ".harness/results/TEMPLATE.md",
    ".harness/reviews",
    ".harness/reviews/README.md",
    ".harness/reviews/TEMPLATE.md",
    ".harness/skill-candidates",
    ".harness/skill-candidates/README.md",
    ".harness/skill-candidates/TEMPLATE.md",
    ".harness/routing",
    ".harness/routing/README.md",
    ".harness/routing/routing-candidates",
    ".harness/routing/routing-candidates/README.md",
    ".harness/routing/routing-candidates/TEMPLATE.md",
    ".harness/events",
    ".harness/events/README.md",
    ".harness/memory",
    ".harness/memory/README.md",
    ".agents/skills",
    ".agents/skills/README.md",
    "AI_CONTEXT.md",
    "docs/PROJECT_MAP.md",
    "docs/process/OPERATING_SYSTEM.md"
)

foreach ($relativePath in $requiredRelativePaths) {
    $resolvedPath = Join-Path $projectRootPath ($relativePath -replace "/", "\")
    if (-not (Test-Path $resolvedPath)) {
        $errors.Add("Missing required path: $relativePath")
    }
}

$docRelativePaths = @(
    "AI_CONTEXT.md",
    "docs/PROJECT_MAP.md",
    "docs/process/OPERATING_SYSTEM.md"
)

foreach ($docRelativePath in $docRelativePaths) {
    $docPath = Join-Path $projectRootPath ($docRelativePath -replace "/", "\")
    if (-not (Test-Path $docPath)) {
        continue
    }

    foreach ($reference in Get-DocPathReferences -DocumentPath $docPath) {
        $resolvedReference = Join-Path $projectRootPath ($reference -replace "/", "\")
        if (-not (Test-Path $resolvedReference)) {
            $errors.Add("$docRelativePath references a missing path: $reference")
        }
    }
}

$skillTemplatePath = Join-Path $projectRootPath ".harness\skill-candidates\TEMPLATE.md"
$routingTemplatePath = Join-Path $projectRootPath ".harness\routing\routing-candidates\TEMPLATE.md"

if (Test-Path $skillTemplatePath) {
    $skillFields = Get-TemplateFields -TemplatePath $skillTemplatePath
    $skillCandidateDir = Join-Path $projectRootPath ".harness\skill-candidates"
    if (Test-Path $skillCandidateDir) {
        foreach ($file in Get-ChildItem -LiteralPath $skillCandidateDir -File -Filter *.md) {
            if ($file.Name -in @("README.md", "TEMPLATE.md")) {
                continue
            }
            $missingFields = Test-TemplateFieldsPresent -DocumentPath $file.FullName -Fields $skillFields
            foreach ($field in $missingFields) {
                $errors.Add("$($file.Name) is missing required field: $field")
            }
        }
    }
}

if (Test-Path $routingTemplatePath) {
    $routingFields = Get-TemplateFields -TemplatePath $routingTemplatePath
    $routingCandidateDir = Join-Path $projectRootPath ".harness\routing\routing-candidates"
    if (Test-Path $routingCandidateDir) {
        foreach ($file in Get-ChildItem -LiteralPath $routingCandidateDir -File -Filter *.md) {
            if ($file.Name -in @("README.md", "TEMPLATE.md")) {
                continue
            }
            $missingFields = Test-TemplateFieldsPresent -DocumentPath $file.FullName -Fields $routingFields
            foreach ($field in $missingFields) {
                $errors.Add("$($file.Name) is missing required field: $field")
            }
        }
    }
}

$promotionLedgerPath = Join-Path $projectRootPath ".harness\memory\promotion-ledger.json"
if (Test-Path -LiteralPath $promotionLedgerPath) {
    if (-not (Test-JsonFile -Path $promotionLedgerPath)) {
        $errors.Add(".harness/memory/promotion-ledger.json is not valid JSON")
    }
}

if ($errors.Count -gt 0) {
    foreach ($errorMessage in $errors) {
        Write-Output "ERROR: $errorMessage"
    }
    exit 1
}

Write-Output "Thin harness validation passed for $projectRootPath"
