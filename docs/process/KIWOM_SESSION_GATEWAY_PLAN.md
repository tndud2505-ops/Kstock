# Kiwoom Session Gateway Plan

Last updated: 2026-05-21

## Current Status

- Status: not complete.
- Current phase: Phase 1 in-process port implemented. A partial Phase 2 API
  contract surface now exists in-process, but the external read-only gateway
  process is not yet implemented.
- Do not claim API restart is session-neutral until Phase 3 is implemented and
  verified.
- Do not move live order routing until Phase 5 idempotency, timeout
  reconciliation, pending exposure, and sellable-quantity tests pass.

## Goal

Allow strategy/API/frontend code to change and restart without forcing a new
Kiwoom OpenAPI login, while preserving stricter live-order safety than the
current in-process design.

The target shape is:

- A long-lived `Kiwoom Session Gateway` process owns OpenAPI/COM, login,
  account preparation, quotes, holdings, open orders, Chejan/order events, and
  final `SendOrder` calls.
- The FastAPI/web/strategy runtime owns scans, recommendation logic, CTX,
  preclose rules, UI contracts, and operator controls. It can restart without
  killing the Kiwoom session.
- Live order submission moves last, after read-only gateway paths and
  reconciliation are stable.

## Current Confirmed Coupling

- `platform/api/api_server.py` creates the main-thread Kiwoom proxy/client at
  API startup. Restarting the API can therefore lose the primary OpenAPI
  session.
- `platform/api/web_shell_service.py` builds `KiwoomClient`, `AccountService`,
  `BrokerClient`, and `ExecutionService` inside one object graph.
- `domains/execution/broker_client_infra.py` submits real orders directly
  through `KiwoomClient.submit_stock_order()`.
- `kiwoom_client.py` is owner-thread/COM-affine and can trigger login from
  data/order methods. That state belongs in one long-lived process.
- `platform/api/account_bundle_cli.py` is a useful partial precedent: it can run
  a long-lived loop with a `KiwoomClient`, but it is not yet a full
  quote/account/order gateway.

## Non-Negotiable Safety Invariants

- Duplicate live orders must be blocked for the same normalized
  `account_no + code + side` while any working order exists.
- Every live order intent needs a durable idempotency key before broker
  submission. Retrying the same key must never call Kiwoom twice.
- Pending orders count as exposure until broker/open-order/order-history
  evidence proves they are terminal.
- Cancel requests require explicit confirmation, original broker order number,
  remaining quantity, and post-cancel reconciliation.
- Fill state comes from Chejan/open-order/history sync, not from submit success.
- Sells must use broker-synced sellable quantity, not only cached strategy
  position quantity.
- The gateway must enforce hard max quantity/value/cash/sellable guards
  immediately before any `SendOrder` call.
- During migration there must be only one active live order path; no split-brain
  API-owned and gateway-owned order submission.

## Target Contracts

Keep gateway facts separate from strategy facts.

- `GET /api/gateway/status`
  - Kiwoom/session facts: connected, primary connected, server mode, backend,
    account readiness, password/config readiness, last sync times, rate limit,
    capabilities, last gateway error.
- `GET /api/gateway/account-snapshot`
  - Cached cash, orderable cash, holdings, open orders, snapshot time, stale
    flag, and sync errors. Display reads should not secretly trigger broker
    refresh.
- `POST /api/gateway/account-snapshot/refresh`
  - Explicit broker refresh, returning the same snapshot shape plus refresh
    result.
- `POST /api/gateway/quotes`
  - Request codes with cache/live mode. Response must show quote source per
    symbol, so stale quotes cannot look tradable.
- `POST /api/gateway/orders/preview`
  - Runs gateway hard blockers without submitting.
  - Current in-process implementation is only a basic shape/working-order
    preview; it must not be treated as the Phase 4 hard-blocker preview until
    the duplicate, pending exposure, sellable quantity, cash reservation, max
    quantity/value, and stale snapshot tests are implemented.
- `POST /api/gateway/orders`
  - Requires `confirm_live=true`, account, gateway session id, and idempotency
    key. Returns accepted/rejected, request id, broker order number when known,
    status, blockers, and raw Kiwoom return metadata.
  - Current in-process implementation intentionally returns
    `GATEWAY_ORDER_SUBMIT_NOT_IMPLEMENTED` until Phase 5 safety gates pass.
- `GET /api/strategy/health`
  - Strategy-only facts: engine state, candidate snapshot, buy window, CTX
    brake, context feed, readiness controls.
- `GET /api/strategy/config`
  - Strategy config, including CTX brake support/enabled state.
- `PATCH /api/strategy/config/context-brake`
  - CTX brake toggle. CTX remains calculated and displayed; OFF only removes
    CTX from strategy decision braking.

## Migration Phases

### Phase 0: Safety Freeze

- Keep today's live Kiwoom session intact.
- Do not run API restart, login, prepare, safe-start, real scan, live order, or
  broker cancel from autonomous work.
- Use `scripts/session_guard.ps1` before any restart-like operation.
- Treat `tmp/auto_prepare.paused` as the pause marker for migration windows
  when watchdog-style flows must be prevented.

### Phase 1: In-Process Gateway Port

- Implementation status: implemented on 2026-05-21 via
  `domains/execution/kiwoom_session_port.py`.
- Define a narrow `KiwoomSessionPort` interface for status, login/connect,
  account snapshot, holdings, open orders, order history, quotes, submit, cancel,
  Chejan drain, and health.
- Add an in-process adapter backed by the existing `KiwoomClient`.
- Route `WebShellService`, `AccountService`, and `BrokerClient` through the
  port without changing runtime behavior.
- Preserve existing `/api/account/auth-status`, `/api/autotrade/state`, and
  `/api/autotrade/summary` payloads.
- Runtime note: this phase does not make API restart session-neutral. The API
  still creates an in-process `KiwoomClient`; the port only creates the seam
  needed for Phase 2 and Phase 3.

### Phase 2: Read-Only External Gateway

- Partial implementation status: the FastAPI contract surface exists
  in-process for gateway status, cached account snapshot, explicit account
  snapshot refresh, quote request, basic order preview, strategy health, and CTX
  brake config. This does not yet preserve a Kiwoom session across API restart.
- Promote the useful parts of `account_bundle_cli.py` into a persistent
  `kiwoom_session_gateway.py` process.
- Start with read-only capabilities: status, explicit login/connect,
  account snapshot, holdings, open orders, order history, quote reads, and
  Chejan/event drain.
- Keep order submission in the current path during this phase.
- Keep the in-process gateway status/account snapshot API contracts compatible
  while replacing their backing reads with the external gateway.
- Add or extend any missing UI surface for gateway status/snapshots without
  changing live order behavior.

### Phase 3: Move Reads To Gateway

- Replace direct live account/quote/auth probes in the API runtime with gateway
  calls.
- API startup must become session-neutral: starting FastAPI must not open login
  windows, prepare accounts, or mutate the broker session.
- Verify API restart preserves the logged-in Kiwoom gateway state.

### Phase 4: Gateway Order Preview

- Add order preview endpoint with all hard blockers and idempotency validation.
- Add tests for duplicate order prevention, pending exposure, sellable quantity,
  cash reservation, max order value/quantity, and stale gateway snapshots.
- UI/strategy can inspect blockers, but live `SendOrder` still remains in the
  old path until preview is proven.

### Phase 5: Gateway Live Orders

- Move `BrokerClient._submit_real_order()` and cancel flow to gateway submit and
  cancel methods.
- Persist the order request journal before calling Kiwoom.
- Reconcile accepted-but-timeout cases via open orders, order history, and Chejan
  events before allowing a retry.
- Keep this phase behind an explicit flag such as
  `KIWOM_SESSION_GATEWAY_ENABLED=1`.

### Phase 6: Remove API-Owned Kiwoom Session

- Stop creating a direct `KiwoomClient()` inside FastAPI startup for live broker
  work.
- Keep the in-process adapter as a rollback/fallback path for paper mode or
  emergency local recovery.
- Update Discord ops, watchdogs, docs, and UI labels so operators can see which
  process owns the session.

## Test Gates

Run the relevant gates before claiming a phase is done:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_live_holdings_sync tests.test_real_sell_safety tests.test_real_order_cancel_workflow tests.test_today_real_trade_check
.\.venv\Scripts\python.exe -m unittest tests.test_autotrade_context_contract tests.test_autotrade_state_snapshot_refresh tests.test_autotrade_start_scan_refresh
.\.venv\Scripts\python.exe -m unittest tests.test_adaptive_risk_and_execution tests.test_pending_group_exposure
```

Add missing gateway-specific tests as implementation begins:

- idempotency replay does not call Kiwoom twice
- crash window after intent journal before submit
- same-symbol same-side working-order ambiguity
- pending buy cash and exposure
- pending sell duplicate block
- cancel/fill race reconciliation
- stale local pending cleared only after broker evidence
- cached quantity greater than broker sellable quantity
- hard max order quantity/value on buy and sell

## Safe Scheduling

- Autonomous scheduled work may inspect code, write docs, write tests, and build
  gateway abstractions.
- Autonomous scheduled work must not run `prepare`, `safe-start`,
  `restart-server`, real scan, login/connect, live order, or live cancel unless
  the operator explicitly arms that phase.
- Preferred restart/migration windows are after market close around 16:10-18:00
  KST, or premarket maintenance around 07:30-08:20 KST.
- Avoid 08:30-15:45 KST for restart/session work unless the operator confirms
  no live session risk, no working orders, and rollback is ready.

## Rollback

- Disable the external gateway flag and fall back to the in-process adapter.
- If API startup opens login/session windows, pause migration immediately.
- If state payloads lose readiness blockers, primary-session fields, pending
  order counts, or live position counts, roll back the phase.
- If `session_guard.ps1` would allow a restart while live positions, working
  orders, active engine, real readiness, or live account session exists, roll
  back the guard change before continuing.
