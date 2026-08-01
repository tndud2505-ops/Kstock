# 2026-07-31 Regime Deployment Calibration Review

review_date: 2026-07-31 KST

verdict: `needs_evidence`

## Requested Operator Meaning

- Reference account: approximately 20,000,000 KRW.
- Weak market: use about 3,000,000 KRW as the combined target and keep combined
  short-term and long-term holdings at or below 4,000,000 KRW.
- Good market: use 10,000,000 KRW as the combined floor and 12,000,000 KRW as
  the working target, reached gradually over several months.
- Change both the recommendation score floor and deployment ceiling by market
  regime.
- Calibrate the parameters in simulation before live use.

## Evidence Checked

- `cache/orders.json`
- `cache/autotrade_state.json`
- `cache/debug/autotrade_decision.jsonl`
- `cache/longterm_research.json`
- `cache/longterm_engine_state.json`
- `domains/recommendation/simulation_service.py`
- `domains/risk/risk_service_application.py`
- `domains/execution/kiwoom_rest_execution_factory.py`
- `domains/execution/kiwoom_rest_execution_adapter.py`
- `platform/api/web_shell_service.py`
- 2026-07-27 and 2026-07-30 AWS runtime reviews

## Confirmed Facts

### The recent no-trade cause was not the score floor alone

- Local July 23-29 order evidence contains 246 BUY attempts:
  - 244 `ORDER_NOT_AUTHORIZED`
  - two `REJECTED`
  - zero confirmed filled BUY notional
- A July 29 candidate with score 56.4 reached `actionable=true` and created a
  25,900 KRW x 10 share intent, then the live order authorizer rejected it.
- On July 30 the allowlist, authentication, and BUY brake were reported
  recovered; subsequent zero orders were attributed to no signal passing all
  execution gates.

### The score floor is still a secondary bottleneck

- July 29 funnel from the 946-symbol snapshot:
  - 946 total
  - 71 bullish
  - 21 supported setups
  - three at score 55 or above and RR 1.5 or above
  - all three ended in `wait`
- Recent maximum score was about 65. The existing `good` regime requires at
  least five actionable names and a top score of at least 67, so no observed
  cycle entered `good`.

### Existing live exposure targets do not implement the requested combined gate

- Live `current_safe` targets are defensive 18%, neutral 36%, and good 78%.
- Those ratios are short-term sizing targets. They do not enforce one combined
  marked short-term + long-term ceiling or rolling 5/20-session cap.
- Therefore the more material questions are:
  - why `good` and sometimes `neutral` do not occur,
  - why actionable orders were rejected,
  - how quickly combined short-term and long-term exposure may grow.

### Current replay cannot prove the proposed 15%/60% deployment targets

- It does not maintain account cash, quantities, marked position value,
  pending BUY reservations, or combined strategy exposure.
- It does not apply the complete live entry, authorizer, cost, and rolling
  budget chain.
- It cannot estimate how many months are required to approach a target holding
  ratio.

### Long-term has a separate zero-candidate bottleneck

- The July 29 long-term plan had zero eligible names, zero allocations, and
  zero actions despite substantial account cash.
- The engine budget also appears to use held-position evaluation without adding
  available cash when the broker evaluation field is positive. Broker field
  semantics must be confirmed before treating this as a code defect.

## Shadow Calibration Contract

This contract is implemented for simulation and operator review only.

| Regime | Recommendation floor | Combined target | Combined ceiling | Short / long ceiling | Daily soft / hard BUY | Rolling 5 / 20-session BUY cap |
|---|---:|---:|---:|---:|---:|---:|
| `risk_off` | BUY disabled | 0% | 10% | 0% / 10% | 0% / 0% | 0% / 0% |
| `defensive` | 58 | 15% | 20% | 5% / 15% | 1.0% / 1.5% | 1% / 2% |
| `neutral` | 54 | 35% | 45% | 20% / 25% | 2.0% / 2.5% | 2.5% / 6% |
| `good` | 52 | 60% | 70% | 35% / 35% | 3.5% / 4.5% | 5% / 15% |

For a 20,000,000 KRW reference account:

- defensive floor / target / ceiling:
  2,000,000 / 3,000,000 / 4,000,000 KRW
- good floor / target / ceiling:
  10,000,000 / 12,000,000 / 14,000,000 KRW
- good rolling 20-session BUY cap: 3,000,000 KRW
- from cash, reaching the 60% target requires about four 20-session blocks
  before considering sells or other gates

## Review Board Findings

### strategy-edge-critic

- Lowering the floor can increase candidates but does not prove improved net
  return.
- The recent sample never reached `good`, so a good-regime relaxation would
  have had no effect on observed trading.
- Current-membership replay, missing fees/slippage, and missing point-in-time
  anomaly history block predictive promotion.

### recommendation-quality-reviewer

- Keep RS/pattern/quality weights independent from the score floor.
- Classify the regime from the unrelaxed candidate pool, then apply the
  regime-specific floor. Reversing this order creates a self-reinforcing loop.
- Keep short-sale/lending as a separate capped deduction and never a positive
  score or direct SELL signal.

### execution-safety-reviewer

- Combined exposure must include marked short-term and long-term holdings plus
  working BUY reservations.
- The effective allowance is the minimum of daily hard cap, rolling 5-session
  remaining, rolling 20-session remaining, exposure-ceiling remaining, scope
  ceiling remaining, available cash, and existing execution limits.
- Existing holdings above a ceiling stop new BUYs only. Regime changes do not
  force SELLs; stop, trailing, target, and operator management remain unchanged.
- Unused allowance does not roll forward.

### qa-evidence-reviewer

- The bounded simulation score input and pure deployment policy are testable,
  but current replay output must be labelled diagnostic.
- Promotion requires walk-forward replay with an account ledger and at least
  20 shadow sessions.
- Daily evidence must separate recommendation rejection, actionable rejection,
  pre-authorizer block, authorizer rejection, broker submission, and fill.

## Hysteresis

- defensive to neutral: require two confirming close sessions
- neutral to good: require three confirming close sessions
- hard-risk demotion: immediate
- risk-off exit: require three clean sessions

The current pure policy stores these confirmation parameters but is not wired
to live state transitions.

## What Changed Locally

- Added `min_total_score` 50-70 to short-term simulation APIs and both
  simulation screens. Default remains 55.
- Added canonical `config/premarket_parameter_policy.json` plus pure
  `account_20m_regime_parameters_v1` calculations.
- The 08:20 recommendation-weight result now produces and persists one
  auditable shadow snapshot containing recommendation, anomaly, regime,
  deployment, long-term, risk/execution, and SELL boundaries.
- Removed the conflicting deployment-preview constants; the operator-state
  preview and the premarket snapshot now use the same config.
- Added a parameter inventory at
  `docs/strategy_memory/premarket-parameter-inventory.md`.
- Updated durable strategy memory and the operator communication guide.

## What Did Not Change

- live candidate threshold
- live regime classification
- position sizing
- BUY or SELL submission
- order authorizer
- broker login or credentials
- service runtime, deployment, or restart

The proposed combined/scope ceilings, rolling caps, regime-specific score
floors, and long-term anomaly strength still have no live consumer. The
existing 08:20 recommendation-weight path remains the only component that may
apply through its separate provenance/approval contract.

## Local Verification

- 123 focused backend tests passed.
- 46 anomaly/UI-contract tests and 19 subtests passed.
- Public and operator TypeScript checks passed.
- Operator production build passed.
- Public Vite compilation passed; final route-shell generation remains blocked
  by the pre-existing stale manifest value `stock_detail_limit=2000`, which is
  outside the active 946-code contract maximum of 948.
- Browser rendering confirmed the public minimum-score control and the
  operator guide's shadow calibration slide with no console errors.

## Required Verification Before Live Promotion

1. Restore and passively verify the broker token, account cash snapshot, and
   live-sync readiness; the 2026-07-31 AWS audit observed error `8005`.
2. Keep the daily no-trade funnel separated through actionable and preflight;
   on 2026-07-31 it ended at zero actionable before authorization.
3. Diagnose long-term zero allocations and confirm account-equity field
   semantics.
4. Add account-ledger replay with cash, quantities, marked exposure, pending
   orders, both strategy scopes, fees/slippage, and rolling budgets.
5. Wire and test one combined exposure gate and one real long-term anomaly
   strength consumer.
6. Run walk-forward parameter comparison without using test-period results to
   select the same period.
7. Run at least 20 shadow sessions and compare fills, unused capacity,
   drawdown, turnover, and exposure time by regime.

## Rollback

- Pause new BUYs and reconcile working orders.
- Keep SELL and position monitoring active.
- Restore `current_safe`, fixed candidate floor 55, and
  RS/pattern/quality `50/35/15`.
- Do not reopen unlimited BUY authority as part of rollback.

recommended_next_action:

- Build the account-ledger replay and daily funnel artifact first. Do not
  promote the shadow score/exposure parameters to live trading yet.
