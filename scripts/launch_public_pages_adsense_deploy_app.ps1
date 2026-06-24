param(
    [string]$ProjectRoot = "",
    [string]$AdSenseEnvFile = "",
    [string]$DeployEnvFile = "",
    [switch]$ShowErrorDialog
)

$ErrorActionPreference = "Stop"

function Show-LaunchError([string]$Message) {
    if (-not $ShowErrorDialog) {
        return
    }
    try {
        Add-Type -AssemblyName System.Windows.Forms
        [System.Windows.Forms.MessageBox]::Show($Message, "Kiwoom Public Pages AdSense Deploy", "OK", "Error") | Out-Null
    } catch {
    }
}

try {
    if (-not $ProjectRoot) {
        $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
    } else {
        $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
    }

    if (-not $AdSenseEnvFile) {
        $defaultAdSenseEnvFile = Join-Path $ProjectRoot "public_pages.adsense.env"
        if (Test-Path -LiteralPath $defaultAdSenseEnvFile) {
            $AdSenseEnvFile = $defaultAdSenseEnvFile
        }
    }
    if (-not $DeployEnvFile) {
        $defaultDeployEnvFile = Join-Path $ProjectRoot "public_pages.deploy.env"
        if (Test-Path -LiteralPath $defaultDeployEnvFile) {
            $DeployEnvFile = $defaultDeployEnvFile
        }
    }

    $applyScript = Join-Path $ProjectRoot "scripts\apply_public_pages_adsense_from_env.ps1"
    if (-not (Test-Path -LiteralPath $applyScript)) {
        throw "apply_public_pages_adsense_from_env.ps1 was not found: $applyScript"
    }
    if (-not $AdSenseEnvFile) {
        throw "public_pages.adsense.env was not found. Copy public_pages.adsense.env.example first."
    }
    if (-not $DeployEnvFile) {
        throw "public_pages.deploy.env was not found. Copy public_pages.deploy.env.example first."
    }

    & $applyScript -ProjectRoot $ProjectRoot -AdSenseEnvFile $AdSenseEnvFile -DeployEnvFile $DeployEnvFile
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    exit $exitCode
} catch {
    $message = $_.Exception.Message
    $logPath = Join-Path $ProjectRoot "tmp\public_pages_adsense_deploy_launcher.log"
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $logPath) | Out-Null
    Add-Content -LiteralPath $logPath -Value ("[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message)
    Show-LaunchError $message
    Write-Error $message
    exit 1
}
