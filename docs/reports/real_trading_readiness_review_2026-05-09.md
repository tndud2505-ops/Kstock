# Real Trading Readiness Review

Date: 2026-05-09

## Scope

- Account connection regression review
- Deposit / withdrawable cash recovery path review
- Autotrade live-mode safety review
- Autotrade operator UI review

## Root Cause Summary

1. The live account overview flow regressed after the web-shell runtime changes.
2. A multi-account live session now requires an explicit account hint, but the UI still relied on manual free-text input.
3. Empty account-overview payloads were treated too optimistically, which hid failures behind blank balances.
4. The live engine could remain active even when account resolution and balance authentication were not ready.

## Changes Applied

### Backend

- Treat empty financial snapshots as a failed account-overview load instead of a successful sync.
- Let account refresh proceed through the recovery path instead of always short-circuiting on missing password.
- Return clearer refresh errors for:
  - multi-account sessions with no selected live account
  - missing inquiry password registration
  - empty overview responses after account resolution
- Re-attempt account overview refresh immediately after login when a usable account context already exists.
- Expose `account_options` in account payloads so the UI can render an explicit account selector.

### Frontend

- Add typed support for `account_options`.
- Replace the fragile account-hint free-text-only flow with a select control when account options are available.
- Add clearer operator messages for multi-account selection and empty overview responses.

### Operational Safety

- Stop the live autotrade engine when the runtime is left in an unsafe disconnected state during remediation.

## Verified Status

- API server restarted successfully on port 8000.
- `GET /api/account/auth-status` now includes `account_options`.
- `POST /api/account/refresh` no longer hides refresh-path failures behind silent empty data handling.
- `GET /api/autotrade/state` now reports the engine as stopped after remediation.
- `KIWOMWEB` production build completed successfully.

## Remaining Live-Trading Blockers

1. A manual Kiwoom login is still required after API server restart.
2. A live account must be selected when multiple Kiwoom accounts are present.
3. The 4-digit inquiry/order password must be re-applied or registered in the Kiwoom account window.
4. A fresh successful account overview sync must populate deposit, orderable cash, and withdrawable cash before live start.

## Recommended Next UI / Feature Additions

1. Add a dedicated live account card that shows:
   - selected account
   - password-applied status
   - last successful account sync time
   - deposit / orderable / withdrawable cash freshness
2. Add a hard live-start checklist modal:
   - confirmed account
   - successful balance sync
   - no pending live orders
   - user confirmation text entry
3. Add live order intervention controls:
   - cancel
   - cancel-all
   - flatten / emergency exit
4. Add explicit live-readiness banners when:
   - login is disconnected
   - account hint is unresolved
   - password is missing
   - balances are stale or empty
5. Add a stronger live-mode recovery flow that automatically switches back to paper or pauses the engine when live readiness is lost.

## Remaining Backend Risks Before Real Trading

1. Duplicate-order protection should treat `ACCEPTED` and `PARTIAL` states as active blockers.
2. Sell flows should honor sellable quantity from live holdings.
3. Live reconciliation should stop inferring fills from weak symbol/action matching.
4. Stub-seeded ledgers should be fully separated from live ledgers.
5. JSON persistence for orders and positions still needs stronger atomic/locking guarantees.
