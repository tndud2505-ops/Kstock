param(
    [string]$ProjectRoot = "",
    [string]$HostAddress = "127.0.0.1",
    [int]$Port = 4175,
    [string]$Route = "/methodology?view=loan",
    [string]$PublicApiBase = "http://127.0.0.1:8100",
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"

function Test-KStockPreview([string]$Url) {
    try {
        $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 5
        return (
            $response.StatusCode -ge 200 -and
            $response.StatusCode -lt 500 -and
            $response.Content -like "*<title>K Stock</title>*"
        )
    } catch {
        return $false
    }
}

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

if (-not $Route.StartsWith("/")) {
    $Route = "/$Route"
}

$buildScript = Join-Path $ProjectRoot "scripts\build_public_pages_bundle.ps1"
$previewScript = Join-Path $ProjectRoot "scripts\preview_public_pages_bundle.ps1"
$openScript = Join-Path $ProjectRoot "scripts\open_kiwoom_app_window.ps1"
foreach ($requiredScript in @($buildScript, $previewScript, $openScript)) {
    if (-not (Test-Path -LiteralPath $requiredScript -PathType Leaf)) {
        throw "Required KSTOCK site harness script was not found: $requiredScript"
    }
}

# Build the same static bundle that is eligible for deployment, without deploying it.
& $buildScript `
    -ProjectRoot $ProjectRoot `
    -PublicApiBase $PublicApiBase `
    -DeploymentMode preview `
    -StaticOnly
$buildExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($buildExitCode -ne 0) {
    throw "KSTOCK pre-deploy bundle build failed. exit_code=$buildExitCode"
}

$previewUrl = "http://{0}:{1}" -f $HostAddress, $Port
$listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
$reusedPreview = $false
$previewProcessId = $null
if ($listener) {
    if (-not (Test-KStockPreview -Url $previewUrl)) {
        throw "Port $Port is already in use by a non-KSTOCK service."
    }
    $reusedPreview = $true
    $previewProcessId = [int]$listener.OwningProcess
} else {
    $previewOutput = & $previewScript -ProjectRoot $ProjectRoot -HostAddress $HostAddress -Port $Port
    $previewExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($previewExitCode -ne 0) {
        throw "KSTOCK preview failed to start. exit_code=$previewExitCode"
    }
    $previewResult = $previewOutput | Select-Object -Last 1 | ConvertFrom-Json
    $previewUrl = [string]$previewResult.PreviewUrl
    $previewProcessId = [int]$previewResult.ProcessId
}

if (-not (Test-KStockPreview -Url $previewUrl)) {
    throw "KSTOCK preview identity check failed: $previewUrl"
}

$reviewUrl = "$previewUrl$Route"
$routeResponse = Invoke-WebRequest -Uri $reviewUrl -UseBasicParsing -TimeoutSec 10
if ($routeResponse.StatusCode -ne 200) {
    throw "KSTOCK review route did not return HTTP 200: $reviewUrl"
}

$gitBranch = ""
$gitCommit = ""
$workspaceDirty = $false
try {
    $gitBranch = [string](& git -C $ProjectRoot branch --show-current 2>$null | Select-Object -First 1)
    $gitCommit = [string](& git -C $ProjectRoot rev-parse --short HEAD 2>$null | Select-Object -First 1)
    $workspaceDirty = @(& git -C $ProjectRoot status --porcelain 2>$null).Count -gt 0
} catch {
}

$state = [ordered]@{
    harness = "KSTOCK_PREDEPLOY_SITE"
    source = "public-web"
    deployed = $false
    build_source = "current_workspace"
    preview_url = $previewUrl
    review_url = $reviewUrl
    default_route = $Route
    process_id = $previewProcessId
    reused_preview = $reusedPreview
    git_branch = $gitBranch.Trim()
    git_commit = $gitCommit.Trim()
    workspace_dirty = $workspaceDirty
    built_at = (Get-Date).ToString("o")
}

$statePath = Join-Path $ProjectRoot "tmp\kstock_site_harness.json"
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $statePath) | Out-Null
$stateJson = $state | ConvertTo-Json -Depth 4
[System.IO.File]::WriteAllText($statePath, $stateJson + [Environment]::NewLine, (New-Object System.Text.UTF8Encoding($false)))

if (-not $NoBrowser) {
    & $openScript `
        -AppUrl $reviewUrl `
        -ProfileName "KStockPredeploySite" `
        -WindowName "KSTOCK pre-deploy site"
    $openExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($openExitCode -ne 0) {
        throw "KSTOCK preview browser failed to open. exit_code=$openExitCode"
    }
}

$stateJson