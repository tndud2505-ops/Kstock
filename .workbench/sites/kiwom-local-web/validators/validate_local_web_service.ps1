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

function Add-Warning([string]$Message) {
    $script:warnings.Add($Message) | Out-Null
}

function Test-RequiredFile([string]$RelativePath) {
    $path = Join-Path $repoRoot $RelativePath
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        Add-Failure "missing required file: $RelativePath"
    }
}

$requiredFiles = @(
    ".workbench\sites\kiwom-local-web\reviews\README.md",
    ".workbench\sites\kiwom-local-web\results\README.md",
    "KIWOMWEB\src\app\App.tsx",
    "KIWOMWEB\src\app\AppLayout.tsx",
    "KIWOMWEB\src\pages\public-safe\ScanPage.tsx",
    "KIWOMWEB\src\pages\public-safe\AnomalyPage.tsx",
    "KIWOMWEB\src\pages\public-safe\SimulationPage.tsx",
    "KIWOMWEB\src\pages\public-safe\RsLeaderboardPage.tsx",
    "KIWOMWEB\src\pages\public-safe\LongTermPage.tsx",
    "KIWOMWEB\src\pages\public-safe\StockDetailPage.tsx",
    "KIWOMWEB\src\pages\operator\AutoTradePage.tsx",
    "KIWOMWEB\src\components\layout\SideNav.tsx"
)

foreach ($file in $requiredFiles) {
    Test-RequiredFile $file
}

$appPath = Join-Path $operatorWeb "src\app\App.tsx"
if (Test-Path -LiteralPath $appPath -PathType Leaf) {
    $app = Get-Content -LiteralPath $appPath -Raw -Encoding UTF8
    foreach ($token in @(
        "../pages/public-safe/ScanPage",
        "../pages/public-safe/AnomalyPage",
        "../pages/public-safe/SimulationPage",
        "../pages/public-safe/RsLeaderboardPage",
        "../pages/public-safe/LongTermPage",
        "../pages/public-safe/StockDetailPage",
        "../pages/operator/AutoTradePage",
        'path="/scanner"',
        'path="/anomaly"',
        'path="/simulation"',
        'path="/rs"',
        'path="/stocks/:code"',
        'path="/longterm"',
        'path="/longterm/:industry"',
        'path="/autotrade"'
    )) {
        if ($app -notlike "*$token*") {
            Add-Failure "operator app must import split route module $token"
        }
    }
}

$layoutPath = Join-Path $operatorWeb "src\app\AppLayout.tsx"
if (Test-Path -LiteralPath $layoutPath -PathType Leaf) {
    $layout = Get-Content -LiteralPath $layoutPath -Raw -Encoding UTF8
    foreach ($token in @(
        "workspace-route-band",
        "isOperatorOnlyRoute",
        'location.pathname.startsWith("/autotrade")',
        'location.pathname.startsWith("/simulation")'
    )) {
        if ($layout -notlike "*$token*") {
            Add-Failure "operator layout must retain shared UI-language token $token"
        }
    }
}

$autotradePath = Join-Path $operatorWeb "src\pages\operator\AutoTradePage.tsx"
if (Test-Path -LiteralPath $autotradePath -PathType Leaf) {
    $autotrade = Get-Content -LiteralPath $autotradePath -Raw -Encoding UTF8
    foreach ($token in @(
        'className="hero-stats autotrade-hero-stats"',
        'autotrade-hero-stat is-',
        'className="scan-headline-summary autotrade-headline-summary"',
        'import { WorkspaceSection } from "@shared/components/WorkspaceSection";',
        '<WorkspaceSection'
    )) {
        if ($autotrade -notlike "*$token*") {
            Add-Failure "operator autotrade page must retain shared local presentation token $token"
        }
    }
    if ($autotrade -like "*ui-shared*") {
        Add-Failure "operator autotrade page must not move execution UI into ui-shared"
    }
    foreach ($token in @(
        'autotrade-shell-actions',
        'autotrade-command-band-grid',
        'autotrade-command-band',
        'autotrade-command-utility-strip',
        'autotrade-engine-command-zone',
        'autotrade-engine-band-grid',
        'autotrade-engine-block',
        'autotrade-engine-block-head',
        'autotrade-engine-block-copy',
        'autotrade-engine-subband-head',
        'autotrade-engine-note-stack',
        'autotrade-engine-inline-note',
        'autotrade-engine-block-meta',
        'autotrade-engine-block-status',
        'autotrade-detail-summary',
        'autotrade-inline-scan-note',
        'autotrade-note-separator'
    )) {
        if ($autotrade -like "*$token*") {
            Add-Failure "operator autotrade page must drop retired autotrade chrome $token"
        }
    }
}

$sideNavPath = Join-Path $operatorWeb "src\components\layout\SideNav.tsx"
if (Test-Path -LiteralPath $sideNavPath -PathType Leaf) {
    $sideNav = Get-Content -LiteralPath $sideNavPath -Raw -Encoding UTF8
    foreach ($token in @(
        'to: "/scanner"',
        'to: "/anomaly"',
        'to: "/simulation"',
        'to: "/rs"',
        'to: "/longterm"',
        'to: "/autotrade"',
        'public-side-rail',
        'brand-mark',
        'tone: "public"',
        'tone: "operator"'
    )) {
        if ($sideNav -notlike "*$token*") {
            Add-Failure "operator SideNav must retain route boundary token $token"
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
    if ($warnings.Count -gt 0) {
        $warnings | ForEach-Object { Write-Host "WARN: $_" }
    }
}

if ($failures.Count -gt 0) {
    exit 1
}
