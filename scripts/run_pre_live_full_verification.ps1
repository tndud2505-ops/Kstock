$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$pythonExe = Join-Path $projectRoot ".venv\Scripts\python.exe"
$scriptPath = Join-Path $projectRoot "scripts\run_pre_live_full_verification.py"

if (-not (Test-Path -LiteralPath $pythonExe)) {
    throw "missing python executable: $pythonExe"
}

& $pythonExe $scriptPath @args
exit $LASTEXITCODE
