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
    foreach ($token in @("../pages/public-safe/ScanPage", "../pages/public-safe/LongTermPage", "../pages/public-safe/StockDetailPage", "../pages/operator/AutoTradePage")) {
        if ($app -notlike "*$token*") {
            Add-Failure "operator app must import split route module $token"
        }
    }
}

$sideNavPath = Join-Path $operatorWeb "src\components\layout\SideNav.tsx"
if (Test-Path -LiteralPath $sideNavPath -PathType Leaf) {
    $sideNav = Get-Content -LiteralPath $sideNavPath -Raw -Encoding UTF8
    foreach ($token in @('to: "/scanner"', 'to: "/longterm"', 'to: "/autotrade"', 'tone: "public"', 'tone: "operator"')) {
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
