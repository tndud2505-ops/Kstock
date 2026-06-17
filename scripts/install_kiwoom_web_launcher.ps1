param(
    [string]$ShortcutPath = ""
)

$ErrorActionPreference = "Stop"
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$launcherBat = Join-Path $projectRoot "start_kiwoom_web_app.bat"

if (-not (Test-Path -LiteralPath $launcherBat)) {
    Write-Error ("Launcher BAT was not found: {0}" -f $launcherBat)
    exit 1
}

if (-not $ShortcutPath) {
    $ShortcutPath = Join-Path ([Environment]::GetFolderPath("Desktop")) "KIWOM Web App.lnk"
}

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($ShortcutPath)
$shortcut.TargetPath = $launcherBat
$shortcut.WorkingDirectory = [string]$projectRoot
$shortcut.Description = "Start the KIWOM API server when needed, then open the web app."
$shortcut.WindowStyle = 7

$chromeCandidates = @(
    (Join-Path ${env:ProgramFiles} "Google\Chrome\Application\chrome.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "Google\Chrome\Application\chrome.exe"),
    (Join-Path ${env:LocalAppData} "Google\Chrome\Application\chrome.exe")
)
$chrome = $chromeCandidates | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
if ($chrome) {
    $shortcut.IconLocation = "$chrome,0"
}

$shortcut.Save()
Write-Host ("Created launcher shortcut: {0}" -f $ShortcutPath)
