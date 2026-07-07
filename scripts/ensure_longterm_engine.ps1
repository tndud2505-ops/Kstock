$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$pythonExe = Join-Path $projectRoot ".venv\Scripts\python.exe"
$scriptPath = Join-Path $projectRoot "scripts\ensure_longterm_engine.py"

if (-not (Test-Path -LiteralPath $pythonExe)) {
    throw "missing python executable: $pythonExe"
}

& $pythonExe $scriptPath @args
exit $LASTEXITCODE
