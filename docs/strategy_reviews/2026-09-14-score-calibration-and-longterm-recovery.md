# 2026-09-14 Score Calibration And Long-Term Recovery

## Conclusion

The no-trade period was not explained by one threshold alone. Short-term
candidate totals were structurally depressed because missing lead/lag evidence
was multiplied as a bearish zero. Long-term scores existed, but scenario
allocation treated every risk label as a hard exclusion, and a changed runtime
profile invalidated the old plan without forcing a replacement inside cadence.

## Approved change

- Keep the short-term minimum score at 55.
- Use neutral 50 only for raw-zero lead/lag rows whose point-in-time status is
  `relationship_unconfirmed` or `insufficient_sample`.
- Keep confirmed `caught_up` and `relationship_departed` zeroes unchanged.
- Preserve the status in historical replay and feature tape v3.
- Allow soft long-term risk-review candidates only in the primary quality-core
  scenario and cap them at the existing small-new-buy multiplier.
- Keep data/classification, liquidity, ATR, overheat, and chase flags as hard
  exclusions; keep defensive-core strict.
- Force a new close plan after a long-term runtime-profile change, but reject a
  refreshed board that still carries the old profile.

## Evidence before implementation

- Supported short-term setups: 139.
- Raw lead/lag zero: 131 of 139; 126 were relationship-unconfirmed and 4 had
  insufficient samples. Treating only those missing-evidence rows as neutral
  produced 50 supported rows at or above 55, but only 5 also met the observed
  RR and current/wait conditions. Full observed-factor renormalization was
  rejected as too permissive.
- Long-term board: 42 candidates at or above 67 and 21 at or above 71, yet all
  scenarios allocated zero because 1,806 candidates carried at least one risk
  flag. The bounded soft-risk rule exposed 8 candidates before downstream
  account, price, plan, and execution gates.

## Safety boundary

This is candidate availability and recovery logic, not profitability evidence.
No threshold, order authority, BUY budget, price guard, broker reconciliation,
duplicate-order protection, or long-term SELL boundary is relaxed. Rollback is
the preceding source/profile/image set under the ordinary AWS BUY-fenced source
handoff.

## Verification

- Focused score, daily-factor, feature-tape, long-term scenario/engine, public
  parameter, and anomaly UI contracts: 201 passed, 2 fixture-dependent skips,
  and 12 subtests passed.
- The public release build passed. Playwright verified the scanner at desktop
  and 390px mobile widths, opened the common score settings, expanded the score
  group, and rendered the operator guide with no console warnings or errors.
- The first AWS handoff activated the target but rolled back after a transient
  account-sync audit failure. One valid strategy BUY filled during the existing
  post-release interval, so exact rollback receipt parity was impossible.
  Guarded recovery retained BUY brakes and reconciled 10 holdings with zero
  pending/working orders; the passive audit then passed ready/live-orders.
- The final live audit keeps every strict gate but now performs a bounded retry
  for transient account synchronization. Deploy/source/rollback contracts
  passed 101 tests, 6 platform skips, and 20 subtests.
- The first successful target activation exposed a second deployment-only BUY
  window: the harness released the API pause for 35 seconds although the
  scheduler already classified the morning/startup data as stale. 삼천리
  (`004690`) 1 share at 136,000 KRW filled before the scheduler restored its
  data-owned pause. This fill is not treated as score-quality evidence, and no
  compensating order was manufactured.
- The full release now requires a fresh scheduler heartbeat plus explicit
  trading-data readiness. A stale result atomically retains the API pause under
  `linux_autotrade_scheduler/public_trading_data_not_ready`; missing evidence
  fails closed. The combined deployment contracts passed 113 tests, 6 skips,
  and 20 subtests.
- Final AWS source `36b1a6421` runs on four healthy services. The corrective
  deployment preserved exactly 28 order intents, 11 holdings, zero pending
  orders, and both engines `RUNNING`. The strict audit passed ready/live-orders;
  the current scheduler-owned data pause is intentional until a qualifying
  fresh checkpoint, and the unrelated partitioned-research warning remains.
