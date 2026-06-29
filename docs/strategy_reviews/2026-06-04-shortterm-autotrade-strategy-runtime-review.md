# 2026-06-04 Short-Term Autotrade Strategy Runtime Review

## Verdict

`risky`: sells were mostly strategy-consistent, but several live buys were
suspicious and should block engine restart until reviewed.

This review used the current strategy docs, runtime logs, order cache, and
three reviewer lenses:

- `strategy-edge-critic`
- `recommendation-quality-reviewer`
- `execution-safety-reviewer`
- `qa-evidence-reviewer`

## Strategy Baseline

The short-term engine is a long-only pipeline:

- BUY-connected setups: `pullback`, `breakout`, `rebound`, constrained
  `preclose pullback`.
- SELL-connected logic: position-driven `stop_loss`, `break_even_stop`,
  `trailing_stop`, `target_1` partial, `target_2` full exit.
- CTX and live-group overlay are defensive brakes, not alpha predictors.
- `defensive` market regime still allows one new buy per cycle.
- `risk_off` is the only market regime that disables new buys.
- Stopping the engine does not automatically cancel submitted live orders.

Primary references:

- `docs/strategy_memory/SHORTTERM_AUTOTRADE_RUNTIME_GUIDE.md`
- `docs/strategy_memory/STRATEGY_CATALOG.md`
- `domains/risk/risk_service_application.py`
- `platform/api/web_shell_service.py`
- `domains/execution/execution_service_application.py`

## Confirmed Runtime Evidence

- `008060` SELL 8 shares submitted at `20750`, filled at `20800`.
- `217270` SELL 1 share submitted at `2925`, filled at `2940`.
- `120240` BUY 13 shares was submitted after the risk-exit operation began.
- `496090` BUY 3 shares was submitted after the stop request path was already
  active.
- Final checked runtime state:
  - `engine_state=STOPPED`
  - broker/account open orders 0
  - live positions 11
  - readiness blockers empty

## Findings

### P0 - No Sell-Only / No-New-Buy Brake During Risk Reduction

When the operator is reducing risk or manually exiting abnormal positions, the
engine has no sell-only latch. Code runs sell monitoring first and then later
evaluates buys in the same cycle.

Evidence:

- `platform/api/web_shell_service.py`: sell monitoring runs before the buy loop.
- `platform/api/web_shell_service.py`: buy loop still evaluates actionable
  candidates later in the cycle.
- `docs/daily_history/2026-06-04.md`: manual risk exits were followed by new
  buys.

Risk:

- The operator can ask to reduce risk, yet the system can immediately add new
  exposure.

Recommended fix:

- Add an explicit operator control or runtime latch:
  `sell_only=true` / `new_buys_paused=true`.
- Allow sells and cancel/reconcile actions while blocking new buys.
- Log `sell_only`, `risk_exit_in_progress`, and `new_buy_block_reason` every
  cycle.

Approval needed:

- This changes live buy behavior, so it needs explicit operator approval before
  implementation.

### P0 - Cancel Reconciliation Can Look Like FILLED

The cancel path can create confusing order rows where a cancellation or cancel
confirmation is represented as `FILLED`, especially when Kiwoom rows contain
`remaining_qty=0` and prior filled quantities.

Evidence:

- `domains/execution/order_store_infra.py` infers terminal status mostly from
  remaining/filled quantity.
- `domains/execution/execution_service_application.py` cancel workflow marks a
  local order as cancel requested, then waits for sync.
- Runtime evidence around `120240` produced confusing filled/cancel-related
  rows.

Risk:

- Reviewers can misread "cancelled" as "bought and filled", or the reverse.
- Audit automation becomes unreliable during fast cancel/fill races.

Recommended fix:

- Add explicit cancel-status normalization for Kiwoom order-history/open-order
  rows.
- Preserve raw and normalized fields:
  `raw_order_status`, `normalized_status`, `action`, `original_order_no`,
  `remaining_qty`, `filled_qty_total`, `cancel_requested`.
- Add tests for filled-before-cancel, fully-cancelled, and still-working.

### P1 - Stop Request Is Not A Hard In-Flight Buy Barrier

The cycle checks stop status before the buy section and after the buy section,
but the buy loop can still submit a buy if the stop request lands between
those checks.

Evidence:

- `platform/api/web_shell_service.py` checks `_stop_requested_since()` before
  candidate evaluation and again after the buy loop.
- `domains/execution/execution_service_application.py` submits the buy after
  its own preflight without checking the service-level stop request.
- Runtime showed a new buy near the stop transition.

Risk:

- Pressing stop can still allow one more buy in the active cycle.

Recommended fix:

- Re-check stop immediately before each live buy submit.
- Add a regression test: stop requested after candidate decoration but before
  broker submit must produce `BUY_SKIPPED`.

### P1 - CTX Wait Can Be Promoted To Runtime Now

A candidate with setup-level `execution_status=wait` can become
`runtime_execution_status=now` when live price enters the range. That can
override the intent of a CTX-weakened rebound wait.

Evidence:

- Strategy docs say rebound is the weakest setup and should be defensive when
  context weakens.
- Runtime evidence showed `120240` as rebound with base `wait`, then runtime
  `now`, then live buy.

Risk:

- The engine can buy a candidate the trade plan originally classified as
  "wait" because live price made it look actionable.

Recommended fix:

- For rebound, do not promote CTX-driven `wait` to `now` unless the wait reason
  is only price-position, not risk/context.
- Log `base_execution_status`, `runtime_execution_status`,
  `runtime_status_promotion_reason`, `context_weakening_score`, and
  `market_risk_off_score` for every submitted buy.

### P1 - Risk-Off Disappeared Without Clear Audit Trail

Earlier cycles showed blockers from consecutive stop-loss risk-off. Later
cycles allowed defensive-regime buys. The code supports this transition, but
the log does not explain why the stop-loss streak no longer applied.

Evidence:

- `domains/risk/risk_service_application.py` makes `consecutive_stop_losses >= 2`
  become `risk_off`.
- Runtime logs show consecutive-stop-loss blockers before later buy cycles.
- Later buy cycles were `defensive`, not `risk_off`.

Risk:

- A reviewer cannot tell whether the regime transition was valid, accidental,
  or caused by order-history reconciliation.

Recommended fix:

- Log `consecutive_stop_loss_count`, its source rows, and reset reason in every
  market-regime decision.

### P2 - Sells Were Strategy-Consistent

The observed sells were consistent with the documented sell path.

Evidence:

- `002220`, `032640`, `198080` sold via `stop_loss`.
- `008060`, `217270` were operator-requested risk exits for missing risk
  levels.
- Sell logic is position-driven and does not depend on recommendation rank.

Risk:

- Broker-native stop/target orders are still not verified; protection is
  loop-managed.

Recommended fix:

- Keep missing-risk positions visible and treat auto-managed missing-risk as a
  restart blocker until resolved or explicitly converted to manual-watch.

## Scenario Matrix

| Scenario | Expected behavior | Evidence status | Gap |
| --- | --- | --- | --- |
| Premarket, no active work | Do not start buys | partly tested | Add daily checklist log |
| Premarket, positions exist | Allow monitoring, no blind buys | partly tested | Scenario replay needed |
| 09:14 KST | Buy blocked | weak | Exact boundary test |
| 09:15 KST | Buy window opens | tested indirectly | Exact boundary test |
| 15:20 KST | Last buy window minute | weak | Exact boundary test |
| 15:21 KST | Buy blocked | weak | Exact boundary test |
| Fresh scan + no live sync | Start/buy blocked or sync refreshed first | partly tested | Direct live-submit block test |
| Stale scan + real buy | Refresh or block buy | tested | Keep |
| Stale scan + sell signal | Sell can continue if live quote exists | tested | Keep |
| Live quote missing for buy | Buy blocked | runtime evidence | Add aggregate alert |
| Live quote missing for sell | `SELL_SKIPPED` logged | tested | Add dashboard count |
| CTX strong weakness | Wait/size reduction | tested | Prevent rebound promotion |
| Live group breakdown | Block breakout/rebound | tested | Outcome review needed |
| Defensive regime | At most one small buy per cycle | code/runtime evidence | Operator wording should say still buys |
| Risk-off regime | No new buys | tested/unit | Explain reset source |
| Consecutive stop losses | Risk-off until reset is justified | weak runtime audit | Add source-row log |
| Max positions reached | New buys blocked | runtime evidence | Direct test |
| Existing position | Same-symbol buy blocked | runtime evidence | Keep |
| Per-symbol daily buy limit | Same-day rebuy blocked | runtime evidence | Keep |
| Pending buy exists | Duplicate buy blocked | tested | Keep |
| Pending sell exists | Duplicate sell blocked | tested | Keep |
| Manual risk-exit active | New buys should pause | failed/absent | Add sell-only latch |
| Stop requested mid-cycle | No further buys | failed/absent | Add pre-submit stop check |
| Cancel submitted | Keep working until broker terminal sync | tested partially | Better status normalization |
| Filled before cancel | Mark filled, not cancelled | weak | New test |
| Cancelled before fill | Mark cancelled, not filled | weak | New test |
| Gateway timeout | Reconciliation required; no retry spam | tested | Keep |
| Duplicate Gateway intent | Block duplicate active intent | tested | Keep |
| Missing stop/target auto-managed | Warn/block restart or risk-exit | runtime evidence | Stronger blocker needed |
| Missing stop/target manual-watch | Warn but do not auto-manage | runtime evidence | Keep |
| Broker account sync stale | Start/buy unavailable or auto-refresh | partly tested | Direct real-buy test |
| Order history date mismatch | Warn and require refresh | runtime evidence | Add clearer operator alert |
| Cache JSON parse failure | Audit should not silently pass | weak | Add validator/quarantine |
| Long-term board candidate | Must never autotrade | documented/test likely | Keep isolation tests |
| Breakdown-follow | Watch-only, no live short | documented | Keep |
| Preclose pullback | Only pullback, scaled half, fresh/live | partly tested | Exact near-close replay |
| Stop-loss burst | Risk-off, no new buys until reviewed | partly tested | Burst replay test |

## Logging Added In This Review

`platform/api/web_shell_service.py` now records additional fields in
`autotrade_loop` and `autotrade_decision` cycle logs:

- `positions_open`
- `market_regime`
- `cycle_buy_cap`
- `stop_requested_during_cycle`
- `live_sync_status`
- `live_sync_error`
- `actionable_count` in decision trace
- `pending_orders` in decision trace

This does not change trading behavior.

## Safety Patch Applied After Review

Applied in the same 2026-06-04 session:

1. Added a hard stop-request recheck immediately before each live buy submit.
2. Added a no-new-buy brake:
   - real sell actions in a cycle block new buys for that cycle only
   - `new_buys_paused` / `sell_only` blocks new buys until resumed
   - sells, cancels, and monitoring remain available
3. Added `/api/autotrade/new-buys-pause`.
4. Added `pause-new-buys` and `resume-new-buys` to
   `scripts/discord_autotrade_ops.ps1`.
5. Normalized Kiwoom cancel-confirm rows with `original_order_no` so they are
   not stored as `FILLED`.

Still open:

1. Add a regression test for CTX/rebound `wait` not being promoted into a buy
   when the wait reason is risk/context, not only price location.
2. Add richer audit logging for why `risk_off` becomes `defensive`.
3. Continue watching real runtime evidence after the next engine start.

## Rollback / Safety Note

Rollback path:

- Disable the manual brake with `/api/autotrade/new-buys-pause` using
  `enabled=false` or `scripts/discord_autotrade_ops.ps1 -Command resume-new-buys`.
- To revert the behavior patch, remove the pre-submit stop recheck, the
  cycle-level sell/no-new-buy guard, and the cancel-confirm normalization.
  This would restore the old behavior and is not recommended unless the new
  guard blocks valid expected buys.
