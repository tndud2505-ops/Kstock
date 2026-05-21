param(
    [string]$ProjectRoot = "",
    [string]$HostAddress = "127.0.0.1",
    [int]$Port = 18765,
    [int]$StartupWaitSec = 5
)

if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    $ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path $ProjectRoot).Path
}

$gatewayUrl = "http://${HostAddress}:$Port"
$ensureScript = Join-Path $ProjectRoot "scripts\ensure_kiwoom_session_gateway.ps1"

$null = & $ensureScript -GatewayUrl $gatewayUrl -TimeoutSec 1 -Json 2>$null
if ($LASTEXITCODE -eq 0) {
    Write-Host "kiwoom_session_gateway already running at $gatewayUrl"
    exit 0
}

$python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    $python = "python"
}

$gatewayScript = Join-Path $ProjectRoot "platform\api\kiwoom_session_gateway.py"
if (-not (Test-Path -LiteralPath $gatewayScript)) {
    Write-Error "gateway_script_missing: $gatewayScript"
    exit 2
}

$arguments = @(
    $gatewayScript,
    "--host",
    $HostAddress,
    "--port",
    [string]$Port
)

$process = Start-Process -FilePath $python -ArgumentList $arguments -WorkingDirectory $ProjectRoot -WindowStyle Hidden -PassThru
Start-Sleep -Seconds $StartupWaitSec

& $ensureScript -GatewayUrl $gatewayUrl -TimeoutSec 2 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Error ("gateway_start_failed pid={0} url={1}" -f $process.Id, $gatewayUrl)
    exit 3
}

Write-Host ("kiwoom_session_gateway started pid={0} url={1}" -f $process.Id, $gatewayUrl)
exit 0
