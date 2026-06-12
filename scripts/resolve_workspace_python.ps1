param(
    [string]$ProjectRoot = ""
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$localPythonPath = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$localVenvRoot = Split-Path -Parent (Split-Path -Parent $localPythonPath)

function Test-VenvPython([string]$VenvRoot) {
    if ([string]::IsNullOrWhiteSpace($VenvRoot)) {
        return $false
    }
    return Test-Path -LiteralPath (Join-Path $VenvRoot "Scripts\python.exe")
}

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

function Get-PreferredPythonPath {
    if (-not (Test-VenvPython -VenvRoot $localVenvRoot)) {
        return $localPythonPath
    }

    try {
        $venvItem = Get-Item -LiteralPath $localVenvRoot -Force
        if ($venvItem.LinkType -eq "Junction" -and $venvItem.Target.Count -gt 0) {
            return (Join-Path ([string]$venvItem.Target[0]) "Scripts\python.exe")
        }
    } catch {
    }

    return $localPythonPath
}

function Get-SharedVenvCandidates {
    $candidates = New-Object System.Collections.Generic.List[string]

    $configuredRoot = Resolve-OptionalPath -PathText ([Environment]::GetEnvironmentVariable("KIWOM_SHARED_VENV_ROOT", "Process"))
    if ($configuredRoot) {
        $candidates.Add($configuredRoot)
    }

    try {
        # Prefer a shared venv discovered from `git worktree list --porcelain`.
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
            $candidates.Add((Join-Path $resolvedWorktreePath ".venv"))
        }
    } catch {
    }

    return @($candidates | Select-Object -Unique)
}

if (Test-VenvPython -VenvRoot $localVenvRoot) {
    Write-Output (Get-PreferredPythonPath)
    exit 0
}

if ((Test-Path -LiteralPath $localVenvRoot) -and -not (Test-VenvPython -VenvRoot $localVenvRoot)) {
    throw "Workspace .venv exists but does not contain python.exe: $localVenvRoot"
}

$sharedVenvRoot = ""
foreach ($candidate in (Get-SharedVenvCandidates)) {
    if (Test-VenvPython -VenvRoot $candidate) {
        $sharedVenvRoot = $candidate
        break
    }
}

if (-not $sharedVenvRoot) {
    throw "Workspace python could not be resolved. Create .venv in this worktree or set KIWOM_SHARED_VENV_ROOT."
}

New-Item -ItemType Junction -Path $localVenvRoot -Target $sharedVenvRoot | Out-Null
Write-Host ("Workspace Python linked to shared install: {0}" -f $sharedVenvRoot)
Write-Output (Get-PreferredPythonPath)
