# Three-week no-trade root-cause review — 2026-08-03

review_date: 2026-08-03 KST

verdict: risky

## Evidence checked

- AWS `cache/orders.json` summarized from 2026-07-13 onward
- AWS `cache/rest_live_orders.sqlite3` durable broker-intent journal
- AWS current `/api/autotrade/state` and `/api/autotrade/candidates`
- AWS `shortterm-simulation-summary.json` for 2026-07-02 through 2026-07-31
- dated AWS runtime reviews for July 23, July 27, July 30, August 1, and August 2
- current score, trade-plan, preflight, runtime-profile, and BUY-count-cap code

## Confirmed from code

- Candidate weights change ranking composition. They do not create a minimum
  number of trades and do not bypass setup, score, risk/reward, stop, price,
  account, authorization, or broker gates.
- `maximum_new_buys_per_day` and `maximum_new_buys_per_cycle` are upper caps,
  not target counts or minimums.
- Runtime parameter application explicitly returns `orders_authorized=false`.
  Order authority remains a separate live-execution contract.
- A normal candidate must use pullback, breakout, or rebound, meet the active
  minimum score and 1.5 risk/reward threshold, and pass live preflight before
  it can become actionable.

## Confirmed from runtime or cache

- From 2026-07-13 onward, `orders.json` contains 212 local order-attempt rows:
  one July 21 live-test row and 211 July 27 rule-engine BUY rows. There are no
  later strategy-order rows.
- The durable REST broker journal contains one July 21 `kstock-live-test-buy`
  submission for one share of `012860`. It is not an autonomous strategy trade.
- Of the 211 July 27 strategy attempts, 209 were `ORDER_NOT_AUTHORIZED` and two
  were rejected before a verified broker submission. The dated July 27 review
  confirms that ordinary short-term BUY authority was then limited to `012860`
  while the two actionable candidates were outside that allowlist.
- The current profile is `fallback_ready`, with candidate weights
  RS/pattern/quality `50/35/15`. The learned weekly overlay was rejected as
  `weekly_overlay_runtime_profile_not_validated`; the fallback was applied.
- Current market strength is 63.052. The daily overlay permits at most two new
  BUYs per day and one per cycle. Those are nonzero caps, not obligations.
- The current candidate funnel has 86 bullish rows but zero preflight-ready and
  zero actionable rows. Sixty-four rows have no supported trade setup, fifteen
  have an explicit score-below-threshold block, and three have a blocked
  execution status. After close, all 86 also lack the required live quote and
  are outside the BUY window.
- The same published July replay window produces 22 modeled trades from
  July 13 through July 31: pullback 4, rebound 13, breakout 5. This replay does
  not prove live edge, but it proves that the strategy model itself was not a
  zero-signal model during that period.

## Confirmed from tests

- Existing tests prove that weights reach scoring and that runtime BUY-count
  values clamp maximum counts. They do not prove full-session AWS uptime or a
  broker submission.
- The prior deployment work passed the focused runtime/profile/harness suites,
  but passing code paths did not establish three weeks of live opportunity.

## Not confirmed

- A complete minute-by-minute live funnel for every trading session; the
  retired unbounded debug logs were deleted after their useful bounded facts
  were extracted.
- That lowering score, stop, or risk/reward gates would improve returns.
- That the July replay's modeled entries would have been executable at live
  prices or profitable after fees and slippage.

## Strategy findings

- The user's intended policy, "allow a small amount of trading," was encoded
  only as nonzero maximum caps. It was not encoded as an evidence-backed
  minimum activity objective.
- The automatic learner is not currently supplying learned weights. It fails
  closed to `50/35/15` because the weekly overlay lacks validated account-ledger
  and holdout evidence.
- The present scanner-to-trade-plan conversion is sparse: 64 of 86 current
  bullish rows have no pullback, breakout, or rebound setup. This is the main
  strategy-quality bottleneck to investigate before relaxing safety gates.

## Execution findings

- The largest confirmed historical live-path failure was authority, not score:
  July 27 produced actionable candidates and repeated BUY attempts, but the
  sealed live authorizer rejected them.
- July 23 and July 30 reviews also show token, pipeline, account snapshot,
  engine-state, and commit-identity failures. August 1-2 staging intentionally
  kept the engine stopped and BUY brakes engaged.
- Therefore the three-week period was not three weeks of a continuously healthy
  strategy choosing not to trade. It was mostly unavailable or fail-closed
  execution, plus some sessions with no actionable candidate.

## Failure modes

- Ranking weights can appear "applied" while the promoted learner is actually
  rejected and the checked-in fallback is active.
- Maximum trade counts can be mistaken for minimum activity targets.
- Repeated local BUY attempts can look like strategy activity while the sealed
  authorizer prevents every broker submission.
- A green container or successful scan can hide a zero-actionable candidate
  funnel or a blocked order-authority layer.

## Required verification

1. Capture one bounded funnel per trading session: scan count, supported setup,
   score pass, RR/stop pass, live-price pass, actionable, authorizer accepted,
   broker submitted, and filled.
2. Require three consecutive full trading sessions with current account,
   profile, scan, CTX, and execution authority before judging trade frequency.
3. Replay the unsupported-setup and score-gate populations separately with
   fees/slippage before proposing any threshold relaxation.
4. Treat a broker-journal submission/fill as the only execution proof; do not
   count local rejected rows as trades.

## Recommended next action

- Keep current risk and broker gates unchanged.
- Add a bounded no-trade watchdog/report that raises an operator alert after
  one session without a complete execution funnel and escalates after three.
- Build a shadow-only candidate-conversion experiment for the 64 unsupported
  setups. Promote nothing until replay and live shadow evidence show acceptable
  drawdown and false-positive rates.

rollback_condition:

- Any proposed activity increase must be abandoned if it requires bypassing
  account freshness, live quote, stop, risk/reward, idempotency, allowlist, or
  broker reconciliation gates, or if shadow replay worsens drawdown materially.

memory_or_doc_update:

- Recorded that the long no-trade period is a live execution-funnel mismatch,
  not proof that the scoring model generated no opportunities. No live trading
  behavior or gate was changed in this review.
