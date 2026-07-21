param(
    [string]$ProjectRoot = "",
    [switch]$Wait
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$publicWebRoot = Join-Path $ProjectRoot "public-web"
if (-not (Test-Path -LiteralPath (Join-Path $publicWebRoot "package.json"))) {
    throw "public-web package.json was not found: $publicWebRoot"
}

$command = "cd /d `"$publicWebRoot`" && npx wrangler login"
if ($Wait.IsPresent) {
    & cmd.exe /d /k $command
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    exit $exitCode
}

Start-Process `
    -FilePath "cmd.exe" `
    -ArgumentList @("/d", "/k", $command) `
    -WorkingDirectory $publicWebRoot | Out-Null

Write-Host "Cloudflare Wrangler login window opened."
