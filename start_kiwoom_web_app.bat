@echo off
setlocal EnableExtensions EnableDelayedExpansion

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

set "APP_URL=http://127.0.0.1:8000"
set "HEALTH_URL=%APP_URL%/health"
set "SIGNATURE_URL=%APP_URL%/__workspace_signature"
set "API_ENTRY=%ROOT%\api_server.py"
set "PLATFORM_API_ENTRY=%ROOT%\platform\api\api_server.py"
set "PYTHON_EXE=%ROOT%\.venv\Scripts\python.exe"
set "RUNTIME_MARKER=%ROOT%\tmp\runtime_api_server.json"
set "CHROME=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" set "CHROME=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"

if not exist "%PYTHON_EXE%" (
  echo Workspace Python was not found: "%PYTHON_EXE%"
  echo Create or restore the .venv for C:\DeVelop\KIWOM, then run this script again.
  exit /b 1
)

if not exist "%API_ENTRY%" (
  echo API entrypoint was not found: "%API_ENTRY%"
  exit /b 1
)

if not exist "%CHROME%" (
  echo Chrome executable not found.
  echo Install Google Chrome or update start_kiwoom_web_app.bat with the correct path.
  exit /b 1
)

call :query_server

if "!SERVER_HEALTHY!"=="1" (
  if "!SERVER_EXPECTED!"=="1" (
    echo Reusing workspace API server on port 8000. PID !SERVER_PID!
    goto open_app
  )
  echo Port 8000 already has a healthy server, but it is not the expected workspace server.
  call :print_process_hint
  echo Stop that server and run this script again so this workspace can start its own server.
  exit /b 1
)

if defined SERVER_PID (
  echo Port 8000 is already occupied, and the expected workspace health check did not pass.
  call :print_process_hint
  echo Free port 8000 or stop the stale process, then run this script again.
  exit /b 1
)

echo Starting workspace API server with "%PYTHON_EXE%"
start "KIWOM API Server" /D "%ROOT%" "%PYTHON_EXE%" "%API_ENTRY%"

call :wait_for_health 30
if not "!SERVER_HEALTHY!"=="1" (
  echo The API server did not become healthy on %APP_URL%.
  echo Check the "KIWOM API Server" console window for startup errors.
  exit /b 1
)

echo Workspace API server is healthy on port 8000. PID !SERVER_PID!

:open_app
echo Opening Chrome app window for %APP_URL%
start "" "%CHROME%" ^
  --app=%APP_URL% ^
  --user-data-dir="%LOCALAPPDATA%\KiwoomWebAppProfile" ^
  --disable-session-crashed-bubble ^
  --disable-features=Translate

endlocal
exit /b 0

:wait_for_health
set "ATTEMPTS=%~1"
if not defined ATTEMPTS set "ATTEMPTS=30"

for /L %%I in (1,1,%ATTEMPTS%) do (
  call :query_server
  if "!SERVER_HEALTHY!"=="1" exit /b 0
  >nul ping 127.0.0.1 -n 2
)

call :query_server
exit /b 1

:query_server
set "SERVER_PID="
set "SERVER_HEALTHY=0"
set "SERVER_EXPECTED=0"
set "SERVER_EXE="
set "SERVER_COMMAND="
set "SERVER_SIGNATURE="
set "SERVER_MARKER_PID="
set "FIELD_EMPTY=<none>"

for /f "usebackq tokens=1-7 delims=|" %%A in (`powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ProgressPreference = 'SilentlyContinue';" ^
  "$root = [System.IO.Path]::GetFullPath('%ROOT%');" ^
  "$expectedExe = [System.IO.Path]::GetFullPath((Join-Path $root '.venv\Scripts\python.exe'));" ^
  "$expectedApiEntry = [System.IO.Path]::GetFullPath('%API_ENTRY%');" ^
  "$expectedPlatformApiEntry = [System.IO.Path]::GetFullPath('%PLATFORM_API_ENTRY%');" ^
  "$runtimeMarkerPath = [System.IO.Path]::GetFullPath('%RUNTIME_MARKER%');" ^
  "$expectedWrapperSha = (Get-FileHash -Algorithm SHA256 -Path $expectedApiEntry).Hash.ToLowerInvariant();" ^
  "$expectedPlatformApiSha = (Get-FileHash -Algorithm SHA256 -Path $expectedPlatformApiEntry).Hash.ToLowerInvariant();" ^
  "$signatureVersion = '2026-05-05.runtime-v2';" ^
  "$signatureBasis = $signatureVersion + [Environment]::NewLine + $root + [Environment]::NewLine + $expectedExe + [Environment]::NewLine + $expectedApiEntry + [Environment]::NewLine + $expectedWrapperSha + [Environment]::NewLine + $expectedPlatformApiSha;" ^
  "$listener = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1;" ^
  "$listenerPid = '';" ^
  "$exe = '';" ^
  "$cmd = '';" ^
  "$healthy = '0';" ^
  "$expected = '0';" ^
  "$serverSignature = '';" ^
  "$markerPid = '';" ^
  "if ($listener) {" ^
  "  $listenerPid = [string]$listener.OwningProcess;" ^
  "  $proc = Get-CimInstance Win32_Process -Filter ('ProcessId = ' + $listener.OwningProcess);" ^
  "  if ($proc) {" ^
  "    if ($proc.ExecutablePath) { $exe = $proc.ExecutablePath };" ^
  "    if ($proc.CommandLine) { $cmd = $proc.CommandLine };" ^
  "  }" ^
  "}" ^
  "try {" ^
  "  $response = Invoke-WebRequest -UseBasicParsing '%HEALTH_URL%' -TimeoutSec 2;" ^
  "  if ($response.StatusCode -eq 200) { $healthy = '1' }" ^
  "} catch {}" ^
  "try {" ^
  "  $signatureResponse = Invoke-WebRequest -UseBasicParsing '%SIGNATURE_URL%' -TimeoutSec 2 | Select-Object -ExpandProperty Content | ConvertFrom-Json;" ^
  "  if ($signatureResponse.workspace_signature) { $serverSignature = [string]$signatureResponse.workspace_signature }" ^
  "} catch {}" ^
  "$markerOwner = $false;" ^
  "if (Test-Path $runtimeMarkerPath) {" ^
  "  try {" ^
  "    $marker = Get-Content -Raw -Path $runtimeMarkerPath | ConvertFrom-Json;" ^
  "    if ($marker.pid) { $markerPid = [string]$marker.pid };" ^
  "    $markerOwner = (" ^
  "      $marker.owner -eq 'kiwoom-workspace-api' -and" ^
  "      $marker.signature_version -eq $signatureVersion -and" ^
  "      [string]$marker.project_root -eq $root -and" ^
  "      [string]$marker.api_entry -eq $expectedApiEntry -and" ^
  "      [string]$marker.platform_api_entry -eq $expectedPlatformApiEntry -and" ^
  "      [string]$marker.python_executable -eq $expectedExe -and" ^
  "      [string]$marker.wrapper_sha256 -eq $expectedWrapperSha -and" ^
  "      [string]$marker.platform_api_sha256 -eq $expectedPlatformApiSha -and" ^
  "      [string]$marker.port -eq '8000' -and" ^
  "      [string]$marker.pid -eq $listenerPid" ^
  "    )" ^
  "  } catch {}" ^
  "}" ^
  "$serverOwner = $false;" ^
  "try {" ^
  "  if ($signatureResponse) {" ^
  "    $serverOwner = (" ^
  "      $signatureResponse.owner -eq 'kiwoom-workspace-api' -and" ^
  "      $signatureResponse.signature_version -eq $signatureVersion -and" ^
  "      [string]$signatureResponse.project_root -eq $root -and" ^
  "      [string]$signatureResponse.api_entry -eq $expectedApiEntry -and" ^
  "      [string]$signatureResponse.platform_api_entry -eq $expectedPlatformApiEntry -and" ^
  "      [string]$signatureResponse.python_executable -eq $expectedExe -and" ^
  "      [string]$signatureResponse.wrapper_sha256 -eq $expectedWrapperSha -and" ^
  "      [string]$signatureResponse.platform_api_sha256 -eq $expectedPlatformApiSha -and" ^
  "      [string]$signatureResponse.port -eq '8000' -and" ^
  "      [string]$signatureResponse.pid -eq $listenerPid" ^
  "    )" ^
  "  }" ^
  "} catch {}" ^
  "$signatureMatch = $false;" ^
  "if ($signatureResponse -and $marker -and $signatureResponse.workspace_signature -and $marker.workspace_signature -and [string]$signatureResponse.workspace_signature -eq [string]$marker.workspace_signature) { $signatureMatch = $true }" ^
  "if ($healthy -eq '1' -and $serverOwner -and $markerOwner -and $signatureMatch) { $expected = '1' }" ^
  "$safeExe = $exe -replace '\|', '/';" ^
  "$safeCmd = $cmd -replace '\|', '/';" ^
  "$safeServerSignature = $serverSignature -replace '\|', '/';" ^
  "$safeMarkerPid = $markerPid -replace '\|', '/';" ^
  "if (-not $safeExe) { $safeExe = '%FIELD_EMPTY%' }" ^
  "if (-not $safeCmd) { $safeCmd = '%FIELD_EMPTY%' }" ^
  "if (-not $safeServerSignature) { $safeServerSignature = '%FIELD_EMPTY%' }" ^
  "if (-not $safeMarkerPid) { $safeMarkerPid = '%FIELD_EMPTY%' }" ^
  "[Console]::WriteLine($listenerPid + '|' + $healthy + '|' + $expected + '|' + $safeExe + '|' + $safeCmd + '|' + $safeServerSignature + '|' + $safeMarkerPid)"`) do (
  set "SERVER_PID=%%A"
  set "SERVER_HEALTHY=%%B"
  set "SERVER_EXPECTED=%%C"
  set "SERVER_EXE=%%D"
  set "SERVER_COMMAND=%%E"
  set "SERVER_SIGNATURE=%%F"
  set "SERVER_MARKER_PID=%%G"
)

if "!SERVER_EXE!"=="%FIELD_EMPTY%" set "SERVER_EXE="
if "!SERVER_COMMAND!"=="%FIELD_EMPTY%" set "SERVER_COMMAND="
if "!SERVER_SIGNATURE!"=="%FIELD_EMPTY%" set "SERVER_SIGNATURE="
if "!SERVER_MARKER_PID!"=="%FIELD_EMPTY%" set "SERVER_MARKER_PID="

exit /b 0

:print_process_hint
if defined SERVER_PID echo PID: !SERVER_PID!
if defined SERVER_EXE echo Executable: !SERVER_EXE!
if defined SERVER_COMMAND echo Command: !SERVER_COMMAND!
if defined SERVER_SIGNATURE echo Server signature: !SERVER_SIGNATURE!
if not defined SERVER_SIGNATURE echo Workspace signature response was missing or invalid.
if defined SERVER_MARKER_PID echo Runtime marker PID: !SERVER_MARKER_PID!
if defined SERVER_PID if not defined SERVER_EXE if not defined SERVER_COMMAND echo Process details were unavailable. Re-check with `Get-CimInstance Win32_Process -Filter "ProcessId = !SERVER_PID!"`.
exit /b 0
