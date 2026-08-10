# 2026-08-11 Relative-Winner Grid Review

review_date: 2026-08-11

evidence_checked:
- checked-in outer-weight search configuration and exact profile builder
- sealed internal walk-forward/OOS report contract
- operator canary packaging and Monday 08:20 reuse path
- focused strategy, runtime-profile, scheduler, and policy tests

confirmed_from_code:
- The recent window remains exactly 63 completed trading sessions.
- The external search now evaluates every positive 10-point RS/pattern/quality
  combination summing to 100: 36 grid profiles plus the exact
  33.3/33.3/33.4 baseline, 37 evaluations total.
- Each outer component can reach 80; quality is no longer capped at 30.
- A non-positive canary result can be packaged only when net return and
  objective are both strictly higher than the sealed baseline and maximum
  drawdown is not worse.
- Absolute drawdown above 20%, stale v1 reports, identity mismatch, resource
  failure, or runtime-consumer mismatch still applies the complete fallback.
- Parameter packaging does not authorize an order and the canary remains
  limited to four positions and one new BUY per day and cycle.

confirmed_from_tests:
- Exact 36-profile 10-point simplex, quality maximum 80, and separate fallback.
- Negative relative winner accepted; lower return or worse drawdown rejected.
- Old v1 canary report rejected by the scheduler.
- Existing runtime, policy, search, walk-forward, and scheduler contracts pass.

confirmed_from_aws:
- The fresh v2 worker evaluated the canonical 946-symbol input and peaked at
  547.43 MiB RSS, below the 700 MiB kill gate.
- It selected outer 60/10/30, RS internals 70/30, and quality internals
  40/10/20/30, but the sealed OOS candidate returned -1.041187% with -3.374739%
  drawdown and -33.582593 objective.
- The exact baseline returned +2.428596% with -1.725182% drawdown and
  -20.129919 objective. The candidate was rejected by all three relative gates.
- AWS bridge `9c08be6c74145d0ccc502fe529e2422e31515816` is embedded in all five healthy
  containers. The verified runtime uses fallback 33.3/33.3/33.4 with three
  positions, zero pending orders, and zero current-session orders.

not_confirmed:
- The 1,985-symbol current-membership result remains research-only and cannot
  be substituted for the canonical 946-symbol live evidence.
- Profitability or future edge is not established.

strategy_findings:
- This implements relative improvement, not an absolute-profit rule. A loss is
  acceptable only when it is strictly less harmful than the same-evidence
  baseline under all three comparisons.
- Coarser 10-point steps expand the outer range while keeping the candidate
  count bounded; they do not provide fine local optimization.

execution_findings:
- Existing broker, account, price, allowlist, brake, idempotency, and SELL rules
  are unchanged.
- An 08:30 activation attempt failed closed on `outside_start_window`, restored
  every BUY brake, and submitted no order. The provenance-owned retry after
  08:40 passed, released the brakes in the verified order, and retained the
  complete fallback because the v2 candidate was worse than baseline.

verdict: useful_now

rollback_condition:
- Any missing comparison, tie, non-finite metric, worse drawdown, absolute MDD
  above 20%, stale/tampered artifact, resource failure, or consumer mismatch
  selects the checked-in 33.3/33.3/33.4 fallback.
