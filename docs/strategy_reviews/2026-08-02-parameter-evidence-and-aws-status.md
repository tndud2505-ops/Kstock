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
  smooths regime movement, applies account-equity-proportional target/ceiling
  and short/long share, subtracts committed exposure, and limits BUYs through a
  60-session ramp. Targets never force a BUY or SELL.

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

- Full regression suite: 1,600 tests and 114 subtests passed.
- Focused backend/UI contract suite: 306 tests and 3 subtests passed.
- KIWOMWEB and public-web TypeScript checks and production bundles passed.
- Desktop and 390px mobile rendered checks had no console warning/error or
  horizontal overflow in the modified score surfaces.
- The canonical KSTOCK pre-deploy site harness correctly failed because the
  scanner snapshot was 80.36 hours old versus the exclusive 72-hour limit.
  The site was not deployed with stale evidence.

## AWS Runtime Evidence

- Deployed staged runtime before this review: canonical commit
  `b0995d5b54ec106f19a9e85927d3ffdb536f3c79`.
- Four containers were healthy; engine `STOPPED`; API BUY pause, scheduler
  pause, and durable BUY brake present; no 2026-08-02 orders.
- The 00:30 full short-sale/lending retry failed before symbol processing when
  Kiwoom OAuth redirected to `http://api.kiwoom.com/start.html`.
- No partial v2 pair, immutable archive, or ready receipt was published. The
  02:00 and 03:30 retries and Sunday 07:00 weekly run remain scheduled.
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

## Decision

Keep the automatic checked-in fallback and every broker/order gate. Do not
describe the current profile as maximum or near-maximum profit, do not promote
the legacy harness result, and do not deploy the public bundle until current
data passes the canonical site harness. Code deployment may remain staged with
BUY brakes retained; live behavior requires current-session runtime evidence.
