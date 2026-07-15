param(
    [string]$ProjectRoot = "",
    [string]$HostAddress = "0.0.0.0",
    [int]$Port = 8100,
    [string]$AllowedOrigins = "",
    [string]$EnvFile = ""
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$pythonPath = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$publicApiEntry = Join-Path $ProjectRoot "public_api.py"

if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw "Workspace python was not found: $pythonPath"
}
if (-not (Test-Path -LiteralPath $publicApiEntry)) {
    throw "public_api.py was not found: $publicApiEntry"
}

if (-not $EnvFile) {
    $defaultEnvFile = Join-Path $ProjectRoot "public_api.env"
    if (Test-Path -LiteralPath $defaultEnvFile) {
        $EnvFile = $defaultEnvFile
    }
}

if ($EnvFile) {
    $resolvedEnvFile = (Resolve-Path -LiteralPath $EnvFile).Path
    Get-Content $resolvedEnvFile | ForEach-Object {
        $line = $_.Trim()
        if (-not $line -or $line.StartsWith("#")) {
            return
        }
        $parts = $line -split "=", 2
        if ($parts.Count -ne 2) {
            return
        }
        [System.Environment]::SetEnvironmentVariable($parts[0].Trim(), $parts[1].Trim(), "Process")
    }
}

$env:KIWOM_PUBLIC_API_HOST = $HostAddress
$env:KIWOM_PUBLIC_API_PORT = [string]$Port
$env:KIWOM_RESEARCH_ONLY_API = "1"
if ($AllowedOrigins) {
    $env:KIWOM_PUBLIC_API_ALLOWED_ORIGINS = $AllowedOrigins
}

Push-Location $ProjectRoot
try {
    & $pythonPath $publicApiEntry
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    exit $exitCode
} finally {
    Pop-Location
}
