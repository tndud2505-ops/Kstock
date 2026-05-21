param(
    [string]$ProjectRoot = "",
    [string]$AppUrl = "http://127.0.0.1:8000",
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$ensureScript = Join-Path $ProjectRoot "scripts\ensure_api_server.ps1"
if (-not (Test-Path -LiteralPath $ensureScript)) {
    Write-Error ("ensure_api_server.ps1 was not found: {0}" -f $ensureScript)
    exit 1
}

& $ensureScript
if ($LASTEXITCODE -ne 0) {
    Write-Error ("API server is not ready. ensure_api_server.ps1 exit_code={0}" -f $LASTEXITCODE)
    exit $LASTEXITCODE
}

if ($NoBrowser) {
    Write-Host "API server is ready; browser launch skipped."
    exit 0
}

$chromeCandidates = @(
    (Join-Path ${env:ProgramFiles} "Google\Chrome\Application\chrome.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "Google\Chrome\Application\chrome.exe"),
    (Join-Path ${env:LocalAppData} "Google\Chrome\Application\chrome.exe")
)

$chrome = $chromeCandidates | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
if (-not $chrome) {
    Write-Error "Chrome executable was not found. Install Google Chrome or open http://127.0.0.1:8000 manually after the server starts."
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
