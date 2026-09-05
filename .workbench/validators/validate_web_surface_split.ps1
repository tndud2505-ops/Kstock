param(
    [switch]$Json
)

$ErrorActionPreference = "Stop"

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$failures = New-Object System.Collections.Generic.List[string]
$warnings = New-Object System.Collections.Generic.List[string]

function Add-Failure([string]$Message) {
    $script:failures.Add($Message) | Out-Null
}

function Invoke-Validator([string]$RelativePath) {
    $path = Join-Path $repoRoot $RelativePath
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        Add-Failure "missing validator: $RelativePath"
        return
    }
    try {
        & powershell -NoProfile -ExecutionPolicy Bypass -File $path | Out-Null
        if ($LASTEXITCODE -ne 0) {
            Add-Failure "validator failed with exit code ${LASTEXITCODE}: $RelativePath"
        }
    } catch {
        Add-Failure "validator failed: $RelativePath"
    }
}

Invoke-Validator ".workbench\sites\kiwom-public-web\validators\validate_public_web_service.ps1"
Invoke-Validator ".workbench\sites\kiwom-local-web\validators\validate_local_web_service.ps1"

foreach ($relativePath in @(
    ".workbench\sites\kiwom-public-web\reviews\README.md",
    ".workbench\sites\kiwom-public-web\results\README.md",
    ".workbench\sites\kiwom-local-web\reviews\README.md",
    ".workbench\sites\kiwom-local-web\results\README.md"
)) {
    $path = Join-Path $repoRoot $relativePath
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        Add-Failure "missing site workbench file: $relativePath"
    }
}

$uiShared = Join-Path $repoRoot "ui-shared"
if (Test-Path -LiteralPath $uiShared -PathType Container) {
    $forbiddenTokens = @(
        "accountApi",
        "autotradeApi",
        "gateway",
        "/api/account",
        "/api/autotrade",
        "/api/order",
        "/api/risk"
    )
    Get-ChildItem -LiteralPath $uiShared -Recurse -Include *.ts,*.tsx |
        Where-Object { -not $_.PSIsContainer } |
        ForEach-Object {
        $content = Get-Content -LiteralPath $_.FullName -Raw -Encoding UTF8
        foreach ($token in $forbiddenTokens) {
            if ($content -like "*$token*") {
                $relative = Resolve-Path -LiteralPath $_.FullName -Relative
                Add-Failure "ui-shared must stay read-only safe. forbidden token '$token' found in $relative"
            }
        }
    }
}

$result = [ordered]@{
    ok = ($failures.Count -eq 0)
    failures = @($failures)
    warnings = @($warnings)
    checked_at = (Get-Date).ToString("s")
    scope = "web-surface-split"
}

if ($Json) {
    $result | ConvertTo-Json -Depth 5
} else {
    if ($failures.Count -eq 0) {
        Write-Host "web surface split validator passed"
    } else {
        Write-Host "web surface split validator failed"
        $failures | ForEach-Object { Write-Host "FAIL: $_" }
    }
}

if ($failures.Count -gt 0) {
    exit 1
}
