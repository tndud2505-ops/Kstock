@echo off
setlocal

set "PROJECT_ROOT=%~dp0."
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%PROJECT_ROOT%\scripts\run_kstock_site_harness.ps1" -ProjectRoot "%PROJECT_ROOT%"
if errorlevel 1 (
  echo.
  echo KSTOCK pre-deploy site harness failed.
  pause
  exit /b 1
)
exit /b 0