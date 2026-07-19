param(
    [string]$ProjectRoot = "",
    [switch]$CopyExampleEnvFiles,
    [switch]$SkipPlaywrightBrowserInstall,
    [switch]$SkipDesktopLaunchers,
    [switch]$ForceNodeInstall
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

function Get-SystemPythonCommand {
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        return @($pyLauncher.Source, "-3.11")
    }

    $python = Get-Command python -ErrorAction SilentlyContinue
    if ($python) {
        return @($python.Source)
    }

    throw "Python 3.11 was not found. Install Python 3.11 first."
}

function Invoke-ExternalCommand {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Command,
        [Parameter(Mandatory = $true)]
        [string]$WorkingDirectory
    )

    Push-Location $WorkingDirectory
    try {
        & $Command[0] $Command[1..($Command.Count - 1)]
        $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
        if ($exitCode -ne 0) {
            throw ("command failed exit_code={0}: {1}" -f $exitCode, ($Command -join " "))
        }
    } finally {
        Pop-Location
    }
}

function Ensure-Venv {
    $venvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $venvPython)) {
        $pythonCommand = Get-SystemPythonCommand
        Write-Host "Creating .venv with python -m venv"
        Invoke-ExternalCommand -Command ($pythonCommand + @("-m", "venv", ".venv")) -WorkingDirectory $ProjectRoot
    }
    return $venvPython
}

function Install-PythonDependencies {
    param(
        [Parameter(Mandatory = $true)]
        [string]$PythonExe
    )

    Write-Host "Installing Python packages with -m pip install --upgrade pip"
    Invoke-ExternalCommand -Command @($PythonExe, "-m", "pip", "install", "--upgrade", "pip") -WorkingDirectory $ProjectRoot
    Write-Host "Installing repo requirements with -m pip install -r requirements.txt"
    Invoke-ExternalCommand -Command @($PythonExe, "-m", "pip", "install", "-r", "requirements.txt") -WorkingDirectory $ProjectRoot

    if (-not $SkipPlaywrightBrowserInstall) {
        Write-Host "Installing browser support with playwright install chromium"
        Invoke-ExternalCommand -Command @($PythonExe, "-m", "playwright", "install", "chromium") -WorkingDirectory $ProjectRoot
    }
}

function Install-NodeWorkspace {
    param(
        [Parameter(Mandatory = $true)]
        [string]$WorkspacePath
    )

    $npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if (-not $npm) {
        $npm = Get-Command npm -ErrorAction SilentlyContinue
    }
    if (-not $npm) {
        throw "npm was not found. Install Node.js first."
    }

    $nodeModules = Join-Path $WorkspacePath "node_modules"
    if ((Test-Path -LiteralPath $nodeModules) -and (-not $ForceNodeInstall)) {
        Write-Host ("Node dependencies already present: {0}" -f $WorkspacePath)
        return
    }

    $packageLock = Join-Path $WorkspacePath "package-lock.json"
    if (Test-Path -LiteralPath $packageLock) {
        Write-Host ("Installing Node dependencies with npm ci: {0}" -f $WorkspacePath)
        Invoke-ExternalCommand -Command @($npm.Source, "ci") -WorkingDirectory $WorkspacePath
    } else {
        Write-Host ("Installing Node dependencies with npm install: {0}" -f $WorkspacePath)
        Invoke-ExternalCommand -Command @($npm.Source, "install") -WorkingDirectory $WorkspacePath
    }
}

function Copy-ExampleFileIfMissing {
    param(
        [Parameter(Mandatory = $true)]
        [string]$SourcePath,
        [Parameter(Mandatory = $true)]
        [string]$TargetPath
    )

    if (Test-Path -LiteralPath $TargetPath) {
        return
    }

    Copy-Item -LiteralPath $SourcePath -Destination $TargetPath
    Write-Host ("Created local template copy: {0}" -f $TargetPath)
}

function Write-DesktopLauncher {
    param(
        [Parameter(Mandatory = $true)]
        [string]$TargetBatPath,
        [Parameter(Mandatory = $true)]
        [string]$RootStartBatName
    )

    $content = @(
        "@echo off",
        "setlocal",
        ("set ""PROJECT_ROOT={0}""" -f $ProjectRoot),
        ("start """" ""%PROJECT_ROOT%\{0}""" -f $RootStartBatName),
        "exit /b 0"
    )
    Set-Content -LiteralPath $TargetBatPath -Value $content -Encoding ASCII
}

$pythonExe = Ensure-Venv
Install-PythonDependencies -PythonExe $pythonExe

Install-NodeWorkspace -WorkspacePath (Join-Path $ProjectRoot "KIWOMWEB")
Install-NodeWorkspace -WorkspacePath (Join-Path $ProjectRoot "public-web")

foreach ($folder in @("tmp", "output")) {
    New-Item -ItemType Directory -Force -Path (Join-Path $ProjectRoot $folder) | Out-Null
}

if ($CopyExampleEnvFiles) {
    Copy-ExampleFileIfMissing -SourcePath (Join-Path $ProjectRoot "kiwoom.gateway.env.example") -TargetPath (Join-Path $ProjectRoot "kiwoom.gateway.env")
    Copy-ExampleFileIfMissing -SourcePath (Join-Path $ProjectRoot "kiwoom.runtime.env.example") -TargetPath (Join-Path $ProjectRoot "kiwoom.runtime.env")
    Copy-ExampleFileIfMissing -SourcePath (Join-Path $ProjectRoot "public_api.env.example") -TargetPath (Join-Path $ProjectRoot "public_api.env")
    Copy-ExampleFileIfMissing -SourcePath (Join-Path $ProjectRoot "public_pages.deploy.env.example") -TargetPath (Join-Path $ProjectRoot "public_pages.deploy.env")
    Copy-ExampleFileIfMissing -SourcePath (Join-Path $ProjectRoot "public_pages.adsense.env.example") -TargetPath (Join-Path $ProjectRoot "public_pages.adsense.env")
    Copy-ExampleFileIfMissing -SourcePath (Join-Path $ProjectRoot "public-web\.env.example") -TargetPath (Join-Path $ProjectRoot "public-web\.env")
}

if (-not $SkipDesktopLaunchers) {
    $desktopRoot = Join-Path ([Environment]::GetFolderPath("Desktop")) "DEVELOP"
    New-Item -ItemType Directory -Force -Path $desktopRoot | Out-Null
    Write-DesktopLauncher -TargetBatPath (Join-Path $desktopRoot "Stock_Trading_Gateway_Login.bat") -RootStartBatName "start_gateway_login_server.bat"
    Write-DesktopLauncher -TargetBatPath (Join-Path $desktopRoot "Stock_Trading_Trading_Server.bat") -RootStartBatName "start_trading_server.bat"
    Write-DesktopLauncher -TargetBatPath (Join-Path $desktopRoot "Stock_Trading_Public_API.bat") -RootStartBatName "start_public_api_server.bat"
    Write-DesktopLauncher -TargetBatPath (Join-Path $desktopRoot "Stock_Trading_KSTOCK_Site.bat") -RootStartBatName "start_kstock_site_harness.bat"
}

Write-Host ""
Write-Host "Bootstrap complete."
Write-Host ("Project root: {0}" -f $ProjectRoot)
Write-Host "Next steps:"
Write-Host "  1. Fill copied env files if needed."
Write-Host "  2. Read AI_CONTEXT.md, docs/project-map.md, docs/process/operating-system.md."
Write-Host "  3. Launch start_gateway_login_server.bat or start_public_web_app.bat as needed."
