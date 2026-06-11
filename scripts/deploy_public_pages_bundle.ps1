param(
    [string]$ProjectRoot = "",
    [string]$PublicApiBase = "",
    [string]$ProjectName = "kiwom-public-web",
    [string]$Branch = "",
    [string]$ProductionBranch = "main",
    [string]$CompatibilityDate = "",
    [string]$CommitHash = "",
    [string]$CommitMessage = "",
    [string]$CloudflareApiToken = "",
    [switch]$CreateProjectIfMissing,
    [switch]$CommitDirty,
    [switch]$SkipCaching,
    [switch]$UploadSourceMaps,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

if (-not $PublicApiBase) {
    throw "PublicApiBase is required. Example: -PublicApiBase https://api.example.com"
}

$publicWebRoot = Join-Path $ProjectRoot "public-web"
$buildScript = Join-Path $ProjectRoot "scripts\build_public_pages_bundle.ps1"
$preflightScript = Join-Path $ProjectRoot "scripts\check_public_pages_preflight.ps1"
$ensureProjectScript = Join-Path $ProjectRoot "scripts\ensure_public_pages_project.ps1"
$distPath = Join-Path $publicWebRoot "dist"

if (-not (Test-Path -LiteralPath $buildScript)) {
    throw "build_public_pages_bundle.ps1 was not found: $buildScript"
}
if (-not (Test-Path -LiteralPath $preflightScript)) {
    throw "check_public_pages_preflight.ps1 was not found: $preflightScript"
}
if (-not (Test-Path -LiteralPath $ensureProjectScript)) {
    throw "ensure_public_pages_project.ps1 was not found: $ensureProjectScript"
}

& $buildScript -ProjectRoot $ProjectRoot -PublicApiBase $PublicApiBase
$buildExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($buildExitCode -ne 0) {
    throw "Public Pages bundle build failed. exit_code=$buildExitCode"
}

if (-not (Test-Path -LiteralPath $distPath)) {
    throw "public-web dist was not found after build: $distPath"
}

$deployArgs = @(
    "wrangler",
    "pages",
    "deploy",
    "dist",
    "--project-name",
    $ProjectName
)

if ($Branch) {
    $deployArgs += @("--branch", $Branch)
}
if ($CommitHash) {
    $deployArgs += @("--commit-hash", $CommitHash)
}
if ($CommitMessage) {
    $deployArgs += @("--commit-message", $CommitMessage)
}
if ($CommitDirty.IsPresent) {
    $deployArgs += @("--commit-dirty", "true")
}
if ($SkipCaching.IsPresent) {
    $deployArgs += "--skip-caching"
}
if ($UploadSourceMaps.IsPresent) {
    $deployArgs += @("--upload-source-maps", "true")
}

$tokenWasSet = $false
$previousToken = $null
if ($CloudflareApiToken) {
    $previousToken = $env:CLOUDFLARE_API_TOKEN
    $env:CLOUDFLARE_API_TOKEN = $CloudflareApiToken
    $tokenWasSet = $true
}

try {
    $commandPreview = "npx " + ($deployArgs -join " ")
    if ($DryRun.IsPresent) {
        Write-Host ("Dry run deploy command: {0}" -f $commandPreview)
        Write-Host ("Pages bundle path: {0}" -f $distPath)
        return
    }

    if ($CreateProjectIfMissing.IsPresent) {
        & $ensureProjectScript `
            -ProjectRoot $ProjectRoot `
            -ProjectName $ProjectName `
            -ProductionBranch $ProductionBranch `
            -CompatibilityDate $CompatibilityDate `
            -CloudflareApiToken $CloudflareApiToken `
            -CreateIfMissing
        $ensureExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
        if ($ensureExitCode -ne 0) {
            throw "Cloudflare project ensure failed. exit_code=$ensureExitCode"
        }
    } else {
        & $preflightScript -ProjectRoot $ProjectRoot -ProjectName $ProjectName -CloudflareApiToken $CloudflareApiToken
        $preflightExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
        if ($preflightExitCode -ne 0) {
            throw "Cloudflare preflight failed. exit_code=$preflightExitCode"
        }
    }

    Push-Location $publicWebRoot
    try {
        & npx @deployArgs
        $deployExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
        if ($deployExitCode -ne 0) {
            throw "Cloudflare Pages deploy failed. exit_code=$deployExitCode"
        }
    } finally {
        Pop-Location
    }
} finally {
    if ($tokenWasSet) {
        if ($null -eq $previousToken) {
            Remove-Item Env:CLOUDFLARE_API_TOKEN -ErrorAction SilentlyContinue
        } else {
            $env:CLOUDFLARE_API_TOKEN = $previousToken
        }
    }
}

Write-Host ("Cloudflare Pages deploy submitted for project: {0}" -f $ProjectName)
