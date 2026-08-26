param(
    [string]$ApiUrl = "http://127.0.0.1:8000",
    [string]$GatewayUrl = $env:KIWOM_SESSION_GATEWAY_URL,
    [switch]$MockGateway,
    [switch]$AllowApiRestart,
    [string]$RestartCommand = ""
)

function Get-GatewayStatusFromApi {
    param([string]$BaseUrl)
    $url = $BaseUrl.TrimEnd("/") + "/api/gateway/status"
    return Invoke-RestMethod -Method Get -Uri $url -TimeoutSec 5
}

function Assert-SameGatewaySession {
    param($Before, $After)
    $beforeData = $Before.data
    $afterData = $After.data
    if ($null -eq $beforeData) { $beforeData = $Before }
    if ($null -eq $afterData) { $afterData = $After }
    if ([string]::IsNullOrWhiteSpace([string]$beforeData.session_id)) {
        throw "before_session_id_missing"
    }
    if ($beforeData.session_id -ne $afterData.session_id) {
        throw ("gateway_session_changed before={0} after={1}" -f $beforeData.session_id, $afterData.session_id)
    }
    if ([bool]$beforeData.connected -and -not [bool]$afterData.connected) {
        throw "gateway_disconnected_after_api_restart"
    }
    return $true
}

function Assert-TransactionalRestartState {
    param([string]$BaseUrl, $GatewayStatus)
    function Get-RequiredNonNegativeInt {
        param($Object, [string]$Name)
        $property = $Object.PSObject.Properties[$Name]
        if ($null -eq $property -or $null -eq $property.Value -or $property.Value -is [bool]) {
            throw ("api_restart_malformed_count field={0}" -f $Name)
        }
        $text = [string]$property.Value
        [int]$parsed = 0
        if (-not [int]::TryParse($text, [ref]$parsed) -or $parsed -lt 0) {
            throw ("api_restart_malformed_count field={0}" -f $Name)
        }
        return $parsed
    }
    $url = $BaseUrl.TrimEnd("/") + "/api/autotrade/control-state"
    $response = Invoke-RestMethod -Method Get -Uri $url -TimeoutSec 5
    $state = if ($null -ne $response.data) { $response.data } else { $response }
    if ([string]$state.engine_state -ne "STOPPED" -or [bool]$state.is_engine_active) {
        throw "api_restart_requires_quiesced_engine"
    }
    if (-not [bool]$state.new_buys_paused) {
        throw "api_restart_requires_new_buy_pause"
    }
    $pendingCount = Get-RequiredNonNegativeInt -Object $state -Name "pending_orders_count"
    $workingCount = Get-RequiredNonNegativeInt -Object $state -Name "working_live_orders_count"
    if ($pendingCount -gt 0 -or $workingCount -gt 0) {
        throw "api_restart_requires_reconciled_pending_orders"
    }
    $gateway = if ($null -ne $GatewayStatus.data) { $GatewayStatus.data } else { $GatewayStatus }
    if ($gateway.durable_buy_brake_engaged -ne $true) {
        throw "api_restart_requires_durable_buy_brake"
    }
    $authUrl = $BaseUrl.TrimEnd("/") + "/api/account/auth-status"
    $authResponse = Invoke-RestMethod -Method Get -Uri $authUrl -TimeoutSec 5
    $auth = if ($null -ne $authResponse.data) { $authResponse.data } else { $authResponse }
    if ($auth.connected -ne $true -or [string]$auth.server_mode -ne "real" -or
        [string]$auth.auth_status -ne "ready" -or
        [string]::IsNullOrWhiteSpace([string]$auth.resolved_account_no)) {
        throw "api_restart_requires_ready_real_account"
    }
    return $true
}

if ($MockGateway) {
    $before = @{
        data = @{
            session_id = "mock-gateway-session"
            connected = $true
            financial_snapshot_ready = $true
        }
    }
    $after = @{
        data = @{
            session_id = "mock-gateway-session"
            connected = $true
            financial_snapshot_ready = $true
        }
    }
    Assert-SameGatewaySession -Before $before -After $after | Out-Null
    [ordered]@{
        ok = $true
        mode = "MockGateway"
        session_id = "mock-gateway-session"
        login_or_connect_actions = 0
        result = "api_restart_preserves_gateway_session"
    } | ConvertTo-Json -Depth 4
    exit 0
}

if (-not $AllowApiRestart) {
    Write-Error "real restart verification requires explicit -AllowApiRestart and a quiesced transactional handoff"
    exit 2
}

if ([string]::IsNullOrWhiteSpace($RestartCommand)) {
    Write-Error "RestartCommand is required when -AllowApiRestart is used"
    exit 3
}

$beforeStatus = Get-GatewayStatusFromApi -BaseUrl $ApiUrl
try {
    Assert-TransactionalRestartState -BaseUrl $ApiUrl -GatewayStatus $beforeStatus | Out-Null
} catch {
    Write-Error $_.Exception.Message
    exit 4
}

Invoke-Expression $RestartCommand
if ($LASTEXITCODE -ne 0) {
    Write-Error ("api_restart_command_failed exit_code={0}" -f $LASTEXITCODE)
    exit 4
}

Start-Sleep -Seconds 3
$afterStatus = Get-GatewayStatusFromApi -BaseUrl $ApiUrl

try {
    Assert-SameGatewaySession -Before $beforeStatus -After $afterStatus | Out-Null
    Assert-TransactionalRestartState -BaseUrl $ApiUrl -GatewayStatus $afterStatus | Out-Null
} catch {
    Write-Error $_.Exception.Message
    exit 5
}

[ordered]@{
    ok = $true
    mode = "real"
    before_session_id = $beforeStatus.data.session_id
    after_session_id = $afterStatus.data.session_id
    result = "api_restart_preserves_gateway_session"
} | ConvertTo-Json -Depth 4
exit 0
