@echo off
setlocal

set "PROJECT_ROOT=%~dp0."
set "PUBLIC_PAGES_ADSENSE_ENV_FILE=%PROJECT_ROOT%\public_pages.adsense.env"
set "PUBLIC_PAGES_DEPLOY_ENV_FILE=%PROJECT_ROOT%\public_pages.deploy.env"

start "Kiwoom Public Pages AdSense Deploy" powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%PROJECT_ROOT%\scripts\launch_public_pages_adsense_deploy_app.ps1" -ProjectRoot "%PROJECT_ROOT%" -AdSenseEnvFile "%PUBLIC_PAGES_ADSENSE_ENV_FILE%" -DeployEnvFile "%PUBLIC_PAGES_DEPLOY_ENV_FILE%" -ShowErrorDialog
exit /b 0
