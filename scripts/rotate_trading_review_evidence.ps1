param(
    [string]$ProjectRoot = "",
    [int]$RetentionDays = 14,
    [switch]$Execute
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$cacheRoot = (Join-Path $ProjectRoot "cache")
$debugRoot = (Join-Path $cacheRoot "debug")
$eventRoot = (Join-Path $cacheRoot "runtime-events")
$legacyNames = @(
    "autotrade_decision.jsonl",
    "autotrade_loop.jsonl",
    "account_service.jsonl",
    "collector.jsonl",
    "scan_service.jsonl",
    "rs_service.jsonl",
    "kiwoom_client.jsonl",
    "rs_laggard.jsonl"
)
$cutoff = (Get-Date).AddDays(-[Math]::Max(1, $RetentionDays))
$targets = @()

foreach ($name in $legacyNames) {
    $path = Join-Path $debugRoot $name
    if (Test-Path -LiteralPath $path -PathType Leaf) {
        $targets += Get-Item -LiteralPath $path
    }
}
if (Test-Path -LiteralPath $eventRoot -PathType Container) {
    $targets += @(Get-ChildItem -LiteralPath $eventRoot -Filter "*.jsonl" -File | Where-Object {
        $_.LastWriteTime -lt $cutoff
    })
}

$removed = @()
$dryRun = @()
foreach ($item in ($targets | Sort-Object FullName -Unique)) {
    $resolved = $item.FullName
    $relative = $resolved.Substring($ProjectRoot.Length).TrimStart("\", "/")
    if (-not ($resolved.StartsWith($debugRoot, [System.StringComparison]::OrdinalIgnoreCase) -or
        $resolved.StartsWith($eventRoot, [System.StringComparison]::OrdinalIgnoreCase))) {
        throw "Refusing cleanup outside runtime evidence roots: $resolved"
    }
    if ($Execute) {
        Remove-Item -LiteralPath $resolved -Force
        $removed += $relative
    } else {
        $dryRun += $relative
    }
}

[ordered]@{
    generated_at = (Get-Date).ToString("o")
    project_root = $ProjectRoot
    retention_days = $RetentionDays
    cutoff = $cutoff.ToString("o")
    execute = [bool]$Execute
    delete_count = if ($Execute) { $removed.Count } else { $dryRun.Count }
    removed = $removed
    dry_run = $dryRun
} | ConvertTo-Json -Depth 8
