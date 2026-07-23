@echo off
setlocal

set "PROJECT_ROOT=%~dp0."
set "KIWOM_SESSION_GATEWAY_URL=http://127.0.0.1:18765"

start "Kiwoom Trading Center" powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%PROJECT_ROOT%\scripts\launch_trading_center_app.ps1" -ProjectRoot "%PROJECT_ROOT%" -GatewayUrl "%KIWOM_SESSION_GATEWAY_URL%" -ShowErrorDialog
exit /b 0
