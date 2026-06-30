param(
    [string]$RootUrl = "http://127.0.0.1:8000",
    [datetime]$Until = [datetime]"2026-06-04T09:16:00",
    [int]$IntervalSec = 120
)

$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$logPath = Join-Path $projectRoot ("tmp\autotrade_live_sync_keepalive_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
New-Item -ItemType Directory -Force -Path (Split-Path $logPath) | Out-Null

function Write-Log($message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8
}

function Get-ResponseData($response) {
    if ($null -eq $response) {
        return $null
    }
    $dataProp = $response.PSObject.Properties["data"]
    if ($null -ne $dataProp -and $null -ne $dataProp.Value) {
        return $dataProp.Value
    }
    return $response
}

function Get-OptionalValue($object, [string]$name) {
    if ($null -eq $object) {
        return $null
    }
    $prop = $object.PSObject.Properties[$name]
    if ($null -eq $prop) {
        return $null
    }
    return $prop.Value
}

function Test-FreshLiveSync($root) {
    $stateResponse = Invoke-RestMethod `
        -UseBasicParsing `
        -Uri "$root/api/autotrade/state" `
        -TimeoutSec 30
    $state = Get-ResponseData $stateResponse
    $lastSyncAt = [string](Get-OptionalValue $state "last_live_sync_at")
    $lastSyncStatus = [string](Get-OptionalValue $state "last_live_sync_status")
    if ([string]::IsNullOrWhiteSpace($lastSyncAt)) {
        return $false
    }
    try {
        $syncAt = [datetimeoffset]::Parse($lastSyncAt)
    } catch {
        return $false
    }
    if ($lastSyncStatus -eq "ERROR") {
        return $false
    }
    $ageSec = [Math]::Abs(((Get-Date) - $syncAt.LocalDateTime).TotalSeconds)
    return ($ageSec -le 240)
}

function Invoke-LiveAccountSync($root) {
    $response = Invoke-RestMethod `
        -UseBasicParsing `
        -Method Post `
        -Uri "$root/api/gateway/account-snapshot/refresh" `
        -TimeoutSec 90
    $payload = Get-ResponseData $response
    $liveSyncResult = Get-OptionalValue $payload "live_sync_result"
    if ($null -eq $liveSyncResult) {
        $refreshResult = Get-OptionalValue $payload "refresh_result"
        $authStatus = [string](Get-OptionalValue $refreshResult "auth_status")
        if (-not [string]::IsNullOrWhiteSpace($authStatus) -and $authStatus -ne "ready") {
            throw ("gateway account refresh is not ready: auth_status={0}" -f $authStatus)
        }
        return "gateway_refresh_only"
    }

    $ok = [bool](Get-OptionalValue $liveSyncResult "ok")
    $reason = [string](Get-OptionalValue $liveSyncResult "reason")
    $error = [string](Get-OptionalValue $liveSyncResult "error")
    if ($ok) {
        if ($reason -eq "sync_in_progress") {
            if (-not (Test-FreshLiveSync $root)) {
                throw "live sync is still in progress and no fresh sync timestamp is visible yet."
            }
            return "sync_in_progress_but_fresh"
        }
        return $(if ([string]::IsNullOrWhiteSpace($reason)) { "ok" } else { $reason })
    }

    throw $(if ([string]::IsNullOrWhiteSpace($error)) {
        if ([string]::IsNullOrWhiteSpace($reason)) { "live account sync failed." } else { $reason }
    } else {
        $error
    })
}

try {
    $root = $RootUrl.TrimEnd("/")
    $safeInterval = [Math]::Max(60, $IntervalSec)
    Write-Log ("live sync keepalive begin root={0} until={1} interval_sec={2}" -f $root, $Until.ToString("s"), $safeInterval)

    while ((Get-Date) -lt $Until) {
        try {
            $mode = Invoke-LiveAccountSync $root
            Write-Log ("live account sync ok mode={0}" -f $mode)
        } catch {
            Write-Log ("live account sync failed: {0}" -f $_.Exception.Message)
        }

        $remaining = [int][Math]::Ceiling(($Until - (Get-Date)).TotalSeconds)
        if ($remaining -le 0) {
            break
        }
        Start-Sleep -Seconds ([Math]::Min($safeInterval, $remaining))
    }

    Write-Log "live sync keepalive done"
} catch {
    Write-Log ("live sync keepalive failed: {0}" -f $_.Exception.Message)
    exit 1
}
