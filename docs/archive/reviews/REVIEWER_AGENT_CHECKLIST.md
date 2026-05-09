# Reviewer Agent Checklist

Date: `2026-05-05`
Reviewer owner: `Pauli`
Chief rule: no autotrade workstream closes before reviewer approval

## Verdict format

Every review must return one of:

- `approved`
- `rework`
- `blocked`

And must include:

- target workstream
- files or runtime path checked
- what was verified
- exact unmet item when not approved

## Mandatory review loop

1. Owner agent implements inside owned files.
2. Owner agent reports changed files and visible/runtime behavior.
3. Reviewer validates with runtime/API behavior, not code shape only.
4. Chief routes `rework` until every critical item passes.

## Global autotrade rule

Reviewer must reject any claim of `safe`, `production ready`, or `fully live ready` if:

- order sync is incomplete
- fill sync is best-effort only
- live blockers are hidden
- submitted and filled are conflated

## State-machine checks

- Engine states exist and are used:
  - `STOPPED`
  - `INIT_DATA_LOADING`
  - `ACCOUNT_SYNCING`
  - `BUILDING_SNAPSHOT`
  - `PRICE_WARMUP`
  - `READY`
  - `RUNNING`
  - `PAUSED`
  - `STOPPING`
  - `ERROR`
- Start enters bootstrap states before `RUNNING`.
- Buy window closed state results in `PAUSED`, not silent buy execution.
- `GET /api/autotrade/state` matches persisted engine state after start/stop/mode actions.
- `STOPPING` or `STOPPED` does not imply live working orders were cancelled unless cancellation actually happened.

## Time-window checks

- New buy is blocked before `09:15`.
- New buy is blocked after `15:00`.
- Position exit monitoring can still run while buy window is blocked.
- UI surfaces the buy-window reason.

## Candidate-pipeline checks

- Full-market snapshot refreshes on `15` minute cadence.
- Recommendation candidate pool is separate from active watch targets.
- `wait` candidate remains watch-only until runtime price moves into entry range.
- Only `runtime_execution_status == now` enters the buy queue.
- `chase_forbidden` candidates are excluded from active watch and buy queue.
- `breakdown_follow` is not treated as a long-entry setup.

## Watch-level checks

- `WATCH_NONE`, `WATCH_SLOW`, `WATCH_MEDIUM`, `WATCH_FAST` are meaningfully distinct.
- Holdings and submitted orders are promoted to fast watch.
- UI does not show every recommendation as equally watched.
- Watch counts match backend payload.

## Risk and preflight checks

- Daily loss limit blocks new buys.
- Max open positions limit blocks new buys.
- Max daily new positions limit blocks new buys.
- Per-symbol buy-per-day limit blocks new buys.
- Consecutive stop-loss limit blocks new buys.
- Same-group exposure is penalized or blocked.
- Snapshot staleness blocks new buys.
- Stop width validation blocks invalid setups.
- Target/stop ordering validation blocks invalid setups.
- Suggested position size is not ignored in quantity calculation.
- Stop width contributes to quantity calculation.
- Strategy multiplier contributes to quantity calculation.
- ATR/volume/drawdown penalties contribute to quantity calculation.
- One cycle can open at most one new position.

## Account and order-sync checks

- Runtime account credentials remain memory-only.
- Runtime credentials override env credentials when present.
- Real overview resolves account number and auth readiness honestly.
- Paper mode orders persist as `FILLED`.
- Real mode accepted orders persist as `SUBMITTED`.
- Submitted real orders do not instantly create filled positions.
- Submitted real sells do not instantly erase positions.
- Duplicate submitted buy and sell orders are blocked.
- Reviewer explicitly notes whether live fill sync is event-driven or best-effort only.
- Reviewer checks that `chejan -> open orders -> order history -> holdings` reconciliation order is preserved.
- Reviewer checks that partial fills remain working orders until `remaining_qty == 0`.
- Reviewer checks that `sellable_qty` is surfaced separately from total holding qty when available.
- Reviewer checks that live sync timestamps are exposed for chejan, open orders, order history, and positions.

## UI checks

- UI centers on engine, account, recommendation pool, watch queue, positions, and orders.
- UI shows exact live blockers.
- UI shows working live order count.
- UI warns that stop does not cancel live working orders when that is true.
- UI distinguishes recommendation pool from active watch.
- UI distinguishes submitted orders from filled orders.
- UI distinguishes filled quantity from remaining quantity.
- UI distinguishes total holding quantity from sellable quantity.
- UI does not label `wait` as immediate buy-ready.
- UI remains usable with larger holdings/order counts.

## Documentation checks

- `AUTOTRADE_RECOMMENDATION_AND_RISK_LOGIC_2026-05-05.md` reflects the current target architecture.
- Open gaps are documented honestly.
- Reviewer must reject if docs overstate live readiness.

## Reject conditions

Reviewer must return `rework` if:

- code changed but runtime behavior still contradicts the design
- a `wait` candidate can still be bought without runtime entry confirmation
- live submitted orders are shown as complete fills
- stop action misleads the operator about working live orders
- live blockers are hidden or vague
- empty/error/blocked states look like valid content

Reviewer must return `blocked` if:

- the broker runtime cannot provide required account/order contracts
- fill synchronization required for safe real-money behavior does not yet exist
- the requested feature would require a cancellation or chejan path not implemented in backend
