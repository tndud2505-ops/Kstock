# Review Curriculum

## Entry evidence follow-up

Use the [original-fact and outcome contract](entry-evidence-and-performance.md)
to review approved policy changes prospectively. Separate observed new-policy
episodes from original-order-only historical restorations. First resolve the
legacy ledger residual, missing BUY/cost fields and one remaining-quantity
mismatch described in the corrected October29 review. Then compare type/score/
condition groups across non-overlapping cohorts and multiple market conditions,
with actual costs or clearly labelled estimates. No elapsed-week or fixed small
sample count proves edge; insufficient evidence means maintain the approved
multiplier. This research does not apply policies automatically.

Last updated: 2026-07-31

This file contains only open hypotheses and the next bounded review work.
Completed evidence belongs in `docs/strategy_reviews/` and
`docs/strategy_reviews/review-index.md`.

## Active Review Task

- Task: Determine whether the continuous premarket profile improves opportunity
  without manufacturing trades or worsening drawdown.
- Current verdict: `needs_evidence`.
- Evidence required:
  - at least three complete short-term walk-forward folds
  - raw RS gap/similarity, pattern, WAIT-distance, and point-in-time anomaly
    inputs for every optimized path
  - long-term 1/3/6-month returns with benchmark series
  - account-ledger replay with cash, marks, quantities, pending BUY
    reservations, both strategy scopes, costs, and rolling budgets
- Safety boundary: do not infer live readiness from config/payload flags or
  stored profile data alone. Keep exposure, sizing, SELL, broker, and order
  authority unchanged until the 08:20 decision is explicit and readiness
  failure remains fail-closed through zero caps plus a cleared consumer marker.
- Success signal: unseen folds and account-ledger replay show net-of-cost
  improvement with no unexplained dead parameters, worse drawdown, or forced
  activity, followed by explicit live approval.

## Current Evidence Gaps

- WebShell activates/stages the runtime profile, consumes it for candidate
  scoring/gates, and forwards effective short-term/allocation values through
  execution to risk without authorizing orders. Runtime, deploy verification,
  and focused tests use the same profile, but the older decision remains stale.
  Readiness failure zeroes BUY caps, clears the policy/consumer marker, and makes
  real start fail closed while leaving candidate state stored. The preview now
  derives live application from the consumer marker; whole-state rollback remains
  a separate consistency choice.
- Runtime-profile validation now checks identity/fingerprints, configured search
  domains, lane semantics, and cross-field constraints. Retain these regression
  gates; non-fallback live use still requires point-in-time evidence and an
  aligned authority record.

- The first 17,821-row short replay produced one evaluable fold, not three.
- The unseen short test segment was negative and the long-term outcome set is
  absent.
- Reconstructed short-sale/lending history lacks verified point-in-time
  publication availability.
- Public deployment readiness is separate from strategy evidence and must not
  be used as proof of edge.

## Candidate Next Tasks

1. Capture complete raw short-term score/anomaly inputs and rerun at least three
   walk-forward folds with fees and slippage.
2. Build long-term 1/3/6-month candidate and benchmark outcomes without turning
   research rank into an order signal.
3. Add account-ledger replay for combined short/long exposure, pending orders,
   daily/rolling budgets, and unused-capacity diagnostics.

## Update Rules

- Keep one active task and no more than three candidate tasks.
- Move completed or failed work to a dated strategy review and update the
  review index.
- Keep hypotheses separate from approved live behavior.
