# KIWOM Strategy Catalog

## Approved entry quantity and long-term risk policy

User agreement: 2026-10-29. These are approved operating values, not statistically
optimal values. Deployment and live evidence are recorded separately in
[October 30 history](../daily_history/2026-10-30.md).

| Strategy / entry type | Quantity multiplier | Change |
| --- | ---: | --- |
| legacy pullback (눌림) | 0.40 | 1.00 → 0.40 |
| legacy breakout (돌파) | 0.45 | 0.90 → 0.45 |
| legacy rebound (반등) | 0.45 | unchanged |
| chart short-term | existing policy | evidence/analysis only |
| long-term | existing allocation/sizing | added risk gates below |

Multipliers scale the existing quantity calculation; they are not shares of
account capital. All three legacy types remain eligible. Reduced sizing must
not be lifted back to an order minimum. An insufficient order is skipped with
its reason; existing cash, exposure, risk, top-up limits and short-term SELL
rules remain authoritative. Preclose's existing additional scale is unchanged.
Canonical constants: `domains/execution/entry_evidence.py`.

Long-term keeps its industry/stock recovery/liquidity selection and ordinary
rebalance. On completed daily bars, **63-session return ≥30% OR 21-session
return ≥20%** holds new/add BUY. Both must be strictly below their thresholds
to release a selected waitlist candidate. Missing/stale/incomplete data,
nontrading gaps and unverified adjustment basis are unknown and hold BUY.

The existing daily close owner reviews only the ordinary rebalance's selected
waitlist and current eligibility. A release can produce a next-session BUY
between rebalances. Execution recalculates holdings, current budget and pending
orders; it does not reuse the old quantity or create a new selection timer.
Waitlist release uses the same current scenario risk multiplier as ordinary
allocation, including the soft-review reduction even when no longer in today's
selected allocations. It never increases the originally selected weight.
An earlier actual BUY must be reconciled against its pre-order quantity and
current/later proven holdings before another BUY. Old unchecked reconciliation
flags are revalidated; terminal BUY holding lag does not suppress protective SELL.
The next ordinary rebalance supersedes the prior selection.

A valid `trade_decision=exit` **AND** current price versus current average entry
≤−15% adds an independent full-exit confirmation and minimum-holding exception.
`watch`/−20% is not this exit; `exit`/−10% follows the existing confirmations.
Existing confirmed price-weakness exits remain effective. Next-session execution
rechecks owner, quantity, average entry, quote, pending SELL and sellable shares.
If loss recovered above −15% and the older confirmation is also false, it skips
a loss-only SELL. No intraday stop service is introduced.

Policy source: `domains/longterm/entry_risk_policy.py`;
decision/execution: `rebalance_logic_domain.py` and `engine_service_application.py`.
Long-term identity v4 seals this policy, source facts and wait history; old plans
are not relabelled. Normal close regeneration supplies the current source plan.

[Entry evidence and performance contract](entry-evidence-and-performance.md)
owns immutable records, order links, outcome calculations and review commands.
[KRW50m paper evaluation](paper-50m-evaluation.md) replays recorded rejections
(chase, RR1, score) and a long-term decision-independent -15% stop on daily bars,
with predeclared adoption rules. It is advisory only and changes no live gate.
[Corrected October 29 review](../strategy_reviews/2026-10-29-strategy-performance-and-score-alignment-review.md)
owns the historical evidence and its unresolved ledger differences.

## October26 execution review and short-term instance extension

Today’s238200 long-term SELL9 is broker-reconciled FILLED at2,340 via ka10076;
the2,615 entry makes gross realized PnL−2,475 before fees/tax. The governing
October23 plan was not BUY-rebalance-due; its confirmed EXIT required all9shares
and bypassed minimum holding by existing policy. Seven remaining watch-only
holdings had cumulative unrealized PnL−350,072 at15:13, not today-only loss.
Short-term preclose had47live quotes,5eligible pullbacks but0selected/attempted:
all5failed score55/RR1.5, and account drawdown−428,117 exceeded the−300,000
BUY guard. Cycle BUY permission/cap were also0 before snapshot expiry. Upstream
drawdown includes LT while final execution excludes explicit LT; this scope
asymmetry needs policy clarification, not an unapproved risk change.
143240 retained8shares despite a daily low/close15,200 below its entry-bound
stop15,322. The crossing time and live monitor quote before15:20 are unresolved;
do not classify this as a normal no-SELL or as a proved missed executable quote.
The other two legacy holdings did not cross their stored stop/target daily bounds.
The implementation separates owner IDs from existing strategy families so future
short-term instances can share the current coordinator without a fixed pair.
No new strategy is configured/activated. Long-term remains a singleton. Supported
filters, common-account competition, exact recovery, tests and deployment state:
[October26 review](../strategy_reviews/2026-10-26-strategy-runtime-and-extensibility-review.md).
Actual b0c938c full handoff98933 completed exit0/source_handoff=ok; public440a6977
and four exact/healthy services independently verified. Historical profile state
was normalized through one current-seal apply and normal cycle, then active LT
close refresh46027. Current plan689035f5/Oct26/b0/c89d has allocation ready,
SELL052300x159/093380x99 and HOLD5 for the next session. No order was submitted by
these operations; full holdings/owners,834orders/85ledger preserved, pending0,
deployment fences released. Temporary30-minute monitor deleted.

## October22 standard ATR setup calibration

User explicitly authorized correction and deployment. Legacy pullback/breakout
recognition uses standard WilderATR ceilings6.0/5.6%, conservatively rescaled
from the inherited close-move3.0/2.8. ReboundATR>=4risk brake and all sizing,
stops/score/RR/context/account controls stay intact; chart and LT are unchanged.
Paired551,593observations support distribution calibration, not profitable edge.
Frozen324plans:30change, actionable static score/RR/status0→0;48symbol replay
has too few trades to establish returns. Review, limits and rollback are in
`docs/strategy_reviews/2026-10-22-shortterm-entry-funnel-review.md`; actual release
status belongs in October22 history. The older pending LT implementation below
is historical; its current-source plan was verified after the11:00release.
Actual rollout907db0e2e9 completed12:37:39; normal scan rebuilt plans12:56:31.
Primary12:58verified real-cycle consumption, S&K폴리텍 breakout/RR1.03stillwait,
both ST lanes/current LT plan enabled, no BUY pause or sync/profile errors and
preserved account/ledger. No actual new submission/fill is claimed.

## October20 industry-state exit implementation — historical implementation record

Explicit approval: “이거기준으로 구현해줘”, referring to the existing shared
industry classification and trend/state decisions. Entry scoring60/25/15, parent
industries, caps and BUY cadence stay unchanged. This is a new implementation of
price confirmation, not evidence that the old unproduced flags were approved.

| State decision | Completed-session stock evidence | Execution meaning |
|---|---|---|
| buy_or_hold / small_new_buy / buy_or_add | Existing entry conditions | Existing allocation and BUY gates |
| watch_only, missing or stale data | Any | Hold; no score/rank-driven liquidation |
| trim_hold | Two negative among5d/1m/3m; all finite and same-session price/features | After minimum holding, reduce once to floor(original quantity/2) |
| exit | Same stock-price confirmation | Full exit; minimum holding does not delay this confirmed exit |

`domains/longterm/state_cycle_domain.py` owns confirmation; the research board,
planner and horizon evaluator reuse it. The existing18:05 close owner reviews
SELL daily; only BUY allocation advances the existing rebalance date. Orders use
the existing next-session owner, current quote, ownership and broker reconciliation.
The existing engine state holds per-position trim targets; its execution ledger
retains ambiguous/partial submissions across daily plans. Exact order lookup
reaches old entries beyond the recent-order window. Fresh buy-eligible recovery
with resolved stock weakness, or a new `opened_at`, begins a new trim episode;
missing evidence never resets it. Plan v3 seals evidence and target quantity.

Evidence at implementation time: contract tests and frozen-input comparison; no
new SELL had yet been observed. October26’s confirmed EXIT fill above supersedes
that execution status; net-return improvement remains unestablished. The existing1/3/6-month horizon evaluator
shares sell decisions but explicitly reports `daily_exit_execution_replayed=false`.
It is not a daily portfolio/fill replay. Industry-strong isolated stock crashes
and overnight gaps remain outside this state-based protection. Existing cadence
fallback counts weekdays rather than all exchange holidays; unchanged here.

Rollback: redeploy the prior approved source/profile through the existing private
handoff/fence/reconciliation owner, then regenerate the matching close plan.
Preserve positions, orders, execution ledger and saved trim targets; never replay
an ambiguous order or restore an old account snapshot. Public publisher rollback
is independent. Deployment and runtime facts belong to October20 daily history.

## October18 official metadata repair — thresholds unchanged

The approved follow-up fills only missing official industries from KRX/KIND and
preserves the single parent-industry definition. Frozen-input comparison changes
BUY0→2 with SELL0 and all seven holdings retained. Sub-industry sensitivity gives
10 BUYs, five from singleton cohorts; this experimental rule is not deployed.
Common RS peer identities also change, requiring normal full scan regeneration
before activation. Numeric RS was held fixed in the matched long-term comparison;
neither more BUYs nor this single snapshot proves better returns. Evidence,
rollback and actual rollout status: October18 industry-buy review and history.

Actual rollout completed October18: public full-scan release98e02363e and private
runtimeb1e318151 are verified; later differences are deploy-harness fixes only.
The12:42 close plan matches source/current profile and October16 session:
BUY2/SELL0/HOLD_NO_ADD7, with24 shared groups and no missing official industry.
Automatic long-term execution is enabled; holdings/orders/ledger are preserved.
This is next-session readiness, not evidence of post-change orders or fills.

## October17 shared industry basis — deployed and plan activated

The user approved the existing public parent-industry definition for long-term
trading and automatic deployment after matched-input validation. One shared
`config/industry_groups.json` defines cohorts; only the long-term board boundary
changes. Short-term groups, weights, budgets and sell protections remain intact.
Officially unclassified stocks have no peer statistics or industry-driven
BUY/SELL signal. New source requires a new close plan, preserving the order ledger.
The frozen October17 comparison of1,983 stocks changes BUY6 to0 and SELL0 to0;
the seven current long-term holdings retain quantities. This is current-input
behavioral validation, not a profitable-edge claim. Deployment receipts and
rollback instructions belong in October17 daily history.
The final full AWS release is `a941b969e`; all four services are healthy on that
source. At23:33 KST the existing close cycle generated the October16 plan
`ltp_d9d318a6e9519412cc06291d`, with matching current policy and source identity.
It is READY_FOR_NEXT_SESSION with seven HOLD_NO_ADD actions and no BUY/SELL.
The existing scheduler/live flags remain enabled; no test order was submitted.
The sealed profile loader is shared across trading and long-term consumers so
a previous-day active cache cannot create a false identity mismatch after deploy.

## October16 verified runtime — both strategies installed

The October15 handoff actually deployed3e304c2fe, including legacy and
chart-no-symmetric-v1, and October16 passive reads confirm the same private
runtime continues cycling. This supersedes the pending/not-installed statements
in the historical checkpoints below. Current runtime health does not prove a
trade or profitable edge. Midday candidate exclusions, successful refresh and
order-evidence limits are recorded in
`docs/strategy_reviews/2026-10-16-market-open-runtime-review.md`.

## October 15 current source — two-strategy operator handoff pending

Both strategy flags are now enabled in the prepared source, with the shared
account ceiling and existing risk authority unchanged. They are not installed
on the operating server. This supersedes the earlier disabled/source-incomplete
checkpoints below; historical research and production receipts remain distinct.

The current cycle's canonical BUY key is retained in the existing ownership
table until flat reconciliation. Account resync uses only that exact key and
positive matched broker fills to recover chart geometry/session state; neither
the latest same-code BUY nor a new candidate may substitute. A positive dated
kt00007 KRX/day-order receipt supports its session date by the documented
same-day validity rule, not a first-fill timestamp. The original timestamp stays
unknown if lost. Earliest confirmed target-1 session wins; break-even requires a
later session. Missing key/order context preserves uncertainty and cannot grant
a session-age exit. Ownership still prevents another strategy trading the symbol.

Recovery: the nullable owner-table column is additive and must be retained with
the canonical journal. Do not delete ownership/order evidence or roll an active
chart portfolio back to a legacy-only engine. The existing deployment backup can
restore the pre-release runtime under retained BUY fences; any post-entry code
rollback must retain chart-aware ownership/SELL monitoring and reconcile pending
orders first. Earlier two-column experimental readers are not schema-compatible.

## October 13 later request — same account, no 50:50 allocation

The user requested real trading on the same account and then replaced 50:50
allocation with identical KRW50m planning bases. Additional funding becomes
available only after broker synchronization; preserve the shared account ceiling
and loss/data-readiness brakes. Existing holdings remain legacy-owned. Current
code includes both an isolated synthetic account and the API source composition.
Separate worker containers and one paper executor are defined in
`deploy/strategy-paper`; the production registry remains disabled and exact
broker fill-session recovery is unfinished. The existing API now owns the chart
decision worker in source, but this has not been deployed. This is not an
activated second strategy. The paper adapter enters
in the first four minutes of the shared risk window, so it is not the earlier
next-open backtest. See [integration and remaining limits](../strategy_reviews/2026-10-13-no-symmetric-validation.md#same-account-preparation).
This supersedes the earlier separate-account review request below, not the
historical research results or deployment receipts.

October14 evening software preparation adds optional general-adapter composition
for atomic strategy reservations in the existing canonical journal and a final
shared-cap/ownership recheck. Credential-free adapter tests cover reservation
rollback and a changed holding/capital snapshot before transport. Production
factory composition now reads the existing registry and shared planning-capital
setting. Disabled/missing policy keeps the legacy path; enabled policy validates
shared-account authority and known strategy instances without granting live-order
permission. The checked-in registry remains disabled. Definitive
pre-transport failures now have a no-replay `NOT_SENT` journal outcome, while
ambiguous transport stays unresolved. This is not live two-strategy deployment.
The next preparation slice adds strategy-scoped sell/cancel identities and
account-bound ownership recovery from the same journal into holdings. A later
cancel decision has a distinct key after a definitely unsent attempt; ambiguous
submissions still require reconciliation. Existing position ownership cannot be
silently overwritten. The 20-completed-session exit now runs in the common scoped
sell loop, after ownership, live-quote/window, pending-order, sellability and
stop checks. Unknown entry age or missing stop does not imply a time exit;
submission still awaits fill reconciliation. Structural-stop policy now runs in
the common engine with an optional frame provider: only the latest completed KRX
session and already-known pivots may raise the stop. Missing, invalid or failed
frame input preserves the stored stop; confirmed prior-session partials permit
break-even. Immediate confirmed fills record the KST partial session and preserve
the same-day stop. The existing WebShell cycle now composes scoped legacy/chart
SELL monitors when the registry is enabled, retaining the unscoped BUY service
and exact preclose identity. Shared runtime settings and the original lifecycle
writer prevent stale monitor state from replacing the active engine state.
The chart frame loader reads once per cycle, independently of the new-BUY flag;
missing input retains the stop. October15 source connects the existing decision
worker to the active API cycle without another service/timer/mount. It reads the
API's existing public-data mount, inherits no broker credentials or Node preload
hooks, reuses a live child, and closes that child on API shutdown. Launch failure
does not abort protective monitoring; the loader still validates all frame
identities and freshness. Production generation remains unobserved. Chart entry
composition was subsequently connected in source as described below;
asynchronous fill-session reconstruction remains unfinished.

October15 entry-cycle source consumes sealed chart signals after revalidating
the completed session and heartbeat following quote IO. Holdings, pending orders
and proxies retain quote priority; chart/legacy watch rankings interleave within
the existing bounded quote cap. Existing snapshot group mapping and context
brakes apply; an unmapped group cannot bypass concentration checks. The normal
risk profile supplies size, with no chart-rank-to-legacy-score conversion.
Chart entries receive first consideration only in the existing risk window's
first four minutes; legacy candidates then retain their ordering and exact
preclose/general order identities. Both routes share one cash/capital policy and
cycle limit, counting pending/ambiguous accepted BUYs as occupied slots. Scoped
consumers follow the original lifecycle writer. Entry geometry/window is checked
again by the scoped executor. Chart pullbacks keep target_1/target_2 unset;
their first obstacle validates entry reward/risk only, with structural stops
owning exits. Existing chart holdings reject minimum-notional top-ups to avoid
mixing signal events. This source is not activated or deployed.
Account resync preserves a cached
chart partial session without inferring target_1 from quantity reduction or
candidate flags. Missing chart entry age remains unknown; an observed flat
snapshot clears the previous position's state. Broker-confirmed reconstruction,
unobserved same-symbol round trips and production activation remain unfinished.
The subsequent recovery slice persists the SELL's scenario and position entry
identity and records positive strictly matched broker fill evidence in the
existing OrderStore. Account sync can restore target_1 completion for that exact
account/owner/position cycle, preventing a second target_1 decision after a
confirmed partial. Chart account switches reject conflicting cached ownership;
old unbound caches are not assigned to the currently selected account and cannot
restore partials.
It does not derive chart_partial_session from order_date, order_time or the local
observation timestamp. Unknown first-fill dates still prevent next-session
break-even promotion; prior-cycle and identity-incomplete orders are not restored.
Journal ownership projection now survives a disabled or absent strategy registry,
so a lost position cache preserves chart identity and unknown entry/partial state.
Admission and worker composition remain separate; source composition does not
establish production operation.
An absent registry cannot authorize chart-key orders or legacy actions against
chart-owned symbols. The same guard runs before authorization, inside journal
reservation and again immediately before transport; ordinary no-ledger legacy
behavior keeps its existing cash and live-authority rules.

## October 12 chart structure redesign — proposed, offline only

October 13 [no-symmetrical-triangle sensitivity replay](../strategy_reviews/2026-10-13-no-symmetric-validation.md): same prices/config, structural exits +2.39% versus all-pattern -3.96%; the largest winner exceeds total profit and the remaining trades lose KRW69,875. Post-hoc in-sample research, no live promotion. AWS networkless one-shot replay completed at 12:54:42 KST after verified production source 2ee507f9b; research source b09b69c56, project kstock-chart-4cceeced2a96, exit 0. All 24 portfolio/4 paired-exit scenarios matched local replay. Production identities/health/restarts/OOM stayed unchanged and engine cycles progressed during observation; full ledger equality was not captured. Receipts are in the report's deployment evidence directory; heartbeat kstock is paused. Separate real account remains review-only.

October 12 [three-month chart-entry simulation](../strategy_reviews/2026-10-12-chart-regime-three-month-simulation.md) is complete: 1,983 current-universe codes, 60 sessions. Basic-cost uniform reference -5.55% vs structural exits -3.96%, with worse drawdown for the candidate. All accepted entries were breakouts; pullback/reversal profitability remains untested. Research only, no live promotion.

Follow-up [matched-entry exit experiment](../strategy_reviews/2026-10-12-matched-exit-validation.md)
is complete: fixed 19 actual fills through October8 close, with 16 excluding
unresolvable same-entry-day exits. Uniform 1R protection/1.5R partial was worse
than the legacy daily model in every tested path/cost scenario; do not promote
these numeric candidates. This does not validate or reject new chart-based entry
selection in that earlier experiment. The subsequent three-month pilot above tests new entries. No live behavior changed.

Production source `4a4603949554` was inspected directly: completed-session geometric
chartScore/trendScore feed scan rows and recommendation ranking. The October 6 public-only design described the original delivery scope, not
the production ranking boundary observed on October 12. Detailed pattern evidence is stripped from
normal row metadata; its entry/failure/target geometry does not drive trade plans.

The user requested connecting that structure to entry, invalidation and profit
protection. [The v0 proposal](../strategy_reviews/2026-10-12-chart-structure-redesign.md)
defines trend pullback/support reclaim, breakout/retest, and confirmed bottom
families; frozen initial risk, pre-partial protection, and a separate long-term
structural-risk exit remain research candidates. An independent offline evaluator
and [operator explanation](../../project-communication/kstock-chart-structure-strategy-proposal.html)
are implemented. Nineteen prior-close entry reconstructions are descriptive coverage,
not profit validation. No live imports, profile changes or orders. Only the independent offline research container was deployed on October 13.

## October 7 superseding chart-factor integration

The user subsequently authorized the shared chart/trend formula for server
recommendations and BUY ranking after operational validation. The active target
is `candidate-four-factor-v2`: one pure TS scorer, a Python completed-session
batch/cache, and shared factors in scan, recommendation, replay and public export.
The public artifact itself and browser weights have no execution authority.
Legacy type-name and moving-average score formulas are removed from active ranking;
setup classification remains entry context. Missing/stale factors remain unavailable,
with no synthetic neutral fallback or old-formula reuse. Per-source GPT weight
selection, account/risk/SELL safeguards and zero live short/loan deduction remain.
Actual activation requires the guarded full handoff receipt, recorded in October7
history. This supersedes the earlier public-only scope below.

## October 6 public chart comparison — implemented for local preview

The server policy below remains unchanged. October7 the user approved one public
comparison basis of geometric pattern structure and trend/level reaction,
precomputed from 120 completed daily bars. See the [approved formulas and official
pattern references](../research/classic-chart-patterns.md#approved-public-comparison-contract).
The comparison has public-only authority; no outer-weight, quality, lead/lag,
short-sale, broker or live execution policy changes. Numeric weights remain an
unvalidated research hypothesis. The first delivery is generated public artifacts
and local preview verification. October7 explicitly authorizes production publication
and the AWS public publisher update; live trading remains unchanged. Implementation and
actual test/data/browser receipts are recorded in [October 6 history](../daily_history/2026-10-06.md).


Last updated: 2026-09-16 KST

## Current override: four-factor source-deployment policy

The September9 continuation supersedes earlier public replay/weekly-weight plans.
Candidate ranking uses lead_lag, chart_type, trend_structure and quality with
a source-bound deployment selection; the checked-in fallback is `45/10/30/15`.
GPT proposes bounded five-point weights locally for
each Git source release; it sees completed-session market evidence, never account
state. Weekly37-grid auto-selection is paused and08:20 validates the deployed seal.
Short/loan live deduction stays0; no short/loan parameter search is enabled.

The public settings surface now mirrors that score contract without granting
runtime authority. Users may vary the four outer weights, the per-chart-type
lookup score, and the ATR/volume quality mix for browser-local comparison.
Lead/lag internals, trend/position bands (`47/27/26`), and the short/loan
`50/30/20 -> 70/15/15 -> 85/15` formula remain fixed and are shown as help
text. `WEAK_MIXED`, `EXTENDED`, and `NONE` have zero default chart-type credit;
the public short/loan maximum deduction is research-only while the live cap
remains sealed at zero.
Order authority and allocation remain separate. The September 10 execution changes
to target selection, sizing caps, rolling net-BUY accounting and protective SELL
reconciliation are documented in the dedicated strategy entries below.
This is a temporary ranking policy, not evidence of profitability.

The September 15 continuity correction preserves the 48-symbol live quote cap
but fills candidate slots by execution readiness and supported setup before
raw-score-only watch rows. Long-term execution can resize an existing sealed
close decision at the next session when close-time allocation alone forced its
quantity to zero and the current matching allocation is ready. Neither path
changes recommendation weights, creates a new signal, relaxes the 103% opening
price guard, bypasses shared budgets, or changes SELL behavior.

The public simulation page/API/replay/R2 publishers are removed; internal Python
simulation and feature-tape generation remain. Implementation and deployment
status are separate: see `docs/daily_history/2026-09-09.md` for remaining evidence,
`shortterm-autotrade-runtime-guide.md` for score meaning, and
`../process/aws-operations-strategy.md` for the four-service rollback transition.

This catalog is the first place a conversation agent should read when the user
asks, "What strategies exist?" or mentions a trading feature from memory.

Every strategy entry must separate confirmed code facts from hypotheses.

This file owns the strategy menu and status, not live-order semantics or
parameter definitions. For any conflict, use
`docs/strategy_memory/trading-operations-strategy.md` for clocks, order types,
and live trust boundaries, and
`docs/strategy_memory/premarket-parameter-inventory.md` plus
`config/premarket_parameter_policy.json` for parameter ownership and defaults.

Detailed short-term runtime and execution flow lives in
`docs/strategy_memory/shortterm-autotrade-runtime-guide.md`.

## Daily leader/follower recommendation component — active

### Agreed contract and evidence routing

이 절은 9월 7~8일 합의한 의미를 정리한다. 아래의 구형 RS 설명은 이 절을
덮어쓰지 않는다. 문서화·로컬 검증·연구 완료·운영 배포는 서로 다른 상태다.

| 합의 | 지켜야 할 의미 | 구현·검증의 기준 문서 |
| --- | --- | --- |
| RS 대신 선행·후행 | 일봉 기준 추천 점수 한 축을 교체한다. 실시간 선행·후행 탐지/진입 엔진을 새로 만들거나 구형 RS에 보너스를 더하는 것이 아니다. | 이 절의 모델 계약과 `domains/rs/daily_lead_lag_score.py` |
| 조정하는 가중치 | 선행·후행 내부 산식은 고정한다. 사용자와 최적화는 추천 총점에서 이 축의 비중을 바꾼다. 기존 품질 성분 연구는 별개이며, 구형 RS gap/similarity 조절을 새 산식에 적용하지 않는다. | `scripts/run_partitioned_internal_parameter_shadow.py`, `domains/strategy_parameters/profile_search.py` |
| 계산 재사용 | 동일 날짜·공식 업종·자료·산식의 고정 점수를 저장한다. 새 날짜·관련 자료 수정·산식 변경은 재계산한다. 오늘 점수를 과거에 복사하지 않는다. | [AWS 계산 수명주기](../process/aws-operations-strategy.md#pending-local-daily-factor-cache-rollout) |
| 시뮬레이션의 역할 | 가중치 후보마다 순위·매수·매도·현금·예약금·보유자산을 다시 계산한다. 점수 캐시 재사용은 거래 재현 생략이 아니다. | [자본·추가매수 계약](premarket-parameter-inventory.md#operator-holdings-goal-2026-09-07) |
| 5천만원 기준 | 전략 계획 자본 가정이다. 실제 잔고라는 주장이나 현금 한도 초과 권한이 아니다. 실제 주문 가능 현금·보유 원가·매수 예약금·리스크는 독립 상한이다. | [자본 계약](premarket-parameter-inventory.md#operator-holdings-goal-2026-09-07) |
| 하루 최대 5건 | 승인된 약세/중립/강세 0/3/5 목표 상한이며 매일 5건 보장이 아니다. 안정화·준비상태·리스크로 더 줄거나 0이 될 수 있다. 매도했다고 당일 매수 횟수가 환급되지 않는다. | [실행 기준](shortterm-autotrade-runtime-guide.md), `domains/risk/daily_buy_budget_policy.py` |
| 두 달 3~4천만원 | 40거래일 시점의 주식 보유 평가액을 보는 참고 목표다. 수익·총자산·기한 달성을 보장하지 않으며 강제 매수/매도나 한도 완화 근거가 아니다. 최소금액 미달 보충매수와 일반 피라미딩도 구분한다. | [목표와 미검증 한계](premarket-parameter-inventory.md#operator-holdings-goal-2026-09-07) |
| UI·상세·설정·학습 일치 | 같은 선행·후행 점수 의미와 모델을 전달한다. 브라우저 사용자 설정은 연구용이며 실전 프로필을 수정하지 않는다. 구형 학습 결과를 이름만 바꿔 새 모델로 사용하지 않는다. | [검증 묶음](../process/task-validation-matrix.md#daily-leadlag-agreement-bundle) |
| 서버 자동 운영 | 매번 로컬 PC로 계산할 필요가 없는 서버 재사용 구조다. 최초 전체 계산 비용은 남는다. 학습 후보 생성, 검증·조건부 채택, 사이트 공개, GitHub 소스 반영은 서로 다른 단계다. | [자동 가중치와 배포](../process/aws-operations-strategy.md#automatic-weights-versus-automatic-publication) |
| 실패·롤백 | 데이터/모델 불일치나 연구 실패를 이유로 준비 검사를 우회하지 않는다. 직전 정상 소스·자료·프로필을 함께 보존한다. 사이트의 독립 결과물 일부 실패와 실전 매수 데이터 장애를 구분한다. | [AWS 운영 기준](../process/aws-operations-strategy.md), [검증 표](../process/task-validation-matrix.md#daily-leadlag-agreement-bundle) |

현재 확인 범위: 일별 고정 점수 캐시와 API/테이프 일관성, 배포 소스와
후보 소비자 신원은 확인됐다. 별도 1년치 연구와 수익성은 완료·입증되지
않았으며, 현재 활성화는 검증된 수익 전략이 아니라 사용자 승인 임시 운영
정책이다.
현재 실행 상태는 [agent_state.json](agent_state.json)과
[최근 기록](../daily_history/daily-history-index.md)을 읽고 실제 증거를 확인한다.
연구 보고서의 `promotion_allowed=false`를 문서 합의만으로 바꾸지 않는다.

- User approved replacing the RS recommendation component, not introducing a realtime engine. Historical branch `codex/lead-lag-isolated-20260902` contains the daily temporal model now reused in `domains/rs/rs_lead_lag_domain.py`; the adapter is `domains/rs/daily_lead_lag_score.py`.
- Model identity: `industry-lead-lag-daily-role-max-v1`. Within official-industry peers, use 1–5-session lag/reverse correlations, next-three-session event CAR and 60/120-session stability. One score is the maximum of a valid selected leader role and confirmed waiting/reaction-start follower roles; no additive role bonus or old RS term. The raw relation score remains zero for unconfirmed/insufficient evidence, but the four-factor total uses a neutral 50 for only those two statuses. Confirmed `caught_up` and `relationship_departed` zeroes stay zero. This prevents missing evidence from consuming the full outer weight without turning it into a BUY signal.
- Training and browser/Python replay consume the same score plus status. Every historical score is refit from that close's data prefix; feature tape v3 preserves the point-in-time status so neutral imputation cannot leak today's state backward. Current membership replay is still not historical membership evidence. Legacy gap/similarity columns stay null. Old learned profiles, replay bases and public summaries cannot silently cross this model boundary.
- Fixed-factor reuse is implemented locally in `domains/rs/daily_lead_lag_cache.py`: cache each official-industry/date calculation using normalized trailing input, membership, configuration and calculation source identity. A hit is the same dated calculation, not today's score copied backward. Candidate ranking, entry/exit and capital replay still run for each outer-weight profile. Corrections invalidate affected factors; corrupt/unwritable entries recompute without granting order authority. Fixed historical 54-peer/two-session evidence: cold 12.341s, warm 0.762s with exact uncached parity; this is not full-universe optimization speed or AWS memory evidence.
- Status: local implementation/verification; full-universe data rebuild, actual retraining, out-of-sample benefit and capacity validation pending. The earlier role-bonus study failed promotion and is not evidence for this replacement. Measured synthetic fit cost was about 0.95s for 20 peers and 6.93s for 60 peers on the local host; this does not establish AWS capacity. Do not activate the full daily/PIT pipeline on AWS without bounded capacity evidence.
- Existing entry setups, SELL, cash/position/count limits, readiness and broker authority remain separate. Rollback requires reverting this scoped migration with its matching old data/profile artifacts; never mix old scores with the new identity. No AWS/Cloudflare deploy or broker action was performed.

## Status Legend

- `active`: implemented in code and covered by at least basic tests.
- `active_defensive`: implemented as a risk brake, not as an alpha predictor.
- `implemented_shadow_needs_evidence`: implemented and testable, but not
  approved as live behavior.
- `hypothesis`: documented idea needing review evidence.
- `watch_only`: visible/reviewed but should not drive execution yet.
- `retired`: retained only for historical routing; not current policy.
- `not_found`: user-described behavior was not found in code.

## Agent Intro Summary

When introducing the current strategy system, say:

```text
The system currently has scan/recommendation ranking, pullback/breakout/rebound
setup strategies, a stale-snapshot CTX brake for scan-time caution, a runtime
live-group breakdown/surge overlay for dynamic buy braking, opening/intraday
timing gates, constrained preclose pullback entry, pending-order continuity
handling, and price/risk-based sizing. CTX and the live-group overlay are not
stand-alone alpha predictors; they are defensive execution controls that still
need post-market review evidence.
```

## Strategy: Shared Tradable Core And Point-In-Time Simulation

- Status: `active_defensive`
- Purpose: Keep long-term, short-term, RS, short-sale collection, public-site
  results, and live recommendation inputs on one bounded stock universe. The
  shared-core contract remains active; runtime code and focused tests now use a
  full dated automatic profile with fail-closed fallback; current evidence does
  not support a non-default live profile.
- Confirmed from code:
  - The shared calculation universe is `public_scan_common_equity_v1`. Stage 1
    collection starts from `data/tradable_core_reference_kr.json`; its validated
    scan becomes the active snapshot, and every downstream lane uses that exact
    membership and fingerprint.
  - Production requires one non-empty active snapshot and exact membership,
    count, and fingerprint parity across every calculation lane. No numeric
    universe target or ceiling is a strategy parameter.
  - The retired 2,000-symbol list is restoration-only at
    `data/reference/manual_universe_kr_2000_reference.json`. Runtime, public
    export, simulation, and tests must not load it.
  - Scan/recommendation, RS, long-term refresh/research, and short-sale
    collection now derive their expected symbols or counts from the same
    tradable core.
  - Short-term simulation replays every available core symbol and selects the
    daily TOP N from that date's rows. It no longer filters history through
    today's bullish candidates.
  - Historical RS is recalculated at each historical close using the
    production group/laggard follow score. Missing point-in-time RS becomes
    zero and never falls back to the latest snapshot score.
  - A close signal enters or exits at the next available session open.
    Signal date, entry date, and exit date are separate evidence fields.
  - The public display summary remains the latest 21 trading bars (`1m`). Live
    candidate-weight selection is a separate rolling 63-trading-bar (`3m`)
    grid. The server builds the requested replay horizon and reuses that base
    across the 26 candidate weight combinations.
  - The current replay still uses today's core membership for past dates and
    excludes fees and slippage. Therefore it is descriptive evidence, not an
    unbiased promotion backtest.
  - The 2026-07-31 decision retires the manual three-month parameter override.
    WebShell, Linux premarket preparation, and deploy verification use one dated
    all-lane runtime profile. A non-default profile still requires exact OOS
    promotion evidence; otherwise both lanes use the checked-in fallback.
  - Missing, stale, corrupt, or non-promotable runtime-profile input falls back
    to the checked-in short-term weights `lead_lag 45 / chart_type 10 /
    trend_structure 30 / quality 15` and
    the complete checked-in long-term/anomaly profile. The fallback does not
    bypass execution safety gates.
  - Public short-sale/lending display rows and private scoring rows are
    separate artifacts. The public table projects reduced read-only fields for
    the full common core; the private artifact additionally keeps component
    coverage status, point-in-time history, exact universe fingerprint, and
    paired snapshot ID.
  - A fresh exact-core private snapshot with accepted short-sale coverage
    computes `short-value-loan-composite-risk-v3` for short-term recommendation,
    live-candidate shadow evidence, and long-term research. `ka10014` supplies
    short trade quantity, value, ratio, and average price; `ka10015` supplies
    the total trade value denominator.
  - Quantity-ratio flow uses current/exact 5-day/exact 20-day averages at
    50/30/20. Short evidence then uses quantity-ratio flow/current value ratio/
    prior-40-day value spike at 70/15/15, followed by short evidence/lending at
    85/15. The 40-day comparison is KSTOCK-internal, not an official KRX ratio.
  - Lending is gated by observed short evidence and cannot create a risk score
    alone. Missing windows or evidence retain their fixed denominator shares;
    weights are not redistributed. Public research/simulation deduction remains
    capped at 10 points; live candidate application is currently capped at zero
    by `shadow` execution mode.
  - Public research surfaces expose browser-local candidates for the period,
    short-evidence, short/loan, range-scale, and maximum-deduction settings. The
    deployed profile supplies reset values, but browser candidates never become
    runtime-profile, broker, or order settings.
  - v1/v2 artifacts remain readable with their legacy short-ratio/lending
    semantics; readers do not synthesize v3 value evidence.
  - Reported net short balance and KRX short-sale-overheat designation are
    uncollected and excluded. Executed short flow and lending balance are not
    remaining net short positions.
  - The collector retains date-local short-flow/lending history and dynamic
    simulation can apply the normalized candidate profile before TOP-N
    selection. The history is currently `derived_unverified_scored`, not
    point-in-time publication-verified, so it remains descriptive and
    `promotion_eligible=false`.
  - Production collection attempts short-sale and lending history for every
    active common-universe member. Missing symbols remain explicit and each
    component's coverage is recorded as a warning/receipt metric, not a default
    percentage gate. Zero accepted evidence or an explicitly requested floor
    violation still blocks. A successful
    public/private pair is archived immutably with publication time, exact
    membership fingerprint, snapshot ID, and content hashes before latest
    artifacts are replaced.
  - The weekly profile remains the scoring anchor. A current-session daily
    overlay adjusts entry score and new-BUY counts, applies market
    deterioration immediately, and relaxes only in bounded daily steps. Its
    policy and overlay fingerprints are part of recommendation cache identity.
  - Equity-proportional allocation subtracts current holdings and working BUY
    reservations from target and ceiling gaps. Missing valuations fail closed;
    target excess blocks new BUY but never forces a SELL.
  - A research-only account ledger now replays cash, reservations, pending and
    filled BUYs, concurrent positions, costs, stop, partial target 1, target 2,
    trailing, maximum holding, and rolling committed-BUY caps. The canonical
    evidence adapter has not yet populated it, so near-maximum-profit claims
    remain blocked.
- Not confirmed:
  - Unbiased performance after historical constituent changes, delistings,
    fees, tax, slippage, and opening gaps.
  - Predictive value from adding short-sale metrics to recommendation scores.
  - Historical publication availability for the new anomaly history and
    verified official ingestion paths for reported net short balance or KRX
    short-sale-overheat designation.
  - Runtime duration on the production host. The local compatible 64-bit
    runtime completed the cold 946-symbol one-month replay in 237.376 seconds;
    a new process reused the cache in 1.295 seconds.
- Evidence level: local code, contract/unit tests, TypeScript checks, public
  production build, and rendered browser review. No deployment or live process
  restart was performed for this change.
- Main code paths:
  - `domains/universe/tradable_core.py`
  - `universe_kr_template.py`
  - `domains/recommendation/simulation_service.py`
  - `platform/api/public_api.py`
  - `platform/api/web_shell_service.py`
  - `scripts/run_rest_morning_pipeline.py`
  - `scripts/run_linux_morning_pipeline.py`
- Safe next action:
  - Keep the automatic all-lane fallback and readiness fail-closed behavior.
    Build a complete account-ledger replay before allowing a non-default profile;
    stored candidate profile data must never be interpreted as live application.
  - Refresh the full common-core static dataset before deploying the public
    site; do not mix the old one-year static summary with the new one-month
    contract.
- Escalation boundary:
  - Do not restore the archived 2,000-symbol list into active calculation or describe the automatic
    runtime profile as proven edge without complete point-in-time evidence,
    aligned contracts/tests, and a rollback path.
  - Do not promote the short-sale/lending overlay beyond the capped warning
    penalty, treat reconstructed replay as promotion evidence, or connect it
    directly to execution/SELL until point-in-time semantics and outcome
    evidence are reviewed.

## Strategy: Long-Term Industry Cycle Engine

- Status: AWS next-session BUY execution observed October19; automatic SELL
  remains blocked by missing price-confirmation production. Scheduling health
  does not establish complete BUY/SELL operation.
- Historical distinction, verified October20:
  - `646b3af97` (July7) connected state-based long-term exits. Before
    `706031fbc`, target-quantity reductions created SELL deltas; non-target
    holdings used `watch_only` HOLD, `trim_hold` partial SELL, and `exit` full
    SELL (other non-target holdings also defaulted to SELL).
  - `706031fbc` (August1; work recorded in July31 daily history) required
    explicit price confirmation and minimum-holding evidence, changing absent
    evidence to `HOLD_NO_ADD`. The documented rationale was to prevent rank,
    allocation or anomaly changes alone from liquidating positions.
  - Therefore "long-term sell rules never existed" is incorrect. Current
    `price_trim_confirmed` / `price_exit_confirmed` consumption does not prove
    a production producer exists. The original approval provenance of the
    later restriction is still under historical review; neither removing the
    guard nor inventing a new trigger is authorized by this factual correction.
  - Verify `state_cycle_domain.py` -> `rebalance_logic_domain.py`
    (`_sell_guard_snapshot`) -> `engine_service_application.py` close-plan /
    next-session submission, all under `domains/longterm/`. The short-term sell
    monitor excludes long-term positions and is not a substitute exit owner.
    See [July31 record](../daily_history/2026-07-31.md) and
    [October20 evidence](../daily_history/2026-10-20.md).
- Purpose: Rank industries first, then build stock-level rebalance actions
  from the selected long-term scenario at the daily close and submit approved
  orders only in the next session.
- Confirmed from code:
  - The active long-term decision chain is now split into three layers so UI
    and backend use the same language:
    - `industry_state`
    - `stock_state`
    - `trade_decision`
  - The current industry-state cycle is:
    - `uptrend` -> hold or fresh buy only when the stock is also strong
    - `turnaround` -> small new buy only after stock-level recovery confirmation
    - `recovery` -> buy or add only when the stock is moving with the group
    - `mixed` -> watch only
    - `cooling` -> no fresh buy; trim only when weakness is visible
    - `weak` -> no new buy; exit is only eligible when an independent price
      trigger and minimum-holding evidence are both present
  - The long-term ranking no longer uses official-event or classification-quality
    score weight in the active cycle score. Those remain context or gating
    fields, not primary ranking drivers.
  - Classification confidence is now a harder gate at `0.70`; low-confidence
    names are blocked from active candidate scoring instead of being treated as
    soft quality hints.
  - The live long-term engine now exists under `domains/longterm/`:
    - `execution_policy_domain.py`
    - `rebalance_logic_domain.py`
    - `engine_service_application.py`
  - Shared data and account plumbing are reused, but execution ownership is
    isolated:
    - long-term rows use `strategy_scope=longterm`
    - short-term execution filters to `strategy_scope=shortterm`
    - shared rows preserve `strategy_scope`, `engine_id`, `scenario_id`, and
      `target_weight_pct`
  - The engine keeps separate runtime state in
    `cache/longterm_engine_state.json`.
  - Operator control endpoints now exist:
    - `GET /api/longterm/state`
    - `POST /api/longterm/start`
    - `POST /api/longterm/stop`
    - `POST /api/longterm/run-close-cycle`
    - `POST /api/longterm/run-next-session-orders`
  - The close cycle now creates a next-session rebalance plan instead of
    stopping at research refresh.
  - Scenario review now allocates only `buy_or_hold`, `small_new_buy`, and
    `buy_or_add` decisions. `small_new_buy` receives a smaller paper weight than
    the full-size buy states.
  - The primary quality-core scenario may include a `risk_review` candidate
    only when every risk is soft. Drawdown, weak-trend, rollover, or volatility
    labels cap the candidate at the existing small-new-buy multiplier. Missing
    data/classification, thin liquidity, high ATR, overheat, and chase risk
    remain hard exclusions. The defensive-core scenario still excludes all
    risk-review candidates.
  - A runtime long-term profile change invalidates the old close plan. The
    next close cycle bypasses the ordinary 20-session cadence only to build a
    new plan from a board carrying the same current profile. An old-profile
    board remains fail-closed and submits no order.
  - The next-session BUY path submits a current-price limit order through the
    sealed general REST `BrokerClient`, not the operator-liquidation gateway;
    non-REST providers keep their existing gateway reservation route. It
    requires a live current price, blocks above 103% of the plan reference
    price, and writes shared order rows tagged `strategy_scope=longterm`. A
    shared-budget cap can only reduce the sealed planned quantity. The exact
    September 16 pre-submit operator-route legacy record may retry once with
    the same action identity; ordinary rejected, accepted, or ambiguous
    outcomes remain duplicate-suppressed. Deployed source8dff has no price-trigger
    producer, so it remains `HOLD_NO_ADD`. The October20 local implementation
    above supplies that producer; deployment must be verified separately.
  - Long-term rebalance planning now skips BUY actions when the same symbol is
    already held by another strategy scope in the shared account, so engine
    ownership stays separate instead of double-stacking the same name.
  - The current runtime uses the active allocation profile's continuous
    market-strength/equity curve and long-term lane ratio. The older `35%`
    engine budget and `300,000 KRW` opening cap are legacy fallback behavior
    only when runtime allocation authority is unavailable; they are not the
    normal target.
  - Existing long-term holdings that fall out of target allocations now branch
    by state instead of forcing one blanket sell:
    - `watch_only` -> hold
    - `trim_hold` -> partial-reduce candidate only with a price trigger
    - `exit` -> full-sell candidate only with a price trigger
  - On deployed source8dff, absent long-term price triggers still keep both
    sell candidates at `HOLD_NO_ADD`. See the October20 implementation above.
  - The unattended owner loop now covers both long-term windows:
    - `18:05` close-cycle refresh
    - `09:01` next-session rebalance submit
  - The unattended runtime now also self-heals long-term activation:
    - `scripts/ensure_longterm_engine.py`
    - `scripts/ensure_longterm_engine.ps1`
    - owner loop now runs a `08:55` long-term engine ensure step before the
      `09:01` next-session order window
    - close refresh can auto-start an inactive long-term engine with
      `force_refresh=true` instead of silently failing when the engine was
      stopped overnight
    - bootstrap now performs a late next-session order catch-up until `09:30`
      when the `09:01` marker is still missing and today's long-term submit has
      not already been recorded
  - The operator UI now exposes a dedicated long-term engine lane through:
    - `KIWOMWEB/src/pages/operator/AutoTradePage.tsx`
    - `KIWOMWEB/src/pages/operator/LongTermEnginePanel.tsx`
  - The read-only research routes remain public-only:
    - `/longterm`
    - `/longterm/:industry`
  - The active public long-term page lives at:
    - `public-web/src/pages/public/LongTermPage.tsx`
    - `ui-shared/components/LongTermStockWorkspace.tsx`
  - The long-term board now uses the shared tradable core for active
    calculation and retains the 2,000-symbol manual universe only as metadata
    reference truth. Legacy expansion and backlog fields remain outside the
    active operating story.
- Not confirmed:
  - Net live edge after tax, slippage, next-session gap risk, and regime
    change.
  - Whether scenario weights are robust enough for unattended scale-up without
    more post-trade review.
  - Whether the current-price limit and 103% reference guard provide acceptable
    fill quality during volatile openings.
- Evidence level: code plus engine/API/UI/harness contract tests. Execution
  authority now exists, but real-money outcome evidence is still limited.
- Related tests:
  - `tests/test_longterm_engine_contract.py`
  - `tests/test_longterm_api_contract.py`
  - `tests/test_longterm_close_refresh_script.py`
  - `tests/test_tomorrow_automation_go_no_go.py`
  - `tests/test_today_real_trade_check.py`
  - `tests/test_gateway_launch_scripts.py`
  - `tests/test_operator_ui_copy_contract.py`
- Main code paths:
  - `domains/longterm/engine_service_application.py`
  - `domains/longterm/rebalance_logic_domain.py`
  - `domains/longterm/execution_policy_domain.py`
  - `domains/position/position_service_application.py`
  - `domains/execution/execution_service_application.py`
  - `platform/api/api_server.py`
  - `platform/api/web_shell_service.py`
  - `scripts/run_longterm_close_refresh.py`
  - `scripts/ensure_longterm_engine.py`
  - `scripts/run_longterm_next_session_orders.py`
  - `scripts/run_kiwoom_auto_prepare_forever.ps1`
  - `KIWOMWEB/src/pages/operator/AutoTradePage.tsx`
  - `KIWOMWEB/src/pages/operator/LongTermEnginePanel.tsx`
- Failure modes:
  - Letting short-term counts or execution paths accidentally include
    long-term rows.
  - Submitting rebalance orders from stale long-term board data.
  - Opening-session retry storms if markers do not suppress duplicate runs.
  - Letting another engine already own the same symbol in the shared account
    while long-term still tries to open a fresh BUY.
- Safe next action:
  - Keep shared data plus shared account, but separate engine state and
    separate `strategy_scope`.
  - Review actual open-session fills and slippage before increasing allocation
    or broadening scenario count.
  - Tighten the existing limit-price/reference guard only if reviewed opening
    evidence shows poor fills or excessive skipped opportunities.
- Escalation boundary:
  - Do not merge long-term and short-term execution ownership.
  - Do not remove `strategy_scope` filtering or next-session-only execution
    gating without explicit approval, rollback notes, and new regression tests.

## Strategy: Weekly Parameter Research And Continuous Daily Allocation

- Status: `recent_63_weight_rule_implemented_local_not_deployed`
- Purpose: Select short outer weights from the latest 63 completed sessions,
  then use checked-in continuous market strength and account net equity each
  morning to choose gradual short/long exposure without manufacturing a daily
  spend amount.
- Configured continuous curve:

| Strength | Combined target / ceiling | Short share | Daily hard BUY | Rolling 5 / 20-session BUY |
|---:|---:|---:|---:|---:|
| 0 | 10% / 15% | 30% | 0.5% | 1% / 2% |
| 25 | 15% / 20% | 35% | 1% | 2% / 4% |
| 50 | 35% / 45% | 50% | 2% | 4% / 8% |
| 75 | 55% / 65% | 55% | 3% | 7% / 12% |
| 100 | 70% / 75% | 60% | 4% | 10% / 16% |

- Confirmed implementation:
  - Values between anchors are interpolated and amounts scale from account net
    equity. At 20,000,000 KRW, strength 25 targets 3,000,000 KRW and strength
    100 targets 14,000,000 KRW. The curve's uncapped limits at strengths
    25/75/100 are 200,000/600,000/800,000 KRW, while executable 60-session caps
    from cash are about 50,000/183,333/233,333 KRW before the short/long split.
    Holdings, working BUY reservations, remaining target gap, and ceiling room
    can reduce the actual amount to zero.
  - Allocation hard ceilings and no-force-BUY/SELL rules are fixed safety
    policy. Under the active 2026-08-03 rule, shared allocation and daily
    response stay at their checked-in defaults rather than being optimized.
  - Market strength uses market/breadth/context risk with a five-session EMA,
    2.5 percentage-point daily target change cap, and three-session minimum
    hold for the displayed regime label.
  - The active weekly search evaluates all 36 positive 10-point
    RS/pattern/quality outer-weight combinations (each 10 through 80, sum 100)
    plus the exact checked-in
    fallback baseline, for 37 profiles total, on the latest 63 completed trading
    sessions. Score internals, anomaly, entry/activity controls, long-term,
    allocation, risk, and order settings remain checked-in defaults.
  - The weekly input builder now inspects reference-mode replay counts and
    membership without expanding every replay row into a second observation
    object graph. The harness materializes only the latest 63 sessions, streams
    the canonical evidence hash, and Sunday plus first-session catch-up work
    runs in bounded child workers without broker/account/deploy credentials.
    Catch-up builds the semantic input in a child before the parent claims its
    exact fingerprint. Child failure retains the checked-in fallback and does
    not authorize orders.
  - At 08:20, a weekly result younger than seven days is reused only when its
    evidence fingerprint is unchanged. If it is stale or a midweek evidence
    fingerprint changes, daily preparation immediately applies the complete
    checked-in fallback; it does not run the expensive search in the market
    start path. Full search remains owned by the Sunday 07:00 window. Daily
    preparation validates the dated profile, activates it while stopped or
    stages it for the next cycle, and falls back as a whole profile. Deployment
    verification also requires the consumer's three weights to equal the
    selected profile exactly.
  - Candidate score weights, quality/anomaly inputs, minimum score, minimum RR,
    and WAIT tolerance consume the active profile.
  - Each parameter group has a setting-to-consumer trace and mutation/effect
    audit.
  - Existing positions above target stop new-BUY capacity; market strength,
    target gaps, and anomaly never force a SELL.
  - Long-term target/rank/sector exclusion becomes `HOLD_NO_ADD`; only explicit
    `trim_hold` or `exit` may produce SELL.
- Current evidence:
  - The 2026-08-03 local harness evaluated 36 outer-weight profiles over the
    latest 63 sessions (2026-04-24 through 2026-07-28) and selected RS 55 /
    pattern 15 / quality 30.
  - The selected replay modeled 130 trades and 11 no-trade sessions, with
    objective -128.312359, cumulative return -52.9218%, and maximum drawdown
    -66.6604%. This proves selection/parity plumbing, not a profitable edge.
  - No later validation/test/consensus gate is active. No AWS deployment or
    live order was performed for this change.
  - The observed active universe was 946 for that collection only. Membership
    and count are derived at runtime and shared by every calculation lane.
  - A fresh local 946-symbol, 36-profile run completed with `selected` status at
    287.01 MiB peak RSS after the memory changes. This is not proof that the
    archived 2,000-symbol reference is ready for active calculation; that
    promotion still requires a separate synthetic/shadow capacity and exact-
    parity run on the target server.
  - No mature long-term 1/3/6-month observation set is available: zero mature
    long outcomes. The 18:05 PIT capture repairs future evidence only.
  - Raw RS gap/similarity, point-in-time anomaly history, and WAIT distance are
    absent; pattern inputs are partial. Thirteen short parameter paths were dead
    rather than proven effective.
  - The current evaluation keeps next-session open entry, TOP-3 selection,
    stop/target-1 and at most one-session close fixed. It does not replay
    position sizing, trailing/partial exits, target 2, account cash, pending
    orders, fills, or concurrent position lifecycle.
  - The previous broader 2026-08-02 search remains historical risk evidence;
    its `needs_evidence` verdict no longer gates the active weight-only rule.
- Safety boundaries and current drift:
  - WebShell passes the runtime profile to candidate scoring and candidate-level
    gates, then forwards effective short-term/allocation values through
    ExecutionService to RiskService. Parameter application authorizes and submits
    no order.
  - Missing/stale/corrupt/invalid profile input uses the complete checked-
    in fallback. Readiness failure zeroes BUY caps, clears policy and the
    consumer-current marker, and makes real start fail closed; the activated
    candidate profile remains stored rather than rolling back the whole state.
  - The read-only preview reports `shadow_only=false` and derives `live_applied`
    from the actual consumer marker. Runtime, deploy verification, and focused
    tests use the automatic `runtime_profile:*` contract.
  - Fixed defensive/neutral/good KRW bands apply only while runtime allocation
    is inactive. A readiness-passing checked-in runtime profile activates the
    continuous allocation instead, so those bands are not an automatic rollback.
    Broker/order authority and price exits remain unchanged; public/operator
    anomaly candidate controls are public research/simulation-only and do not
    alter the runtime profile or execution path.
  - Direct AWS staging on 2026-08-02 verified exact commit `1de63fdf` in all
    four healthy services. The engine remained stopped, all three BUY brakes
    remained engaged, and the daily order count remained zero. This proves the
    staged runtime and safety state, not the next trading session's 08:20
    application; that remains pending evidence.
- Main code paths:
  - `config/premarket_parameter_policy.json`
  - `domains/risk/premarket_parameter_policy.py`
  - `domains/risk/regime_deployment_policy.py`
  - `domains/strategy_parameters/`
  - `scripts/run_trading_parameter_harness.py`
  - `platform/api/web_shell_service.py`
- Required next evidence:
  - A fresh v2 canary on the sealed bounded sample (at most 1,000 symbols)
    proving strictly higher net return and
    objective than the sealed baseline with no worse drawdown before AWS/live
    profile packaging.
  - Current-session 08:20 proof that selected, runtime, and consumer weights and
    fingerprints match, plus verified zero-BUY fail-closed behavior on mismatch.
- Rollback:
  - Restore the source-bound four-factor `50/10/25/15` seal, minimum score
    55, public-research anomaly maximum deduction 10, live anomaly maximum
    deduction zero (`shadow`), and price-confirmed exits. The live
    execution universe is read from the current sealed membership rather than
    a fixed count, and BUY limits remain 4 positions, 1 per
    day, 1 per cycle. Because that checked-in profile still enables
    continuous allocation when readiness passes, a true cash-allocation rollback
    requires an explicit runtime-allocation disable or new-BUY pause; keep SELL
    monitoring active during reconciliation.

## Strategy: Shared Daily New-Buy Budget

- Status: `active_with_runtime_override`
- Purpose: Prevent short-term and long-term BUY orders from independently
  spending past the intended daily cash deployment level. Runtime allocation
  supplies the active target/cap when ready; fixed regime bands are fallback.
- Confirmed from code:
  - Filled and submitted/accepted/working BUY notional is counted across both
    `shortterm` and `longterm`.
  - Confirmed SELL proceeds restore rolling net-BUY capacity from the next KRX
    session. Credit uses the fill session and explicit strategy scope; same-day,
    unfilled, missing-fill-time, or unscoped SELL does not restore a lane.
  - When runtime allocation is inactive, fallback budget bands are:
    - `risk_off`: target/cap `0 / 0 KRW`
    - `defensive`: target/cap `200,000 / 300,000 KRW`
    - `neutral`: target/cap `400,000 / 500,000 KRW`
    - `good`: soft target/hard cap `700,000 / 900,000 KRW`
  - The `700,000 KRW` fixed-fallback good-regime value is a soft target, never
    a minimum spend. With readiness-passing runtime allocation, continuous
    net-equity values override that table. Missing candidates, risk blocks,
    price, cash, or broker limits may leave actual spend below target or at zero.
  - Effective minimum order notional steps down with the regime:
    `100,000 / 200,000 / 300,000 KRW` for defensive/neutral/good.
    It is never reduced to fit a smaller budget and never uplifts quantity. A
    one-share exception applies only when the share itself clears the minimum
    and all cash, risk, rolling-budget, gateway and `1,000,000 KRW` order caps.
  - Weak market, group-breadth, or CTX evidence prevents promotion to the good
    budget even when recommendation count and top score are high.
  - The operator surface shows regime, target, cap, filled, reserved,
    committed, and remaining values. The public site does not expose account
    budget controls.
- Not confirmed:
  - That reaching or spending `700,000 KRW` on good days improves net results;
    the current 20,000,000 KRW curve reaches a 700,000 total hard ceiling only
    near maximum strength, not as a required spend.
  - That current regime thresholds are stable across recommendation-weight
    changes or larger account sizes.
  - Concurrency safety across separate processes; the current shared order
    journal is authoritative within the API process and must be reconciled
    before any multi-process execution expansion.
- Evidence level: local code, unit/contract tests, TypeScript build, no deploy
  or broker order.
- Main code paths:
  - `domains/risk/daily_buy_budget_policy.py`
  - `domains/risk/risk_service_application.py`
  - `domains/execution/execution_service_application.py`
  - `domains/longterm/engine_service_application.py`
  - `platform/api/web_shell_service.py`
- Failure modes:
  - Treating the 70만원 target as an obligation and lowering candidate
    thresholds to fill it.
  - Excluding working orders and therefore reserving the same cash twice.
  - Confusing the old per-order 30만원 minimum with the new daily 30만원 cap.
  - Letting the 09:01 long-term engine consume the entire good-day allowance
    before short-term market evidence is available.
- Safe next action:
  - Run shadow/paper review for at least 20 sessions by regime, including
    blocked high-price shares, fills, reservations, cancellations, slippage,
    and unused target budget.
- Rollback:
  - Pause new BUYs, keep SELL monitoring active, reconcile working orders,
    and only then disable the budget policy. Candidate weights keep their
    separately approved provenance/fallback path and must not be changed as a
    side effect of budget rollback. Never roll back by immediately reopening
    unlimited BUYs.

## Strategy: Short-Term Seed Fast Exposure Overlay

- Status: `active`
- Purpose: Let the short-term engine scale with market quality while treating
  long-term plus short-term holdings as one combined account exposure budget.
- Confirmed from code:
  - `capital_deployment_profile=seed_15m_fast` applies to
    `small_seed_10m`, `seed_15m`, and `seed_30m` capital profiles. Crossing
    20m KRW therefore does not silently disable the overlay.
  - Combined exposure targets are:
    - `defensive`: `30%`
    - `neutral`: `50%`
    - `good`: `100%`
  - `build_order_plan(...)` caps the next BUY by the remaining value under the
    active combined exposure target. When the current investment ratio already
    fills the target, the next BUY quantity is `0` with
    `capped_by=target_investment_ratio`.
  - Gateway hard caps are now available to the order plan through
    `max_order_qty` and `max_order_value`, so live order sizing is reduced
    before Gateway preview/submit instead of repeatedly producing oversized
    preview-blocked orders.
  - REST `general` execution preserves the selected fast overlay. REST `pilot`
    still forces `current_safe`. The fast overlay can use the hard capacity of
    12 positions and its `1/2/3` regime cycle limits even when the learned base
    profile is `4 positions / 1 per cycle`; the daily BUY cap, loss brakes,
    quote/freshness checks, group exposure, and Gateway quantity/notional caps
    remain authoritative.
- Not confirmed:
  - Whether the `100%` good-market target improves realized returns after tax,
    slippage, failed fills, and intraday reversal risk.
  - Whether the current market-regime thresholds are robust enough for larger
    capital without post-trade review.
- Evidence level: unit and contract tests for regime targets, combined
  exposure cap, order-value cap, and Gateway cap status exposure.
- Main code paths:
  - `domains/risk/risk_service_application.py`
  - `domains/execution/order_logic_domain.py`
  - `domains/execution/execution_service_application.py`
  - `platform/api/web_shell_service.py`
  - `platform/api/kiwoom_session_gateway.py`
- Safe next action:
  - Review actual fills and skipped-buy reasons after the next live session
    before increasing regime thresholds or removing the cash reserve.
- Escalation boundary:
  - Do not treat the target ratio as guaranteed invested capital. It is an
    upper target that can still be reduced by account cash, risk, order limits,
    stale data, and Gateway safety checks.

## Strategy: Context Weakening / Sector Weakness Brake

- Status: `active_defensive`
- Purpose: Prevent late chase entries when leader, group breadth, market, and
  own-symbol weakness suggest follow-through risk.
- Confirmed from code:
  - Scores are computed from built scan/recommendation rows, not live ticks.
  - Full score uses leader, breadth, own weakness, and market risk-off proxies.
  - `CTX >= 50` raises chase caution; `CTX >= 70` can force long plans to wait
    and reduce suggested position size.
  - Autotrade candidates expose `context_weakening_score`, `watch_level`,
    `watch_reason`, `preclose_entry_score`, and `preclose_entry_ready`.
  - A `context_brake_enabled` runtime toggle keeps raw CTX calculation visible
    while allowing the execution layer to ignore CTX wait/preclose brakes when
    explicitly disabled. Hard price, risk, scan freshness, live quote, account,
    order, and live-group breakdown checks remain active.
- Not confirmed:
  - True minute-level VWAP sector engine.
  - Live Samsung/SK Hynix leader-tick recomputation.
  - A direct "this stock will fall" prediction signal.
- Evidence level: code + unit tests, outcome review still needed.
- Related tests:
  - `tests/test_contextual_weakening_filter.py`
  - `tests/test_trade_plan_logic.py`
  - `tests/test_autotrade_context_contract.py`
  - `tests/test_context_field_contracts.py`
- UI surface:
  - `KIWOMWEB/src/pages/operator/AutoTradePage.tsx`
- Owner agents:
  - `strategy-edge-critic`
  - `recommendation-quality-reviewer`
  - `contract-data-reviewer`
  - `ui-operator-reviewer`
- Failure modes:
  - Stale snapshots can make CTX look current when it is not.
  - Defensive filter can block continuation setups if thresholds are too strict.
  - Calling it "real-time" can mislead operators until live VWAP/breadth exists.
  - Disabling the CTX brake can raise false-positive entries in weak markets;
    keep raw CTX visible for review when the brake is off.
- Safe next action:
  - Keep as warning/wait/position-size brake.
  - Review post-market outcomes before escalating to autotrade block.
- Escalation boundary:
  - Do not turn CTX into sell-now or autotrade-block behavior without explicit
    evidence, tests, and user approval.

## Strategy: Runtime Live Group Breakdown / Surge Overlay

- Status: `active_defensive`
- Purpose: Re-check relevant groups during runtime using live quotes, so new
  buys can be slowed or blocked when group leadership cracks in real trade.
- Confirmed from code:
  - Runtime watches a bounded, dynamic universe built from open positions,
    pending orders, current candidates, per-group samples, and market proxies.
  - Live quote history is stored in memory and recent 3-minute returns are
    compared across leader, followers, and market proxies.
  - The overlay classifies groups as `GROUP_BREAKDOWN`, `GROUP_SURGE`,
    `GROUP_WEAKENING`, `GROUP_BUILDING`, or `NONE`.
  - Negative alignment is intentionally stronger than positive alignment:
    aligned breakdown can reduce runtime score by roughly 8-12 points, cap
    suggested size near 4%, and block new breakout/rebound entries.
  - Positive alignment is intentionally weaker: aligned surge only gives a
    small runtime score lift and does not increase position size or force a
    buy.
  - When live quotes are absent or stale, the overlay stays neutral instead of
    fabricating a signal from old snapshot prices.
- Not confirmed:
  - Net profitability of the overlay after slippage and missed-opportunity
    costs.
  - Whether pullback entries should eventually be blocked more aggressively on
    severe group breakdown.
- Evidence level: code + targeted unit tests; market-outcome review still
  needed.
- Related tests:
  - `tests/test_live_group_runtime_overlay.py`
  - `tests/test_context_live_watch_set.py`
  - `tests/test_autotrade_context_contract.py`
- UI surface:
  - `platform/api/web_shell_service.py` runtime candidate/watch fields and
    autotrade summary/state payloads.
- Owner agents:
  - `strategy-edge-critic`
  - `recommendation-quality-reviewer`
  - `execution-safety-reviewer`
  - `qa-evidence-reviewer`
- Failure modes:
  - A live-quote outage makes the overlay neutral, which preserves safety but
    removes the intended runtime brake.
  - Overly broad watch universes can create noisy group signals and false
    negative buy blocks.
  - Positive group surges can still tempt late chasing if the chart/setup layer
    is weak; this overlay is not allowed to create buys by itself.
- Safe next action:
  - Keep the overlay on the buy side only.
  - Treat `GROUP_BREAKDOWN` as the main decision input and `GROUP_SURGE` as a
    secondary rank hint.
  - Review skipped-buy and follow-through outcomes before changing thresholds
    or promoting it into sell behavior.

## Strategy: Trade Setup Plans

- Status: `active`
- Purpose: Convert recommendation rows into trade plans for pullback, breakout,
  rebound, and breakdown-follow contexts.
- Confirmed from code:
  - Setup branches exist in recommendation trade-plan logic.
  - `execution_status` can be `now`, `wait`, or `chase_forbidden`.
  - Entry range, targets, stop loss, ATR/gap context, and risk/reward affect
    plan behavior.
  - `atr` now means Wilder True Range ATR14 divided by the latest completed
    daily close (`wilder_true_range_14_v1`). The legacy close-to-close proxy is
    retained only as `close_move_pct_14` for shadow comparison and rollback.
  - Bullish candidates without a complete pullback, breakout, or rebound setup
    stay watch-only instead of being labeled executable.
  - Rebound setups with high ATR or excessive MA20 extension are forced to
    chase-forbidden/watch-only.
  - Runtime sorting now prefers `pullback`, then `breakout`, then `rebound`,
    and rebound setup sizing is capped earlier when context weakens.
- Not confirmed:
  - Separate nominal price-tier strategies such as low-price vs high-price
    stock playbooks.
- Evidence level: code + tests, outcome review needed by setup type.
  The inherited ATR cutoffs are `needs_evidence`: a 946-symbol shadow sample
  materially changed their pass rates, and the fixed three-symbol replay was
  too small to justify retuning.
- Related tests:
  - `tests/test_trade_plan_logic.py`
  - `tests/test_intraday_execution_strategy.py`
- UI surface:
  - Autotrade candidate table and trade-plan badges.
- Owner agents:
  - `recommendation-quality-reviewer`
  - `strategy-edge-critic`
  - `qa-evidence-reviewer`
- Failure modes:
  - Setup labels can sound predictive even when execution should wait.
  - Strategy changes can affect autotrade candidate count sharply.
  - Rebound setups are the weakest live candidate for next-session use until
    more outcome evidence is collected.
  - Market-regime aggression now expands mostly in `good`; weaker breadth falls
    back to smaller deployed capital and fewer new buys.
- Safe next action:
  - Review outcomes separately for pullback, breakout, rebound, and breakdown.

## Strategy: Opening / Intraday Timing Rules

- Status: `active`
- Purpose: Keep real buys inside a controlled intraday window and avoid treating
  the market open as an unrestricted chase signal.
- Confirmed from code:
  - New buys are time-gated through risk preflight.
  - Default buy window is 09:15 KST through just before the 15:15 KST boundary;
    exactly 15:15 is closed. Protective SELL monitoring remains separate until
    15:20.
  - Real autotrade start can use a previous-close reference snapshot during the
    08:30-09:14 KST premarket window instead of forcing a fresh scan first.
  - If no valid previous-close reference snapshot exists, real autotrade start
    still tries to refresh the candidate scan before real start; if refresh
    fails, real start is blocked.
  - During a real runtime cycle, sell monitoring runs first; then, if the buy
    window is open and the candidate scan is stale for real buys, the runtime
    can refresh the scan before buy-candidate evaluation.
  - The runtime no longer forces a pre-open intraday scan refresh just because
    the 08:30 KST data window opened; the first same-day buy refresh matters
    after the 09:15 KST buy gate, not before it.
  - Runtime cycles still require live price, preflight, entry range, CTX/live
    group checks, and risk gates after the window opens.
  - The opening phase exists in execution as a trailing-stop phase until 10:00
    KST; it widens trailing stop width for existing positions rather than
    creating an opening buy signal.
- Not confirmed:
  - A separate "opening buy alpha" strategy.
  - A rule that buys at the open only because a symbol is strong at the open.
- Evidence level: code + tests for buy window and intraday execution behavior.
- Related tests:
  - `tests/test_intraday_execution_strategy.py`
  - `tests/test_adaptive_risk_and_execution.py`
- Main code paths:
  - `domains/risk/risk_service_application.py`
  - `domains/risk/risk_logic_domain.py`
  - `domains/execution/execution_service_application.py`
  - `platform/api/web_shell_service.py`
- Failure modes:
  - Calling this an opening strategy can mislead operators; it is an execution
    timing rule, not a proven open-drive edge.
  - A previous-close reference snapshot is good enough for premarket engine
    start, but it is still too stale for same-day new buys after the open.
  - A fresh scan at the first buy-capable cycle can still be poor if live
    quotes, entry ranges, or CTX/live group checks fail after the open.
- Safe next action:
  - For next-session use, allow opening-period buys only after the 09:15 gate
    and only when the normal setup, live quote, preflight, and context checks
    pass.
  - If the user wants a true opening strategy, define it as a new hypothesis and
    collect separate opening-follow-through evidence before live use.

## Strategy: Preclose Current-Price Rerank Buy

- Status: `active` plus `hypothesis`
- Strategy ID: `shortterm_preclose_current_price_rerank`
- Purpose: Reprice and rerank the complete eligible late-day universe, then
  allow only constrained pullback entries that may be acceptable for
  next-session follow-through.
- Confirmed from code:
  - `13:50-14:40` is a read-only broad preparation scan.
  - `14:40-15:15` is the live-price rerank and submit window.
  - `16:20` is public data refresh/deploy only and never submits a close BUY.
  - The complete structured bullish setup universe is required. A universe
    larger than the live-quote cap of 48 blocks the decision instead of being
    silently truncated.
  - Full-universe preparation passes unavailable daily rows through the daily
    lead/lag service so they receive an explicit versioned
    `insufficient_sample` zero contribution. One unavailable symbol therefore
    cannot erase the scoring identity of the whole preparation scan, and the
    partial rerank cannot reuse that symbol's stale reference score. Existing
    setup, score, quote, CTX, price, and order gates still decide eligibility.
  - The decision requires a snapshot no older than 15 minutes, quotes no older
    than 120 seconds, and 100% live-price coverage.
  - Ranking uses preclose score, total score, RS, then code.
  - At most two rows per session and at most one row per group are selected.
  - Only pullback rows are live-eligible. Breakout and rebound rows remain
    shadow outcomes.
  - Candidate must be pullback-like and `preclose_entry_ready`.
  - Price must not be too far above entry and not too close to stop.
  - Position size is scaled down.
  - `CTX >= 58`, market risk-off, and live-group breakdown can block readiness.
  - Runtime also requires preflight readiness, live/effective current price,
    entry/stop fields, and the active preclose window.
  - A stable decision ID, price timestamp/source, rank, attempts, accepted order
    IDs, and blockers are persisted atomically.
  - Selected and blocked/shadow rows are joined to next-session gap,
    return, MFE, MAE, fill, slippage, and fee evidence.
- Not confirmed:
  - Guaranteed next-session appreciation.
  - A validated edge for breakout or rebound close entries.
- Evidence level: code + tests; next-session gap/follow-through review needed.
- Related tests:
  - `tests/test_intraday_execution_strategy.py`
  - `tests/test_contextual_weakening_filter.py`
  - `tests/test_preclose_current_price_rerank_contract.py`
  - `tests/test_preclose_intraday_scan.py`
  - `tests/test_preclose_outcome_service.py`
- UI surface:
  - Autotrade CTX card, candidate preclose line, and operator communication
    guides.
- Owner agents:
  - `strategy-edge-critic`
  - `qa-evidence-reviewer`
  - `execution-safety-reviewer`
- Failure modes:
  - Late-day entries can become overnight gap risk.
  - Incomplete or stale quote coverage blocks the whole decision and can reduce
    opportunity count.
  - Treating the regular recommendation list as a "tomorrow riser" list can
    overstate the strategy; only decision-selected pullback rows that pass every
    runtime gate are eligible.
- Safe next action:
  - Confirm the 13:50 preparation result and 14:40 decision artifact before
    trusting any late-day entry list.
  - Review next-session outcomes before promoting shadow setups or loosening
    coverage, CTX, or deadline gates.

## Strategy: Pending Order And Execution Continuity

- Status: `active`
- Purpose: Keep the runtime aware of submitted but unfilled real orders and open
  positions instead of treating slow orders as completed.
- Confirmed from code:
  - Real broker submissions can return `fill_pending=True`.
  - Pending buys/sells are recorded as submitted.
  - Duplicate same-side orders are blocked while pending.
  - Runtime can continue monitoring when pending orders or positions exist.
  - Stale scans block buy readiness more than sell readiness.
  - Engine stop warns that submitted live orders are not canceled
    automatically.
  - Operators can explicitly submit live cancel requests for working real
    orders through `/api/autotrade/cancel-live-orders` with
    `confirm_live=true`.
  - Cancel requests mark the original local order as `cancel_requested`; the
    order is still treated as working until live sync confirms cancellation or
    fill.
  - Premarket readiness now blocks while live working orders remain.
  - Sell monitoring is loop-based: it needs a current price for the symbol, and
    real-mode sell decisions can be skipped when a live quote is required but
    unavailable.
  - Missing current prices now create an explicit `SELL_SKIPPED` action instead
    of silently skipping the position.
  - The static symbol allowlist is an entry fence, not an exit fence. A SELL
    outside that list still requires a fresh intended-account holding with
    enough sellable quantity; a cancel still requires an observed working
    order.
  - Real protective SELL submission is limited to 09:00-15:20 KST. The engine
    may reconcile and monitor after hours, but it does not create an after-close
    market-order attempt.
  - Same-group pending buy orders are counted into projected group exposure
    before a new buy is evaluated.
- Not confirmed:
  - Automatic cancellation of submitted live orders on engine stop.
  - Broker-native protective stop/target orders that remain active outside the
    Python loop.
- Evidence level: code + tests.
- Related tests:
  - `tests/test_real_sell_safety.py`
  - `tests/test_real_order_cancel_workflow.py`
  - `tests/test_adaptive_risk_and_execution.py`
  - `tests/test_live_holdings_sync.py`
  - `tests/test_today_real_trade_check.py`
- Owner agents:
  - `execution-safety-reviewer`
  - `qa-evidence-reviewer`
- Failure modes:
  - Live account sync gaps can still skip sells.
  - Stopping the engine does not cancel pending live orders unless the operator
    separately runs the explicit cancel workflow.
  - Missing current prices still mean no protective broker order fires from
    this Python loop; the system now exposes the skip, but it does not replace
    broker-native protection.
  - Pending buy group exposure depends on pending orders carrying `group_key`;
    older/manual orders without group metadata may not count.
- Safe next action:
  - Keep sell safety and account-sync readiness visible in UI/reviews.
  - Use explicit cancel during premarket/shutdown review, then wait for live
    sync confirmation before treating the order as gone.
  - Research broker-native conditional/OCO protection separately before scaling
    size; ordinary sell-limit orders are not a safe stop-loss substitute.

## Strategy: Price And Risk Based Entry, Exit, And Sizing

- Status: `active`
- Purpose: Adjust entry permission, exit behavior, and order quantity based on
  where the current price sits relative to entry range, target, stop, cash, and
  account risk.
- Confirmed from code:
  - Trade-plan logic creates setup-specific `entry_min`, `entry_max`,
    `stop_loss`, `target_1`, and `target_2`.
  - Pullback entries are built around MA/support; breakout entries are built
    around the box upper band; rebound entries are built around the current
    rebound base.
  - If the current price is more than about 1% above the preferred entry zone,
    long plans can become `chase_forbidden`.
  - If the current price is still below the preferred entry pocket, execution
    stays `wait`.
  - Gap versus MA20 at roughly 9% or more blocks disciplined long chasing.
  - Runtime buy execution blocks prices outside the entry range unless the
    constrained preclose pullback exception applies.
  - Runtime buy execution blocks new buys when price is already within roughly
    1% of the first target.
  - Preclose pullback entry is allowed only when price is no more than about
    1% above `entry_min` and not too close to `stop_loss`.
  - Order quantity is capped by both cash budget and risk budget.
  - Stop width converts current price versus stop loss into per-share risk; a
    wider stop reduces risk-based quantity.
  - Risk/reward below preferred thresholds reduces allocation and can block
    preflight.
  - High ATR, overheated volume, same-group exposure, and daily drawdown reduce
    allocation.
  - Daily drawdown checks include a conservative open-position unrealized
    drawdown blocker for new buys.
  - A 15m KRW seed capital profile exists as `seed_15m`. When
    `capital_deployment_profile=seed_15m_fast` and the account is in a seed
    profile through `seed_30m`, the market-regime targets are
    an aggressive trial overlay: defensive 30% / 6 positions / 1 new buy per
    cycle, neutral 50% / 9 positions / 2 new buys, and good 100% / 12 positions /
    3 new buys. `current_safe` restores the conservative sizing profile and its
    defensive 18% / 3-position base only when runtime allocation is inactive;
    it does not disable a readiness-passing continuous allocation by itself.
  - New buy sizing uses the current market regime's effective minimum order
    notional: defensive `100,000`, neutral `200,000`, and good `300,000 KRW`.
    Quantity is never uplifted to reach that floor. If the risk-adjusted amount
    is smaller, the order is skipped. Target exposure and target position count
    can only cap the result. Existing-position top-ups cannot exceed the natural
    strategy quantity; under-minimum partial-fill positions remain cleanup-only.
  - The general REST path independently caps every BUY at `1,000,000 KRW`, even
    if a gateway is configured with a larger value.
  - Target 1 uses the nearest valid MA20/box/20-60-120-session high or breakout
    measured move. Structural reward below `1.5R` blocks the entry; synthetic
    `1.5R/2.5R` is used only when no valid structural target exists.
  - Capital profiles explicitly handle <=12m, <=20m, <=40m, and <=70m KRW; the
    <=20m profile is named `seed_15m` and the <=70m profile is named
    `seed_50m`.
  - Sell monitoring uses price against dynamic stop, target 1, and target 2:
    first target can trigger partial profit, second target can trigger full
    exit, and post-partial positions use break-even/trailing-stop protection.
  - Stale safety-exit sell limits have an automatic cancel-then-reprice rule:
    for `stop_loss`, `trailing_stop`, `break_even_stop`, and
    `under_minimum_partial_fill_cleanup`, if a live SELL remains working for
    60+ seconds and the live price is below the submitted sell limit, the old
    sell is canceled first, and only after the working order disappears does the
    next cycle submit a market-like Kiwoom `hoga="03"` SELL. Stop-loss style
    exits pause all new buys while recovery is pending; under-minimum partial
    cleanup stays symbol-scoped and does not freeze unrelated new buys. The
    automatic reprice cap is 2 attempts per position; profit-target sells are
    excluded. No new cancel/reprice sequence begins at or after 15:15. Broker
    cancellation confirmation matches the original order by exact identity and
    never converts cancellation quantity into a fake fill.
- Not confirmed:
  - Separate strategy branches by nominal stock price level.
  - A low-price/high-price playbook such as "cheap stocks use strategy A,
    expensive stocks use strategy B."
  - Slippage/liquidity-specific maximum order value rules.
- Evidence level: code + tests.
- Main code paths:
  - `domains/recommendation/trade_plan_logic_domain.py`
  - `domains/execution/execution_service_application.py`
  - `domains/execution/order_logic_domain.py`
  - `domains/risk/risk_service_application.py`
- Related tests:
  - `tests/test_adaptive_risk_and_execution.py`
  - `tests/test_intraday_execution_strategy.py`
- Owner agents:
  - `recommendation-quality-reviewer`
  - `execution-safety-reviewer`
- Failure modes:
  - Bad current price source can distort sizing.
  - Missing live prices can block otherwise valid actions.
  - The `seed_15m_fast` deployment profile is an active defensive/aggressive
    trial control, not proven edge. It increases deployment only after the
    same live quote, stale scan, live sync, daily loss, stop-loss streak, and
    group exposure gates pass.
  - Fast deployment changes entry capacity only. It does not add a maximum
    holding period or force existing positions out before their active
    stop/trailing/target rules.
  - If targets/stops are poorly generated, the price gate can look precise but
    still enforce a weak plan.
  - Near-target buy blocking may skip valid momentum continuation trades.
  - The `seed_50m` profile is a safety sizing profile, not a proven edge.
  - Open-position drawdown now blocks new buys when it is large, but it does
    not automatically liquidate positions.
- Safe next action:
  - Keep price source and freshness visible in reviews and UI.
  - If the user wants a true price-tier strategy, define it as a new hypothesis
    and test separately instead of mixing it into the existing risk-sizing
    rules.
  - Before scaling toward 50m KRW, review outcomes under the new `seed_50m`
    profile and decide whether slippage/liquidity caps are needed.

## Strategy: Autonomous Review / Learning Loop

- Status: `active` documentation system, `hypothesis` for true learning value.
- Purpose: Preserve daily evidence, project history, strategy hypotheses, and
  compact operating context so future agents can start with better context.
- Confirmed:
  - Daily project history and strategy memory files exist.
  - Agent state has compact continuity.
  - Document cleanup is governed by `docs/process/operating-system.md`; stale
    or duplicate docs can be merged and deleted when useful content is
    preserved.
- Not confirmed:
  - Automatic strategy improvement from outcomes without human review.
- Owner agents:
  - `strategy-edge-critic`
  - `docs-memory-curator`
  - `qa-evidence-reviewer`
- Safe next action:
  - Update `docs/daily_history/YYYY-MM-DD.md` after every meaningful task.
  - Promote only repeated/evidence-backed lessons to durable strategy memory.

## Strategy: Operator-Approved Internal-Weight Canary

The numerical RS gap/similarity settings and August results below are **legacy
RS evidence**, not daily lead/lag parameters or a newly accepted profile. The
canary's execution/promotion boundary is separate from the isolated partitioned
research lane. For the pending daily-model migration, follow the agreed contract
at the top and the current parameter inventory; no old profile is relabelled.

- Legacy-lane status, not daily-model acceptance: `strict relative-winner canary`,
  using one sealed sample of at most 1,000 symbols; the documented August sample
  contained 946. The learned profile can be
  consumed by the separately sealed runtime universe only after the existing
  promotion, account, risk, allowlist, and activation gates pass.
- Legacy protocol purpose: Apply internally searched short-term weights automatically
  while keeping exposure small enough to collect real execution evidence.
- Inputs:
  - sealed one-year public replay and exact 63-session walk-forward geometry
  - outer 37 (36 complete 10-point combinations plus fallback), RS 10,
    quality 231, and bounded exact cross replay
  - sealed OOS result and filled-order execution-cost report
  - checked-in approval policy
- Current selected profile from the 2026-08-10 production actual-946 run:
  - outer RS/pattern/quality: `55/15/30`
  - RS gap/similarity: `75/25`
  - quality ATR/gap20/gap60/volume: `15/25/35/25`
  - OOS cumulative return `+2.410142%`, MDD `-2.503077%`, six trades
  - baseline returned `+2.428596%` with `-1.725182%` MDD; candidate return,
    drawdown, and objective did not beat it, so this is not proven edge
  - the operator-approved lane may open OOS after weak development folds, but
    live packaging requires strictly higher net return and objective than the
    sealed baseline with no worse drawdown; a negative result is allowed only
    when all three relative comparisons pass
  - the 2026-08-10 55/15/30 candidate fails that new relative gate and its v1
    canary artifact is rejected by contract version
  - the default shadow lane remains fail-closed and no artifact authorizes orders
- Runtime bounds:
  - maximum positions `4`
  - maximum new BUYs per day `1`
  - maximum new BUYs per cycle `1`
  - no change to SELL, order type, price, account, allowlist, or broker gates
  - these are learned base-profile bounds; `seed_15m_fast` may override only
    effective position/cycle capacity up to `12/3`, while the dated daily
    overlay and all safety/broker gates remain separate
- Automatic rejection and rollback:
  - absolute MDD over 20%
  - net return or objective not strictly better than baseline, or drawdown worse
  - consensus below two of three folds
  - missing/tampered/stale lock, OOS, cost, config, or profile fingerprints
  - Sunday worker host available memory below 512 MiB, RSS above 700 MiB, or
    two-hour timeout
  - any 08:20 runtime consumer mismatch
  - rejection uses the complete checked-in `45/40/15` profile
- Execution-cost learning:
  - filled BUY/SELL adverse price and fees are summarized after close
  - the 40 bps evaluation floor can rise but cannot fall automatically
  - no learned cost changes a submitted order price
  - the first production report found 107 eligible historical real-mode fills;
    observed median adverse cost was 0 bps, so the 40 bps floor remained active
- Explicit exclusions:
  - anomaly internal weights remain unlearned until point-in-time evidence exists
  - 2,000 symbols remain blocked on the current 2 GiB server
  - parameter application does not authorize an order
- Main code paths:
  - `domains/strategy_parameters/operator_canary.py`
  - `domains/execution/execution_cost_learning.py`
  - `scripts/run_internal_parameter_canary.py`
  - `scripts/run_linux_trading_scheduler.py`

## Strategy: Maximum-Safe Partitioned Research

- Status: `implemented_shadow_needs_evidence`; automatic weekly research,
  never automatic live promotion.
- Purpose: run exact global parameter comparisons on the active maximum-safe
  universe without loading or scoring two independent portfolios. The normal
  Sunday lane reuses the latest sealed live feature tape; a fresh official
  universe collection and full tape bootstrap remain separately confirmed
  operator actions.
- Sunday schedule: 12:30-20:30 KST in one bounded child, after the public and
  outer-weight research lanes and before the separate 21:00 bounded-sample
  canary.
- Evaluation contract:
  - up to 2,000 current classified symbols, with a smaller maximum-safe result
    accepted when ambiguous or ineligible securities are excluded
  - storage children of no more than 1,000 symbols
  - one merged date-level TOP-N, one lifecycle, and one portfolio
  - outer/RS/quality exact research; no partition-return addition or averaging
- Runtime boundary: reports fix live apply, promotion, runtime connection, and
  order authority to false. The active site, simulation pointer, dynamically
  sealed execution allowlist, account, and broker order path remain unchanged.
- Capacity boundary: host preflight 768 MiB available, child termination above
  700 MiB RSS, eight-hour/window deadline, and serialization against the 21:00
  canary.
- Tape lifecycle boundary:
  - the first full 252-session build requires the exact active artifact ID and
    an explicit expensive-build confirmation
  - weekdays append exactly one session after verifying membership, symbol
    metadata, calculation versions, and the complete preceding OHLCV prefix
  - Sunday research requires the sealed live tape status, active artifact ID,
    set ID, session, receipt, and membership fingerprint to match; it never
    falls back to a full tape build
- Evidence still required: dated PIT membership, point-in-time anomaly inputs,
  raw pattern components, physical low-memory Android, and a non-loss-making
  validated candidate. Current-membership or capacity success is not strategy
  edge.
- Main code paths:
  - `scripts/run_partitioned_research_pipeline.py`
  - `scripts/collect_shadow_universe_sources.py`
  - `scripts/run_linux_autotrade_scheduler.py`
  - `domains/strategy_parameters/partitioned_shortterm_evaluator.py`
