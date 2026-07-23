@echo off
setlocal

set "PROJECT_ROOT=%~dp0."
set "KIWOM_PUBLIC_API_URL=http://127.0.0.1:8100"

start "Kiwoom Public Web" powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%PROJECT_ROOT%\scripts\launch_public_web_app.ps1" -ProjectRoot "%PROJECT_ROOT%" -PublicApiUrl "%KIWOM_PUBLIC_API_URL%" -ShowErrorDialog
exit /b 0
