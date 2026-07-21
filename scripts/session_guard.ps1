param(
    [string]$Mode = "",
    [string]$RootUrl = "http://127.0.0.1:8000",
    [switch]$Force
)

$script:KiwomSessionGuardProjectRoot = if ($PSScriptRoot) {
    Split-Path -Parent $PSScriptRoot
} else {
    Convert-Path "."
}
$script:KiwomSessionGuardDebugDir = Join-Path $script:KiwomSessionGuardProjectRoot "cache\debug"
$script:KiwomSessionGuardEventPath = Join-Path $script:KiwomSessionGuardDebugDir "session_guard.jsonl"

function Get-KiwomObjectValue {
    param(
        $Object,
        [string]$Name,
        $Default = $null
    )
    if ($null -eq $Object) {
        return $Default
    }
    if ($Object -is [System.Collections.IDictionary]) {
        if ($Object.Contains($Name)) {
            return $Object[$Name]
        }
        return $Default
    }
    $prop = $Object.PSObject.Properties[$Name]
    if ($null -ne $prop) {
        return $prop.Value
    }
    return $Default
}

function ConvertTo-KiwomBoolean {
    param($Value)
    if ($null -eq $Value) {
        return $false
    }
    if ($Value -is [bool]) {
        return [bool]$Value
    }
    $text = ([string]$Value).Trim().ToLowerInvariant()
    return $text -in @("1", "true", "yes", "y", "on")
}

function Get-KiwomResponseData {
    param($Response)
    $data = Get-KiwomObjectValue $Response "data" $null
    if ($null -ne $data) {
        return $data
    }
    return $Response
}

function Write-KiwomSessionGuardEvent {
    param(
        [string]$Event,
        $Details = @{}
    )
    try {
        New-Item -ItemType Directory -Force -Path $script:KiwomSessionGuardDebugDir | Out-Null
        $payload = [ordered]@{
            ts = (Get-Date).ToString("o")
            source = "session_guard"
            event = $Event
            details = $Details
        }
        $line = $payload | ConvertTo-Json -Depth 12 -Compress
        Add-Content -LiteralPath $script:KiwomSessionGuardEventPath -Value $line -Encoding UTF8
    } catch {
    }
}

function Get-KiwomTradingSessionState {
    param(
        [string]$RootUrl = "http://127.0.0.1:8000",
        [int]$TimeoutSec = 5
    )

    $errors = @()
    $health = $null
    $auth = $null
    $autotrade = $null
    $gateway = $null

    try {
        $health = Invoke-RestMethod -UseBasicParsing -Uri "$RootUrl/health" -TimeoutSec $TimeoutSec
    } catch {
        $errors += ("health: {0}" -f $_.Exception.Message)
    }
    try {
        $auth = Get-KiwomResponseData (Invoke-RestMethod -UseBasicParsing -Uri "$RootUrl/api/account/auth-status" -TimeoutSec $TimeoutSec)
    } catch {
        $errors += ("auth-status: {0}" -f $_.Exception.Message)
    }
    try {
        $autotrade = Get-KiwomResponseData (Invoke-RestMethod -UseBasicParsing -Uri "$RootUrl/api/autotrade/state" -TimeoutSec $TimeoutSec)
    } catch {
        $errors += ("autotrade-state: {0}" -f $_.Exception.Message)
    }
    try {
        $gateway = Get-KiwomResponseData (Invoke-RestMethod -UseBasicParsing -Uri "$RootUrl/api/gateway/status" -TimeoutSec $TimeoutSec)
    } catch {
        $errors += ("gateway-status: {0}" -f $_.Exception.Message)
    }

    $engineState = ([string](Get-KiwomObjectValue $autotrade "engine_state" "STOPPED")).ToUpperInvariant()
    $mode = ([string](Get-KiwomObjectValue $autotrade "mode" "")).ToLowerInvariant()
    $apiHealthy = ConvertTo-KiwomBoolean (Get-KiwomObjectValue $health "ok" $false)
    $activeEngineStates = @(
        "INIT_DATA_LOADING",
        "ACCOUNT_SYNCING",
        "BUILDING_SNAPSHOT",
        "PRICE_WARMUP",
        "READY",
        "RUNNING",
        "PAUSED",
        "STOPPING"
    )
    $engineActive = $activeEngineStates -contains $engineState

    $serverMode = ([string](Get-KiwomObjectValue $auth "server_mode" "")).ToLowerInvariant()
    $authStatus = ([string](Get-KiwomObjectValue $auth "auth_status" "")).ToLowerInvariant()
    $accountConnected = ConvertTo-KiwomBoolean (Get-KiwomObjectValue $auth "connected" $false)
    $primaryConnected = ConvertTo-KiwomBoolean (Get-KiwomObjectValue $auth "primary_connected" $false)
    $primaryRequired = ConvertTo-KiwomBoolean (Get-KiwomObjectValue $auth "primary_connection_required" $false)
    $financialSnapshotReady = ConvertTo-KiwomBoolean (Get-KiwomObjectValue $auth "financial_snapshot_ready" $false)
    $resolvedAccount = [string](Get-KiwomObjectValue $auth "resolved_account_no" "")

    $buyWindowOpen = ConvertTo-KiwomBoolean (Get-KiwomObjectValue $autotrade "buy_window_open" $false)
    $liveTradingAvailable = ConvertTo-KiwomBoolean (Get-KiwomObjectValue $autotrade "live_trading_available" $false)
    $realReady = $false
    $realReadiness = Get-KiwomObjectValue $autotrade "real_readiness" $null
    if ($null -ne $realReadiness) {
        $realReady = ConvertTo-KiwomBoolean (Get-KiwomObjectValue $realReadiness "live_ready" $false)
    }
    $workingLiveOrdersCount = [int](Get-KiwomObjectValue $autotrade "working_live_orders_count" 0)
    $pendingOrdersCount = [int](Get-KiwomObjectValue $autotrade "pending_orders_count" 0)
    $liveOpenOrdersCount = [int](Get-KiwomObjectValue $autotrade "live_open_orders_count" 0)
    $livePositionsCount = [int](Get-KiwomObjectValue $autotrade "live_positions_count" 0)
    $gatewaySource = ([string](Get-KiwomObjectValue $gateway "source" "")).ToLowerInvariant()
    $gatewayConnected = ConvertTo-KiwomBoolean (Get-KiwomObjectValue $gateway "connected" $false)
    $apiOwnsKiwoomSession = -not ($gatewaySource -eq "external_session_gateway")

    $protectReasons = @()
    if ($engineActive) {
        $protectReasons += ("autotrade engine is {0}" -f $engineState)
    }
    if ($mode -eq "real" -and $buyWindowOpen) {
        $protectReasons += "real-mode buy window is open"
    }
    if ($liveTradingAvailable -or $realReady) {
        $protectReasons += "real trading readiness is available"
    }
    if ($pendingOrdersCount -gt 0) {
        $protectReasons += "pending orders exist"
    }
    if ($workingLiveOrdersCount -gt 0 -or $liveOpenOrdersCount -gt 0) {
        $protectReasons += "live working orders exist"
    }
    if ($livePositionsCount -gt 0) {
        $protectReasons += "live positions exist"
    }
    if (
        $accountConnected -and
        $serverMode -eq "real" -and
        $authStatus -notin @("disconnected", "simulation")
    ) {
        if ($apiOwnsKiwoomSession) {
            $protectReasons += "Kiwoom live account session is connected"
        }
    }
    if ($serverMode -eq "real" -and $primaryConnected) {
        if ($apiOwnsKiwoomSession) {
            $protectReasons += "primary Kiwoom order/API session is connected"
        }
    }
    if ($apiHealthy -and (@($errors | Where-Object { $_ -like "auth-status:*" -or $_ -like "autotrade-state:*" }).Count -gt 0)) {
        $protectReasons += "API is running but live session state could not be verified"
    }

    $protectReasons = @($protectReasons | Where-Object { -not [string]::IsNullOrWhiteSpace([string]$_) } | Select-Object -Unique)

    return [ordered]@{
        ok = (@($errors).Count -eq 0)
        api_healthy = $apiHealthy
        account_connected = $accountConnected
        server_mode = $serverMode
        auth_status = $authStatus
        resolved_account = $resolvedAccount
        financial_snapshot_ready = $financialSnapshotReady
        primary_connected = $primaryConnected
        primary_connection_required = $primaryRequired
        engine_state = $engineState
        engine_active = $engineActive
        mode = $mode
        buy_window_open = $buyWindowOpen
        live_trading_available = $liveTradingAvailable
        real_live_ready = $realReady
        pending_orders_count = $pendingOrdersCount
        working_live_orders_count = $workingLiveOrdersCount
        live_open_orders_count = $liveOpenOrdersCount
        live_positions_count = $livePositionsCount
        gateway_source = $gatewaySource
        gateway_connected = $gatewayConnected
        api_owns_kiwoom_session = $apiOwnsKiwoomSession
        api_strategy_restart_safe = ($gatewaySource -eq "external_session_gateway" -and $gatewayConnected)
        protected = (@($protectReasons).Count -gt 0)
        protect_reasons = $protectReasons
        errors = $errors
    }
}

function Test-KiwomSessionRestartAllowed {
    param(
        [string]$RootUrl = "http://127.0.0.1:8000",
        [string]$Reason = "api_restart",
        [string]$RestartMode = "ApiRestart",
        [switch]$Force
    )
    $state = Get-KiwomTradingSessionState -RootUrl $RootUrl
    $gatewayRestartProtected = $false
    if ($RestartMode -eq "GatewayRestart" -and [bool]$state.gateway_connected) {
        $gatewayRestartProtected = $true
    }
    $stateVerified = [bool]$state.ok
    $apiRestartProtectReasons = @($state.protect_reasons)
    $apiRestartProtected = [bool]$state.protected
    if ($RestartMode -eq "ApiRestart" -and [bool]$state.api_strategy_restart_safe) {
        $apiRestartProtectReasons = @()
        if ([bool]$state.engine_active) {
            $apiRestartProtectReasons += ("autotrade engine is {0}" -f $state.engine_state)
        }
        if ([int]$state.pending_orders_count -gt 0) {
            $apiRestartProtectReasons += "pending orders exist"
        }
        if ([int]$state.working_live_orders_count -gt 0 -or [int]$state.live_open_orders_count -gt 0) {
            $apiRestartProtectReasons += "live working orders exist"
        }
        $apiRestartProtectReasons = @($apiRestartProtectReasons | Where-Object { -not [string]::IsNullOrWhiteSpace([string]$_) } | Select-Object -Unique)
        $apiRestartProtected = (@($apiRestartProtectReasons).Count -gt 0)
    }
    $restartProtected = if ($RestartMode -eq "ApiRestart") { $apiRestartProtected } else { [bool]$state.protected }
    $allowed = [bool]$Force -or ($stateVerified -and (-not $restartProtected) -and (-not $gatewayRestartProtected))
    $decision = [ordered]@{
        allowed = $allowed
        forced = [bool]$Force
        reason = $Reason
        restart_mode = $RestartMode
        api_restart_protected = $apiRestartProtected
        api_restart_protect_reasons = $apiRestartProtectReasons
        message = if ($allowed) {
            if ($RestartMode -eq "GatewayRestart") {
                "Gateway restart is allowed."
            } else {
                "API restart is allowed."
            }
        } elseif (-not $stateVerified) {
            "Restart blocked because live session state could not be verified."
        } elseif ($gatewayRestartProtected) {
            "Gateway restart blocked to preserve the external Kiwoom session."
        } elseif ($RestartMode -eq "ApiRestart" -and [bool]$state.api_strategy_restart_safe) {
            "API restart blocked because the strategy runtime is active or live orders exist."
        } else {
            "API restart blocked to preserve the current Kiwoom session."
        }
        state = $state
    }
    Write-KiwomSessionGuardEvent -Event "restart_decision" -Details $decision
    return $decision
}

function Assert-KiwomSessionRestartAllowed {
    param(
        [string]$RootUrl = "http://127.0.0.1:8000",
        [string]$Reason = "api_restart",
        [string]$RestartMode = "ApiRestart",
        [switch]$Force
    )
    $decision = Test-KiwomSessionRestartAllowed -RootUrl $RootUrl -Reason $Reason -RestartMode $RestartMode -Force:$Force
    if (-not [bool]$decision.allowed) {
        $reasons = if ($RestartMode -eq "ApiRestart") {
            @($decision.api_restart_protect_reasons) -join "; "
        } else {
            @($decision.state.protect_reasons) -join "; "
        }
        throw ("API restart blocked to preserve the current Kiwoom session: {0}" -f $reasons)
    }
    return $decision
}

if ($MyInvocation.InvocationName -ne "." -and -not [string]::IsNullOrWhiteSpace($Mode)) {
    $normalizedMode = $Mode.Trim()
    if ($normalizedMode -notin @("ApiRestart", "GatewayRestart")) {
        Write-Error "Unsupported session guard mode: $Mode"
        exit 2
    }
    $decision = Test-KiwomSessionRestartAllowed -RootUrl $RootUrl -Reason $normalizedMode -RestartMode $normalizedMode -Force:$Force
    $decision | ConvertTo-Json -Depth 12
    exit ($(if ([bool]$decision.allowed) { 0 } else { 1 }))
}
