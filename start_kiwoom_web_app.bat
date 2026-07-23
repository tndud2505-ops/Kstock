@echo off
setlocal EnableExtensions

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\launch_kiwoom_web_app.ps1" %*
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
  echo.
  echo KIWOM web app launcher failed with exit code %EXIT_CODE%.
  echo Check tmp\ensure_api_server_launch.log, tmp\api_server_stdout.log, and tmp\api_server_stderr.log.
)

endlocal & exit /b %EXIT_CODE%
