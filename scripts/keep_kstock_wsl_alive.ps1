# Keep a Windows-owned WSL client alive across WSL termination.
# Linux systemd services alone do not preserve the Windows-side WSL lifetime.
[CmdletBinding()]
param(
    [Parameter()]
    [ValidateNotNullOrEmpty()]
    [string]$Distribution = "KstockUbuntu"
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$wslExecutable = Join-Path $env:WINDIR "System32\wsl.exe"

while ($true) {
    try {
        & $wslExecutable --distribution $Distribution --user nobody --exec /usr/bin/sleep infinity
    }
    catch {
        [Console]::Error.WriteLine("WSL keepalive client exited; retrying.")
    }
    Start-Sleep -Seconds 5
}
