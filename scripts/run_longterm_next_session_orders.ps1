$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$scriptPath = Join-Path $projectRoot "scripts\run_longterm_next_session_orders.py"
$pythonPath = Join-Path $projectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $pythonPath)) {
    $pythonPath = "python"
}

& $pythonPath $scriptPath @args
exit $LASTEXITCODE
