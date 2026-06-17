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

function Invoke-LiveAccountSync($root) {
    Invoke-RestMethod `
        -UseBasicParsing `
        -Method Post `
        -Uri "$root/api/gateway/account-snapshot/refresh" `
        -TimeoutSec 90 | Out-Null
}

try {
    $root = $RootUrl.TrimEnd("/")
    $safeInterval = [Math]::Max(60, $IntervalSec)
    Write-Log ("live sync keepalive begin root={0} until={1} interval_sec={2}" -f $root, $Until.ToString("s"), $safeInterval)

    while ((Get-Date) -lt $Until) {
        try {
            Invoke-LiveAccountSync $root
            Write-Log "live account sync ok"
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
