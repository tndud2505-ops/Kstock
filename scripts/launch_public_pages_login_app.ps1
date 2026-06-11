param(
    [string]$ProjectRoot = "",
    [switch]$ShowErrorDialog
)

$ErrorActionPreference = "Stop"

function Show-LaunchError([string]$Message) {
    if (-not $ShowErrorDialog) {
        return
    }
    try {
        Add-Type -AssemblyName System.Windows.Forms
        [System.Windows.Forms.MessageBox]::Show($Message, "Kiwoom Public Pages Login", "OK", "Error") | Out-Null
    } catch {
    }
}

try {
    if (-not $ProjectRoot) {
        $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
    } else {
        $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
    }

    $loginScript = Join-Path $ProjectRoot "scripts\start_public_pages_login.ps1"
    if (-not (Test-Path -LiteralPath $loginScript)) {
        throw "start_public_pages_login.ps1 was not found: $loginScript"
    }

    & $loginScript -ProjectRoot $ProjectRoot
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    exit $exitCode
} catch {
    $message = $_.Exception.Message
    $logPath = Join-Path $ProjectRoot "tmp\public_pages_login_launcher.log"
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $logPath) | Out-Null
    Add-Content -LiteralPath $logPath -Value ("[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message)
    Show-LaunchError $message
    Write-Error $message
    exit 1
}
