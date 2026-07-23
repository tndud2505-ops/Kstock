@echo off
setlocal

set "PROJECT_ROOT=%~dp0."
set "PUBLIC_PAGES_ENV_FILE=%PROJECT_ROOT%\public_pages.deploy.env"

start "Kiwoom Public Pages Deploy" powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%PROJECT_ROOT%\scripts\launch_public_pages_deploy_app.ps1" -ProjectRoot "%PROJECT_ROOT%" -EnvFile "%PUBLIC_PAGES_ENV_FILE%" -ShowErrorDialog
exit /b 0
