# Automatic Premarket Parameter Application Review

Date: 2026-07-31 KST

verdict: `needs_evidence`
deploy_decision: `defer_live_deployment`

## Decision

The manual parameter approval/apply switch is retired. At 08:20 the private
scheduler automatically prepares one dated short/long runtime profile. The
exact consensus profile must pass the all-lane promotion gate; otherwise both
lanes use the complete checked-in fallback. Parameter application does not
grant broker or order authority.

## Confirmed implementation

- Weekly bounded search covers short RS/pattern/quality/anomaly/trade values and
  long score/portfolio values with coordinate and deterministic interaction
  profiles.
- Selection uses training/validation/test walk-forward segments, minimum unseen
  evidence, five-fold minimum, 60% consensus, and re-evaluates the exact
  consensus profile on every outer test segment.
- Long research combines 1/3/6-month outcomes at 20/50/30 and requires return
  and benchmark evidence in every horizon.
- Runtime profiles validate current session, config/fingerprints, configured
  value domains, and cross-field constraints.
- Daily market strength and net equity derive target exposure and daily/5/20-
  session BUY caps. Missing, stale, preview-only, or unapplied policy makes both
  short- and long-term BUY capacity zero.
- Long-term state/rank/anomaly cannot sell. A trim/exit also requires minimum
  holding evidence and an explicit price trigger. No production trigger
  producer exists yet, so automatic long-term SELL remains disabled.

## Canonical evidence

Final config fingerprint:
`6f7b10ee981bb7c1034f6093f4bb96a0afb0e7de0f5d13a38c54de65c30b37a9`

- 429 short and 368 long candidate profiles
- 17,821 short observations from only 71 current bullish symbols
- seven short folds; three had enough unseen evidence
- consensus ratio 0.333333
- exact-consensus OOS objective mean -35.016362
- raw RS, pattern, point-in-time anomaly, and WAIT completeness: zero
- long-term observations/folds: zero
- promotion: `rejected`; `live_apply_allowed=false`
- active runtime result: `fallback_applied`

This bounded sample is not a global or near-global optimum proof. The adapter
also does not replay the real account position lifecycle, fills, stop/target/
trailing exits, cash, reservations, overlapping holdings, or rolling budgets.

## Deployment boundary

No AWS deployment, service restart, or live order was performed. The regular
session had ended, the broker/account readiness audit was unhealthy, the source
worktree was heavily dirty, and the canonical evidence rejected promotion.
Before the next deployment, verify an exact source commit, current-session
fallback/profile artifact, passive broker/account/pending-order readiness, and
the 08:20 -> 08:40 -> 09:01 sequence.

## Next evidence

1. Point-in-time 946-symbol raw score and anomaly dataset.
2. Account-ledger simulator with fills, cash, reservations, positions, stop,
   target, trailing, costs, and daily/5/20-session budgets.
3. Nested walk-forward plus locked holdout and plateau/sensitivity selection.
4. Long 1/3/6-month benchmark outcomes.
5. Production long-term price-trigger producer with end-to-end tests.
