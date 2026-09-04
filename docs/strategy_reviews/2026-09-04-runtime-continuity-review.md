# Runtime continuity review — 2026-09-04

review_date: 2026-09-04 KST

verdict: recovery_in_progress

## Evidence window

- Read-only AWS runtime and scheduler inspection beginning at 08:42 KST
- Passive full and private-scope audits
- Container, systemd, scheduler-heartbeat, account-sync, engine, order-journal,
  long-term plan, and public deployment receipts
- Direct production reads of `https://www.kstockclock.com/data/manifest.json`,
  `scan-snapshot.json`, and `anomaly-summary.json`

## Confirmed runtime facts

- All five AWS containers were running and healthy with `unless-stopped`.
  Host `main`/`HEAD`, OCI revision, embedded source commit, and execution pin
  all matched `3270532221a85d82f0a534c60723f53638a19073`.
- The private audit reported `ready=yes` and `live-orders=yes`. Authentication,
  account resolution, and the financial snapshot were ready. Eight positions,
  zero pending orders, and a normal 08:41 account sync/cycle were observed.
- At 09:02 the short-term context was live and its sync/cycle was fresh and not
  stalled, but the engine remained `PAUSED`/`PRICE_WARMUP` with
  `trading_data_ready=false`. The engine later moved to `RUNNING` even though
  that public-data flag was still false. It submitted two BUY orders at 09:17
  and 09:19. At the 09:23 check one order was fully filled and the other was
  still working; positions had increased from eight to nine.
- The long-term engine was `RUNNING/active`. The 2026-09-03 18:06 close event
  completed successfully, found that the 20-session cadence was not due, and
  retained the 2026-08-28 plan. Both plan rows were `HOLD`, so actionable
  actions and ledger submissions were zero. The 2026-09-04 09:01:30 open event
  ran successfully, skipped those same two non-actionable rows, and recorded
  `submitted=0`, `rejected=0`, and a completed marker with an empty ledger.
- Long-term double opt-in flags were enabled. The 08:22 stored common policy,
  active allocation, runtime-profile, and consumer fingerprints matched and
  reported `orders_ready=true`. The order-time 09:01 receipt nevertheless
  recorded `premarket_allocation_unavailable`, `fallback_used=true`,
  `orders_ready=false`, a null policy/fingerprint, and zero BUY caps. Code
  inspection confirmed that the allocation provider re-ran a raw-state private
  fingerprint check against an already projected API state that intentionally
  omits those raw fields, so valid projected readiness always failed.

## Confirmed continuity failure

- The 2026-09-03 post-close public pipeline and the 2026-09-04 08:35 morning
  attempt both failed immediately at `fixed_ip_preflight`.
- Both allowlisted IP-check endpoints failed inside the two collector
  containers with `Temporary failure in name resolution`. Host DNS, host HTTP,
  and DNS in newly created ordinary containers were healthy.
- The fault was stale shared-network-namespace attachment, not the Docker
  daemon resolver. `morning-pipeline` and `public-research-scheduler` still
  referenced a deleted `public-api` container ID after that owner service had
  been recreated. Recreating only the two dependent services rebound both to
  the current `public-api` namespace and restored DNS without restarting Docker,
  `trading-api`, or `trading-scheduler`.
- The morning scheduler heartbeat was fresh but its last result had `ok=false`.
  The trading-data checkpoint was not reached and
  `last_autotrade.trading_data_ready=false`.
- The 08:20 short-term profile was retained from a 2026-08-25 promoted result.
  The ordinary reuse path enforces an age under seven days, while the
  `last_promoted` reuse path validates the envelope/profile but not its age and
  then reseals it for the current session. This is a confirmed code/policy
  mismatch. The applied 10/10/80 profile is not profitability proof: its
  evidence recorded cumulative return `-3.44%`, maximum drawdown `-13.07%`,
  win rate `44.44%`, and average trade return `-0.359%` over 99 trades.
- The active-engine branch of the autotrade scheduler recorded
  `trading_data_ready=false` and returned without engaging a BUY pause. The
  engine's narrower scan path could then become active and submit BUYs. This is
  a confirmed execution-gate hole, not a normal no-signal session.
- Production remained on the release generated at 2026-09-02 08:19 KST:
  scanner 2026-09-02 08:10, long-term 2026-09-02 08:10, anomaly
  2026-09-02 07:53 with anomaly session 2026-09-01, and 1,983 scanner rows.

## Long-term evidence limitation

- The long-term point-in-time capture reported `evidence_ready=0/1982`, with
  price evidence dated 2026-09-02, benchmark coverage `0/7`, and no official
  score input. This is an evidence block, not permission to infer a weak or
  strong recommendation result.
- The scheduler implementation exposes the 09:01-09:10 open window but no
  separate documented 08:55 ensure or 09:30 catch-up path. An overnight
  `STOPPED` or `ERROR` state therefore has a self-heal continuity gap that
  should be reviewed separately after the current recovery.

## Recovery actions

- At 09:22 the API new-BUY pause was engaged with an operational recovery
  owner. A separate durable BUY-brake file was then installed. SELL and position
  monitoring remained enabled; neither observed BUY order was cancelled.
- Under the runtime recreation lock, only `morning-pipeline` and
  `public-research-scheduler` were force-recreated. Both returned healthy and
  their network-mode owner matched the current `public-api` container.
- A single production recovery pipeline was started with every live-order flag
  forced off. `fixed_ip_preflight` passed. Its daily stage accounted for all
  1,983 symbols with 1,979 refreshed, three reused, zero failures, and one
  explicitly handled insufficient-history/public-chart fallback. The anomaly
  collection stage was still running when this review entry was updated.
- The scheduler now pauses new BUYs whenever the engine is active but public
  trading data is not ready. It auto-releases only a pause carrying the exact
  scheduler-owned reason and owner; operator and deployment pauses are retained.
- Weekly-profile reuse now shares one under-seven-day freshness predicate across
  normal loading, last-promoted loading, same-session retention, and marker
  validation. A stale resealed marker is rejected and replaced by the safe
  fallback.
- The long-term allocation provider now consumes the projected
  `runtime_parameter_consumers_current` result instead of applying a private
  raw-state check to the projection.
- Deployment and real-runtime harnesses now verify that both shared-netns
  services reference the exact active `public-api` container and recreate the
  dependents whenever the namespace owner changes.
- Relevant recovery suites passed: 316 tests, four skipped, and 29 subtests;
  the public anomaly/settings contracts added another 50 tests and three
  subtests. Both frontend TypeScript typechecks passed.

## Interpretation

- Service liveness and private account authority were healthy at the review
  point, but the complete system was not healthy. Public-data failure must stop
  every new BUY while allowing existing-position SELL monitoring; production
  did not enforce that boundary for an already active engine.
- Today cannot be certified as a normal trading session. Two orders were
  submitted while `trading_data_ready=false`; one was filled before the
  recovery brakes were installed. Normalization requires a successful current
  pipeline, exact broker/local order reconciliation, deployment of the fixed
  gate, current-session profile/readiness receipts, and only then a controlled
  brake release.
- The current issue is operational DNS, not evidence that recommendation
  thresholds or the restored short-sale score should be loosened.

## Next checks

- 09:01-09:10: completed safely with two non-actionable skips and zero order
  attempts; deploy and verify the corrected projected readiness check.
- Reconcile the 09:17 and 09:19 BUYs against broker history, local pending
  orders, holdings, and the order journal before either BUY brake is released.
- Complete the current production pipeline and verify the new manifest/session
  from both the runtime and public site.
- Deploy the scheduler, freshness, long-term, and shared-netns fixes through the
  source-handoff harness, retaining both BUY brakes through strict audit.
- 13:50 and 14:40: verify preclose preparation and exact live-quote rerank.
- 16:20 and 19:00: verify the public retry and one exact-session reconcile.
- 18:05 and 20:30/20:45: verify the long-term close cycle and outcome/cost
  evidence work.

## Safety boundary

- No cancel, test order, broker credential change, Docker-daemon restart,
  trading-service restart, or BUY-brake release was performed.
- Two collector services were recreated, a production public pipeline was
  started with order flags off, and API plus durable new-BUY brakes were engaged.
  Those brakes remain the rollback boundary until deployment and reconciliation
  receipts are complete.
