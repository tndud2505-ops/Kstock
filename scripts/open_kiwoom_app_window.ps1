param(
    [Parameter(Mandatory = $true)]
    [string]$AppUrl,
    [string]$ProfileName = "KiwoomApp",
    [string]$WindowName = "Kiwoom App"
)

$ErrorActionPreference = "Stop"

function Resolve-AppBrowser {
    $candidates = @(
        (Join-Path ${env:ProgramFiles} "Google\Chrome\Application\chrome.exe"),
        (Join-Path ${env:ProgramFiles(x86)} "Google\Chrome\Application\chrome.exe"),
        (Join-Path ${env:LocalAppData} "Google\Chrome\Application\chrome.exe"),
        (Join-Path ${env:ProgramFiles} "Microsoft\Edge\Application\msedge.exe"),
        (Join-Path ${env:ProgramFiles(x86)} "Microsoft\Edge\Application\msedge.exe"),
        (Join-Path ${env:LocalAppData} "Microsoft\Edge\Application\msedge.exe")
    )

    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) {
            return $candidate
        }
    }

    foreach ($command in @("chrome.exe", "msedge.exe")) {
        $resolved = Get-Command $command -ErrorAction SilentlyContinue
        if ($resolved -and $resolved.Source) {
            return $resolved.Source
        }
    }

    return ""
}

try {
    $uri = [Uri]$AppUrl
} catch {
    Write-Error ("AppUrl must be an absolute URL: {0}" -f $AppUrl)
    exit 1
}

$browser = Resolve-AppBrowser
if (-not $browser) {
    Start-Process -FilePath $AppUrl | Out-Null
    exit 0
}

$safeProfileName = ($ProfileName -replace "[^A-Za-z0-9_.-]", "_")
if ([string]::IsNullOrWhiteSpace($safeProfileName)) {
    $safeProfileName = "KiwoomApp"
}
$profileRoot = Join-Path ${env:LocalAppData} "KiwoomAppWindows"
$profileDir = Join-Path $profileRoot $safeProfileName
New-Item -ItemType Directory -Force -Path $profileDir | Out-Null

$arguments = @(
    "--app=$($uri.AbsoluteUri)",
    "--user-data-dir=$profileDir",
    "--no-first-run",
    "--disable-session-crashed-bubble",
    "--disable-features=Translate"
)

Write-Host ("Opening {0}: {1}" -f $WindowName, $uri.AbsoluteUri)
Start-Process -FilePath $browser -ArgumentList $arguments | Out-Null
exit 0
