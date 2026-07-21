@echo off
setlocal

set "PROJECT_ROOT=%~dp0."
set "LIVE_ORDER_ARGS="

if /I "%~1"=="--live-orders" (
  if not defined KIWOM_GATEWAY_MAX_ORDER_QTY set "KIWOM_GATEWAY_MAX_ORDER_QTY=10000"
  if not defined KIWOM_GATEWAY_MAX_ORDER_VALUE set "KIWOM_GATEWAY_MAX_ORDER_VALUE=1500000"
  set "LIVE_ORDER_ARGS=-EnableLiveOrders"
)

start "Kiwoom Gateway Login" powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%PROJECT_ROOT%\scripts\launch_gateway_login_app.ps1" -ProjectRoot "%PROJECT_ROOT%" %LIVE_ORDER_ARGS% -ShowErrorDialog
exit /b 0
