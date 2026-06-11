param(
    [string]$ProjectRoot = "",
    [string]$HostAddress = "127.0.0.1",
    [int]$Port = 4174
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$publicWebRoot = Join-Path $ProjectRoot "public-web"
$distRoot = Join-Path $publicWebRoot "dist"
$stdoutLog = Join-Path $ProjectRoot "tmp\public_pages_preview_stdout.log"
$stderrLog = Join-Path $ProjectRoot "tmp\public_pages_preview_stderr.log"

if (-not (Test-Path -LiteralPath (Join-Path $publicWebRoot "package.json"))) {
    throw "public-web package.json was not found: $publicWebRoot"
}
if (-not (Test-Path -LiteralPath $distRoot)) {
    throw "public-web dist was not found: $distRoot"
}

$npmCmd = Get-Command npm.cmd -ErrorAction SilentlyContinue
if (-not $npmCmd) {
    $npmCmd = Get-Command npm -ErrorAction SilentlyContinue
}
if (-not $npmCmd) {
    throw "npm was not found. Install Node.js before previewing the Pages bundle."
}

if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    throw "Preview port $Port is already in use."
}

$command = "npm run preview -- --host $HostAddress --port $Port"
$proc = Start-Process `
    -FilePath "powershell.exe" `
    -ArgumentList @("-NoProfile", "-Command", $command) `
    -WorkingDirectory $publicWebRoot `
    -WindowStyle Hidden `
    -RedirectStandardOutput $stdoutLog `
    -RedirectStandardError $stderrLog `
    -PassThru

$previewUrl = "http://{0}:{1}" -f $HostAddress, $Port
$deadline = (Get-Date).AddSeconds(25)
while ((Get-Date) -lt $deadline) {
    try {
        $response = Invoke-WebRequest -Uri $previewUrl -UseBasicParsing -TimeoutSec 5
        if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 500) {
            [pscustomobject]@{
                PreviewUrl = $previewUrl
                ProcessId = $proc.Id
            } | ConvertTo-Json -Compress
            exit 0
        }
    } catch {
    }
    Start-Sleep -Seconds 2
}

try {
    if (-not $proc.HasExited) {
        Stop-Process -Id $proc.Id -Force -ErrorAction Stop
    }
} catch {
}

throw "Public Pages preview did not become ready on $previewUrl"
