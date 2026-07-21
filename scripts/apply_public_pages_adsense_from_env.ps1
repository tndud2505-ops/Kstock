param(
    [string]$ProjectRoot = "",
    [string]$AdSenseEnvFile = "",
    [string]$DeployEnvFile = "",
    [switch]$SkipDeploy
)

$ErrorActionPreference = "Stop"

function Resolve-ProjectPath([string]$BasePath, [string]$CandidatePath) {
    if (-not $CandidatePath) {
        return ""
    }

    if ([System.IO.Path]::IsPathRooted($CandidatePath)) {
        return (Resolve-Path -LiteralPath $CandidatePath).Path
    }

    return (Resolve-Path -LiteralPath (Join-Path $BasePath $CandidatePath)).Path
}

function Read-EnvFile([string]$Path) {
    $map = @{}
    foreach ($rawLine in (Get-Content -LiteralPath $Path -Encoding UTF8)) {
        $line = $rawLine.Trim()
        if (-not $line -or $line.StartsWith("#")) {
            continue
        }

        $parts = $line -split "=", 2
        if ($parts.Count -ne 2) {
            continue
        }

        $key = $parts[0].Trim()
        $value = $parts[1].Trim()
        $map[$key] = $value
    }

    return $map
}

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

if (-not $AdSenseEnvFile) {
    $AdSenseEnvFile = Join-Path $ProjectRoot "public_pages.adsense.env"
}
if (-not $DeployEnvFile) {
    $DeployEnvFile = Join-Path $ProjectRoot "public_pages.deploy.env"
}

$AdSenseEnvFile = (Resolve-Path -LiteralPath $AdSenseEnvFile).Path
$DeployEnvFile = (Resolve-Path -LiteralPath $DeployEnvFile).Path

$publicWebRoot = Join-Path $ProjectRoot "public-web"
$applyScript = Join-Path $publicWebRoot "scripts\apply-adsense-artifacts.mjs"
$publicWebValidatorScript = Join-Path $ProjectRoot ".workbench\sites\kiwom-public-web\validators\validate_public_web_service.ps1"
$indexPath = Join-Path $publicWebRoot "index.html"
$adsTxtPath = Join-Path $publicWebRoot "public\ads.txt"

if (-not (Test-Path -LiteralPath $applyScript)) {
    throw "apply-adsense-artifacts.mjs was not found: $applyScript"
}
if (-not (Test-Path -LiteralPath $publicWebValidatorScript)) {
    throw "validate_public_web_service.ps1 was not found: $publicWebValidatorScript"
}

$adsenseEnv = Read-EnvFile -Path $AdSenseEnvFile
$client = [string]$adsenseEnv["KIWOM_PUBLIC_ADSENSE_CLIENT"]
$publisher = [string]$adsenseEnv["KIWOM_PUBLIC_ADSENSE_PUBLISHER"]
$scriptFileRaw = [string]$adsenseEnv["KIWOM_PUBLIC_ADSENSE_SCRIPT_FILE"]
$scriptFile = ""

if ($scriptFileRaw) {
    $scriptFile = Resolve-ProjectPath -BasePath (Split-Path -Parent $AdSenseEnvFile) -CandidatePath $scriptFileRaw
}

if (-not $client -and -not $scriptFile) {
    throw "Either KIWOM_PUBLIC_ADSENSE_CLIENT or KIWOM_PUBLIC_ADSENSE_SCRIPT_FILE is required in the AdSense env file."
}
if ($client -and $scriptFile) {
    throw "Use only one of KIWOM_PUBLIC_ADSENSE_CLIENT or KIWOM_PUBLIC_ADSENSE_SCRIPT_FILE."
}
if ($scriptFile -and -not $publisher) {
    throw "KIWOM_PUBLIC_ADSENSE_PUBLISHER is required when KIWOM_PUBLIC_ADSENSE_SCRIPT_FILE is used."
}

$applyArgs = @(".\scripts\apply-adsense-artifacts.mjs")
if ($client) {
    $applyArgs += @("--client", $client, "--ads-txt")
    if ($publisher) {
        $applyArgs += @("--publisher", $publisher)
    }
} else {
    $applyArgs += @("--script-file", $scriptFile, "--publisher", $publisher, "--ads-txt")
}

Push-Location $publicWebRoot
$indexBefore = [System.IO.File]::ReadAllText($indexPath, [System.Text.Encoding]::UTF8)
$adsTxtExisted = Test-Path -LiteralPath $adsTxtPath -PathType Leaf
$adsTxtBefore = if ($adsTxtExisted) { [System.IO.File]::ReadAllText($adsTxtPath, [System.Text.Encoding]::UTF8) } else { $null }
try {
    & node @applyArgs
    $applyExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($applyExitCode -ne 0) {
        throw "AdSense artifact apply failed. exit_code=$applyExitCode"
    }

    & npm run verify:adsense:google
    $verifyExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($verifyExitCode -ne 0) {
        throw "AdSense Google readiness verification failed. exit_code=$verifyExitCode"
    }

    & $publicWebValidatorScript
    $publicWebValidatorExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
    if ($publicWebValidatorExitCode -ne 0) {
        throw "Public web validator failed after AdSense apply. exit_code=$publicWebValidatorExitCode"
    }
} catch {
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($indexPath, $indexBefore, $utf8NoBom)
    if ($adsTxtExisted) {
        [System.IO.File]::WriteAllText($adsTxtPath, $adsTxtBefore, $utf8NoBom)
    } elseif (Test-Path -LiteralPath $adsTxtPath -PathType Leaf) {
        Remove-Item -LiteralPath $adsTxtPath -Force
    }
    throw
} finally {
    Pop-Location
}

if ($SkipDeploy.IsPresent) {
    Write-Host "AdSense artifacts applied and verified. Deploy skipped."
    exit 0
}

$deployScript = Join-Path $ProjectRoot "scripts\deploy_public_pages_from_env.ps1"
if (-not (Test-Path -LiteralPath $deployScript)) {
    throw "deploy_public_pages_from_env.ps1 was not found: $deployScript"
}

& $deployScript -ProjectRoot $ProjectRoot -EnvFile $DeployEnvFile
$deployExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
if ($deployExitCode -ne 0) {
    throw "Public Pages deploy failed after AdSense apply. exit_code=$deployExitCode"
}

Write-Host "AdSense artifacts applied, verified, and Cloudflare Pages deploy submitted."
