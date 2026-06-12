param(
    [string]$ProjectRoot = "",
    [string]$ApiBase = "http://127.0.0.1:8100",
    [switch]$SkipApiEnsure
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$publicDataRoot = Join-Path $ProjectRoot "public-web\public\data"
$ensurePublicApiScript = Join-Path $ProjectRoot "scripts\ensure_public_api_server.ps1"

if (-not (Test-Path -LiteralPath $ensurePublicApiScript)) {
    throw "ensure_public_api_server.ps1 was not found: $ensurePublicApiScript"
}

function Save-JsonEndpoint([string]$Path, [string]$OutputName) {
    $url = $ApiBase.TrimEnd("/") + $Path
    $response = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 30
    if ([int]$response.StatusCode -lt 200 -or [int]$response.StatusCode -ge 300) {
        throw ("Static snapshot export failed for {0}. status={1}" -f $Path, [int]$response.StatusCode)
    }

    $payload = $response.Content | ConvertFrom-Json
    $data = if ($payload.PSObject.Properties.Name -contains "data") { $payload.data } else { $payload }
    $outputPath = Join-Path $publicDataRoot $OutputName
    $data | ConvertTo-Json -Depth 80 -Compress | Set-Content -LiteralPath $outputPath -Encoding UTF8
    return [ordered]@{
        path = $Path
        output = $outputPath
        bytes = (Get-Item -LiteralPath $outputPath).Length
    }
}

New-Item -ItemType Directory -Force -Path $publicDataRoot | Out-Null

$apiUri = [Uri]$ApiBase
$isLocalApi = $apiUri.Host -in @("127.0.0.1", "localhost", "::1")
if (-not $SkipApiEnsure.IsPresent -and $isLocalApi) {
    $hostAddress = $apiUri.Host
    $port = if ($apiUri.Port -gt 0) { $apiUri.Port } else { 80 }
    & $ensurePublicApiScript -ProjectRoot $ProjectRoot -HostAddress $hostAddress -Port $port
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($exitCode -ne 0) {
        throw "Public API ensure failed. exit_code=$exitCode"
    }
}

$exports = @()
$exports += Save-JsonEndpoint -Path "/api/scan/snapshot" -OutputName "scan-snapshot.json"
$exports += Save-JsonEndpoint -Path "/api/longterm/summary" -OutputName "longterm-summary.json"
$exports += Save-JsonEndpoint -Path "/api/longterm/taxonomy" -OutputName "longterm-taxonomy.json"
$exports += Save-JsonEndpoint -Path "/api/longterm/theme-map" -OutputName "longterm-theme-map.json"
$exports += Save-JsonEndpoint -Path "/api/longterm/evidence" -OutputName "longterm-evidence.json"

$manifest = [ordered]@{
    generated_at = (Get-Date).ToString("o")
    api_base = $ApiBase
    exports = $exports
}
$manifestPath = Join-Path $publicDataRoot "manifest.json"
$manifest | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath $manifestPath -Encoding UTF8

$manifest | ConvertTo-Json -Depth 20
