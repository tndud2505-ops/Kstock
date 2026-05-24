@echo off
setlocal

set "PROJECT_ROOT=%~dp0."
set "LIVE_ORDER_ARGS="

if /I "%~1"=="--live-orders" (
  set "LIVE_ORDER_ARGS=-EnableLiveOrders"
)

start "Kiwoom Gateway Login" powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%PROJECT_ROOT%\scripts\launch_gateway_login_app.ps1" -ProjectRoot "%PROJECT_ROOT%" %LIVE_ORDER_ARGS% -ShowErrorDialog
exit /b 0
