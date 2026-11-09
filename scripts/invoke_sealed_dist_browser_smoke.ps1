param(
    [string]$ProjectRoot = "",
    [ValidateSet("ui-fast", "full")]
    [string]$BrowserProfile = "ui-fast"
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$harnessScript = Join-Path $ProjectRoot "scripts\run_kstock_site_harness.ps1"
$releaseReceiptPath = Join-Path $ProjectRoot "public-web\dist\.kstock-release-receipt.json"
$smokeReceiptPath = Join-Path $ProjectRoot "tmp\kstock_sealed_dist_smoke_receipt.json"
if (-not (Test-Path -LiteralPath $harnessScript -PathType Leaf)) {
    throw "KSTOCK site harness was not found: $harnessScript"
}
if (-not (Test-Path -LiteralPath $releaseReceiptPath -PathType Leaf)) {
    throw "Sealed release receipt was not found: $releaseReceiptPath"
}

$releaseReceipt = Get-Content -LiteralPath $releaseReceiptPath -Raw -Encoding UTF8 | ConvertFrom-Json
if ([string]$releaseReceipt.validation_profile -notin @("ui-fast", "full")) {
    throw "Sealed release validation profile is missing or unsupported."
}

$portAllocator = [System.Net.Sockets.TcpListener]::new(
    [System.Net.IPAddress]::Loopback,
    0
)
$portAllocator.Start()
$previewPort = [int]$portAllocator.LocalEndpoint.Port
$portAllocator.Stop()

$smokeOutput = $null
try {
    $smokeOutput = & $harnessScript `
        -ProjectRoot $ProjectRoot `
        -Port $previewPort `
        -UseSealedDist `
        -BrowserProfile $browserProfile `
        -NoOpenBrowser
    $smokeExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($smokeExitCode -ne 0) {
        throw "KSTOCK sealed-dist browser smoke failed. exit_code=$smokeExitCode"
    }
    if (-not (Test-Path -LiteralPath $smokeReceiptPath -PathType Leaf)) {
        throw "KSTOCK sealed-dist browser smoke receipt was not written: $smokeReceiptPath"
    }
} finally {
    $previewListener = Get-NetTCPConnection -LocalPort $previewPort -State Listen -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($previewListener) {
        Stop-Process -Id ([int]$previewListener.OwningProcess) -Force -ErrorAction SilentlyContinue
    }
}

$smokeOutput
