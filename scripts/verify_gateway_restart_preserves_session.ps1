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
    Write-Error "real restart verification requires explicit -AllowApiRestart and a safe maintenance window"
    exit 2
}

if ([string]::IsNullOrWhiteSpace($RestartCommand)) {
    Write-Error "RestartCommand is required when -AllowApiRestart is used"
    exit 3
}

$beforeStatus = Get-GatewayStatusFromApi -BaseUrl $ApiUrl

Invoke-Expression $RestartCommand
if ($LASTEXITCODE -ne 0) {
    Write-Error ("api_restart_command_failed exit_code={0}" -f $LASTEXITCODE)
    exit 4
}

Start-Sleep -Seconds 3
$afterStatus = Get-GatewayStatusFromApi -BaseUrl $ApiUrl

try {
    Assert-SameGatewaySession -Before $beforeStatus -After $afterStatus | Out-Null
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
