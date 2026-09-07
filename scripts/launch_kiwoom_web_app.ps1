param(
    [string]$ProjectRoot = "",
    [string]$AppUrl = "http://127.0.0.1:8000/autotrade",
    [string]$GatewayUrl = $env:KIWOM_SESSION_GATEWAY_URL,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}
$envImportScript = Join-Path $ProjectRoot "scripts\import_key_value_env.ps1"
if (Test-Path -LiteralPath $envImportScript) {
    . $envImportScript
    Import-KeyValueEnvFile -Path (Join-Path $ProjectRoot "kiwoom.runtime.env") -Quiet | Out-Null
}
if (-not $PSBoundParameters.ContainsKey("GatewayUrl") -and -not [string]::IsNullOrWhiteSpace([string]$env:KIWOM_SESSION_GATEWAY_URL)) {
    $GatewayUrl = [string]$env:KIWOM_SESSION_GATEWAY_URL
}
if ([string]::IsNullOrWhiteSpace($GatewayUrl)) {
    $GatewayUrl = "http://127.0.0.1:18765"
}
$GatewayUrl = $GatewayUrl.TrimEnd("/")

$startGatewayScript = Join-Path $ProjectRoot "scripts\start_kiwoom_session_gateway.ps1"
if (-not (Test-Path -LiteralPath $startGatewayScript)) {
    Write-Error ("start_kiwoom_session_gateway.ps1 was not found: {0}" -f $startGatewayScript)
    exit 1
}

$ensureScript = Join-Path $ProjectRoot "scripts\ensure_api_server.ps1"
if (-not (Test-Path -LiteralPath $ensureScript)) {
    Write-Error ("ensure_api_server.ps1 was not found: {0}" -f $ensureScript)
    exit 1
}

$operatorWebRoot = Join-Path $ProjectRoot "KIWOMWEB"
$operatorIndex = Join-Path $operatorWebRoot "dist\index.html"
$npmCommand = Get-Command npm.cmd -ErrorAction SilentlyContinue
if (-not $npmCommand) {
    Write-Error "npm.cmd was not found. Run the repository bootstrap, then try again."
    exit 1
}
Write-Host "Building the current local trading-engine console."
Push-Location $operatorWebRoot
try {
    & $npmCommand.Source run build
    if ($LASTEXITCODE -ne 0) {
        Write-Error ("KIWOMWEB build failed. npm exit_code={0}" -f $LASTEXITCODE)
        exit $LASTEXITCODE
    }
} finally {
    Pop-Location
}
if (-not (Test-Path -LiteralPath $operatorIndex -PathType Leaf)) {
    Write-Error ("KIWOMWEB build completed without the expected output: {0}" -f $operatorIndex)
    exit 1
}

try {
    $gatewayUri = [Uri]$GatewayUrl
} catch {
    Write-Error ("GatewayUrl must be an absolute URL: {0}" -f $GatewayUrl)
    exit 1
}
$gatewayHost = $gatewayUri.Host
$gatewayPort = $gatewayUri.Port
if ($gatewayPort -le 0) {
    $gatewayPort = 18765
}

& $startGatewayScript -ProjectRoot $ProjectRoot -HostAddress $gatewayHost -Port $gatewayPort
if ($LASTEXITCODE -ne 0) {
    Write-Error ("Kiwoom session Gateway is not ready. start_kiwoom_session_gateway.ps1 exit_code={0}" -f $LASTEXITCODE)
    exit $LASTEXITCODE
}

& $ensureScript -ProjectRoot $ProjectRoot -GatewayUrl $GatewayUrl -RequireExternalGateway
if ($LASTEXITCODE -ne 0) {
    Write-Error ("API server is not ready. ensure_api_server.ps1 exit_code={0}" -f $LASTEXITCODE)
    exit $LASTEXITCODE
}

if ($NoBrowser) {
    Write-Host ("Gateway and API server are ready; browser launch skipped. gateway={0}" -f $GatewayUrl)
    exit 0
}

$chromeCandidates = @(
    (Join-Path ${env:ProgramFiles} "Google\Chrome\Application\chrome.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "Google\Chrome\Application\chrome.exe"),
    (Join-Path ${env:LocalAppData} "Google\Chrome\Application\chrome.exe")
)

$chrome = $chromeCandidates | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
if (-not $chrome) {
    Write-Error ("Chrome executable was not found. Install Google Chrome or open {0} manually after the server starts." -f $AppUrl)
    exit 1
}

$profileDir = Join-Path ${env:LocalAppData} "KiwoomWebAppProfile"
$arguments = @(
    "--app=$AppUrl",
    "--user-data-dir=$profileDir",
    "--disable-session-crashed-bubble",
    "--disable-features=Translate"
)

Write-Host ("Opening KIWOM web app: {0}" -f $AppUrl)
Start-Process -FilePath $chrome -ArgumentList $arguments | Out-Null
exit 0
