@echo off
setlocal

set "PROJECT_ROOT=%~dp0."

start "Kiwoom Public Pages Login" powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%PROJECT_ROOT%\scripts\launch_public_pages_login_app.ps1" -ProjectRoot "%PROJECT_ROOT%" -ShowErrorDialog
exit /b 0
