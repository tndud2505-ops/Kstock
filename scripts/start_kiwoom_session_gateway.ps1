param(
    [string]$ProjectRoot = "",
    [string]$HostAddress = "127.0.0.1",
    [int]$Port = 18765,
    [int]$StartupWaitSec = 5,
    [switch]$EnableLiveOrders
)

if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    $ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path $ProjectRoot).Path
}

$gatewayUrl = "http://${HostAddress}:$Port"
$ensureScript = Join-Path $ProjectRoot "scripts\ensure_kiwoom_session_gateway.ps1"
$enableLiveFromEnv = [string]$env:KIWOM_GATEWAY_ENABLE_LIVE_ORDERS
$liveOrdersRequested = $EnableLiveOrders.IsPresent -or ($enableLiveFromEnv -in @("1", "true", "TRUE", "yes", "YES", "on", "ON"))
$maxOrderQtyText = [string]$env:KIWOM_GATEWAY_MAX_ORDER_QTY
$maxOrderValueText = [string]$env:KIWOM_GATEWAY_MAX_ORDER_VALUE
if ($liveOrdersRequested -and ([string]::IsNullOrWhiteSpace($maxOrderQtyText) -or [string]::IsNullOrWhiteSpace($maxOrderValueText))) {
    Write-Error "live order submit requires KIWOM_GATEWAY_MAX_ORDER_QTY and KIWOM_GATEWAY_MAX_ORDER_VALUE. Refusing to arm Gateway live orders without hard caps."
    exit 7
}

New-Item -ItemType Directory -Force -Path (Join-Path $ProjectRoot "tmp") | Out-Null
$lockName = "kiwoom_session_gateway_{0}_{1}.lock" -f (($HostAddress -replace "[^A-Za-z0-9_.-]", "_")), $Port
$lockPath = Join-Path $ProjectRoot ("tmp\{0}" -f $lockName)
$script:gatewayStartLock = $null

function Close-GatewayStartLock {
    if ($null -ne $script:gatewayStartLock) {
        try { $script:gatewayStartLock.Close() } catch {}
        try { $script:gatewayStartLock.Dispose() } catch {}
        $script:gatewayStartLock = $null
    }
}

function Acquire-GatewayStartLock {
    $lockDeadline = (Get-Date).AddSeconds(20)
    while ($null -eq $script:gatewayStartLock -and (Get-Date) -lt $lockDeadline) {
        try {
            $script:gatewayStartLock = [System.IO.File]::Open($lockPath, [System.IO.FileMode]::OpenOrCreate, [System.IO.FileAccess]::ReadWrite, [System.IO.FileShare]::None)
        } catch {
            Start-Sleep -Milliseconds 250
        }
    }
    if ($null -eq $script:gatewayStartLock) {
        Write-Error ("kiwoom_session_gateway start is already in progress. url={0}" -f $gatewayUrl)
        exit 6
    }
}

function Use-ExistingGatewayIfReady {
    param(
        [string]$StatusJson
    )
    if ($liveOrdersRequested) {
        try {
            $statusPayload = $StatusJson | ConvertFrom-Json
            $orderSubmitEnabled = [bool]$statusPayload.capabilities.order_submit
        } catch {
            $orderSubmitEnabled = $false
        }
        if (-not $orderSubmitEnabled) {
            Write-Error "kiwoom_session_gateway already running without live order submit enabled. Stop it only when safe, then start again with --live-orders."
            exit 4
        }
    }
    Write-Host "kiwoom_session_gateway already running at $gatewayUrl"
    exit 0
}

function Test-GatewayHealth {
    param(
        [int]$TimeoutSec = 2
    )
    $script:LastGatewayStatusJson = & $ensureScript -GatewayUrl $gatewayUrl -TimeoutSec $TimeoutSec -Json 2>$null
    $script:LastGatewayStatusCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    return ($script:LastGatewayStatusCode -eq 0)
}

function Retry-GatewayHealthCheck {
    param(
        [int]$Attempts = 4,
        [int]$TimeoutSec = 3
    )
    for ($attempt = 1; $attempt -le $Attempts; $attempt++) {
        Start-Sleep -Seconds 1
        if (Test-GatewayHealth -TimeoutSec $TimeoutSec) {
            Write-Host ("gateway listener recovered before duplicate refusal. attempt={0} url={1}" -f $attempt, $gatewayUrl)
            Use-ExistingGatewayIfReady -StatusJson $script:LastGatewayStatusJson
        }
    }
    return $false
}

if (Test-GatewayHealth -TimeoutSec 2) {
    Use-ExistingGatewayIfReady -StatusJson $script:LastGatewayStatusJson
}

Acquire-GatewayStartLock

$existingListeners = @(
    Get-NetTCPConnection -LocalAddress $HostAddress -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Where-Object { $_.OwningProcess -gt 0 }
)
if ($existingListeners.Count -gt 0) {
    $listenerPids = ($existingListeners | Select-Object -ExpandProperty OwningProcess -Unique) -join ","
    Retry-GatewayHealthCheck | Out-Null
    Write-Error ("kiwoom_session_gateway port is occupied but health check failed after retries. Refusing to start a duplicate Gateway. listener_pids={0} url={1}" -f $listenerPids, $gatewayUrl)
    exit 5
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
if ($liveOrdersRequested) {
    $arguments += "--enable-live-orders"
    $arguments += @("--max-order-qty", $maxOrderQtyText)
    $arguments += @("--max-order-value", $maxOrderValueText)
}

Close-GatewayStartLock
$process = Start-Process -FilePath $python -ArgumentList $arguments -WorkingDirectory $ProjectRoot -WindowStyle Hidden -PassThru
Start-Sleep -Seconds $StartupWaitSec

& $ensureScript -GatewayUrl $gatewayUrl -TimeoutSec 2 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Error ("gateway_start_failed pid={0} url={1}" -f $process.Id, $gatewayUrl)
    exit 3
}

Write-Host ("kiwoom_session_gateway started pid={0} url={1}" -f $process.Id, $gatewayUrl)
exit 0
