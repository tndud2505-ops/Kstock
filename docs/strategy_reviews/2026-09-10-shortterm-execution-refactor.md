# 2026-09-10 Short-Term Execution Refactor Review

## Decision

Implement the user-approved execution changes while preserving CTX, the sealed
candidate weights `50/10/25/15`, live short/loan deduction `0`, broker authority,
and the existing pullback/breakout/rebound setup ownership.

Verdict: **code and contract ready for guarded deployment; profitability remains
needs_evidence**.

## Implemented contract

- Structural target 1 uses the nearest valid MA20, box upper, 20/60/120-session
  high, or breakout measured move. Structural RR below `1.5` makes the candidate
  watch-only. `1.5R/2.5R` is fallback only when no valid structural level exists.
- Final quantity is never raised by target exposure, target position count, or
  the economic minimum. General orders are independently capped at
  `1,000,000 KRW`; preclose scaling cannot re-uplift.
- Filled SELL proceeds restore rolling net-BUY capacity from the next actual KRX
  session, using fill time and explicit strategy scope. Same-day, unfilled,
  missing-fill-time and unscoped SELL receives no lane credit.
- New BUY freshness is 30 minutes and all new BUY ends at 15:15. Protective SELL
  monitoring remains through 15:20.
- Protective stale SELL repricing uses 60 seconds, begins only before 15:15,
  waits for exact original-order cancellation reconciliation, and does not turn
  cancellation quantity into a fill.
- Terminal SELL evidence records holding observations, MFE, MAE and target status.
  No maximum-holding forced exit was added.

## Independent review findings resolved

- Connected OHLC 20/60/120-session highs so fallback targets do not ignore an
  immediate visible resistance such as E1's recent high.
- Enforced one-risk-unit spacing between target 1 and target 2 when structural
  levels are nearly identical.
- Changed SELL recycling from submission date to fill date and removed the
  unsafe hardcoded short-term scope for unscoped/manual holdings.
- Added strict cancellation matching through `original_order_no`, retained the
  original broker order number, and ignored cancellation-derived fake fills.
- Added the 15:15 cancel/reprice cutoff and owner-scoped pause release after a
  fresh terminal live sync.
- Made future scan and preclose timestamps fail closed.
- Added a no-symlink, inode-checked ownership handoff for `cache/orders.json` so
  host-side broker reconciliation cannot fail solely because the root-running
  trading container last replaced the journal file.

## Scenario evidence

Thirteen existing public-stock artifacts were replayed from their stored 120-bar
charts: `013580`, `007770`, `025000`, `017940`, `014440`, `002760`, `072870`,
`032560`, `004780`, `007310`, `003230`, `082640`, and `096610`.

- Every generated target stayed above entry and target 2 stayed above target 1.
- Every static `now` plan had RR at least `1.5`.
- `025000`, `017940`, `002760`, `072870`, and `032560` were correctly held at
  `wait` because the nearest structural resistance offered less than `1.5R`.
- The source data was scanned on September 8, 2026 and is stale for live BUY on
  September 10, 2026. The scenario run validates deterministic logic only; it
  does not authorize an order or prove future return.

## Verification and rollback

Focused strategy, execution, broker-cancel, budget, freshness, preclose and
current-stock scenario tests must pass before source handoff. Deployment uses the
ordinary BUY fence, engine quiescence, exact broker/local pending reconciliation,
four-service health checks, source/profile/candidate identity, zero deployment
orders and schedule restoration.

Rollback restores the prior exact source and sealed `50/10/25/15` profile while
keeping new BUY paused until broker/local orders and runtime consumers reconcile.
Protective SELL monitoring remains available during rollback.
