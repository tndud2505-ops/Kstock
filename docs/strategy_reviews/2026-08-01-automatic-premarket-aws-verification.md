# Automatic Premarket And AWS Verification Review

Date: 2026-08-01 KST

Verdict: `needs_evidence`

## Decision

The common calculation universe is dynamic. The observed count for the latest
snapshot was 946, but no production or test rule may require 946. Scanner, RS,
recommendation, short-sale/lending, long-term, simulation, anomaly public and
private artifacts, and the execution allowlist must use the exact current code
membership and fingerprint.

The automatic parameter framework is implemented, but the present evidence
does not justify a non-default live profile or a maximum-profit claim. Both
lanes must use the complete checked-in fallback until every promotion gate
passes.

## Independent Review Findings

- Strategy edge critic: bounded coordinate plus deterministic interaction
  search and chronological walk-forward exist. An optional account-ledger
  replay now models cash, reservations, pending and filled BUYs, concurrent
  holdings, costs, stop, partial target 1, target 2, trailing, and maximum
  holding exits. The canonical evidence adapter does not yet supply complete
  ledger/equity-curve inputs, so it is still not a proven account-PnL optimizer.
- Recommendation quality reviewer: the latest run had 429 short and 396 long
  candidates. Short evidence had six evaluated folds out of seven but only
  0.166667 exact-profile consensus and negative OOS results. Long observations
  remain zero.
- Execution safety reviewer: profile application does not authorize an order.
  Missing/stale premarket results, profile-fingerprint mismatch, anomaly schema
  damage, membership mismatch, account-auth failure, or live-sync failure keep
  new BUY blocked.
- QA evidence reviewer: fixed `900`/`946` runtime expectations were removed
  from the relevant morning/anomaly gates. Arbitrary dynamic membership and
  corrupt public/private v2 artifacts are covered by regression tests.
- Research source reviewer: the official Kiwoom OAuth contract returns a JSON
  token. AWS instead returned HTTP 200 with an empty HTML body during the
  observed failure, so no symbol-level v2 collection evidence was produced.

## Implemented Corrections

1. Long-term internal fallback-weight groups remain normalized to 1.0.
2. Short and long lanes must share one anomaly subprofile and fingerprint.
3. Parameter effectiveness distinguishes PnL, selection, score, and label-only
   changes; a label-only mutation is not promotion evidence.
4. The anomaly collector writes a new running diagnostic before OAuth, retries
   bounded non-JSON OAuth responses, redacts credentials, and replaces stale
   success state when login fails.
5. The private scheduler invokes complete public/private v2 validators and
   exact current membership checks.
6. If 08:20 preparation was missed, the scheduler applies the full same-session
   checked-in fallback before engine start rather than starting with an
   unverified or stale profile.
7. Scheduler, API consumer, active artifact, and deploy verifier require the
   same profile fingerprint.
8. The public site default artifact is regenerated from the executable policy;
   UI exposes only integrated maximum deduction for anomaly risk.
9. Private rollback restores the prior execution/allowlist/scheduler/runtime
   environment as well as tagged images, retains all new-BUY brakes, and leaves
   a durable rollback-required marker for the next source-alignment audit.
10. Incomplete, ambiguous, or numerically overflowing anomaly subprofiles can
    no longer pass atomic promotion or escape the checked-in fallback path.
11. Deployment examples no longer carry a fixed 900-row floor. Production
    release now compares the exact canonical, runtime-scan, anomaly, simulation,
    and frozen execution-allowlist memberships and fingerprints.
12. A same-count but different-membership simulation cache is rejected instead
    of being reused as current evidence.
13. The daily layer keeps the weekly score profile as its anchor, tightens entry
    score/count gates immediately on market deterioration, and relaxes only in
    bounded daily steps. Recommendation cache identity includes the daily
    policy and overlay fingerprints.
14. Equity-proportional allocation subtracts conservatively valued holdings and
    working BUY reservations from the target gap. Missing position or order
    valuation fails closed, target/ceiling excess makes new-BUY capacity zero,
    and no target level authorizes a forced SELL.
15. Short-sale and lending collection now attempts every member of the active
    dynamic universe. Successful public/private v2 pairs are archived
    immutably before latest files are replaced. Public/private membership must
    be unique, exactly identical, and match its recomputed fingerprint; the
    completed three-file archive is promoted with one atomic directory rename.
16. The evaluation harness exposes account net return and drawdown only when a
    complete ledger and aligned equity curve exist. Ledger completeness alone
    never permits a near-maximum claim. Eligibility is limited to the bounded
    evaluated search and additionally requires exhaustive candidate coverage,
    bounded regret, profile identity, and an independent passing holdout.
17. The executable daily BUY hard cap is the minimum of the curve's policy
    limit, target notional divided by the ramp sessions, remaining target gap,
    and ceiling room.
    For 20,000,000 KRW from zero exposure, strengths 25/75/100 begin at about
    50,000/183,333/233,333 KRW rather than 200,000/600,000/800,000 KRW.
18. Staged activation now writes a durable in-progress guard and a
    `release_ready` receipt before releasing the durable brake. The engine stays
    stopped through validation, then starts in real mode only while the API BUY
    pause is engaged. After an `activated` receipt is written, the guard is
    cleared and the API pause is released last. systemd `ExecStopPost` restores
    the durable brake when SIGKILL/OOM leaves the guard; a retry repeats every
    gate. A receipt no-op requires current commit/container identity and real
    released-brake state.
19. Anomaly collection defaults to the latest completed KRX session rather
    than the calendar date. An atomic premarket receipt binds the public/private
    v2 pair to exact membership, snapshot identity, policy versions, and file
    hashes. A valid Friday receipt lets Monday 06:20 skip only the expensive
    anomaly recollection; the current scan, export, build, and quality gates
    still run.

## Current AWS State

- AWS source is fast-forwarded to
  `eebe578f84d4d12af9344ec7e8769f7a59b723cf`. Trading API and scheduler were
  verified directly on that commit; public API and morning pipeline were
  rebuilt from the same checkout and contain the new archive/collection code.
  All four containers are healthy.
- Private deployment completed in `stage-only` mode. The engine is `STOPPED`,
  and the stage-owned scheduler pause, durable file BUY brake, and API BUY pause
  remain engaged. The rollback-required marker was cleared only after the
  verified stage succeeded.
- OAuth collection was blocked during Kiwoom's 2026-08-01 13:00-22:00 KST
  all-service maintenance window. Redirects are now classified as
  `oauth_protocol_redirect` and are never followed into an HTML success.
- The new stage submitted zero orders; the 2026-08-01 journal also contains
  zero newly submitted orders. A semantic fingerprint of the deployed public
  parameter defaults matches the checked-in artifact.
- Post-maintenance refresh first ran at 22:10 KST; retries remain at 22:30,
  23:30, and 03:30. Weekly precompute is scheduled for Sunday 07:00 KST. Idempotent staged
  activation attempts are scheduled for Monday 08:30, 08:38, and 08:50 KST;
  any failed gate retains all BUY brakes.
- The one-off collection/retry units have three-hour timeouts and the activation
  attempts have one-hour timeouts. The durable weekday activation timer is now
  installed, enabled, and active; its next run is Monday 08:30 KST.
- The read-only quick-public replacement succeeded, but its final strict audit
  returned `account_auth_not_ready`, `live_sync_stale`, and
  `position_monitoring_not_active` during the weekend. It reported three
  positions, zero pending orders, and zero orders today. These blockers prevent
  staged activation rather than authorizing a BUY.
- The inspected execution allowlist contained 946 symbols, but that value is an
  observed dynamic membership result, not a configured count or test target.
- The 22:10 timer fired, but OAuth still returned a maintenance-page HTTP 302.
  Bounded confirmation failed in `rest_daily_core` before any symbol request;
  no v2 pair, archive, receipt, or partial publication was created. Read-only
  retries were added for 22:30 and 23:30 while the existing 03:30 retry remains.
  The pipeline lock prevents overlapping full runs.

## Automatic Weekly Evidence Input

- The Sunday scheduler now rebuilds `cache/trading_parameter_harness_input.json`
  from the current short-term replay base, the long-term point-in-time review
  log, daily price caches, and account snapshot artifacts before it runs the
  weekly harness. A builder exception rejects the weekly result; an older input
  is never reused after that failure.
- Active membership remains data-derived. The current local source happened to
  contain 946 codes and produced 237,214 short observations, but neither value
  is a configured requirement.
- The scheduled form records source hashes, observation counts, provenance,
  and blockers while referencing the short-term base directly. It does not
  duplicate the observations into the input JSON; the resulting local input
  was 6,168 bytes.
- Long-term promotion remains unavailable: the review log has zero point-in-time
  reviews, and the required benchmark caches and fully matured +21/+63/+126
  session outcomes do not exist. The adapter excludes missing, partial, or
  rewritten evidence rather than filling it with zeroes or present-day fields.
- New long-term review snapshots now preserve and re-verify the exact source
  membership, feature, price, and source-snapshot fingerprints, all raw scoring
  inputs, signal close/date, and benchmark identity. Existing reviews are not
  retroactively upgraded; future snapshots can mature into valid 1/3/6-month
  observations.
- Candidate-specific account replay and independent optimizer holdout evidence
  also remain unavailable. Global order and position snapshots are diagnostic
  only, so the builder explicitly writes `needs_evidence`, zero evaluated
  optimizer candidates, and a closed promotion gate.
- A completed account or optimizer claim supplied inside the same harness input
  is treated as untrusted and downgraded to incomplete. The current code has no
  normal promotion path until an internal candidate-specific replay and
  independently produced holdout artifact are implemented.
- A builder exception now returns `ok=false`; the Sunday marker is not written,
  so the bounded 07:00-12:00 retry window remains available. CLI use also
  rejects simultaneous embedded short observations and a short-term base path.
- A harness exception or missing promotion artifact follows the same failure
  contract and cannot create the Sunday success marker.
- The operator UI now says that the automatic profile covers short/long score
  and entry parameters. It no longer describes the allocation curve or ramp as
  searched parameters; those remain validated checked-in defaults.

## Release Gate

Private activation and BUY-pause release require, in order: valid OAuth JSON,
fresh paired anomaly v2 artifacts, exact dynamic membership parity, a
current-session all-lane profile with four-way fingerprint parity, account and
working-order reconciliation, and a clean strict AWS audit. No fixed count,
spending target, score target, or stored profile may bypass these gates.

Final verification passed 1,561 Python tests plus 114 subtests. Two legacy
day-cycle fixtures initially lacked the new receipt; after they were corrected,
the affected 92-test set and the clean full rerun passed. The prior verification
also passed both web applications' TypeScript checks,
the operator production build, and HTML validation. The public production
bundle compiled, but route-shell publication correctly rejected stale scanner
data. The real harness still
rejected promotion: 429 short profiles over 237,214 observations produced
0.166667 consensus and -19.72955% average OOS net return, while 396 long
profiles had zero long-term observations.

The later automatic-input and point-in-time writer changes passed a clean
1,584-test regression plus 114 subtests. The operator TypeScript check, HTML
validation, Python compilation, and whitespace checks also passed.
