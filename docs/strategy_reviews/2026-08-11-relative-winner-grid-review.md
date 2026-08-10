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

not_confirmed:
- The new grid's actual 946-symbol winner has not yet been calculated on AWS.
- The 1,985-symbol current-membership result is research-only and cannot be
  substituted for the canonical 946-symbol live evidence.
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
- The superseded v1 AWS activation was cancelled and deployment brakes remain
  until a v2 report is generated and verified.

verdict: useful_now

rollback_condition:
- Any missing comparison, tie, non-finite metric, worse drawdown, absolute MDD
  above 20%, stale/tampered artifact, resource failure, or consumer mismatch
  selects the checked-in 33.3/33.3/33.4 fallback.
