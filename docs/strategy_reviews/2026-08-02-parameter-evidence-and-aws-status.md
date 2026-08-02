# Parameter Evidence And AWS Status Review — 2026-08-02

verdict: `needs_evidence`

## User Meaning

The system must not target a fixed number of symbols or a fixed KRW purchase
table. Recommendation, RS, anomaly, simulation, long-term research, and entry
authority start from the same dynamically measured common universe. Weekly
research chooses score and trade parameters; the daily lane adjusts exposure
and BUY capacity from current market strength, account equity, holdings, and
working BUY reservations.

## Weight Search Contract

- Weekly short search covers RS internals, pattern components and adjustments,
  quality ranges and weights, outer RS/pattern/quality weights, anomaly windows
  and maximum deduction, minimum score/RR/WAIT, and activity limits.
- Weekly long search covers industry/stock/liquidity scoring internals and outer
  weights plus watch/core/add/hold/trim/exit, position, name, sector, rebalance,
  and minimum-holding parameters.
- Candidate generation is a bounded coordinate-plus-interaction search, not a
  global exhaustive optimizer. The checked-in profile is always a candidate.
- The final test-sized period is sealed before development folds are built.
  Fold winners and the exact consensus profile are chosen without it; the fixed
  consensus profile is then evaluated once on the final holdout and against the
  checked-in baseline.
- Legacy results without `final_holdout` are rejected. Both short and long lanes
  must pass together; one lane cannot be promoted alone.
- Daily preparation does not refit score weights. It derives market strength,
  smooths regime movement, applies the weekly-selected account-equity-
  proportional target/ceiling curve, short/long share, and 20/40/60/80-session
  ramp, subtracts committed exposure, and derives the bounded daily score/count
  overlay. Targets never force a BUY or SELL.
- A separate shared weekly search evaluates market-risk/breadth/CTX weights,
  target-curve scale, defensive BUY-pace reductions, short/long share, ramp
  sessions, and bounded daily score/count response on one candidate-specific
  combined account ledger. It is promoted atomically with the exact short and
  long score profiles that produced its replay evidence.
- Complete immutable premarket and close journals are the only canonical source
  for future account-replay windows. Raw snapshots are never combined after the
  fact. Daily windows chain only when equity, cash, universe, policy, positions,
  pending reservations, and their fingerprints are continuous.
- The private clock captures the premarket anchor at 08:10 and the close replay
  window at 18:10, after the independent 18:05 long-term PIT/close cycle. A
  rejected diagnostic remains retryable; incomplete evidence never creates the
  canonical file or success marker.

## Long-Term Evidence Repair

The 18:05 scheduler now captures point-in-time long-term evidence independently
from engine activation and order authority. Scheduled capture force-refreshes
the board, records every dynamically eligible candidate, and requires exact
eligible/captured/ready counts. It stores actual held state, holding sessions,
price exit/trim confirmation, rebalance due state, and sessions since rebalance.
Missing context, stale provenance, duplicate/incomplete evidence, or zero
candidates cannot create the success marker. The evidence adapter no longer
converts missing values silently to `false` or `0`.

This repairs future collection only. The current journal still has zero mature
long-term observations. KOSPI/sector benchmark caches and exact +21/+63/+126
trading-session outcomes must accumulate before long-term promotion can pass.

## Public And Operator UI

- The operator label now says `주간 탐색·장전 적용`, matching Sunday research
  and daily 08:20 application instead of implying a full simulation every
  morning.
- Public Scanner/Simulation identify `주간 검증값` versus `검증 기본값`.
- Public Scanner and RS leaderboard read deployed RS gap/similarity defaults
  instead of fixing them at 70/30; missing values retain the safe 70/30
  fallback.
- The only exposed anomaly control remains maximum deduction 0–10. Internal
  short/lending weights stay research parameters and anomaly never directly
  creates a SELL.

## Verified Results

- Initial parameter/journal checkpoint: 1,683 tests and 114 subtests passed.
- The corresponding read-only safety audit found no P0/P1 at that checkpoint. Its focused
  producer/journal/scheduler/promotion checks passed 149 tests and the final
  scheduler/journal recheck passed 69 tests.
- The internal bounded-search integration reaches
  `automatic_promotion.live_apply_allowed=true` without accepting an external
  success declaration. The final holdout remains selection-blind.
- Real-shaped short and long research intents produce candidate-specific
  hypothetical fills and ledger PnL without being represented as broker orders.
  Complete zero-candidate sessions remain in the inactivity objective, and
  production input rejects direct-file evidence that bypasses canonical journal
  validation.
- If the Sunday artifact is unavailable, the first KRX trading session may run
  one 05:40 catch-up with a 07:20 cutoff. It never delays the 08:10 journal or
  08:20 fallback, and it has no broker/order/engine authority.
- KIWOMWEB TypeScript and production build passed. The public-web TypeScript and
  Vite bundle passed, then the deployment shell generation correctly failed on
  stale scanner evidence.
- Desktop and 390px mobile rendered checks had no console warning/error or
  horizontal overflow in the modified score surfaces.
- The canonical KSTOCK pre-deploy site harness correctly failed because the
  scanner snapshot was 80.36 hours old versus the exclusive 72-hour limit.
  The site was not deployed with stale evidence.

## AWS Runtime Evidence

- Deployed staged runtime before the current shared-search implementation:
  canonical commit `87fa75bc`.
- Four containers were healthy; engine `STOPPED`; API BUY pause, scheduler
  pause, and durable BUY brake present; no 2026-08-02 orders.
- The 00:30 full short-sale/lending retry failed before symbol processing when
  Kiwoom OAuth redirected to `http://api.kiwoom.com/start.html`.
- No partial v2 pair, immutable archive, or ready receipt was published. The
  02:00 and 03:30 retries also failed before symbol processing on the same
  maintenance redirect. Existing v1 files stayed byte-identical, daily orders
  remained zero, and all BUY brakes remained present. A dated 05:30 post-
  maintenance retry is scheduled; it does not create a permanent fixed-count
  or duplicate-universe schedule.
- Private staged rebuild reached exact commit `cf6c2ef7`; all four containers
  were healthy, the engine and BUY brakes remained stopped/engaged, and daily
  orders remained zero. Cold autotrade state assembly took 34–36 seconds, so
  the 30-second staged verification timed out safely. The verification-only
  bound was raised to 60 seconds before the final rerun.
- The original staged-only AWS harness then exited 0 on `87fa75bc`. Host,
  execution commit pin, and trading container matched exactly; all four
  containers were healthy, the engine was stopped, every BUY brake was present,
  the scheduler was in `weekend_wait`, and the daily order count was zero.
  Public deployment remained blocked by stale scanner evidence.
- The hardened automatic evidence/runtime change was then staged on exact
  `bbbc19b9`. The original stage-only harness exited 0 with zero submitted
  orders and retained brakes. At 05:21 KST the host, execution pin, and trading
  container matched; all four containers were healthy, engine `STOPPED`, API
  pause and durable/file BUY brakes present, daily orders zero, and the 05:30
  collection timer still waiting. Public deployment was not attempted.
- The new short research endpoint correctly returned HTTP 503 for its stale
  snapshot. The long endpoint returned a complete read-only 945-candidate
  snapshot with exact membership fingerprint equality. The observed count is
  runtime evidence only and is not a configured contract.
- A later fresh collection completed for one dynamically derived common
  universe. It observed 946 members, short-sale coverage 903/946, and lending
  balance coverage 946/946. Public/scoring v2 artifacts, their exact hash
  receipt, and the immutable PIT archive were published atomically under the
  same membership fingerprint. This observed count is not a fixed gate.
- The Sunday 07:00 weekly precompute completed with 58,652 short observations
  and zero mature long observations. Its `needs_evidence` verdict and five
  blockers correctly prevented non-fallback promotion; no maximum- or
  near-maximum-profit claim is supported.
- Deployment and public-source defects found by real staging were corrected:
  all four shared-source services are now rebuilt, exact OCI/source revision is
  verified, rollback restores each prior service and commit atomically, failed
  restaging disables activation, provenance lives outside `/app`, and source
  cleanliness compares content rather than read-only Git-index timestamps.
- Exact `1de63fdf` staged successfully on all four healthy AWS services with
  engine inactive, all BUY brakes retained, and zero orders. Fresh static
  export completed 946/946 rows with zero failures, built 987 route shells, and
  passed module quality with zero issues. Optional unavailable anomaly metrics
  remain null rather than zero; non-null values retain strict type, finite, and
  range checks. That pre-release checkpoint passed 1,701 tests plus 114
  subtests; it is superseded by the final strict-release result below.
- The canonical site harness later passed. Cloudflare production deployment
  `55335620-9f02-437d-a389-95829109cf10` serves the exact anomaly v2 artifact
  hash from `https://kstockclock.com`, including the loan methodology route.
  Publication did not alter the engine, systemd activation timers, BUY brakes,
  or order counts.
- The release attempt exposed two additional pipeline defects: cache reuse
  still ran the scanner/API exporter, and direct-file quality invocation lost
  the `scripts` module path. The follow-up implementation makes cache-only
  release an external-data/API-zero path, uses module invocation, derives new
  collection membership from the canonical reference instead of the prior
  release, and seals every static data file in a full-tree receipt verified
  against both source and `dist/data`.
- Final strict-release hardening added the explicit R -> validated scan -> A
  transition, removed import-time prior-scan count coupling, isolated release in
  `compose.public-release.yaml`, pinned Wrangler, and rechecks the complete
  deploy bundle tree before upload and deploy retry. The final repository run
  passed 1,718 tests, 1 skipped test, and 114 subtests in 227.36 seconds.
- Final source `b1bc8c4e` is staged on four exact-source healthy services with
  the engine stopped, all BUY brakes retained, and zero new orders. A real
  `deploy_cached --deploy` run verified the 1,902-file source/dist receipt,
  recorded zero external market-data calls, skipped all collection/API export
  stages, and completed pinned-Wrangler deployment at
  `https://6de1dc7d.kiwom-public-web.pages.dev`. The public domain retained
  HTTP 200 and exact anomaly artifact hash parity.

## Decision

Keep the automatic checked-in fallback and every broker/order gate. The new
path can select and atomically apply a validated profile, but no real profile is
yet maximum or near-maximum-profit evidence because complete future journals
and long-horizon outcomes have not accumulated. Do not promote the legacy
harness result. The current public bundle passed the canonical site harness and
was published with exact artifact-hash parity. Code deployment remains staged
with BUY brakes retained; next-session live behavior still requires
current-session 08:20 runtime evidence.
