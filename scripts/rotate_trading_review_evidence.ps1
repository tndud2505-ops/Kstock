param(
    [string]$ProjectRoot = "",
    [int]$RetentionDays = 7,
    [switch]$Execute
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$cutoff = (Get-Date).AddDays(-[Math]::Max(1, $RetentionDays))
$targets = @()
$patterns = @(
    "cache\debug\*.jsonl",
    "cache\*.corrupt.*.json",
    "cache\review_evidence_*.json",
    "cache\autotrade_review_*.json"
)

foreach ($pattern in $patterns) {
    $fullPattern = Join-Path $ProjectRoot $pattern
    $targets += @(Get-ChildItem -Path $fullPattern -File -ErrorAction SilentlyContinue | Where-Object { $_.LastWriteTime -lt $cutoff })
}

$deleted = @()
$dryRun = @()
foreach ($item in ($targets | Sort-Object FullName -Unique)) {
    $relative = $item.FullName.Substring($ProjectRoot.Length).TrimStart("\", "/")
    if ($relative -like "docs\*" -or $relative -like "docs/*") {
        continue
    }
    if ($Execute) {
        Remove-Item -LiteralPath $item.FullName -Force
        $deleted += $relative
    } else {
        $dryRun += $relative
    }
}

$deleteCount = $dryRun.Count
if ($Execute) {
    $deleteCount = $deleted.Count
}

[ordered]@{
    generated_at = (Get-Date).ToString("o")
    project_root = $ProjectRoot
    retention_days = $RetentionDays
    cutoff = $cutoff.ToString("o")
    execute = [bool]$Execute
    delete_count = $deleteCount
    deleted = $deleted
    dry_run = $dryRun
} | ConvertTo-Json -Depth 8
