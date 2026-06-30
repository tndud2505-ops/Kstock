# Long-Term Autotrade Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a real long-term autotrade engine that coexists with the existing short-term engine using shared broker infrastructure but fully separated engine state, position ownership, and execution intent.

**Architecture:** Keep the current short-term runtime owner intact and add a sibling long-term engine service under `domains/longterm/`. The new service will build rebalance plans from the existing long-term board, persist its own runtime state, and only operate on rows tagged `strategy_scope=longterm`. Operator UI and readiness harnesses will consume dedicated long-term state and execution summaries without changing the public research-only contract.

**Tech Stack:** Python domain/application services, FastAPI endpoints, shared order/position stores, React + React Query operator UI, unittest contract suites, PowerShell/Python automation harness scripts.

---

## File Map

- Create: `domains/longterm/execution_policy_domain.py`
  - Pure long-term allocation, cap, and keep/sell threshold helpers.
- Create: `domains/longterm/rebalance_logic_domain.py`
  - Convert a long-term board into target weights and rebalance actions.
- Create: `domains/longterm/engine_service_application.py`
  - Long-term engine lifecycle, state transitions, dry-run cycle, next-session execution.
- Modify: `platform/api/web_shell_service.py`
  - Construct the long-term engine service, expose long-term state into the operator autotrade payload, and provide long-term start/stop/cycle methods.
- Modify: `platform/api/api_server.py`
  - Add `/api/longterm/state`, `/api/longterm/start`, `/api/longterm/stop`, `/api/longterm/run-close-cycle`, `/api/longterm/run-next-session-orders`.
- Modify: `KIWOMWEB/src/types/longterm.ts`
  - Add operator long-term engine state/summary types without changing public research-only board types.
- Modify: `KIWOMWEB/src/api/longtermApi.ts`
  - Add operator long-term engine API calls.
- Modify: `KIWOMWEB/src/pages/operator/AutoTradePage.tsx`
  - Fetch long-term engine state and pass control props into the panel.
- Modify: `KIWOMWEB/src/pages/operator/LongTermEnginePanel.tsx`
  - Add start/stop/readiness/execution controls and summaries.
- Modify: `scripts/today_real_trade_check.py`
  - Add long-term engine readiness and ownership-separation checks.
- Modify: `scripts/run_kiwoom_auto_prepare_forever.ps1`
  - Add long-term engine close-cycle and next-session execution dispatch hooks.
- Modify: `tests/test_longterm_api_contract.py`
  - Lock new long-term engine endpoint and safety contract.
- Create: `tests/test_longterm_engine_contract.py`
  - Lock engine state transitions, rebalance planning, and ownership separation.
- Modify: `tests/test_operator_ui_copy_contract.py`
  - Lock operator long-term engine control lane copy/structure.
- Modify: `tests/test_today_real_trade_check.py`
  - Lock long-term harness readiness summary and blocker rules.
- Modify: `docs/daily_history/2026-06-30.md`
  - Record the strategy/runtime contract change and rollback boundary.

### Task 1: Lock the New Long-Term Engine Contract

**Files:**
- Create: `tests/test_longterm_engine_contract.py`
- Modify: `tests/test_longterm_api_contract.py`

- [ ] **Step 1: Write the failing engine contract test**

```python
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.longterm.engine_service_application import LongTermEngineService


class LongTermEngineContractTests(unittest.TestCase):
    def test_default_state_is_stopped_and_board_refresh_does_not_start_engine(self) -> None:
        service = LongTermEngineService(
            board_loader=lambda force=False: {
                "strategy_scope": "longterm_research_only",
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "generated_at": "2026-06-30T18:10:00+09:00",
                "candidates": [],
                "scenario_review": {"scenarios": []},
            },
            positions_provider=lambda: [],
            orders_provider=lambda: [],
            order_submitter=lambda *_args, **_kwargs: [],
        )

        state = service.get_state()

        self.assertEqual(state["engine_state"], "STOPPED")
        self.assertFalse(state["is_active"])
        self.assertEqual(state["strategy_scope"], "longterm")
```

- [ ] **Step 2: Run the new test to verify it fails**

Run: `.\.venv\Scripts\python.exe -m unittest tests.test_longterm_engine_contract.LongTermEngineContractTests.test_default_state_is_stopped_and_board_refresh_does_not_start_engine -v`

Expected: `ImportError` or `AttributeError` because `LongTermEngineService` does not exist yet.

- [ ] **Step 3: Write the minimal engine shell**

```python
class LongTermEngineService:
    def __init__(self, *, board_loader, positions_provider, orders_provider, order_submitter):
        self._board_loader = board_loader
        self._positions_provider = positions_provider
        self._orders_provider = orders_provider
        self._order_submitter = order_submitter
        self._state = {
            "engine_state": "STOPPED",
            "is_active": False,
            "strategy_scope": "longterm",
            "last_cycle_summary": None,
            "last_execution_result": None,
        }

    def get_state(self) -> dict:
        return dict(self._state)
```

- [ ] **Step 4: Run the single test to verify it passes**

Run: `.\.venv\Scripts\python.exe -m unittest tests.test_longterm_engine_contract.LongTermEngineContractTests.test_default_state_is_stopped_and_board_refresh_does_not_start_engine -v`

Expected: `OK`

- [ ] **Step 5: Add the failing long-term API contract test**

```python
def test_longterm_state_endpoint_wraps_engine_state_with_operator_scope(self) -> None:
    class FakeService:
        def get_longterm_engine_state(self):
            return {
                "engine_state": "STOPPED",
                "is_active": False,
                "strategy_scope": "longterm",
                "start_available": True,
                "stop_available": False,
            }

    with mock.patch.object(api_server, "_get_web_shell_service", return_value=FakeService()):
        payload = api_server.longterm_state()

    self.assertEqual(payload["ok"], True)
    self.assertEqual(payload["data"]["engine_state"], "STOPPED")
    self.assertEqual(payload["data"]["strategy_scope"], "longterm")
```

- [ ] **Step 6: Run the API contract test to verify it fails**

Run: `.\.venv\Scripts\python.exe -m unittest tests.test_longterm_api_contract.LongTermApiContractTest.test_longterm_state_endpoint_wraps_engine_state_with_operator_scope -v`

Expected: `AttributeError` because `longterm_state` endpoint does not exist yet.

- [ ] **Step 7: Add the minimal endpoint stub**

```python
@app.get("/api/longterm/state", summary="Long-term engine state")
def longterm_state():
    return _ok(_get_web_shell_service().get_longterm_engine_state())
```

- [ ] **Step 8: Run both contract tests**

Run: `.\.venv\Scripts\python.exe -m unittest tests.test_longterm_engine_contract tests.test_longterm_api_contract -v`

Expected: both tests pass.

- [ ] **Step 9: Commit**

```bash
git add tests/test_longterm_engine_contract.py tests/test_longterm_api_contract.py domains/longterm/engine_service_application.py platform/api/api_server.py
git commit -m "feat: add longterm engine state contract"
```

### Task 2: Build Pure Rebalance Planning Before Live Orders

**Files:**
- Create: `domains/longterm/execution_policy_domain.py`
- Create: `domains/longterm/rebalance_logic_domain.py`
- Modify: `tests/test_longterm_engine_contract.py`

- [ ] **Step 1: Write the failing rebalance-plan test**

```python
def test_close_cycle_builds_next_session_rebalance_plan_from_core_allocations(self) -> None:
    board = {
        "generated_at": "2026-06-30T18:20:00+09:00",
        "candidates": [
            {
                "code": "005930",
                "name": "Samsung Electronics",
                "sector": "semiconductor",
                "review_bucket": "core_review",
                "longterm_score": 82.0,
                "stock_recovery_score": 75.0,
                "data_quality": "daily_cache",
                "risk_flags": [],
            }
        ],
        "scenario_review": {
            "scenarios": [
                {
                    "scenario_id": "quality_core_monthly",
                    "rebalance_interval": "monthly_review_only",
                    "allocations": [
                        {
                            "code": "005930",
                            "name": "Samsung Electronics",
                            "sector": "semiconductor",
                            "review_bucket": "core_review",
                            "target_weight_pct": 10.0,
                            "risk_flags": [],
                            "data_quality": "daily_cache",
                        }
                    ],
                }
            ]
        },
    }
    service = self._build_service(board=board, positions=[])

    result = service.run_close_cycle()

    self.assertEqual(result["engine_state"], "READY_FOR_NEXT_SESSION")
    self.assertEqual(result["rebalance_plan"]["actions"][0]["action"], "BUY")
    self.assertEqual(result["rebalance_plan"]["actions"][0]["strategy_scope"], "longterm")
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.\.venv\Scripts\python.exe -m unittest tests.test_longterm_engine_contract.LongTermEngineContractTests.test_close_cycle_builds_next_session_rebalance_plan_from_core_allocations -v`

Expected: failure because `run_close_cycle()` or `rebalance_plan` does not exist.

- [ ] **Step 3: Add minimal pure-policy helpers**

```python
def clamp_target_weight(weight_pct: float, *, max_single_weight_pct: float) -> float:
    return max(0.0, min(float(weight_pct), float(max_single_weight_pct)))


def longterm_position_owned(row: dict) -> bool:
    return str(row.get("strategy_scope") or "").strip().lower() == "longterm"
```

- [ ] **Step 4: Add minimal rebalance-plan builder**

```python
def build_rebalance_plan(*, board: dict, positions: list[dict]) -> dict:
    scenarios = ((board.get("scenario_review") or {}).get("scenarios") or [])
    primary = scenarios[0] if scenarios else {}
    allocations = primary.get("allocations") or []
    actions = []
    held_codes = {str(row.get("code") or "") for row in positions if longterm_position_owned(row)}
    for allocation in allocations:
        code = str(allocation.get("code") or "")
        if not code:
            continue
        actions.append(
            {
                "action": "HOLD" if code in held_codes else "BUY",
                "code": code,
                "name": allocation.get("name"),
                "sector": allocation.get("sector"),
                "target_weight_pct": clamp_target_weight(
                    allocation.get("target_weight_pct") or 0.0,
                    max_single_weight_pct=10.0,
                ),
                "strategy_scope": "longterm",
            }
        )
    return {
        "scenario_id": primary.get("scenario_id"),
        "actions": actions,
    }
```

- [ ] **Step 5: Wire the close-cycle method into the engine shell**

```python
def run_close_cycle(self) -> dict:
    board = self._board_loader(force=True)
    plan = build_rebalance_plan(board=board, positions=list(self._positions_provider()))
    self._state.update(
        {
            "engine_state": "READY_FOR_NEXT_SESSION",
            "is_active": True,
            "last_rebalance_plan": plan,
            "last_cycle_summary": {
                "board_generated_at": board.get("generated_at"),
                "action_count": len(plan.get("actions") or []),
                "scenario_id": plan.get("scenario_id"),
            },
        }
    )
    return {
        "engine_state": self._state["engine_state"],
        "rebalance_plan": plan,
    }
```

- [ ] **Step 6: Run the focused engine contract suite**

Run: `.\.venv\Scripts\python.exe -m unittest tests.test_longterm_engine_contract -v`

Expected: close-cycle and state tests pass.

- [ ] **Step 7: Commit**

```bash
git add domains/longterm/execution_policy_domain.py domains/longterm/rebalance_logic_domain.py domains/longterm/engine_service_application.py tests/test_longterm_engine_contract.py
git commit -m "feat: add longterm rebalance planning"
```

### Task 3: Add Operator Runtime Integration and Engine Control Endpoints

**Files:**
- Modify: `platform/api/web_shell_service.py`
- Modify: `platform/api/api_server.py`
- Modify: `tests/test_longterm_api_contract.py`

- [ ] **Step 1: Write the failing operator-state contract test**

```python
def test_autotrade_state_contains_longterm_engine_summary(self) -> None:
    service = object.__new__(web_shell_service.WebShellService)
    service.state_store = type("Store", (), {"load": lambda _self: {"engine_state": "STOPPED", "mode": "real"}})()
    service.position_service = type("Positions", (), {"list_positions": lambda _self: []})()
    service.order_store = type("Orders", (), {"list_pending": lambda _self, limit=200: [], "list_recent": lambda _self, limit=1000: [], "realized_pnl_today": lambda _self: 0.0})()
    service._load_candidate_snapshot = lambda limit=100, force=False: {}
    service._buy_window_status = lambda: (False, "")
    service.get_account_auth_status = lambda: {"connected": True, "server_mode": "real", "auth_status": "ready", "resolved_account_no": "123"}
    service._build_autotrade_readiness = lambda **_kwargs: {"live_ready": True, "live_blockers": [], "reference_snapshot_ready": True, "reference_snapshot_reason": None, "scan_fresh": True}
    service.get_longterm_engine_state = lambda: {"engine_state": "STOPPED", "start_available": True, "stop_available": False, "strategy_scope": "longterm"}

    state = web_shell_service.WebShellService.get_autotrade_state(service)

    self.assertIn("longterm", state)
    self.assertEqual(state["longterm"]["engine_state"], "STOPPED")
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.\.venv\Scripts\python.exe -m unittest tests.test_longterm_api_contract tests.test_autotrade_start_scan_refresh -v`

Expected: failure because `get_autotrade_state()` does not yet include `longterm`.

- [ ] **Step 3: Add WebShell long-term engine constructor and state wrapper**

```python
def _longterm_engine(self):
    if getattr(self, "_cached_longterm_engine", None) is None:
        self._cached_longterm_engine = LongTermEngineService(
            board_loader=lambda force=False: _get_longterm_board_for_engine(force=force),
            positions_provider=lambda: self.position_service.list_positions(),
            orders_provider=lambda: self.order_store.list_pending(200),
            order_submitter=self._submit_longterm_orders,
        )
    return self._cached_longterm_engine


def get_longterm_engine_state(self) -> dict[str, Any]:
    return self._longterm_engine().get_state()
```

- [ ] **Step 4: Add start/stop/close-cycle/next-session methods**

```python
def start_longterm_engine(self) -> dict[str, Any]:
    return self._longterm_engine().start()


def stop_longterm_engine(self) -> dict[str, Any]:
    return self._longterm_engine().stop(reason="operator_request")


def run_longterm_close_cycle(self) -> dict[str, Any]:
    return self._longterm_engine().run_close_cycle()


def run_longterm_next_session_orders(self) -> dict[str, Any]:
    return self._longterm_engine().run_next_session_orders()
```

- [ ] **Step 5: Surface the long-term summary inside `/api/autotrade/state`**

```python
longterm_state = self.get_longterm_engine_state()

return {
    ...
    "longterm": {
        "engine_state": longterm_state.get("engine_state"),
        "is_active": longterm_state.get("is_active"),
        "start_available": longterm_state.get("start_available"),
        "stop_available": longterm_state.get("stop_available"),
        "readiness": longterm_state.get("readiness"),
        "last_cycle_summary": longterm_state.get("last_cycle_summary"),
        "last_execution_result": longterm_state.get("last_execution_result"),
    },
}
```

- [ ] **Step 6: Add the FastAPI endpoints**

```python
@app.post("/api/longterm/start", summary="Start long-term engine")
def longterm_start():
    return _ok(_get_web_shell_service().start_longterm_engine())


@app.post("/api/longterm/stop", summary="Stop long-term engine")
def longterm_stop():
    return _ok(_get_web_shell_service().stop_longterm_engine())


@app.post("/api/longterm/run-close-cycle", summary="Run long-term close cycle")
def longterm_run_close_cycle():
    return _ok(_get_web_shell_service().run_longterm_close_cycle())


@app.post("/api/longterm/run-next-session-orders", summary="Run long-term next-session orders")
def longterm_run_next_session_orders():
    return _ok(_get_web_shell_service().run_longterm_next_session_orders())
```

- [ ] **Step 7: Run the backend contract suites**

Run: `.\.venv\Scripts\python.exe -m unittest tests.test_longterm_api_contract tests.test_autotrade_start_scan_refresh -v`

Expected: no failing long-term contract regressions and no short-term state regressions.

- [ ] **Step 8: Commit**

```bash
git add platform/api/web_shell_service.py platform/api/api_server.py tests/test_longterm_api_contract.py
git commit -m "feat: expose longterm engine control endpoints"
```

### Task 4: Enforce Ownership Separation and Order Submission Scope

**Files:**
- Modify: `domains/longterm/engine_service_application.py`
- Modify: `tests/test_longterm_engine_contract.py`

- [ ] **Step 1: Write the failing ownership-separation test**

```python
def test_next_session_orders_submit_only_longterm_owned_actions(self) -> None:
    submitted = []
    board = {
        "generated_at": "2026-06-30T18:30:00+09:00",
        "scenario_review": {
            "scenarios": [
                {
                    "scenario_id": "quality_core_monthly",
                    "allocations": [
                        {"code": "005930", "name": "Samsung Electronics", "sector": "semiconductor", "target_weight_pct": 10.0, "data_quality": "daily_cache", "risk_flags": []}
                    ],
                }
            ]
        },
        "candidates": [],
    }
    positions = [
        {"code": "035420", "strategy_scope": "shortterm", "qty": 3},
    ]
    service = self._build_service(board=board, positions=positions, order_submitter=lambda actions: submitted.extend(actions) or actions)
    service.run_close_cycle()

    result = service.run_next_session_orders()

    self.assertEqual(result["submitted_count"], 1)
    self.assertEqual(submitted[0]["strategy_scope"], "longterm")
    self.assertEqual(submitted[0]["code"], "005930")
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.\.venv\Scripts\python.exe -m unittest tests.test_longterm_engine_contract.LongTermEngineContractTests.test_next_session_orders_submit_only_longterm_owned_actions -v`

Expected: failure because `run_next_session_orders()` is missing or does not tag orders.

- [ ] **Step 3: Add the minimal next-session execution method**

```python
def run_next_session_orders(self) -> dict:
    plan = self._state.get("last_rebalance_plan") or {}
    actions = [dict(action) for action in (plan.get("actions") or []) if action.get("strategy_scope") == "longterm"]
    submitted = self._order_submitter(actions)
    self._state.update(
        {
            "engine_state": "RUNNING",
            "is_active": True,
            "last_execution_result": {
                "submitted_count": len(actions),
                "submitted_codes": [action.get("code") for action in actions],
            },
        }
    )
    return dict(self._state["last_execution_result"])
```

- [ ] **Step 4: Add an explicit ownership filter helper**

```python
def _longterm_positions(self) -> list[dict]:
    return [
        dict(row)
        for row in self._positions_provider()
        if str(row.get("strategy_scope") or "").strip().lower() == "longterm"
    ]
```

- [ ] **Step 5: Re-run the engine suite**

Run: `.\.venv\Scripts\python.exe -m unittest tests.test_longterm_engine_contract -v`

Expected: state, planning, and ownership tests all pass.

- [ ] **Step 6: Commit**

```bash
git add domains/longterm/engine_service_application.py tests/test_longterm_engine_contract.py
git commit -m "feat: enforce longterm execution ownership"
```

### Task 5: Upgrade the Operator UI from Display Lane to Control Lane

**Files:**
- Modify: `KIWOMWEB/src/types/longterm.ts`
- Modify: `KIWOMWEB/src/api/longtermApi.ts`
- Modify: `KIWOMWEB/src/pages/operator/AutoTradePage.tsx`
- Modify: `KIWOMWEB/src/pages/operator/LongTermEnginePanel.tsx`
- Modify: `tests/test_operator_ui_copy_contract.py`

- [ ] **Step 1: Write the failing UI contract test**

```python
def test_longterm_panel_exposes_engine_controls_and_readiness_summary(self) -> None:
    content = self.read(AUTOTRADE_LONGTERM_PANEL)
    for token in (
        "startLongTermEngine",
        "stopLongTermEngine",
        "longtermEngineState",
        "start_available",
        "stop_available",
        "last_execution_result",
        "리밸런싱 실행",
    ):
        self.assertIn(token, content)
```

- [ ] **Step 2: Run the UI contract test to verify it fails**

Run: `.\.venv\Scripts\python.exe -m unittest tests.test_operator_ui_copy_contract.OperatorUiCopyContractTests.test_longterm_panel_exposes_engine_controls_and_readiness_summary -v`

Expected: failure because those control hooks/copy do not exist yet.

- [ ] **Step 3: Add long-term engine client types and API calls**

```ts
export type LongTermEngineState = {
  engine_state: string;
  is_active: boolean;
  start_available: boolean;
  stop_available: boolean;
  readiness?: { ok?: boolean; reasons?: string[] };
  last_cycle_summary?: Record<string, unknown> | null;
  last_execution_result?: Record<string, unknown> | null;
};

export function fetchLongTermEngineState() {
  return apiRequest<LongTermEngineState>("/api/longterm/state");
}

export function startLongTermEngine() {
  return apiRequest<LongTermEngineState>("/api/longterm/start", { method: "POST" });
}

export function stopLongTermEngine() {
  return apiRequest<LongTermEngineState>("/api/longterm/stop", { method: "POST" });
}
```

- [ ] **Step 4: Fetch long-term engine state in the operator page**

```tsx
const longtermEngineQuery = useQuery({
  queryKey: ["autotrade", "longterm", "engine"],
  queryFn: fetchLongTermEngineState,
  refetchInterval: 15000,
});
```

- [ ] **Step 5: Pass control props into the panel**

```tsx
<LongTermEnginePanel
  board={longtermBoardQuery.data ?? null}
  isLoading={longtermBoardQuery.isLoading || longtermEngineQuery.isLoading}
  errorText={longtermBoardQuery.error instanceof Error ? longtermBoardQuery.error.message : null}
  engineState={longtermEngineQuery.data ?? null}
  onStartEngine={async () => {
    await startLongTermEngine();
    await queryClient.invalidateQueries({ queryKey: ["autotrade", "longterm", "engine"] });
  }}
  onStopEngine={async () => {
    await stopLongTermEngine();
    await queryClient.invalidateQueries({ queryKey: ["autotrade", "longterm", "engine"] });
  }}
  onOpenIndustry={...}
  onOpenStock={...}
/>
```

- [ ] **Step 6: Render control affordances in the panel**

```tsx
<div className="autotrade-engine-actions">
  <button type="button" onClick={onStartEngine} disabled={!engineState?.start_available}>
    장기 엔진 시작
  </button>
  <button type="button" onClick={onStopEngine} disabled={!engineState?.stop_available}>
    장기 엔진 중지
  </button>
</div>
<StatusBadge tone={engineState?.is_active ? "positive" : "muted"}>
  {engineState?.engine_state || "STOPPED"}
</StatusBadge>
```

- [ ] **Step 7: Run the UI contract and build checks**

Run:

```bash
.\.venv\Scripts\python.exe -m unittest tests.test_operator_ui_copy_contract -v
cd KIWOMWEB
npm run typecheck
```

Expected: UI contract passes and TypeScript is clean.

- [ ] **Step 8: Commit**

```bash
git add KIWOMWEB/src/types/longterm.ts KIWOMWEB/src/api/longtermApi.ts KIWOMWEB/src/pages/operator/AutoTradePage.tsx KIWOMWEB/src/pages/operator/LongTermEnginePanel.tsx tests/test_operator_ui_copy_contract.py
git commit -m "feat: add longterm operator engine controls"
```

### Task 6: Extend Readiness and Automation Harnesses

**Files:**
- Modify: `scripts/today_real_trade_check.py`
- Modify: `scripts/run_kiwoom_auto_prepare_forever.ps1`
- Modify: `tests/test_today_real_trade_check.py`
- Modify: `docs/daily_history/2026-06-30.md`

- [ ] **Step 1: Write the failing harness test**

```python
def test_readiness_blocks_when_longterm_engine_reports_ownership_violation(self) -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        cache_dir = Path(temp_dir)
        (cache_dir / "positions.json").write_text(json.dumps({"positions": []}), encoding="utf-8")
        (cache_dir / "orders.json").write_text(json.dumps({"orders": []}), encoding="utf-8")

        report = today_real_trade_check.build_report(
            base_url="http://example.test",
            cache_dir=cache_dir,
            http_request=lambda method, path, timeout: {
                "/health": {"ok": True},
                "/api/account/prepare": {"ok": True},
                "/api/account/auth-status": {"connected": True, "server_mode": "real", "auth_status": "ready", "resolved_account_no": "1234567890", "password_configured": True},
                "/api/autotrade/state": {
                    "mode": "real",
                    "engine_state": "STOPPED",
                    "start_available": True,
                    "live_trading_available": True,
                    "readiness": {"live_ready": True, "live_blockers": []},
                    "longterm": {
                        "engine_state": "ERROR",
                        "last_execution_result": {"ownership_violation": True},
                    },
                },
                "/api/autotrade/candidates?limit=100": {"ok": True, "data": []},
            }[path],
        )

    self.assertFalse(report.trade_available)
    self.assertTrue(any("long-term engine ownership violation" in blocker for blocker in report.blockers))
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.\.venv\Scripts\python.exe -m unittest tests.test_today_real_trade_check.TodayRealTradeCheckTests.test_readiness_blocks_when_longterm_engine_reports_ownership_violation -v`

Expected: failure because the harness does not inspect `state["longterm"]` yet.

- [ ] **Step 3: Add long-term readiness extraction**

```python
longterm_state = state.get("longterm") if isinstance(state.get("longterm"), dict) else {}
if bool(((longterm_state.get("last_execution_result") or {}).get("ownership_violation"))):
    blockers.append("long-term engine ownership violation was detected in the latest execution result.")
```

- [ ] **Step 4: Add long-term owner-loop dispatch hooks**

```powershell
Invoke-OwnedStep `
    -StepId "longterm_engine_close_cycle_1810" `
    -ScriptPath (Join-Path $projectRoot "scripts\run_longterm_close_cycle.ps1")

Invoke-OwnedStep `
    -StepId "longterm_engine_next_session_orders_0855" `
    -ScriptPath (Join-Path $projectRoot "scripts\run_longterm_next_session_orders.ps1")
```

- [ ] **Step 5: Add the new daily-history note**

```md
## Long-Term Execution Engine Skeleton
- Added a separate long-term engine state and control API.
- Added ownership-separated long-term rebalance planning on top of the shared broker path.
- Kept public long-term research payloads paper-only while exposing operator-only execution state.
```

- [ ] **Step 6: Run the harness contract suites**

Run: `.\.venv\Scripts\python.exe -m unittest tests.test_today_real_trade_check tests.test_gateway_launch_scripts -v`

Expected: readiness and automation-harness contracts pass.

- [ ] **Step 7: Commit**

```bash
git add scripts/today_real_trade_check.py scripts/run_kiwoom_auto_prepare_forever.ps1 tests/test_today_real_trade_check.py docs/daily_history/2026-06-30.md
git commit -m "feat: add longterm engine readiness harness"
```

## Self-Review

- Spec coverage:
  - separate long-term engine state: covered by Tasks 1 and 3
  - rebalance planning: covered by Task 2
  - order ownership separation: covered by Task 4
  - operator control lane: covered by Task 5
  - harness/readiness: covered by Task 6
- Placeholder scan:
  - no `TBD`, `TODO`, or deferred placeholders left in task steps
- Type consistency:
  - engine state uses `engine_state`, `is_active`, `last_cycle_summary`, `last_execution_result` consistently
  - execution ownership uses `strategy_scope=longterm` consistently

## Notes for Execution

- Do not change public `/api/longterm/summary` or public-web long-term payloads into execution-enabled contracts.
- Do not let short-term runtime management touch long-term-owned positions.
- Prefer adding focused files under `domains/longterm/` instead of inflating `platform/api/web_shell_service.py` with long-term-specific decision logic.
