# Long-Term Autotrade Engine Design

**Date:** 2026-06-30

**Status:** approved design draft

## Goal

Promote the current long-term lane from `research_only / paper_only` close-review
automation into a real long-term autotrade engine that can coexist with the
existing short-term engine without sharing execution state, order ownership, or
position-management intent.

## Why This Change Exists

The current repository already has:

- a real short-term autotrade engine
- a long-term research board with industry-first stock review
- a dual-lane operator UI that visually separates short-term and long-term

What it does **not** have yet is a true long-term execution engine. The long-term
lane currently refreshes research data after the close, but it does not own
start/stop state, execution authority, or rebalance orders.

The user intent is now explicit: both short-term and long-term should run as
automatic trading engines.

## Product Decision

Use **shared broker/order/position infrastructure with separated engine state and
strategy scope**.

This means:

- short-term and long-term share the same Kiwoom session, gateway, order submit
  path, order store, and position store
- short-term and long-term do **not** share engine state, execution loops,
  position-management logic, or cash-budget ownership
- every position and order created by the long-term engine must carry
  `strategy_scope=longterm`
- every position and order created by the short-term engine must continue to
  carry `strategy_scope=shortterm` or the equivalent existing short-term marker

This is the safest path because it preserves the proven broker integration while
making it impossible for the short-term engine to accidentally manage long-term
positions or the long-term engine to accidentally flatten short-term trades.

## Strategy Scope

The long-term engine philosophy for v1 is:

- **industry-first**
- **stock recovery inside the selected industry**
- **neutral risk posture**
- **daily close re-evaluation**

The engine is not an intraday momentum trader.

The engine should:

- evaluate industries after the cash close using the long-term board
- rank stocks inside selected industries by recovery quality and stability
- rebalance slowly
- avoid same-day intraday chase behavior

## Trading Behavior for V1

### Rebalance Rhythm

The long-term engine will evaluate every weekday after the close and may emit a
rebalance decision for the next session.

V1 execution timing:

- run the long-term analysis after market close
- compute the desired target portfolio from official end-of-day data
- place next-session orders during the following allowed execution window

This keeps the engine honest to the "daily close re-evaluation" rule and avoids
pretending that official close-based ranking can also trade at that same close
without look-ahead ambiguity.

### Buy / Hold / Sell Principles

Buy when:

- the industry is inside the allowed long-term states
- the stock remains inside the allowed review bucket
- the stock recovery quality clears the scenario threshold
- risk limits by sector, symbol, and total engine budget are still available

Hold when:

- the industry remains acceptable
- the stock is no longer a top add candidate but still remains above the
  long-term minimum keep threshold
- there is no forced exit reason

Sell or reduce when:

- the industry falls below the allowed state floor
- the stock drops below the long-term minimum keep threshold
- sector concentration exceeds the cap after a new rebalance
- the engine target weight falls materially below the current held weight

### Neutral Risk Posture

Neutral means:

- no leverage
- no averaging down ladder
- no intraday rescue buys
- capped sector concentration
- capped single-name concentration
- rebalance through target weights instead of aggressive all-in rotations

## Coexistence Contract with the Short-Term Engine

### Shared

- Kiwoom external gateway session
- broker order submit/cancel path
- order store persistence
- position store persistence
- account auth and cash snapshot inputs

### Separate

- engine state
- execution loop
- candidate selection logic
- risk budget
- buy/sell ownership
- monitoring summaries
- readiness gates

### Required Ownership Rule

Short-term may manage only short-term-owned rows.

Long-term may manage only long-term-owned rows.

Shared persistence rows must therefore be queryable by `strategy_scope`.

Any stop-loss, target, partial-profit, or exit rule that is short-term specific
must never be applied to long-term positions.

Any long-term rebalance trim or exit must never mutate short-term positions.

## State Model

There are two levels of state.

### Engine State

The long-term engine gets its own runtime state keys:

- `longterm_engine_state`
- `longterm_engine_active`
- `last_longterm_cycle_at`
- `last_longterm_cycle_summary`
- `last_longterm_cycle_error`
- `last_longterm_rebalance_plan`
- `last_longterm_execution_result`

Proposed engine states:

- `STOPPED`
- `SCHEDULED`
- `ANALYZING_CLOSE`
- `READY_FOR_NEXT_SESSION`
- `SUBMITTING_REBALANCE`
- `RUNNING`
- `PAUSED`
- `ERROR`

### Position / Order State

Every persisted long-term order and position needs:

- `strategy_scope=longterm`
- `engine_id=longterm`
- rebalance metadata such as target weight, source scenario, and industry key

This is how the shared stores remain physically shared while behavior stays
logically separated.

## Backend Design

### New Domain Units

Create focused long-term execution units instead of forcing the short-term
engine file to absorb everything.

Proposed units:

- `domains/longterm/engine_service_application.py`
  long-term engine lifecycle, cycle execution, readiness checks
- `domains/longterm/rebalance_logic_domain.py`
  convert board/scenario output into target allocations and rebalance actions
- `domains/longterm/execution_policy_domain.py`
  budget caps, sector caps, keep/sell thresholds, next-session order rules
- `domains/longterm/position_view_domain.py`
  scope-filtered views over shared positions/orders

### Integration Boundary

The current short-term runtime owner remains `platform/api/web_shell_service.py`.

V1 long-term execution should integrate there as a sibling service, not as a
branch inside the short-term cycle logic.

That means:

- keep short-term cycle code untouched as much as possible
- instantiate a long-term engine service with the shared dependencies
- expose long-term API methods through dedicated wrapper methods

## API Design

### New Endpoints

Add dedicated long-term engine endpoints:

- `GET /api/longterm/state`
- `POST /api/longterm/start`
- `POST /api/longterm/stop`
- `POST /api/longterm/run-close-cycle`
- `POST /api/longterm/run-next-session-orders`

`/api/longterm/refresh` remains the board-building endpoint and should not be
treated as "engine start".

### Existing Autotrade State

The operator `/api/autotrade/state` payload should gain a summarized long-term
section so the unified console can render both engines together without adding a
second top-level polling workflow.

Recommended shape:

- `longterm.state`
- `longterm.start_available`
- `longterm.stop_available`
- `longterm.readiness`
- `longterm.last_cycle_summary`
- `longterm.last_execution_result`

This keeps the current single-console UX while preserving engine separation.

## UI Design

The existing `LongTermEnginePanel` is a display lane. It becomes a real control
lane.

### Add

- start button
- stop button
- engine state badge
- readiness summary
- latest rebalance summary
- target allocation preview
- latest execution result

### Keep

- industry-first explanation
- scenario summary
- stock review workspace

### Do Not Add in V1

- manual micro-order controls
- intraday chart-based long-term execution widgets
- short-term style target-1 / target-2 UI

The long-term lane should look slower, more portfolio-like, and more deliberate
than the short-term lane.

## Automation / Harness Design

The current owner loop already runs long-term close refresh after market close.

V1 changes:

- keep the close refresh
- add a long-term engine close-cycle step after the board refresh
- add a next-session execution step inside the morning harness

Suggested loop ownership:

- after close:
  - `run_longterm_close_refresh.py`
  - `run_longterm_close_cycle.py`
- next morning:
  - `run_longterm_next_session_orders.py`

The harness must verify:

- long-term engine state is not stale
- last rebalance plan exists when expected
- long-term execution did not touch short-term-owned positions
- runtime source hash and long-term engine contract match local source

## Migration Rules

The repository currently guarantees:

- `paper_only=true`
- `autotrade_eligible=false`
- `live_trading_approved=false`

These cannot simply disappear everywhere at once.

Migration rule:

- keep research endpoints and public-safe long-term payloads paper-only
- add execution-enabled fields only to the operator long-term engine state and
  engine-specific execution payloads
- do not change public-web long-term routes into live-trading surfaces

This avoids breaking the public/research contract while enabling operator-side
execution.

## Error Handling

The long-term engine must fail safely.

Required safety behavior:

- if the board is stale, do not submit rebalance orders
- if next-session rebalance plan is missing, morning execution must no-op
- if long-term readiness is incomplete, keep state as `PAUSED` or `ERROR`
- if a position/order ownership mismatch is detected, abort the long-term cycle
- if order submission partially fails, persist exact failed symbols and keep the
  remaining state inspectable

## Testing Strategy

Minimum required coverage:

- long-term engine state transitions
- rebalance-plan generation from a board
- ownership separation across shared positions/orders
- API contract for `/api/longterm/state/start/stop`
- operator UI contract for long-term control surface
- harness contract for after-close and next-session steps

Critical regression tests:

- short-term engine must ignore long-term positions
- long-term engine must ignore short-term positions
- long-term board refresh alone must not imply long-term engine started
- public long-term endpoints must remain research-only

## Non-Goals for V1

- tax-aware optimization
- multi-account support
- same-close execution using official close ranking
- long-term intraday tactical overlay
- live public-web exposure of long-term execution authority

## Recommended Implementation Order

1. Add long-term engine state model and operator-facing state API.
2. Add rebalance-plan builder with no live order submit.
3. Add shared-store ownership filtering by `strategy_scope`.
4. Add long-term start/stop and close-cycle execution.
5. Add morning next-session order submission.
6. Upgrade the operator long-term panel from display to control surface.
7. Extend harness and readiness verification.

## Acceptance Criteria

The work is only complete when all of the following are true:

- the operator can start and stop the long-term engine independently
- the long-term engine can generate a next-session rebalance plan
- the long-term engine can submit only long-term-owned orders
- the short-term engine never manages long-term-owned positions
- the unified operator console shows both engines without conflating their
  runtime state
- the harness can detect long-term engine stale state, failed execution, and
  ownership-crossing bugs before market use
