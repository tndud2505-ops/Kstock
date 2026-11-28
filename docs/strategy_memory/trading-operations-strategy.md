# Trading Operations Strategy

## Entry evidence and existing close owners

Every strategy's new/add BUY persists its immutable fact and intent link before
broker transport. Storage failure holds that BUY and records the cause; SELL
continues through the existing path. The evidence database never authorizes an
order. [Record contract](entry-evidence-and-performance.md) owns this boundary.

The existing long-term close event now also reviews selected runup waitlists;
the next-session event recomputes quantity after release. The close plan has priority
over the research capture. Evening candidate outcomes and the KRW50m paper evaluation
share the publisher's existing work lock. [November 28 rollout record](../daily_history/2026-11-28.md).
The [strategy catalog](strategy-catalog.md#approved-entry-quantity-and-long-term-risk-policy)
defines policy values and the conditional loss exit.

Last updated: 2026-11-28

## Meaning

The system is long-only and risk-gated. Recommendation rank is not an order.
Every live order still needs current market data, account reconciliation,
working-order checks, strategy gates, risk sizing, explicit live authority, and
an unpaused runtime.

AWS deployment and rollback policy belongs in
`docs/process/aws-operations-strategy.md`.

This file is authoritative for trading clocks, live-order meaning, and safety
boundaries. Parameter definitions belong in
`docs/strategy_memory/premarket-parameter-inventory.md`; detailed short-term
implementation belongs in
`docs/strategy_memory/shortterm-autotrade-runtime-guide.md`.

## Canonical Trading Clock

October20 local implementation: the existing long-term close event reviews
state-confirmed SELL every session while BUY retains the rebalance cadence.
The next-session owner executes both through the existing account/order guards.
Price confirmation, one-time trim targets, evidence limits and activation status
are in [the strategy catalog](strategy-catalog.md#october20-industry-state-exit-implementation--not-yet-deployed).
No new timer or intraday long-term price monitor is added.

| KST | Event | Order meaning |
|---|---|---|
| 08:20 | Runtime parameter profile | Automatically prepares or reuses the dated short/long runtime profile, activates it while stopped or stages it for the next cycle while running; missing/stale/corrupt/non-promotable input becomes the complete checked-in fallback. No manual parameter approval and no order authority |
| 08:40 | Short-term engine start/recovery | Reconciles account, positions, and working orders; no pre-09:15 new buy |
| 09:01-09:10 | Long-term next-session execution | Separate broker live opt-in only; current-price limit BUY, stable action ID, reconciliation gates, and the current account-proportional daily/5/20-session shared BUY caps |
| 09:15 | Normal short-term BUY window opens | Pullback, breakout, and rebound may trade only after all runtime gates |
| 13:50-14:35 | Preclose preparation | Full read-only scan creates the near-close candidate universe; no order. Stops cooperatively by 14:35; an incomplete or late scan never replaces the canonical snapshot |
| 14:40-15:15 | Current-price rerank and constrained BUY | Reprice every eligible candidate, rerank, and allow only the selected pullback rows through the normal execution path |
| 15:15 | All short-term BUY submissions stop | No normal or preclose new BUY may submit at or after this boundary |
| 15:20 | Protective SELL boundary | Existing position and order monitoring may continue, but no new protective SELL submits at or after this boundary |
| 16:20 | Post-close public data refresh/deploy | Data update only; never a close BUY event |
| 18:05 | Long-term close cycle | Prepare the next-session plan from ready inputs before collecting the research snapshot. |
| 21:40 / 22:00 (server configuration) | Candidate outcomes / KRW50m paper evaluation | Earliest evening start times. Give post-close publication and any due late-data collection priority. Use the completed KRX session for deferred research. |

The private clocks are owned by `scripts/run_linux_trading_scheduler.py`.
The public data clocks are owned separately by
`scripts/run_linux_autotrade_scheduler.py`.

## Harness Interpretation

The runtime audit separates current obligation from the next scheduled event.

- The full premarket parameter profile is required from 08:20 through the
  15:15 new-entry boundary. WebShell validates, activates or stages the dated
  profile and falls back as one complete short/long snapshot for invalid input.
  Candidate scoring and candidate-level thresholds consume it; WebShell also
  calls the execution applicator, which forwards the same short-term/allocation
  values to RiskService. Parameter application grants no order authority and
  submits no order.
- Weekly 37-profile live selection is suspended. Each Git source release seals
  one bounded 5-point four-factor profile; 08:20 verifies and applies that exact
  source/data identity without searching again.
- The 2026-07-31 decision retires the manual 3-month parameter approval lane.
  The scheduler applies an automatically validated all-lane profile or the
  complete checked-in fallback. This removes the parameter switch, not broker,
  account, reconciliation, BUY-pause, price, or order-preflight safety gates.
- A live CTX feed is required only during 09:00-15:15. `STALE` after the
  market is expected while the engine remains active for account and position
  reconciliation.
- Preclose freshness is required only during 14:40-15:15.
- A complete winner is applied only when its objective is strictly greater
  than the exact baseline objective. The winner and baseline may both be
  negative. Ties, worse objectives, incomplete evidence, or identity mismatch
  use the complete fallback. This is relative historical fit, not proof of
  future profit.
- The 16:20 public refresh is always reported separately and never satisfies a
  trading-clock requirement.
- Long-term scheduling and long-term live-order authority are separate fields.
  A complete 18:05/09:01 schedule does not imply that double opt-in live
  execution has been approved.

## Runtime partial scans and full-source authority

The bounded live refresh writes only its refreshed rows to
`cache/latest_scan_partial.json`. It never merges into or republishes
`cache/latest_scan.json`. At read time, the private runtime overlays newer rows
on the currently loaded full generation; a delayed partial write cannot replace
a newer full row. The dedicated preclose path retains its existing ownership.
Each candidate's actual row timestamp governs the live BUY freshness check;
the partial file's timestamp governs refresh cadence only. Missing, future or
stale row times cannot inherit freshness from another symbol's update.

The runtime overlay is explicitly incomplete research evidence. Read-only
short-term research continues to require a coherent full/preclose source and
its existing freshness bound; a503 from an incomplete or stale source is not
permission to relabel the overlay, refresh on GET, or relax trading risk gates.
The full publication owner remains the morning/post-close pipeline. No scoring,
position sizing, loss limits or order authority changes with this separation.
Rollback uses the guarded private source handoff and its account reconciliation;
if reverting this repair, retain BUY protection until a fresh coherent full
source is verified, because the previous writer can mix row generations again.

## 1. Premarket Parameters

- The 08:20 parameter contract is automatic. It prepares one dated short/long
  `runtime_profile:*`, validates search-domain values and cross-field
  constraints, applies both promoted lanes atomically, or falls back both lanes
  atomically. No parameter application grants order authority or may force SELL.
- The selected candidate profile is fixed at the source-bound four-factor keys
  `lead_lag/chart_type/trend_structure/quality`; the actual selection comes
  from the current source-bound seal and the checked-in fallback is
  `45/10/30/15`. GPT sees completed-session market/breadth/candidate/data state,
  never account cash or holdings, and it receives no order authority.
- The daily 08:20 event selects a validated profile, derives market strength
  from market/breadth/context risk, scales targets from account net equity, and
  stores one atomic snapshot.
- Market strength uses a five-session EMA. Target exposure may move at most
  2.5 percentage points per session, and a display profile is held for at least
  three sessions.
- Missing, stale, corrupt, or non-promotable profile input restores the complete
  checked-in fallback. Readiness failure zeroes BUY caps, clears policy and the
  consumer-current marker, and makes real start fail closed. Stored candidate
  profile data alone is not live-application evidence.
- The former manual recommendation-weight approval is superseded. Broker and
  order authority remain separate and unchanged.
- Parameter changes never bypass broker, price, CTX, risk, position, notional,
  quantity, or order gates.

## 2. Normal Short-Term Strategies

- `pullback`: primary trend-support entry.
- `breakout`: active only when live CTX/group/risk gates do not indicate chase
  risk.
- `rebound`: smaller and more defensive.
- Normal entries begin at 09:15 and stop at the 15:15 boundary.
- Existing positions, partial fills, pending orders, stops, and targets remain
  monitored independently of new-buy eligibility.

## 2.1 Shared Daily New-Buy Accounting And Fixed Fallback

Market regime controls cash deployment; short-sale/lending controls stock-level
risk. They are separate axes so the same weakness is not counted twice. The
following fixed KRW bands apply only when runtime allocation is inactive. With
readiness-passing `runtime_profile:*`, continuous net-equity allocation overrides
the target/cap columns; `risk_off` still zeroes new BUY capacity.

| Inactive-runtime regime fallback | Soft target | Hard cap | Effective per-order minimum |
|---|---:|---:|---:|
| `risk_off` | 0 | 0 | 0 |
| `defensive` | 200,000 KRW | 300,000 KRW | 100,000 KRW |
| `neutral` | 400,000 KRW | 500,000 KRW | 200,000 KRW |
| `good` | 700,000 KRW | 900,000 KRW | 300,000 KRW |

- The budget is shared by short-term and long-term BUYs.
- Submitted, accepted, partial, pending, and working BUY notional remains
  reserved until final cancellation/rejection reconciliation.
- Filled BUY notional remains consumed even if the stock is sold later that
  day.
- Confirmed SELL proceeds reduce rolling net-BUY usage from the next KRX
  session, using the fill session and exact strategy scope. Same-session SELL,
  missing fill time, unfilled SELL and unscoped historical SELL do not restore a
  strategy lane.
- SELL and cancel safety actions are never blocked by the BUY budget.
- The fixed-table `good` target is optional and is not the current continuous
  profile's guaranteed spend. Candidate thresholds must not be lowered to spend
  700,000 KRW.
- At 09:01, long-term BUYs consume the current account-proportional daily and
  rolling shared caps. If the current-session premarket policy is missing,
  stale, preview-only, or not applied to consumers, long-term BUY capacity is
  zero. The later short-term window may use remaining room only after its own
  gates pass.
- Weak market-risk, group-breadth, or CTX evidence holds the budget at
  defensive even when recommendation count or top score appears strong.

## 2.2 Entry Targets And Order Size

- Target 1 uses the nearest valid chart resistance above entry: MA20 where
  relevant, box upper, 20/60/120-session highs, or breakout box measured move.
- If the nearest structural target offers less than `1.5R`, the candidate is
  watch-only. `1.5R/2.5R` remains a fallback only when no valid structural
  target exists.
- Final quantity is the minimum of strategy allocation, stop-risk quantity,
  broker cash, daily/5/20-session remaining capacity, gateway limits and the
  hard `1,000,000 KRW` general-order ceiling.
- Legacy quantity multipliers follow the [approved catalog](strategy-catalog.md#approved-entry-quantity-and-long-term-risk-policy). The separate preclose scale remains `0.5`; neither coefficient is a capital allocation ratio.
  Exposure targets and position counts can only cap the result; they cannot
  raise a reduced order.
- Regime minimums `100,000/200,000/300,000 KRW` are economic filters. A smaller
  calculated order is skipped, never uplifted. The one-share exception applies
  only when one share itself clears the minimum and all other limits.

## 2.3 Continuous Exposure Calibration (`automatic contract`)

The calibration contract uses combined marked exposure, not a daily spend
quota. Market strength is continuous; regime names are compatibility labels.

| Strength | Target / ceiling | Short share | Daily hard BUY | Rolling 5 / 20-session BUY |
|---:|---:|---:|---:|---:|
| 0 | 10% / 15% | 30% | 0.5% | 1% / 2% |
| 25 | 15% / 20% | 35% | 1% | 2% / 4% |
| 50 | 35% / 45% | 50% | 2% | 4% / 8% |
| 75 | 55% / 65% | 55% | 3% | 7% / 12% |
| 100 | 70% / 75% | 60% | 4% | 10% / 16% |

- Values between anchors are linearly interpolated.
- For 20,000,000 KRW, strength 25 targets 3,000,000 KRW and strength 100
  targets 14,000,000 KRW.
- At that equity, the curve's uncapped limits at strengths 25/75/100 are
  200,000/600,000/800,000 KRW. Executable 60-session caps from cash are about
  50,000/183,333/233,333 KRW before the short/long split. The actual cap is the
  minimum of the curve limit, target notional divided by ramp sessions,
  remaining target gap, and ceiling room. Actual BUY can be lower or zero, so
  700,000 KRW is not a good-day minimum.
- The checked-in destination period is 60 trading sessions. The shared weekly
  harness actively evaluates 20/40/60/80-session ramp candidates together with
  curve scale, lane share, BUY pace, and daily response on a combined ledger.
- Existing holdings above a ceiling cause new-BUY capacity to become zero;
  market strength and target gaps never force a SELL.
- The replay is not promotion-ready until it models raw score inputs, cash,
  quantities, pending orders, combined short/long exposure, costs, and rolling
  budgets.
- The current checked-in candidate fallback is the four-factor
  `lead_lag/chart_type/trend_structure/quality = 45/10/30/15` profile with minimum
  score 55 and live anomaly deduction zero. Internal research profiles cannot
  replace it without a new source-bound deployment seal.
- A missing daily relationship is not treated as a bearish 0. Only
  `relationship_unconfirmed` and `insufficient_sample` use neutral 50 inside
  the weighted total. Confirmed `caught_up` and `relationship_departed` zeroes
  remain zero. The 55-point entry threshold and every downstream gate remain.
- Continuous allocation and risk/execution limits are forwarded through
  `ExecutionService.apply_runtime_parameters` to RiskService with no order
  authorization. Readiness failure zeroes BUY caps and clears the consumer
  marker, so real entry fails closed; the candidate profile remains stored and
  therefore is not a whole-state rollback. The preview derives live application
  from the current consumer marker.
- Runtime, deploy verification, and focused tests use `runtime_profile:*`; the
  manual parameter approval switch is retired.
- Full parameter ownership and current consumers are listed in
  `docs/strategy_memory/premarket-parameter-inventory.md`.

## 3. Long-Term Strategy

- The 18:05 close cycle creates a stable plan and stable action IDs from the
  completed source session.
- A changed long-term runtime profile invalidates the previous plan and forces
  one new close plan without waiting for the normal rebalance interval. The
  refreshed board must carry the same current profile; otherwise the close
  cycle stays fail-closed and keeps `new_close_plan_required=true`.
- Orders may run only on a later session date.
- Long-term live execution requires both
  `KIWOM_LONGTERM_LIVE_EXECUTION_ENABLED=1` and
  `KIWOM_LONGTERM_CONFIRM_LIVE=1`.
- A BUY requires a live current price and is blocked above 103% of its plan
  reference price.
- A non-allowlisted BUY is authorized only from 09:01 through 09:10 KST when
  the persisted engine state is actively submitting and the runtime commit,
  source session, stable plan/action IDs, code, quantity, reference-price
  guard, and `SUBMITTING` ledger row all match exactly.
- BUY uses a current-price limit order. Long-term SELL requires explicit
  trim/exit state, holding-period evidence, and an actual price-trigger field;
  no production trigger producer exists yet, so automatic long-term SELL
  remains disabled.
- Existing same-side working orders, cross-strategy holdings, processed action
  IDs, and ambiguous submissions block another attempt.
- Long-term next-session BUYs consume the same filled/reserved daily, rolling
  5-session, and rolling 20-session account-proportional caps as short-term BUYs.
- Research scoring is industry turnaround 60%, stock recovery 25%, and
  liquidity/stability 15%, less the integrated anomaly deduction. Every child
  range, multiplier, bonus, and penalty is represented in the weekly research
  profile.
- The primary scenario may admit only soft `risk_review` flags and caps them at
  the existing small-new-buy multiplier. Data/classification gaps, thin
  liquidity, high ATR, overheat, and chase risk remain hard exclusions. The
  defensive-core scenario does not admit soft-risk exceptions.
- Removal from a target allocation, rank loss, sector cap, short pressure, or
  lending pressure changes an existing holding to `HOLD_NO_ADD`; it does not
  liquidate it.
- Only explicit `trim_hold` or `exit` state can create a long-term SELL, and
  research evaluation requires price confirmation plus the minimum holding
  period.
- Long-term research quality is not live-order evidence. Live authority may be
  enabled only after the deployed plan, quote, submit, journal, and
  reconciliation control chain passes its separate AWS gate.

AWS long-term authority was explicitly approved and enabled on 2026-07-23.
This changes permission, not strategy meaning: a zero-action 18:05 plan
correctly produces zero next-session orders. The first future non-empty plan
still requires broker quote, price, account, working-order, ownership,
idempotency, and reconciliation gates before submission.

## 4. CTX And Live-Group Logic

CTX is a defensive brake, not a tomorrow-price predictor.

- Scan-time CTX measures leader weakening, group breadth, market risk-off, and
  own-symbol weakness.
- Runtime live-group state observes recent live quotes for group surge or
  breakdown.
- `CTX >= 58` blocks the final breakout/rebound and preclose live decision.
- `CTX >= 70` is a stronger wait condition.
- `market_risk_off` blocks new buys.
- A group surge may improve ranking but never forces a buy.
- A group breakdown can reduce size or block entry.

## 4.1 Short-Sale And Lending Risk Overlay

- RS/chart/quality remain a 100-point alpha score. Short-sale/lending is a
  separate risk deduction, not a fourth positive weight.
- `short-value-loan-composite-risk-v3` produces one 0-100 risk score. Kiwoom
  `ka10014` supplies short-sale trade quantity, value, ratio, and average price;
  `ka10015` supplies the same-day total trade value denominator.
- Quantity-ratio flow combines the current ratio with exact 5-day and 20-day
  observed-day averages at `50:30:20`. Short evidence then combines quantity-
  ratio flow `70`, current short-value ratio `15`, and current short value versus
  the prior 40 observed days `15`.
- The prior-40-day comparison excludes today and is a KSTOCK internal metric,
  not an official KRX 40-day ratio. The final mix is short evidence `85` and
  five-session lending-balance change `15`.
- Missing periods or evidence keep their fixed denominator share and are never
  redistributed into observed components.
- Lending is supporting evidence, not proof of short selling. Its component is
  multiplied by observed short-evidence confirmation, so lending alone cannot
  create the composite risk score.
- In public research and simulation, the score maps linearly to a capped
  deduction: `risk score / 100 * max_penalty`, with `max_penalty: 0..10`.
- Live candidate scoring is deliberately separate: it runs in `shadow` mode
  with `live_max_penalty=0`, so v3 evidence is observable but cannot change live
  rank or eligibility. Non-zero activation requires a separate reviewed change
  and the direct rollback is `shadow` plus zero.
- Public research users can adjust browser-local period, short-evidence,
  short/loan, range-scale, and maximum-deduction candidates. Those values
  recompute the public scanner, anomaly table, and simulation only.
- The effective deployed profile supplies the browser reset values. A browser
  change never writes the runtime profile, changes operator/live settings, or
  grants broker/order authority.
- Public anomaly recomputes from published raw observations. Missing periods
  remain unobserved and receive no deduction rather than being converted to
  zero risk.
- Public anomaly uses a full common-universe display table with reduced
  read-only fields. Private scoring remains a separate exact-universe artifact
  with per-code component coverage, point-in-time history, and a paired
  snapshot ID.
- v1/v2 artifacts remain readable for backward compatibility and keep their
  legacy short-ratio/lending meaning; readers never invent v3 value evidence.
- Missing or stale evidence is unknown/neutral, not proof of low risk.
- Short-sale/lending alone never creates a SELL.
- Reported net short balance and KRX short-sale-overheat designation are
  uncollected and excluded from scoring and controls. Executed short flow and
  lending balance describe activity or lending inventory; neither is the
  remaining net short position.
- Internal weights and conversion ranges remain research candidates. Until
  point-in-time publication history is verified, automatic promotion remains
  blocked.
- Official interpretation references:
  - FSC: lending balance is not identical to executed short selling:
    <https://www.fsc.go.kr/no010101/70516>
  - KRX short-sale trading ratios and publication timing:
    <https://data.krx.co.kr/comm/srt/srtLoader/index.cmd?screenId=MDCSTAT301>
  - KRX reported net short balance and T+2/revision limits:
    <https://data.krx.co.kr/comm/srt/srtLoader/index.cmd?screenId=MDCSTAT305>

## 5. Preclose Current-Price Rerank BUY

Canonical strategy ID:
`shortterm_preclose_current_price_rerank`.

This is the concrete implementation of the operator phrase “장마감할 때 현재가로
다시 등급을 매겨 내일 오를 가능성이 있는 종목을 산다.” It is not a claim
that tomorrow's rise is guaranteed.

Contract:

1. At 13:50, refresh the broad candidate basis in read-only mode.
2. At 14:40, select the complete structured bullish setup universe.
3. Block when the universe exceeds the live-quote cap of 48; never silently
   truncate candidates.
4. Require 100% live-price coverage, quotes no older than 120 seconds, and a
   candidate snapshot no older than 15 minutes.
5. Recompute and sort by preclose score, total score, RS, then code.
6. Apply CTX, market risk, live-group, setup, price-range, account, and order
   gates.
7. Select at most two rows for the session and at most one row per group.
8. Live-submit only `pullback` rows through the existing short-term order path.
   `breakout` and `rebound` remain shadow outcomes until evidence supports a
   separate approval.
9. A symbol outside the static entry allowlist is authorized only when the
   current-session decision file names the exact selected code, decision ID,
   runtime commit, and `preclose-buy-{decision_id}-{code}` idempotency key
   during the 14:40-15:15 window.
10. Persist a stable decision ID, price timestamp/source, ranking, selection,
   attempts, accepted order IDs, and blockers.
11. Stop new preclose submissions at 15:15. The 16:20 job only refreshes public
    data.

The common-core-derived symbol allowlist restricts entries, not risk reduction. A SELL for
an actually held and sellable position, or a cancel for an actually working
order, may pass outside the entry allowlist after the same fresh account and
final pre-submit checks. This prevents a pilot entry restriction from disabling
protection for an existing holding. Real SELL submission is additionally
  bounded to 09:00-15:20 KST; outside that window the engine may reconcile and
monitor state but does not send a protective market order.

## Evidence And Review

October 1 operational repair: the generic <=30-minute candidate scan remains
required for ordinary short-term BUY. An exact long-term BUY intent can instead
use its current sealed lane profile, next-session plan, SUBMITTING action ledger
and runtime identity during the existing 09:01-09:10 window. Only scan age is
treated separately; data BUY pauses, account sync, budget, live quote, 103% price
ceiling, broker authorization and persistent duplicate prevention still apply.

New close plans use identity v2: the original decision, score action, strategy
scope, close-time allocation readiness and long lane identity are sealed with
the existing source/date/action/quantity/reference/weight fields. A deferred
zero-quantity HOLD can recover BUY sizing only for its exact eligible close
decision, deterministic recovery identity, current consumer/profile/policy,
policy-bound planning equity and rounded allocation ratio, and freshly read
broker holding quantity. The canonical SUBMITTING ledger carries the original
action and sizing proof; both authorization and final pre-submit recheck it.
Explicit daily-budget capping only reduces that derived quantity. The unchanged
close plan and all submitted/ambiguous action identities remain preserved.
Legacy normal BUY plans remain readable; legacy HOLD recovery fails closed.
The existing 18:05-23:00 close owner preserves its daily marker but replans a
source/profile-mismatched plan with the existing retry interval after a later
deployment. It does not introduce another scheduler or replay submitted actions.

When a current-session pending order is absent from the fill list, the REST
client reads Kiwoom's dated `kt00007` order details. An accepted row with zero
remainder does not prove a fill or cancellation. Full unfilled cancellation
requires an explicit cancellation confirmation, original order identity,
confirmed quantity and exact account/session/code/side/quantity match. The
canonical OrderStore records zero fills and CANCELLED; the journal reservation
is retained. Journal reconciliation additionally binds the dated evidence to
the original session and idempotency key. Ambiguous evidence stays pending.

The strategy is implemented and contract-tested, but its predictive edge is
still a hypothesis. Review selected rows and blocked/shadow rows using:

- next-session open gap
- next-session close return
- next-session high MFE and low MAE
- actual fill, slippage, and fees
- decision ID to order-journal reconciliation

Do not promote breakout/rebound to live preclose orders or loosen the 48-code,
100%-coverage, CTX, quote-age, or deadline gates without reviewed outcome
evidence and explicit approval.

## Canonical Code And Tests

- `domains/execution/preclose_rerank_contract.py`
- `domains/execution/preclose_outcome_service.py`
- `platform/api/web_shell_service.py`
- `domains/execution/execution_service_application.py`
- `domains/execution/kiwoom_rest_execution_factory.py`
- `scripts/run_linux_trading_scheduler.py`
- `tests/test_kiwoom_rest_execution_factory.py`
- `tests/test_preclose_current_price_rerank_contract.py`
- `tests/test_preclose_intraday_scan.py`
- `tests/test_preclose_outcome_service.py`
- `tests/test_longterm_engine_contract.py`
- `tests/test_linux_trading_scheduler.py`
