param(
    [string]$ProjectRoot = "",
    [switch]$InstallIfMissing
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

function Find-CloudflaredPath {
    $candidates = @()

    try {
        $command = Get-Command cloudflared -ErrorAction Stop
        if ($command -and $command.Source) {
            $candidates += [string]$command.Source
        }
    } catch {
    }

    $candidates += @(
        "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\Cloudflare.cloudflared_Microsoft.Winget.Source_8wekyb3d8bbwe\cloudflared.exe",
        (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links\cloudflared.exe"),
        (Join-Path $env:LOCALAPPDATA "Microsoft\WindowsApps\cloudflared.exe")
    )

    foreach ($candidate in ($candidates | Where-Object { $_ } | Select-Object -Unique)) {
        if (Test-Path -LiteralPath $candidate) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }

    return ""
}

$cloudflaredPath = Find-CloudflaredPath
if (-not $cloudflaredPath -and $InstallIfMissing.IsPresent) {
    & winget install --id Cloudflare.cloudflared --exact --accept-package-agreements --accept-source-agreements
    $installExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($installExitCode -ne 0) {
        throw "cloudflared installation failed. exit_code=$installExitCode"
    }
    $cloudflaredPath = Find-CloudflaredPath
}

if (-not $cloudflaredPath) {
    throw "cloudflared was not found. Install it with `winget install --id Cloudflare.cloudflared` or re-run with -InstallIfMissing."
}

Write-Output $cloudflaredPath
