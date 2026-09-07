param(
    [switch]$Json
)

$ErrorActionPreference = "Stop"

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..\..\..")
$operatorWeb = Join-Path $repoRoot "KIWOMWEB"
$failures = New-Object System.Collections.Generic.List[string]
$warnings = New-Object System.Collections.Generic.List[string]

function Add-Failure([string]$Message) {
    $script:failures.Add($Message) | Out-Null
}

function Test-RequiredFile([string]$RelativePath) {
    $path = Join-Path $repoRoot $RelativePath
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        Add-Failure "missing required file: $RelativePath"
    }
}

foreach ($file in @(
    ".workbench\sites\kiwom-local-web\reviews\README.md",
    ".workbench\sites\kiwom-local-web\results\README.md",
    "KIWOMWEB\src\app\App.tsx",
    "KIWOMWEB\src\pages\operator\AutoTradePage.tsx",
    "KIWOMWEB\src\pages\operator\LongTermEnginePanel.tsx",
    "KIWOMWEB\src\api\accountApi.ts",
    "KIWOMWEB\src\api\autotradeApi.ts",
    "KIWOMWEB\src\api\gatewayApi.ts",
    "KIWOMWEB\src\api\longtermApi.ts"
)) {
    Test-RequiredFile $file
}

$publicSafePath = Join-Path $operatorWeb "src\pages\public-safe"
if (Test-Path -LiteralPath $publicSafePath) {
    Add-Failure "operator web must not retain the local public-safe page tree"
}

$appPath = Join-Path $operatorWeb "src\app\App.tsx"
if (Test-Path -LiteralPath $appPath -PathType Leaf) {
    $app = Get-Content -LiteralPath $appPath -Raw -Encoding UTF8
    foreach ($token in @(
        "../pages/operator/AutoTradePage",
        'path="/autotrade"',
        '<Navigate to="/autotrade" replace />',
        'className="operator-shell"'
    )) {
        if ($app -notlike "*$token*") {
            Add-Failure "operator app must retain the autotrade-only token $token"
        }
    }
    foreach ($removedRoute in @(
        'path="/scanner"',
        'path="/anomaly"',
        'path="/simulation"',
        'path="/rs"',
        'path="/stocks/:code"',
        'path="/longterm"'
    )) {
        if ($app -like "*$removedRoute*") {
            Add-Failure "operator app must not retain public route $removedRoute"
        }
    }
}

$manifestPath = Join-Path $operatorWeb "public\manifest.webmanifest"
if (Test-Path -LiteralPath $manifestPath -PathType Leaf) {
    $manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8
    if ($manifest -notlike '*"start_url": "/autotrade"*') {
        Add-Failure 'operator app manifest must start at /autotrade'
    }
    foreach ($removedDescription in @("스캔", "종목 분석")) {
        if ($manifest -like "*$removedDescription*") {
            Add-Failure "operator app manifest must not advertise removed public GUI: $removedDescription"
        }
    }
}

$autotradePath = Join-Path $operatorWeb "src\pages\operator\AutoTradePage.tsx"
if (Test-Path -LiteralPath $autotradePath -PathType Leaf) {
    $autotrade = Get-Content -LiteralPath $autotradePath -Raw -Encoding UTF8
    foreach ($token in @(
        'className="hero-stats autotrade-hero-stats"',
        'autotrade-shared-status-strip',
        'import { ScannerResultsTable } from "@shared/components/ScannerResultsTable";',
        'import { WorkspaceSection } from "@shared/components/WorkspaceSection";',
        '<LongTermEnginePanel'
    )) {
        if ($autotrade -notlike "*$token*") {
            Add-Failure "operator autotrade page must retain engine console token $token"
        }
    }
    foreach ($removedToken in @("useNavigate", "openDetail(", "openLongTermIndustry(")) {
        if ($autotrade -like "*$removedToken*") {
            Add-Failure "operator autotrade page must not link to removed local page via $removedToken"
        }
    }
}

$result = [ordered]@{
    ok = ($failures.Count -eq 0)
    failures = @($failures)
    warnings = @($warnings)
    checked_at = (Get-Date).ToString("s")
    scope = "kiwom-local-web"
}

if ($Json) {
    $result | ConvertTo-Json -Depth 5
} else {
    if ($failures.Count -eq 0) {
        Write-Host "kiwom-local-web validator passed"
    } else {
        Write-Host "kiwom-local-web validator failed"
        $failures | ForEach-Object { Write-Host "FAIL: $_" }
    }
}

if ($failures.Count -gt 0) {
    exit 1
}
