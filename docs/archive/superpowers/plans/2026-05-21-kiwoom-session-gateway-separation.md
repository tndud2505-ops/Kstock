# Kiwoom Session Gateway Separation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make API, strategy, and calculation logic restartable during a logged-in trading day without killing the Kiwoom OpenAPI session.

**Architecture:** Split the system into a long-lived Kiwoom Session Gateway process and a restartable API/strategy runtime. The gateway owns OpenAPI/COM, login, account/quote/order facts, Chejan events, and eventually the final `SendOrder` call; the API/strategy process owns scans, recommendation logic, CTX, UI contracts, and operator controls. Live order routing moves only after read-only gateway paths, hard order preview blockers, idempotency, and reconciliation are proven.

**Tech Stack:** Python, FastAPI runtime, PyQt/Kiwoom OpenAPI, stdlib `http.server` or equivalent localhost IPC, existing `KiwoomSessionPort`, PowerShell ops scripts, `unittest`, React UI where status display is needed.

---

## Current Facts

- `platform/api/api_server.py` still creates `KiwoomClient()` during FastAPI startup, so API restart can still kill the primary Kiwoom session.
- `platform/api/web_shell_service.py` still defaults to `KiwoomClient()` when no client is injected.
- `domains/execution/kiwoom_session_port.py` already defines the narrow in-process port needed for the split.
- `platform/api/account_bundle_cli.py` is the useful precedent for a long-lived Kiwoom client loop, but it is not yet an independent gateway service.
- `/api/gateway/*` and `/api/strategy/*` contract endpoints exist in-process, but they are not yet backed by an external session-preserving process.

## Non-Negotiable Operating Rules

- Do not run restart, login/connect, prepare, safe-start, real scan, live order, or live cancel commands while implementing unless the operator explicitly arms that phase.
- Do not claim API restart is session-neutral until Task 5 passes against the external gateway.
- Do not move live orders until Task 7 idempotency, duplicate, pending exposure, sellable quantity, timeout reconciliation, and stale snapshot tests pass.
- During migration there must be only one active live order path.
- The external gateway must execute Kiwoom calls on the owner/main thread; HTTP or IPC handler threads must enqueue work to that owner thread.

## Target Process Split

```text
Kiwoom Session Gateway process
  owns: KiwoomClient, OpenAPI/COM, login, account snapshot, holdings,
        open orders, order history, quote reads, Chejan drain,
        order preview hard blockers, final SendOrder after Phase 5
  lifetime: all trading day, no API code reload

FastAPI / strategy process
  owns: UI API, scan, recommendation, CTX, preclose logic, operator controls,
        strategy runtime state, visible warnings
  lifetime: restartable after code changes once Phase 3 is verified

Frontend
  reads: gateway owner status and strategy version/status separately
```

## Definition Of Done

- API startup can run without constructing `KiwoomClient()` when external gateway mode is enabled.
- Restarting the API/strategy process leaves the gateway session id, connected status, account readiness, and cached snapshot intact.
- Account, quote, holdings, open-order, order-history, and Chejan reads flow through the gateway in live mode.
- Strategy/calculation code changes can be loaded by restarting only the API/strategy process; Kiwoom relogin is not required.
- Live orders are submitted only by the gateway, only with durable idempotency keys and reconciliation.
- UI/status clearly separates `gateway_session` facts from `strategy_runtime` facts.

---

## File Structure

Create:

- `platform/api/kiwoom_session_gateway.py` - long-lived localhost gateway process; owns `KiwoomClient` and main-thread request execution.
- `domains/execution/kiwoom_gateway_client.py` - restartable API-side client implementing `KiwoomSessionPort`.
- `domains/execution/gateway_order_safety.py` - pure hard-blocker preview logic for duplicates, pending exposure, sellable quantity, cash, max quantity/value, and stale snapshots.
- `domains/execution/order_intent_journal.py` - durable idempotency journal before live gateway order submission.
- `scripts/start_kiwoom_session_gateway.ps1` - starts or reuses the gateway without touching the API process.
- `scripts/ensure_kiwoom_session_gateway.ps1` - readiness check used by launchers/scheduled tasks.
- `scripts/verify_gateway_restart_preserves_session.ps1` - restart proof gate; must support mock/fake gateway mode.
- `tests/test_kiwoom_gateway_client.py` - API-side gateway client contract tests.
- `tests/test_kiwoom_session_gateway_process.py` - gateway request dispatch and status contract tests.
- `tests/test_api_external_gateway_startup.py` - proves FastAPI external mode does not construct `KiwoomClient()`.
- `tests/test_gateway_order_safety.py` - hard preview blocker tests.
- `tests/test_gateway_order_idempotency.py` - journal and retry/reconciliation tests.
- `tests/test_strategy_runtime_restart_contract.py` - strategy/API restart and runtime version contract tests.

Modify:

- `domains/execution/kiwoom_session_port.py` - keep the protocol stable; add only methods required by gateway reads/order flow.
- `platform/api/api_server.py` - choose external gateway client in startup before in-process fallback.
- `platform/api/web_shell_service.py` - remove live-mode default construction of `KiwoomClient()` once external mode is enabled.
- `domains/execution/broker_client_infra.py` - move real submit/cancel to gateway only in the gated live-order phase.
- `scripts/session_guard.ps1` - distinguish gateway restart risk from API-only restart risk after Phase 3.
- `docs/process/KIWOM_SESSION_GATEWAY_PLAN.md` - update phase status after each task.
- `docs/daily_history/YYYY-MM-DD.md` - record meaningful architecture changes and verification.

---

## Task 1: External Read-Only Gateway Process

**Files:**
- Create: `platform/api/kiwoom_session_gateway.py`
- Create: `scripts/start_kiwoom_session_gateway.ps1`
- Create: `scripts/ensure_kiwoom_session_gateway.ps1`
- Test: `tests/test_kiwoom_session_gateway_process.py`

- [ ] **Step 1: Write failing gateway dispatch tests**

Test the gateway with a fake client and without real Kiwoom login. Required cases:

```python
def test_status_response_contains_stable_session_id_and_capabilities():
    gateway = build_gateway_for_test(fake_client=ConnectedFakeKiwoomClient())
    first = gateway.handle_request({"action": "status"})
    second = gateway.handle_request({"action": "status"})
    assert first["ok"] is True
    assert first["session_id"] == second["session_id"]
    assert first["capabilities"]["account_snapshot"] is True
    assert first["capabilities"]["order_submit"] is False


def test_http_worker_enqueues_to_owner_thread_not_direct_client_call():
    fake = ThreadRecordingFakeKiwoomClient()
    gateway = build_gateway_for_test(fake_client=fake)
    gateway.handle_request_from_worker_thread({"action": "account_snapshot", "account_no": "12345678"})
    assert fake.called_on_owner_thread is True
```

Run:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_kiwoom_session_gateway_process -v
```

Expected: fail because the gateway module does not exist.

- [ ] **Step 2: Implement the gateway owner-thread request loop**

Use this shape in `platform/api/kiwoom_session_gateway.py`:

```python
class KiwoomSessionGateway:
    def __init__(self, client: KiwoomClient, *, session_id: str | None = None) -> None:
        self.client = client
        self.session_id = session_id or uuid.uuid4().hex
        self.started_at = _now_iso()

    def handle_request(self, request: dict[str, Any]) -> dict[str, Any]:
        action = str(request.get("action") or "status").strip().lower()
        if action == "status":
            return self._status()
        if action == "account_snapshot":
            return self._account_snapshot(request)
        if action == "account_snapshot_refresh":
            return self._account_snapshot_refresh(request)
        if action == "quotes":
            return self._quotes(request)
        if action == "order_preview":
            return self._order_preview_basic(request)
        if action == "order_submit":
            return self._order_submit_blocked()
        return {"ok": False, "error": f"unknown action: {action}"}
```

The HTTP or IPC server must place requests on a queue drained by a Qt `QTimer`, mirroring the safe pattern in `platform/api/account_bundle_cli.py`. The handler thread waits for the response queue; it must not call `KiwoomClient` directly.

- [ ] **Step 3: Add gateway start and ensure scripts**

`scripts/start_kiwoom_session_gateway.ps1` starts the gateway if no healthy gateway responds on the configured localhost port. `scripts/ensure_kiwoom_session_gateway.ps1` checks only status and must not trigger login unless passed an explicit operator-controlled flag.

Run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\ensure_kiwoom_session_gateway.ps1
```

Expected in no-gateway environment: clear nonzero result with `gateway_unavailable`, not a login attempt.

- [ ] **Step 4: Run verification**

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_kiwoom_session_gateway_process -v
powershell -NoProfile -Command "Get-Content scripts\start_kiwoom_session_gateway.ps1 | Out-Null"
powershell -NoProfile -Command "Get-Content scripts\ensure_kiwoom_session_gateway.ps1 | Out-Null"
```

Expected: gateway process tests pass; scripts parse/read without executing Kiwoom login.

---

## Task 2: API-Side Gateway Client Adapter

**Files:**
- Create: `domains/execution/kiwoom_gateway_client.py`
- Modify: `domains/execution/kiwoom_session_port.py`
- Test: `tests/test_kiwoom_gateway_client.py`

- [ ] **Step 1: Write failing adapter tests**

Required tests:

```python
def test_gateway_client_implements_session_port_without_raw_kiwoom_client():
    client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=FakeTransport())
    assert client.kiwoom_session_port is True
    assert client.raw_client is None


def test_gateway_client_status_maps_connected_and_backend():
    transport = FakeTransport({"ok": True, "connected": True, "backend": "external_gateway"})
    client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)
    assert client.is_connected() is True
    assert client.backend_status()["backend"] == "external_gateway"


def test_gateway_client_submit_stock_order_stays_blocked_before_phase_5():
    transport = FakeTransport({"ok": False, "status": "NOT_IMPLEMENTED", "submitted": False})
    client = KiwoomGatewayClient(base_url="http://127.0.0.1:9999", transport=transport)
    result = client.submit_stock_order(account_no="1", code="005930", side="buy", qty=1)
    assert result["accepted"] is False
    assert result["submitted"] is False
```

- [ ] **Step 2: Implement `KiwoomGatewayClient`**

The adapter must implement every method currently used by `WebShellService`, `AccountService`, and `BrokerClient`. `raw_client` returns `None`; any code that needs direct raw Kiwoom access must be treated as not yet migrated.

- [ ] **Step 3: Run verification**

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_kiwoom_gateway_client tests.test_kiwoom_session_port -v
```

Expected: adapter and existing in-process port tests pass.

---

## Task 3: External Gateway Mode In API Startup

**Files:**
- Modify: `platform/api/api_server.py`
- Modify: `platform/api/web_shell_service.py`
- Test: `tests/test_api_external_gateway_startup.py`

- [ ] **Step 1: Write failing startup tests**

Patch `platform/api/api_server.py` so `KiwoomClient()` raises if constructed while `KIWOM_SESSION_GATEWAY_URL` is set.

```python
def test_external_gateway_startup_does_not_construct_kiwoom_client(monkeypatch):
    monkeypatch.setenv("KIWOM_SESSION_GATEWAY_URL", "http://127.0.0.1:18765")
    monkeypatch.setattr(api_server, "KiwoomClient", RaisingKiwoomClient)
    service = api_server.build_web_shell_service_for_test()
    assert service.get_gateway_status()["source"] == "external_session_gateway"
```

- [ ] **Step 2: Add external client selection**

Startup selection rules:

```text
if KIWOM_SESSION_GATEWAY_URL is set:
    use KiwoomGatewayClient
    do not create KiwoomClient
elif explicitly allowed in-process fallback:
    use InProcessKiwoomSessionAdapter(KiwoomClient())
else:
    start degraded API with gateway unavailable status
```

Do not remove the in-process adapter yet; it remains the rollback path.

- [ ] **Step 3: Stop live-mode default `KiwoomClient()` construction in `WebShellService`**

Change default construction so external mode can build a service with a gateway client or a `UnavailableKiwoomSessionPort`. The service must expose visible blockers instead of opening login windows.

- [ ] **Step 4: Run verification**

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_api_external_gateway_startup tests.test_gateway_strategy_contract tests.test_live_holdings_sync -v
.\.venv\Scripts\python.exe -m py_compile platform\api\api_server.py platform\api\web_shell_service.py domains\execution\kiwoom_gateway_client.py
```

Expected: external mode never constructs `KiwoomClient`; existing contract tests still pass.

---

## Task 4: Move Read Paths To External Gateway

**Files:**
- Modify: `platform/api/web_shell_service.py`
- Modify: `domains/execution/account_service_application.py`
- Modify: `domains/execution/kiwoom_gateway_client.py`
- Test: `tests/test_gateway_strategy_contract.py`
- Test: `tests/test_live_holdings_sync.py`

- [ ] **Step 1: Write tests for gateway-backed reads**

Cover these facts:

```python
def test_account_auth_status_uses_gateway_snapshot_without_login_side_effect():
    service = service_with_gateway_client(fake_snapshot_ready=True)
    payload = service.get_account_auth_status()
    assert payload["auth_status"] in {"ready", "partial"}
    assert fake_gateway_transport.actions == ["status", "account_snapshot"]


def test_live_quote_request_reports_source_per_symbol():
    payload = service.get_gateway_quotes(codes=["005930"], mode="live", require_live=True)
    assert payload["quotes"][0]["source"] in {"live", "live_error", "none"}
```

- [ ] **Step 2: Route account/auth/account overview through gateway in external mode**

`WebShellService` must not call helper login/prepare paths for routine status reads when external gateway mode is enabled. Explicit connect/prepare actions remain operator-controlled and should target the gateway process, not the API process.

- [ ] **Step 3: Route quote reads through gateway**

`get_gateway_quotes()` must call the external gateway client. Every symbol response must carry a source: `live`, `cache`, `none`, or `live_error`.

- [ ] **Step 4: Run verification**

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_gateway_strategy_contract tests.test_live_holdings_sync tests.test_autotrade_state_snapshot_refresh -v
```

Expected: read endpoints work from gateway-backed state and do not invent holdings/open-orders lists when unavailable.

---

## Task 5: Prove API Restart Preserves Gateway Session

**Files:**
- Create: `scripts/verify_gateway_restart_preserves_session.ps1`
- Test: `tests/test_strategy_runtime_restart_contract.py`
- Modify: `docs/process/KIWOM_SESSION_GATEWAY_PLAN.md`

- [ ] **Step 1: Add restart contract test in fake gateway mode**

Test sequence:

```text
1. fake gateway returns session_id=abc123 and connected=true
2. API service starts with external gateway URL
3. API service reports gateway session_id=abc123
4. API service is rebuilt/restarted in test
5. API service still reports gateway session_id=abc123
6. fake gateway saw no login or connect action
```

- [ ] **Step 2: Add PowerShell verification script**

The script must:

```text
1. call /api/gateway/status and capture session_id
2. run scripts/session_guard.ps1 in API-only restart mode
3. restart only the API process, not the gateway
4. call /api/gateway/status again
5. fail if session_id changed, connected dropped unexpectedly, or account readiness disappeared
```

Live mode requires explicit operator confirmation; mock/fake gateway mode can run in CI/local tests.

- [ ] **Step 3: Update phase status**

Only after this task passes, update `docs/process/KIWOM_SESSION_GATEWAY_PLAN.md` to say Phase 3 is verified and API restart is session-neutral when external gateway mode is active.

- [ ] **Step 4: Run verification**

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_strategy_runtime_restart_contract tests.test_api_external_gateway_startup -v
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\verify_gateway_restart_preserves_session.ps1 -MockGateway
```

Expected: API restart preserves fake gateway session id and does not issue login/connect.

---

## Task 6: Hard Gateway Order Preview

**Files:**
- Create: `domains/execution/gateway_order_safety.py`
- Modify: `platform/api/kiwoom_session_gateway.py`
- Modify: `platform/api/web_shell_service.py`
- Test: `tests/test_gateway_order_safety.py`

- [ ] **Step 1: Write blocker tests**

Required cases:

```python
def test_blocks_duplicate_same_symbol_side_working_order():
    result = preview_order(snapshot=with_open_order(code="005930", side="BUY"), request=buy("005930"))
    assert "working order already exists" in result.blockers


def test_blocks_buy_when_pending_exposure_exceeds_cash():
    result = preview_order(snapshot=with_cash(orderable=10000, pending_buy_value=9000), request=buy_value(5000))
    assert "pending buy exposure exceeds orderable cash" in result.blockers


def test_blocks_sell_above_broker_sellable_quantity():
    result = preview_order(snapshot=with_sellable(code="005930", qty=3), request=sell_qty("005930", 4))
    assert "sell quantity exceeds broker sellable quantity" in result.blockers


def test_blocks_stale_snapshot_for_live_order_preview():
    result = preview_order(snapshot=stale_snapshot(minutes_old=10), request=buy("005930"))
    assert "gateway snapshot is stale" in result.blockers
```

- [ ] **Step 2: Implement pure preview logic**

The preview function takes a normalized order request plus gateway snapshot and returns `accepted`, `blockers`, `warnings`, `normalized_request`, and `reserved_exposure`. It must not submit orders and must not call Kiwoom.

- [ ] **Step 3: Wire preview endpoint**

The gateway preview endpoint uses the hard-blocker logic. API `preview_gateway_order()` returns the gateway response and sets `capabilities.order_preview_hard_blockers=true` only when this hard preview is active.

- [ ] **Step 4: Run verification**

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_gateway_order_safety tests.test_gateway_strategy_contract tests.test_pending_group_exposure -v
```

Expected: hard preview tests pass and live submit remains blocked.

---

## Task 7: Gateway Live Orders Behind Idempotency

**Files:**
- Create: `domains/execution/order_intent_journal.py`
- Modify: `platform/api/kiwoom_session_gateway.py`
- Modify: `domains/execution/kiwoom_gateway_client.py`
- Modify: `domains/execution/broker_client_infra.py`
- Test: `tests/test_gateway_order_idempotency.py`
- Test: `tests/test_real_order_cancel_workflow.py`
- Test: `tests/test_real_sell_safety.py`

- [ ] **Step 1: Write idempotency and reconciliation tests**

Required cases:

```python
def test_replaying_same_idempotency_key_does_not_call_submit_twice():
    gateway = gateway_with_fake_submit()
    first = gateway.submit_order(order(idempotency_key="k1"))
    second = gateway.submit_order(order(idempotency_key="k1"))
    assert first["request_id"] == second["request_id"]
    assert gateway.fake_client.submit_call_count == 1


def test_timeout_after_submit_requires_reconciliation_before_retry():
    gateway = gateway_with_timeout_after_broker_call()
    result = gateway.submit_order(order(idempotency_key="k2"))
    assert result["status"] == "RECONCILIATION_REQUIRED"
    assert gateway.retry_allowed("k2") is False


def test_cancel_requires_original_order_number_and_remaining_qty():
    result = gateway.cancel_order(cancel_request(order_no="", remaining_qty=1))
    assert result["accepted"] is False
```

- [ ] **Step 2: Implement durable intent journal**

Journal states:

```text
PREPARED -> SUBMITTING -> ACCEPTED | REJECTED | RECONCILIATION_REQUIRED
ACCEPTED -> PARTIALLY_FILLED | FILLED | CANCEL_REQUESTED | CANCELLED | EXPIRED
```

Persist the journal entry before `SendOrder`. The gateway must read existing journal entries before attempting any retry.

- [ ] **Step 3: Move `BrokerClient._submit_real_order()` to gateway under explicit flag**

Use a flag such as `KIWOM_SESSION_GATEWAY_LIVE_ORDERS=1`. Without the flag, live order submit remains in the current path or blocked according to migration status. With the flag, `BrokerClient` submits through `KiwoomGatewayClient.submit_stock_order()`.

- [ ] **Step 4: Run verification**

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_gateway_order_idempotency tests.test_real_order_cancel_workflow tests.test_real_sell_safety tests.test_today_real_trade_check -v
```

Expected: duplicate submit is blocked, timeout retry requires reconciliation, sellable quantity is broker-derived, cancel safety still passes.

---

## Task 8: Remove API-Owned Kiwoom Session In Live Mode

**Files:**
- Modify: `platform/api/api_server.py`
- Modify: `platform/api/web_shell_service.py`
- Modify: `scripts/session_guard.ps1`
- Modify: `docs/process/DISCORD_REMOTE_AUTOTRADE_RUNBOOK.md`
- Test: `tests/test_api_external_gateway_startup.py`

- [ ] **Step 1: Add test that live external mode forbids direct Kiwoom construction**

```python
def test_live_external_mode_fails_closed_if_gateway_unavailable():
    service = build_service_with_unavailable_gateway(mode="real")
    status = service.get_gateway_status()
    readiness = service.get_autotrade_state()["readiness"]
    assert status["connected"] is False
    assert readiness["live_ready"] is False
```

- [ ] **Step 2: Make API-only restart the normal safe operation after Phase 3**

`scripts/session_guard.ps1` should distinguish:

```text
API restart: allowed when external gateway is connected and API process no longer owns Kiwoom
Gateway restart: blocked when live session, positions, orders, or active real engine may exist
```

- [ ] **Step 3: Update runbook and UI labels**

Operator-visible labels must say which process owns the session:

```text
gateway_owner=external
api_strategy_restart_safe=true
gateway_restart_safe=false
```

- [ ] **Step 4: Run verification**

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_api_external_gateway_startup tests.test_gateway_strategy_contract tests.test_autotrade_state_snapshot_refresh -v
powershell -NoProfile -Command ".\scripts\session_guard.ps1 -Mode ApiRestart"
```

Expected: API restart safety is based on external gateway ownership, while gateway restart remains protected.

---

## Task 9: Strategy And Calculation Runtime Reload Workflow

**Files:**
- Modify: `platform/api/web_shell_service.py`
- Modify: `platform/api/api_server.py`
- Create: `domains/recommendation/strategy_runtime_version.py`
- Test: `tests/test_strategy_runtime_restart_contract.py`

- [ ] **Step 1: Write strategy runtime version tests**

```python
def test_strategy_health_exposes_runtime_generation_and_code_version():
    payload = service.get_strategy_health()
    assert payload["runtime_generation"] >= 1
    assert payload["strategy_code_version"]


def test_runtime_reload_is_blocked_while_real_engine_is_running():
    service = service_with_engine_state("RUNNING", mode="real")
    with pytest.raises(RuntimeError):
        service.reload_strategy_runtime(confirm_reload=True)
```

- [ ] **Step 2: Add strategy version metadata**

Expose:

```text
strategy_code_version
runtime_generation
runtime_started_at
last_reload_at
reload_allowed
reload_blockers
```

- [ ] **Step 3: Support safe reload only for config/calculation surfaces**

The default safe workflow after Phase 3 is:

```text
1. edit strategy/calculation code
2. run tests
3. restart API/strategy process only
4. gateway session remains alive
5. operator verifies strategy health and gateway status
6. resume/continue autotrade if readiness passes
```

Do not hot-swap live order execution code while a real engine cycle is active. A true in-process reload endpoint is allowed only for config-like calculation surfaces and must be blocked when `mode=real` and `engine_state=RUNNING`.

- [ ] **Step 4: Run verification**

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_strategy_runtime_restart_contract tests.test_autotrade_context_contract tests.test_trade_plan_logic tests.test_intraday_execution_strategy -v
```

Expected: strategy health shows a visible runtime version, reload is blocked during real live engine execution, and API restart remains the preferred code-load path.

---

## Task 10: Final Migration Gate

**Files:**
- Modify: `docs/process/KIWOM_SESSION_GATEWAY_PLAN.md`
- Modify: `AI_CONTEXT.md`
- Modify: `docs/PROJECT_MAP.md`
- Modify: `docs/daily_history/YYYY-MM-DD.md`

- [ ] **Step 1: Run full safety gate**

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_live_holdings_sync tests.test_real_sell_safety tests.test_real_order_cancel_workflow tests.test_today_real_trade_check
.\.venv\Scripts\python.exe -m unittest tests.test_autotrade_context_contract tests.test_autotrade_state_snapshot_refresh tests.test_autotrade_start_scan_refresh
.\.venv\Scripts\python.exe -m unittest tests.test_adaptive_risk_and_execution tests.test_pending_group_exposure
.\.venv\Scripts\python.exe -m unittest tests.test_kiwoom_gateway_client tests.test_kiwoom_session_gateway_process tests.test_api_external_gateway_startup tests.test_gateway_order_safety tests.test_gateway_order_idempotency tests.test_strategy_runtime_restart_contract
```

- [ ] **Step 2: Run restart proof gate**

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\verify_gateway_restart_preserves_session.ps1 -MockGateway
```

For a real-market verification window, run only after operator approval and only in a safe maintenance window.

- [ ] **Step 3: Update durable docs**

Update `AI_CONTEXT.md`, `docs/PROJECT_MAP.md`, and `docs/process/KIWOM_SESSION_GATEWAY_PLAN.md` so future agents start from the completed split and do not rediscover old coupling.

- [ ] **Step 4: Record daily history**

Record:

```text
- what changed
- whether API restart is now session-neutral
- whether live order path moved
- verification commands
- rollback flag or fallback path
```

---

## Rollback Strategy

- If external gateway read mode fails: unset `KIWOM_SESSION_GATEWAY_URL` and use the in-process adapter in a non-live maintenance window.
- If API startup opens login windows in external mode: immediately roll back Task 3.
- If account/auth payloads lose primary session, readiness blockers, live position count, or open-order count: roll back Task 4.
- If hard preview misses duplicate/pending/sellable/cash blockers: keep live orders blocked and roll back Task 6.
- If idempotency journal cannot reconcile timeout cases: keep `KIWOM_SESSION_GATEWAY_LIVE_ORDERS=0`.

## Execution Recommendation

Use this order:

```text
Tasks 1-3: architecture split, no live behavior change
Tasks 4-5: prove API restart can be session-neutral
Task 9: make strategy/calculation updates operationally smooth
Tasks 6-8: move preview and live orders only after read split is proven
Task 10: final docs and safety gate
```

The user goal is satisfied for mid-session strategy/calculation code changes after Task 5: restart only the API/strategy runtime, keep the Kiwoom gateway alive, verify gateway status, then continue. Live order migration is deliberately later because it is the highest-loss-risk part of the split.
