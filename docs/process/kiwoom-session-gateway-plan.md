# Kiwoom Session Gateway Plan

Last updated: 2026-05-27

## Current Status

- Status: in progress; external gateway read paths, preview hard blockers, and
  a guarded fake-client live-submit path now exist. Live submit remains disabled
  by default and is not certified against a real logged-in Kiwoom session.
- Current phase: Phase 3 code path implemented for external gateway mode. The
  API can be built with `KIWOM_SESSION_GATEWAY_URL` so it uses
  `KiwoomGatewayClient` instead of constructing `KiwoomClient()`, and mock
  restart-proof verification is available via
  `scripts/verify_gateway_restart_preserves_session.ps1 -MockGateway`.
- Actual runtime smoke verification on 2026-05-22 KST started the external
  Gateway and API in external mode, restarted only the API, and confirmed the
  Gateway process/session id stayed alive. This was a disconnected-Gateway
  proof only: no `confirm_connect=true` login, account prepare, real scan, live
  order, or cancel was executed.
- Gateway `connect/login` now requires an explicit `confirm_connect=true`
  action before it can call Kiwoom login. A no-confirm runtime request was
  verified to return `CONNECT_CONFIRMATION_REQUIRED` with
  `login_requested=false`.
- Gateway `account_window` now requires an explicit
  `confirm_account_window=true` action before it can open the Kiwoom account
  password window, so direct Gateway HTTP calls cannot pop the broker-side UI
  accidentally.
- Gateway `chejan_events` now respects the same disconnected read-only
  boundary as other Phase 2 reads: when the session is disconnected it returns
  `gateway_disconnected` without touching the client-side drain call, so a
  stale/disconnected Gateway status cannot accidentally poke the broker event
  path.
- Gateway cached `account_snapshot` reads now respect that same disconnected
  read-only boundary: after a snapshot has been cached, a later disconnect
  returns the last snapshot with `connected=false`,
  `error="gateway_disconnected"`, and no new broker read, so Trading Center
  blockers are not hidden behind stale cached readiness.
- External Gateway disconnected live quotes are now pinned at the higher
  WebShell/API contract boundary too: when the external session is down, the
  passthrough quote payload remains non-live (`feed_status="DISCONNECTED"`,
  per-symbol `source="none"`, `price=null`,
  `error="live_quote_required"`) instead of looking tradable after service
  rebuilds.
- External Gateway order-history reads are now exposed at a dedicated
  read-only higher-layer boundary too: `WebShellService.get_gateway_order_history()`
  and `GET /api/gateway/order-history` request only
  `include_order_history=true` while keeping holdings/open-orders excluded, so
  passive account snapshot polling still hides optional order-history payloads.
- Public Gateway Chejan/event drain is now exposed at the higher-layer
  boundary too: `WebShellService.get_gateway_chejan_events()` and
  `POST /api/gateway/chejan-events` forward only `limit` and preserve
  `stale + sync_errors` wrapper semantics. The route stays `POST` because the
  drain is consumptive and should not look cache-safe or idempotent.
- Public `refresh_candidate_scan()` failure-state coverage now pins the same
  split-session read boundary above the scan executor: when external
  `daily_bars` failures leave no valid daily dataset, the wrapper/state
  contract stays `last_start_scan_refresh_status="failed"` with the surfaced
  error instead of looking fresh or healthy at the API/UI layer.
- Multi-review hardening on 2026-05-22 KST tightened the split contract:
  account snapshot display reads use the Gateway cache only, explicit
  `account_snapshot_refresh` performs broker reads, Gateway preview no longer
  refreshes broker state secretly, real autotrade start in external
  read-only mode blocks before any legacy account prepare/login fallback, and
  external live-cancel UI/API paths are disabled until Gateway cancel is
  implemented.
- External-mode account operator actions now follow the split boundary:
  `/api/account/connect`, `/api/account/prepare`, and
  `/api/account/refresh` use the external Gateway login/snapshot path instead
  of the legacy account-bundle helper, and the UI disables the legacy account
  password window button while Gateway owns the Kiwoom session.
- Operational launch now follows the split boundary by default:
  `scripts/launch_kiwoom_web_app.ps1` starts/reuses the external Gateway before
  checking the API, and `scripts/ensure_api_server.ps1` starts/reuses the
  Gateway then launches API with `KIWOM_SESSION_GATEWAY_URL` inherited by the
  child process.
- WebShell/API service rebuild now also prefers the explicit
  `KIWOM_SESSION_GATEWAY_URL` over any stale cached in-process proxy, so a
  rebuilt Trading Center service cannot silently reclaim Kiwoom session
  ownership inside the API process when external Gateway mode is intended.
- `session_guard.ps1` now treats cached live positions, working orders,
  active real engine, and unverifiable state as restart blockers unless an
  operator explicitly uses the local force path. API-only restarts are allowed
  only when the external Gateway mode is verified and live exposure/session
  blockers are absent.
- Latest safe process verification used separate local ports
  `127.0.0.1:18766` and `127.0.0.1:8001` with a fake connected Gateway to
  exercise the actual Gateway/API HTTP processes without Kiwoom login. It
  verified cache-required preview, max order blockers, API external status,
  real-start blocking, and live-cancel blocking, then stopped those test
  processes.
- Split-server order safety hardening now covers additional live-order race
  windows in tests: queued Gateway live mutating requests that time out before
  owner-thread execution are cancelled before broker submit, active journal
  intents block same `account_no + code + side` duplicate submits even when the
  cached open-order snapshot has not caught up, Gateway/API/BrokerClient
  preserve blocker and reconciliation-required statuses, and timeout-after-submit
  buy/sell paths are recorded as pending exposure until broker evidence
  reconciles them.
- Live-submit arming now requires positive max quantity/value caps at CLI
  startup, runtime status, and order preview. Same-key journal replay preserves
  `submitted=true` only for accepted/submitting/reconciliation states, prepared
  key reuse with a different order returns `IDEMPOTENCY_KEY_CONFLICT`, and a
  synchronous Kiwoom `ret_code != 0` rejection remains `submitted=false` and is
  not treated as pending exposure by API/BrokerClient.
- Cancel reconciliation now has a journal-level boundary:
  `OrderIntentJournal.reconcile_cancel_intent()` keeps an accepted cancel
  intent active while broker open-order evidence still shows the original order
  working, and only clears it after matching order-history or Chejan terminal
  evidence such as `FILLED` or `CANCELLED`.
- Gateway cancel-path duplicate checks now consume cached
  `account_snapshot_refresh` open-order and order-history evidence before
  blocking a second cancel request. If that cached broker-backed evidence
  proves the original order is already terminal, the Gateway replays the
  reconciled terminal status instead of submitting a second broker cancel.
- Operator cancel workflow now preserves that broker-backed terminal replay
  boundary end-to-end: `ExecutionService.cancel_working_live_orders()` returns
  `CANCEL_TERMINAL` with the reconciled terminal status, and
  `/api/autotrade/cancel-live-orders` reports those outcomes separately from
  fresh cancel submits or hard rejects.
- High-layer reconciliation contracts now pin those live-order race outcomes at
  the public API boundary too: `/api/gateway/orders` preserves
  `RECONCILIATION_REQUIRED` timeout-after-submit payloads, and the external
  `/api/autotrade/cancel-live-orders` path preserves `CANCEL_TERMINAL` counts
  and payload fields instead of collapsing them into a generic duplicate-cancel
  failure.
- The external cancel summary now also preserves duplicate-cancel blocking:
  `CANCEL_ALREADY_REQUESTED` increments
  `cancel_already_requested_count` at `/api/autotrade/cancel-live-orders`, and
  the direct `WebShellService.cancel_live_working_orders()` sibling contract is
  pinned too, so the high-layer payload no longer reports a duplicate-cancel
  block as an empty success with zero meaningful counts.
- The same public external cancel contract is now pinned for hard broker
  cancel rejection too: a pure `CANCEL_REJECTED` batch preserves
  `cancel_rejected_count` and its action payload instead of collapsing into the
  duplicate-cancel or terminal-replay buckets.
- Trading Center real/paper engine start is single-flight guarded so repeated
  start clicks or concurrent API calls cannot run the initial scan/start path
  twice.
- Do not claim the current in-process runtime is session-neutral. API restart is
  session-neutral only when external gateway mode is enabled and the restart
  proof gate passes for that runtime.
- Do not claim logged-in session preservation is fully operational until a
  maintenance-window test logs into the Gateway, confirms `connected=true`, then
  restarts only the API and verifies the same Gateway session remains connected.
- Do not use Gateway live order routing operationally until Phase 5 idempotency,
  timeout reconciliation, pending exposure, sellable-quantity, and logged-in
  real-session verification gates pass with an explicit rollback path.

## Operator Split-Server Quick Runbook

Use the split-server launch path when the goal is to edit or restart Trading
Center logic without losing a long-lived Kiwoom login session.

- Gateway/login app:
  `C:\Users\local-user\OneDrive\Desktop\DEVELOP\Stock_Trading_Gateway_Login.bat`
  opens `http://127.0.0.1:18765/session`.
- Trading Center app:
  `C:\Users\local-user\OneDrive\Desktop\DEVELOP\Stock_Trading_Trading_Server.bat`
  opens `http://127.0.0.1:8000/autotrade` and points the API at
  `KIWOM_SESSION_GATEWAY_URL=http://127.0.0.1:18765`.
- Login/connect/account password/account snapshot ownership belongs to the
  Gateway Session Console. Trading Center reads account, holdings, orders, and
  status through the Gateway and must show blockers while the Gateway is
  disconnected.
- Reopening either BAT should reuse healthy existing processes. Reopening the
  Trading Center must not force a Kiwoom relogin when the Gateway is already
  healthy.
- Before stopping or restarting the API, run
  `scripts/session_guard.ps1 -Mode ApiRestart`. API restart is allowed only
  when the guard verifies no real engine, live positions, live working orders,
  or unverifiable live state blocks the restart.
- Before touching the Gateway process, run
  `scripts/session_guard.ps1 -Mode GatewayRestart`. Do not restart the Gateway
  while logged in or while any real exposure/order/engine risk may exist.
- Live order submission is disabled by default. Do not start the Gateway with
  live order submit enabled unless the live-order migration gates, hard caps,
  idempotency, and reconciliation checks are intentionally armed and verified.

### Maintenance-Mode Checklist

During Kiwoom maintenance, do not run broker-backed prepare, safe-start, real
scan, live order, live cancel, or forced restart flows. It is still useful to
verify:

- both BAT files open app windows;
- Gateway status is reachable but safely disconnected;
- Trading Center reports `source=external_session_gateway`;
- Trading Center shows account and engine blockers instead of readiness;
- reopening the Trading Center BAT reuses the existing Gateway;
- mock tests, UI rendering, docs, and disconnected-mode contracts pass.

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
  API startup when external gateway mode is not enabled. Restarting that
  in-process mode can therefore lose the primary OpenAPI session.
- With `KIWOM_SESSION_GATEWAY_URL` set, API startup uses
  `domains/execution/kiwoom_gateway_client.py` and should not construct
  `KiwoomClient()`.
- `platform/api/web_shell_service.py` builds `KiwoomClient`, `AccountService`,
  `BrokerClient`, and `ExecutionService` inside one object graph.
- `domains/execution/broker_client_infra.py` submits real orders directly
  through `KiwoomClient.submit_stock_order()`.
- `kiwoom_client.py` is owner-thread/COM-affine and can trigger login from
  data/order methods. That state belongs in one long-lived process.
- `platform/api/account_bundle_cli.py` remains a useful partial precedent.
  `platform/api/kiwoom_session_gateway.py` is now the read-only gateway process
  scaffold for status, account snapshot, quote, Chejan drain, and blocked order
  submit contracts.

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
- `GET /api/gateway/order-history`
  - Read-only order-history view for one `order_date` using the same external
    Gateway snapshot boundary, but requesting only order-history payloads so
    passive status/account polling does not widen into heavier optional reads.
- `POST /api/gateway/chejan-events`
  - Read-only Gateway event-drain view for one consumptive `limit` request.
    Response preserves `events`, `events_count`, `stale`, and `sync_errors`
    without silently treating disconnected or error states as an empty success.
- `POST /api/gateway/account-snapshot/refresh`
  - Explicit broker refresh, returning the same snapshot shape plus refresh
    result.
- `POST /api/gateway/quotes`
  - Request codes with cache/live mode. Response must show quote source per
    symbol, so stale quotes cannot look tradable.
- `POST /api/gateway/orders/preview`
  - Runs gateway hard blockers without submitting.
  - Uses the latest cached Gateway account snapshot; display/preview reads
    must not secretly perform broker refresh. Operators or automation must call
    `POST /api/gateway/account-snapshot/refresh` explicitly before treating
    preview output as current.
  - Hard blockers now include duplicate working order, pending exposure above
    orderable cash, missing/zero cash for buys, sellable quantity for sells,
    stale/missing snapshot, and max order quantity/value. Live submit capability
    remains false unless the Gateway is explicitly started with live orders and
    positive hard caps.
- `POST /api/gateway/orders`
  - Requires `confirm_live=true`, account, gateway session id, and idempotency
    key. Returns accepted/rejected, request id, broker order number when known,
    status, blockers, and raw Kiwoom return metadata.
  - Default Gateway startup intentionally returns `NOT_IMPLEMENTED`. The armed
    path requires `--enable-live-orders`, positive hard caps, `confirm_live`,
    active Gateway session id, cached account preview, and idempotency key. This
    path is fake-client verified but still requires operator-approved real
    Kiwoom verification before production use.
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
- As of 2026-07-01, the workstation default is paused/no autostart:
  `scripts/start_kiwoom_auto_prepare_session.ps1` must check the pause marker
  before API/Gateway ensure, and
  `scripts/register_kiwoom_auto_prepare_task.ps1` must not recreate Startup or
  HKCU Run fallbacks unless `-EnableAutoPrepare -EnableLoginFallbacks` is
  supplied intentionally.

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

- Implementation status: read-only scaffold implemented on 2026-05-21 via
  `platform/api/kiwoom_session_gateway.py`,
  `domains/execution/kiwoom_gateway_client.py`, and gateway start/ensure
  scripts. It is code/test verified with fake clients and disconnected runtime
  smoke-tested. Logged-in Gateway verification requires an explicitly armed,
  quiesced transactional handoff with reconciled pending/working orders.
- Promote the useful parts of `account_bundle_cli.py` into a persistent
  `kiwoom_session_gateway.py` process. Initial scaffold is present; future work
  can harden login/connect/account-window actions.
- Start with read-only capabilities: status, explicit login/connect,
  account snapshot, holdings, open orders, order history, quote reads, daily
  bar reads for scan/RS refresh, and Chejan/event drain.
- Keep order submission in the current path during this phase.
- Keep the in-process gateway status/account snapshot API contracts compatible
  while replacing their backing reads with the external gateway.
- Add or extend any missing UI surface for gateway status/snapshots without
  changing live order behavior.

### Phase 3: Move Reads To Gateway

- Implementation status: external-mode read path implemented for API startup,
  account auth/snapshot, quote request, gateway order preview, and strategy
  health contracts. Mock API-restart preservation is verified by
  `scripts/verify_gateway_restart_preserves_session.ps1 -MockGateway`.
  `KiwoomGatewayClient` refreshes status reads so a disconnected Gateway is not
  hidden behind stale cached `connected=true`. Disconnected runtime smoke
  testing confirmed API-only restart preserves the external Gateway process and
  session id; multi-review hardening blocks external read-only real start
  before legacy account prepare/login fallback. Logged-in preservation remains
  an explicit state-based transaction gate.
- Replace direct live account/quote/auth probes in the API runtime with gateway
  calls.
- API startup must become session-neutral: starting FastAPI must not open login
  windows, prepare accounts, or mutate the broker session.
- Verify API restart preserves the logged-in Kiwoom gateway state.

### Phase 4: Gateway Order Preview

- Implementation status: hard preview pure logic exists in
  `domains/execution/gateway_order_safety.py` and is wired into the external
  Gateway `order_preview` action. It blocks duplicate working orders, pending
  buy exposure above orderable cash, missing/zero orderable cash for buys,
  sells above broker sellable quantity, and stale snapshots. Preview uses only
  the cached Gateway snapshot and returns a hard blocker when the cache is
  missing. Live-submit capability remains false unless the Gateway is
  intentionally armed with positive hard caps.
- Add order preview endpoint with all hard blockers and idempotency validation.
- Add tests for duplicate order prevention, pending exposure, sellable quantity,
  cash reservation, max order value/quantity, and stale gateway snapshots.
- UI/strategy can inspect blockers, but live `SendOrder` still remains in the
  old path until preview is proven.

### Phase 5: Gateway Live Orders

- Implementation status: idempotency journal exists in
  `domains/execution/order_intent_journal.py` and fake-submit tests prove same
  key replay does not call submit twice, timeout-after-submit enters
  reconciliation-required, active duplicate intents are blocked, prepared-key
  request mismatches are rejected, hard caps are required, and synchronous
  Kiwoom rejection is not reported as pending exposure. Real live order routing
  remains disabled by default and unverified against a real logged-in Kiwoom
  session.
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
- cancel/fill race reconciliation
- stale local pending cleared only after broker evidence

Recently added and verified:

- same-symbol same-side working-order ambiguity
- pending buy cash and exposure
- cached quantity greater than broker sellable quantity
- hard max order quantity/value on buy and sell
- positive hard caps required before live-submit capability is advertised or
  accepted
- same account/code/side active Gateway intent blocks duplicate live submit
- same account/code/original-order active Gateway cancel intent blocks
  duplicate live cancel
- accepted cancel intents stay active until broker open-order evidence clears
  and matching order-history/Chejan terminal evidence reconciles them
- cached Gateway cancel duplicate checks replay terminal `FILLED`/`CANCELLED`
  reconciliation instead of submitting a second broker cancel
- cached Gateway cancel duplicate checks now prefer matching terminal Chejan
  evidence over stale cached open-order rows, so a drain-confirmed fill/cancel
  can replay the terminal result without a second broker cancel even before the
  next account-snapshot refresh catches up
- Gateway account-snapshot keepalive must not treat transport success as
  runtime live-sync success; callers need to inspect `live_sync_result`, and a
  `sync_in_progress` response is acceptable only when a still-fresh
  `last_live_sync_at` already exists
- WebShell/API order-preview contracts preserve broker-synced sellable-quantity
  blockers from the external Gateway, so split-process preview does not hide a
  sell rejection above the pure Gateway/process test layer
- same idempotency-key replay keeps submitted evidence for accepted and
  reconciliation-required entries
- persisted `PREPARED` journal intents survive a Gateway restart and submit
  exactly once when the same idempotency key is replayed after the pre-submit
  crash window
- prepared idempotency-key reuse with a different order is rejected as
  `IDEMPOTENCY_KEY_CONFLICT`
- queued mutating Gateway request timeout cancels unstarted broker submit
- Gateway client order-submit timeout maps to reconciliation-required
- timeout-after-submit buy/sell results remain pending exposure
- synchronous Kiwoom `ret_code != 0` rejection remains rejected, not pending
  exposure
- concurrent autotrade start calls are rejected before scan/engine start
- cached-vs-refresh account snapshot separation
- external read-only real start blocks before legacy prepare/login fallback
- external Gateway live cancel is hidden/blocked until implemented
- `session_guard.ps1` blocks restarts when live positions exist or state cannot
  be verified
- web-app/API ensure scripts start or reuse the external Gateway before API and
  keep `KIWOM_SESSION_GATEWAY_URL` on the API child process
- external Gateway exposes `daily_bars`/`get_daily` so split-process start scan
  refresh can collect RS inputs without creating a second Kiwoom login session
- Gateway request queue has a bounded limit and rejects queue-full live submit
  requests before broker submission
- Chejan/event drain failures surface as sync errors instead of silently
  returning an empty event list
- cached `account_snapshot` reads flip to disconnected/stale without new
  broker reads after a Gateway session drop
- disconnected live-quote requests stay non-live, report
  `feed_status="DISCONNECTED"`, and avoid client price reads when the Gateway
  session is down
- disconnected `daily_bars` requests fail with `gateway_disconnected` and
  avoid `get_daily()` reads when the Gateway session is down
- in-process scan wrapper verifies the external session once per scan so first
  scan does not send one status request per symbol before each daily request
- split-process scan refresh now aborts before RS/recommendation work when
  external `daily_bars` collection yields zero symbols with valid daily data,
  so disconnected Gateway read failures cannot produce an empty-but-fresh
  candidate snapshot
- `refresh_candidate_scan()` preserves that failed scan-refresh contract in its
  public wrapper/state payload when the existing-session scan raises during an
  external `daily_bars` failure window
- `/api/gateway/orders` preserves external Gateway
  `RECONCILIATION_REQUIRED` timeout-after-submit payloads at the public API
  boundary so pending exposure cannot look like a hard failure
- external `/api/autotrade/cancel-live-orders` preserves
  `CANCEL_TERMINAL` replay counts and action/status payloads instead of
  flattening reconciled terminal outcomes into a generic cancel failure
- terminal `CANCEL_TERMINAL` replay now also preserves
  `reconciliation_source` such as `chejan_events` from the Gateway journal
  through the execution/public cancel workflow, so operator-facing payloads can
  distinguish drain-confirmed terminal replay from other reconciliation paths
- the same Chejan-sourced terminal replay path is now pinned symmetrically for
  terminal cancel outcomes too, including `CANCELED` -> `CANCELLED`
  normalization at the Gateway process boundary plus execution/public cancel
  workflow preservation of `status="CANCELLED"` and
  `reconciliation_source="chejan_events"`
- external `/api/autotrade/cancel-live-orders` preserves
  `CANCEL_ALREADY_REQUESTED` duplicate-cancel blocking via
  `cancel_already_requested_count`, so the public payload cannot collapse that
  outcome into the same state as terminal replay or an empty-success summary
- direct `WebShellService.cancel_live_working_orders()` preserves the same
  duplicate-cancel-only `cancel_already_requested_count` contract above the
  execution-service boundary
- external `/api/autotrade/cancel-live-orders` also preserves pure
  `CANCEL_REJECTED` hard reject counts and action payloads, so operator-facing
  state keeps hard cancel failure distinct from duplicate-cancel replay and
  terminal reconciliation

## Safe Scheduling

- Autonomous scheduled work may inspect code, write docs, write tests, and build
  gateway abstractions.
- Autonomous scheduled work must not run `prepare`, `safe-start`,
  `restart-server`, real scan, login/connect, live order, or live cancel unless
  the operator explicitly arms that phase.
- Restart/migration admission is state-based, not time-of-day based. The
  transaction must pause new BUYs, quiesce the strategy engine, reconcile the
  current account from fresh prepare data, apply terminal broker history,
  require a terminal receipt for any in-flight cycle, compare exact holdings
  plus broker/local pending and working-order identities,
  preserve rollback evidence, verify the restarted session, and resume only
  the prior monitoring obligation.
- Missing current-session identity, malformed quantities, ambiguous pending
  intent, failed quiescence, or incomplete rollback evidence blocks the
  transaction at every time of day.

## REST Operator Full Liquidation

- The production `kiwoom_rest_live_general` composition may expose an
  operator-initiated emergency liquidation through `POST /api/gateway/orders`.
  This is a narrow REST path; it does not enable the retired Windows Gateway
  live-submit path and does not add a manual BUY capability.
- The request must be a market `SELL`, use
  `strategy_ref="operator-liquidation"`, set `confirm_live=true`, and carry a
  code-bound persistent operator idempotency key.
- Caller-provided account and session identifiers are rejected. The service
  resolves the configured live account, forces a fresh holdings sync, rejects
  an existing working SELL, and requires the requested quantity to equal both
  the full held quantity and the full sellable quantity.
- The existing REST execution adapter still owns the sealed account, host,
  commit, allowlist, persistent idempotency, broker-account refresh, and final
  pre-submit checks. A rejected order is not recorded as pending; an ambiguous
  result is recorded as reconciliation-required so an operator retry cannot
  silently create duplicate exposure.
- This path is for an explicit operator liquidation only. Normal automatic
  SELLs remain owned by stop, target, trailing, and break-even rules.

## Rollback

- Disable the external gateway flag and fall back to the in-process adapter.
- If API startup opens login/session windows, pause migration immediately.
- If state payloads lose readiness blockers, primary-session fields, pending
  order counts, or live position counts, roll back the phase.
- If `session_guard.ps1` would allow a restart while live positions, working
  orders, active engine, real readiness, or live account session exists, roll
  back the guard change before continuing.
- To roll back the REST operator liquidation path, deploy the prior commit.
  Existing accepted broker orders must be reconciled by their original
  idempotency key and order number; rollback must never resubmit them.
