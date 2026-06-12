param(
    [string]$ProjectRoot = ""
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$localCacheRoot = Join-Path $ProjectRoot "cache"

function Resolve-OptionalPath([string]$PathText) {
    if ([string]::IsNullOrWhiteSpace($PathText)) {
        return ""
    }
    try {
        return (Resolve-Path -LiteralPath $PathText).Path
    } catch {
        return ""
    }
}

function Test-CacheRoot([string]$CacheRoot) {
    if ([string]::IsNullOrWhiteSpace($CacheRoot)) {
        return $false
    }
    return (Test-Path -LiteralPath $CacheRoot) -and (Test-Path -LiteralPath (Join-Path $CacheRoot "latest_scan.json"))
}

function Get-SharedCacheCandidates {
    $candidates = New-Object System.Collections.Generic.List[string]

    $configuredRoot = Resolve-OptionalPath -PathText ([Environment]::GetEnvironmentVariable("KIWOM_SHARED_CACHE_ROOT", "Process"))
    if ($configuredRoot) {
        $candidates.Add($configuredRoot)
    }

    try {
        # Prefer a shared cache discovered from `git worktree list --porcelain`.
        $worktreeOutput = & git -C $ProjectRoot worktree list --porcelain
        foreach ($line in @($worktreeOutput)) {
            if (-not $line.StartsWith("worktree ")) {
                continue
            }
            $worktreePath = $line.Substring("worktree ".Length).Trim()
            if ([string]::IsNullOrWhiteSpace($worktreePath)) {
                continue
            }
            $resolvedWorktreePath = Resolve-OptionalPath -PathText $worktreePath
            if (-not $resolvedWorktreePath) {
                continue
            }
            if ([string]::Equals($resolvedWorktreePath, $ProjectRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
                continue
            }
            $candidates.Add((Join-Path $resolvedWorktreePath "cache"))
        }
    } catch {
    }

    return @($candidates | Select-Object -Unique)
}

if (Test-CacheRoot -CacheRoot $localCacheRoot) {
    Write-Output $localCacheRoot
    exit 0
}

if ((Test-Path -LiteralPath $localCacheRoot) -and -not (Test-CacheRoot -CacheRoot $localCacheRoot)) {
    throw "Workspace cache exists but does not contain the expected public snapshot files: $localCacheRoot"
}

$sharedCacheRoot = ""
foreach ($candidate in (Get-SharedCacheCandidates)) {
    if (Test-CacheRoot -CacheRoot $candidate) {
        $sharedCacheRoot = $candidate
        break
    }
}

if (-not $sharedCacheRoot) {
    throw "Workspace cache could not be resolved. Create cache in this worktree or set KIWOM_SHARED_CACHE_ROOT."
}

New-Item -ItemType Junction -Path $localCacheRoot -Target $sharedCacheRoot | Out-Null
Write-Host ("Workspace cache linked to shared install: {0}" -f $sharedCacheRoot)
Write-Output $localCacheRoot
