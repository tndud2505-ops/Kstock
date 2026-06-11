param(
    [string]$ProjectRoot = "",
    [string]$EnvFile = "",
    [switch]$ShowErrorDialog
)

$ErrorActionPreference = "Stop"

function Show-LaunchError([string]$Message) {
    if (-not $ShowErrorDialog) {
        return
    }
    try {
        Add-Type -AssemblyName System.Windows.Forms
        [System.Windows.Forms.MessageBox]::Show($Message, "Kiwoom Public Pages Deploy", "OK", "Error") | Out-Null
    } catch {
    }
}

try {
    if (-not $ProjectRoot) {
        $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
    } else {
        $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
    }

    if (-not $EnvFile) {
        $defaultEnvFile = Join-Path $ProjectRoot "public_pages.deploy.env"
        if (Test-Path -LiteralPath $defaultEnvFile) {
            $EnvFile = $defaultEnvFile
        }
    }

    $deployScript = Join-Path $ProjectRoot "scripts\deploy_public_pages_from_env.ps1"
    if (-not (Test-Path -LiteralPath $deployScript)) {
        throw "deploy_public_pages_from_env.ps1 was not found: $deployScript"
    }
    if (-not $EnvFile) {
        throw "public_pages.deploy.env was not found. Copy public_pages.deploy.env.example first."
    }

    & $deployScript -ProjectRoot $ProjectRoot -EnvFile $EnvFile
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    exit $exitCode
} catch {
    $message = $_.Exception.Message
    $logPath = Join-Path $ProjectRoot "tmp\public_pages_deploy_launcher.log"
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $logPath) | Out-Null
    Add-Content -LiteralPath $logPath -Value ("[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message)
    Show-LaunchError $message
    Write-Error $message
    exit 1
}
