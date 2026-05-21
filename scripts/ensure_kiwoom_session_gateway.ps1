param(
    [string]$GatewayUrl = $env:KIWOM_SESSION_GATEWAY_URL,
    [int]$TimeoutSec = 2,
    [switch]$Json
)

if ([string]::IsNullOrWhiteSpace($GatewayUrl)) {
    $GatewayUrl = "http://127.0.0.1:18765"
}

$statusUrl = $GatewayUrl.TrimEnd("/") + "/status"

try {
    $response = Invoke-RestMethod -Method Get -Uri $statusUrl -TimeoutSec $TimeoutSec
} catch {
    $payload = [ordered]@{
        ok = $false
        status = "gateway_unavailable"
        gateway_url = $GatewayUrl
        error = $_.Exception.Message
    }
    if ($Json) {
        $payload | ConvertTo-Json -Depth 6
    } else {
        Write-Error ("gateway_unavailable: {0}" -f $_.Exception.Message)
    }
    exit 2
}

if (-not $response.ok) {
    $payload = [ordered]@{
        ok = $false
        status = "gateway_not_ready"
        gateway_url = $GatewayUrl
        response = $response
    }
    if ($Json) {
        $payload | ConvertTo-Json -Depth 8
    } else {
        Write-Error "gateway_not_ready"
    }
    exit 3
}

if ($Json) {
    $response | ConvertTo-Json -Depth 8
} else {
    Write-Host ("gateway_ready session_id={0} connected={1} source={2}" -f $response.session_id, $response.connected, $response.source)
}
exit 0
