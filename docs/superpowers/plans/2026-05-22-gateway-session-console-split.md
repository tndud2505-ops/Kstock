# Gateway Session Console Split Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split Kiwoom login/account-session operations from the trading/scanning web app so strategy/API code can restart without requiring a Kiwoom relogin.

**Architecture:** The external Gateway process on `127.0.0.1:18765` owns Kiwoom COM, login, account snapshot, holdings, open orders, live quotes, and order-preview contracts. The API/Trading process on `127.0.0.1:8000` talks to the Gateway through `KiwoomGatewayClient` and no longer presents itself as the owner of login/account-password UI.

**Tech Stack:** Python `ThreadingHTTPServer`, existing `KiwoomSessionGateway`, existing FastAPI server wrapper, React/Vite trading UI, PowerShell launch scripts, Windows BAT entrypoints, `unittest`, `npm run build`.

---

### Task 1: Gateway Session Console

**Files:**
- Modify: `platform/api/kiwoom_session_gateway.py`
- Test: `tests/test_kiwoom_session_gateway_process.py`

- [x] Add memory-only account credential state to `KiwoomSessionGateway`: `_account_no_hint` and `_account_password`.
- [x] Add `configure_account` and `account_window` actions. `configure_account` stores only process-memory values. `account_window` calls `client.show_account_window()` when available and otherwise returns a clear unsupported response.
- [x] Update `_account_snapshot()` so a password submitted from the Gateway console can be reused by later API refreshes without storing it on disk.
- [x] Add `_session_console_html()` and serve it at `/session` and `/` when the browser asks for HTML. The console must show connection/server/account status, login request, account/password fields, snapshot refresh, balances, holdings, open orders, and the trading app link.
- [x] Add unit tests covering the HTML route helper, memory-only credential reuse, and account-window action behavior.

### Task 2: Two BAT Entrypoints

**Files:**
- Create: `start_gateway_login_server.bat`
- Create: `start_trading_server.bat`
- Modify: `scripts/start_kiwoom_session_gateway.ps1`
- Modify: `scripts/launch_kiwoom_web_app.ps1`

- [x] Add a Gateway BAT that starts only the Gateway and opens `http://127.0.0.1:18765/session`.
- [x] Add a Trading BAT that starts the API bound to `KIWOM_SESSION_GATEWAY_URL=http://127.0.0.1:18765` and opens `http://127.0.0.1:8000/autotrade`.
- [x] Keep `launch_kiwoom_web_app.ps1` as the all-in-one convenience path, but let the two BATs expose the separated operational model.
- [x] Do not restart the Gateway when only the Trading server is relaunched if the Gateway is already healthy.

### Task 3: Trading UI Responsibility Cleanup

**Files:**
- Modify: `KIWOMWEB/src/pages/AutoTradePage.tsx`
- Test: `npm run build`

- [x] In external Gateway mode, replace legacy login/account-window language with "Gateway Session Console" language.
- [x] Add a visible button/link that opens `http://127.0.0.1:18765/session` in a separate browser tab/window.
- [x] Keep account refresh/status buttons because those are trading-console reads through the Gateway, but make it clear that login itself belongs to the Gateway console.
- [x] Keep existing non-Gateway fallback behavior intact for in-process/local development.

### Task 4: Verification

**Files:**
- Existing tests and runtime scripts

- [x] Run targeted Python tests:
  `python -m unittest tests.test_kiwoom_session_gateway_process tests.test_kiwoom_gateway_client tests.test_gateway_strategy_contract tests.test_api_external_gateway_startup`
- [x] Run frontend build: `npm run build` in `KIWOMWEB`.
- [x] Start Gateway and API with the separated scripts.
- [x] Verify:
  `GET http://127.0.0.1:18765/session` returns HTML,
  `GET http://127.0.0.1:18765/status` returns Gateway JSON,
  `GET http://127.0.0.1:8000/api/gateway/status` reports `source=external_session_gateway`,
  `GET http://127.0.0.1:8000/api/account/auth-status` does not construct a legacy Kiwoom session.
- [x] Open the trading UI and confirm it links to the Gateway Session Console.
- [x] Do not submit real orders during verification. Live order submit remains opt-in and blocked unless explicitly enabled and confirmed.
