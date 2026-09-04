# Runtime continuity review — 2026-09-04

review_date: 2026-09-04 KST

verdict: runtime_recovered_with_scheduler_owned_buy_pause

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
  and 09:19. By the 10:18 reconciliation both orders were `FILLED` with zero
  remaining quantity; positions had increased from eight to ten and local plus
  broker pending orders were both zero.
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
- The first production recovery pipeline ran with every live-order flag forced
  off and refreshed the 2026-09-03 market data, but correctly stopped when one
  symbol (`082640`) still ended at 2026-08-31 while 1,982 symbols ended at
  2026-09-03. It did not publish an incoherent feature tape.
- The bounded `post_close` recovery then completed at 11:08 KST. It published
  all 1,983 coherent scan/detail/chart artifacts with no quarantined stock,
  anomaly coverage 1,849 collected plus 134 explicitly excluded, and fresh
  long-term research for 1,983 symbols. The one mismatched daily calendar kept
  the last-known-good 2026-08-31 public simulation tape with
  `orders_authorized=false`; Cloudflare deployment completed and the public
  page advanced from the stale 09/02 release to the 09/04 10:58 collection
  stamp backed by the 2026-09-03 completed market session.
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
- Final rebased recovery regression passed 800 tests, nine skipped, and 42
  subtests. Both frontend TypeScript typechecks, Python compilation, Bash
  syntax validation, and `git diff --check` passed.

## Interpretation

- Today cannot be certified as a normal trading session. Two orders were
  submitted and both filled while `trading_data_ready=false`. The fixed gate is
  now deployed, so the active engine remains available for position and SELL
  monitoring while a scheduler-owned pause blocks every new BUY.
- Runtime service, identity, account, scheduler, public-data, and broker/local
  reconciliation receipts are recovered. The remaining BUY pause is an
  intentional safe state: the failed morning/startup trading-data checkpoints
  have not been replaced by a qualifying same-session checkpoint. It was not
  manually released or reinterpreted from the later public-only recovery.
- The current issue is operational DNS, not evidence that recommendation
  thresholds or the restored short-sale score should be loosened.

## Final guarded deployment and v3 release

- Source handoff completed on AWS at exact commit
  `5cfb2dfe8f1238774de7d4e7fb622cb1a269de1f`. All five services are healthy,
  carry that OCI revision, and both shared-network-namespace collectors point
  to the current `public-api` container. The final runtime audit has no critical
  failure; its only warning is the older 2026-08-30 partitioned-research run.
- The deployed anomaly snapshot is `kiwoom-rest-anomaly-v3`, dated
  2026-09-03, with snapshot ID
  `836c9612668657f8b3a2b90ceb88731e87617f0cd4ef30b21ac9bfdbf0c5a254`.
  It contains 1,983 risk rows, 1,849 collected rows, 134 explicit source
  exclusions, and source API IDs `ka90012`, `ka20068`, `ka10014`, and
  `ka10015`.
- The sealed static export accepted all 1,983 stock detail/chart artifacts with
  zero quarantine. Its source tree SHA-256 is
  `06ac689afeacece4e9f7e02569dfca8a4b4053a4c396eb14fb45ee37e9d1c6fa`;
  the sealed dist SHA-256 is
  `d86edbdb16a0c14473cbd5856d0e08f44228f610df05edb3f48cdc7531eb9c31`.
  Browser smoke verified all nine settings and the explicit 0-100 risk-score to
  0-10 research-deduction mapping.
- Cloudflare deployment completed at
  `https://b07ea794.kiwom-public-web.pages.dev`. Production
  `https://www.kstockclock.com/anomaly` serves the same v3 surface and 1,983
  rows. A production stock-detail read confirmed the chart payload carries
  short evidence, lending evidence, v3 risk score, coverage/confidence, and the
  bounded research deduction.
- Final broker/API reconciliation confirms both 2026-09-04 BUYs are `FILLED`
  with zero remaining quantity: 041460, 282 shares at 3,535 KRW; 208140, 434
  shares at 2,300 KRW. There are ten synchronized positions, zero broker open
  orders, zero local pending/working orders, and two current-session submitted
  intents. Submission alone remains insufficient as fill proof; the API rows
  carry the terminal `ka10076` fill evidence.
- At 13:45 KST the short-term engine was active in account-sync/warm-up cycles,
  its last cycle and broker sync were fresh, and it was `sell_only=true` under
  `public_trading_data_not_ready`. The long-term engine was `RUNNING`, its
  scheduler owned both close and next-open events, and today's open cycle had
  already produced zero orders from two HOLD rows.
- The 13:50 preclose preparation started on schedule as a full scan with
  `orders_allowed=false`. Its HTTP work was still running at the final read;
  the independent scheduler heartbeat and API health probes stayed fresh, so
  the 14:40 rerank outcome remains delegated to the read-only heartbeat rather
  than being inferred early.

## Next checks

- Keep the reconciled 09:17 and 09:19 `FILLED` rows tied to the ten-position,
  zero-pending broker/local receipt and continue position/SELL monitoring.
- Keep the scheduler-owned new-BUY pause until its existing readiness contract
  observes a qualifying current-session pipeline; do not force-release it from
  the 11:08 public-only recovery receipt.
- Keep the successful v3 public release and its one-symbol simulation-tape
  fallback visible as separate facts. The simulation tape remains dated
  2026-08-31 and carries `orders_authorized=false`.
- 13:50 and 14:40: verify preclose preparation and exact live-quote rerank.
- 16:20 and 19:00: verify the public retry and one exact-session reconcile.
- 18:05 and 20:30/20:45: verify the long-term close cycle and outcome/cost
  evidence work.

## Safety boundary

- No cancel, test order, broker credential change, Docker-daemon restart, or
  manual BUY-pause release was performed.
- Two collector services were recreated, a production public pipeline was
  started with order flags off, and API plus durable new-BUY brakes were engaged
  during recovery. The guarded handoff cleared only deployment/durable recovery
  state after exact receipts; the scheduler-owned data pause remains the live
  rollback boundary for new BUYs.
