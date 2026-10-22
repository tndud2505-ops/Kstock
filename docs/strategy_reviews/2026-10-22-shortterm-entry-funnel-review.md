# October22 short-term entry funnel and correction

User asked for real-symbol exclusions and misapplied old criteria before any
relaxation. The initial evidence below precedes the11:00verified deployment;
the later ATR follow-up records the separately authorized calibration and rollout.

## Observed inputs and first blockers

Private source70ca2ec8ea1c remains deployed. Frozen09:31 runtime snapshot has324
bullish legacy candidates:233unsupported setup,51setup-time chase status,
38below score and2below first-target reward/risk. These are first reasons;
failures overlap. Independently,34score at least55 and8RR at least1.5, but their
intersection is0. Lowering the score alone does not resolve the other gates.
The100returned live-view rows also have0actionable entries.

| Actual symbol | Observed criteria | Before / after correction |
|---|---|---|
| S&K폴리텍091340 | Score74.73; ATR5.05%; would otherwise meet a breakout shape, whose ATR limit is2.8%; rebound alternative exceeds its4% ceiling; RR0.53 | Excluded / excluded |
| CS홀딩스000590 | Score59.75; entry70020.71–71781.11, stop69140.52, nearest target72100; stored entry-ceiling RR0.12; live-view quote70700 | Excluded / excluded |
| NICE평가정보030190 | Score54.54 vs55; RR0.28 vs1.5; live-view quote17120 | Excluded / excluded |
| Chart strategy, 삼립005610 | Latest completed-session signal is October21; boundary40180, stop38450, target43400. A separate10:13:48 live quote40100 is below boundary; actual window has closed | No entry / no entry |

The chart worker has1973frames and only1new eligible signal. This lane does not
trade every visible pattern: a fresh confirmed event/reaction, geometry,
liquidity and completed-session checks precede its09:15–09:18 entry window.
The09:18 actual cycle skipped 삼립 as invalidated_quote; its exact historical
quote was not persisted in that receipt. The later40100 quote is not substituted
for that historical value. At10:13 both versions return chart_opening_window_closed.
No window, signal age, quote freshness or net1.5R rule was changed.

## Old ATR criterion concern

Current ATR correctly uses Wilder14 True Range (high/low/previous close),
not the former average absolute close movement. The runtime guide explicitly
records that the2.8/3/4percent entry limits were inherited, without performance
recalibration. On the frozen inputs,35rows satisfy the other pullback/breakout
shape predicates but fail the corresponding ATR ceiling; some fall back to
rebound and others remain none. This count does NOT mean35tradable buys or
prove that a higher ceiling improves outcomes. Price/score/stop/nearest-target
and loss gates still apply. ATR limits and the standard ATR calculator remain
unchanged; replacing them with old close-move values would hide real volatility.

Definition reference: [Fidelity ATR guide](https://www.fidelity.com/learning-center/trading-investing/technical-analysis/technical-indicator-guide/atr).
Implementation: shared/analysis/price_features.py; inherited limits:
domains/recommendation/trade_plan_logic_domain.py. Recalibration needs matched
inputs and cost/drawdown evidence rather than choosing a ceiling to make buys.

## Confirmed application bug and narrow correction

Runtime decoration omitted both actionable_candidates_count and
top_candidate_score when calling RiskService.build_buy_preflight. The defaults
were0/None. Its existing isolated-loss recovery branch requires a pullback or
breakout, score>=63 and at least one entry candidate, so this branch could not
be reached through decoration even with otherwise valid evidence.

The call now passes the row's actual runtime score and a0/1 indication that this
row satisfies its existing static block/status gates before loss reassessment.
This is an entry-eligibility signal, not final order approval or an invented
population count. It cannot select neutral/good regimes requiring2/5candidates.
All live-quote, freshness, ownership, cash, stops, loss and final executor checks
still apply. The existing isolated-recovery branch retains its0.5position scale.
Snapshot/stale rows may receive that diagnostic classification but still remain
preflight_ready=false. The preclose exception is outside this correction.

All51observed chase blocks are the existing high-volatility/extension rebound
reason; clearing chase status wholesale would remove a real guard. That path
was not relaxed. The chart lane has no equivalent score/count omission and was
left unchanged.

## Comparison and validation

-73tests and50subtests passed across existing context, chart-live and trade-plan
 suites, including a new regression inside the existing context test file.
- The actual pre-change decoration method reproduces unknown_wait on otherwise
 eligible isolated-loss evidence; the corrected method reaches the existing
 reduced-size recovery branch. Rebound, market breakdown, low score, chase,
 poor RR, missing live quote and stale data remain blocked in the regression.
- A frozen diagnostic comparison of100real live-view rows preserved every other
 observed risk blocker and re-evaluated only the changed loss-preflight inputs:
 changed decisions0, actionable0→0. This is not a full account/order replay,
 profitable-edge validation, or a claim of post-change live fills.
- The chart comparison uses the same saved signal and quote in both versions;
 its decision is unchanged. Static324row score/RR intersection remains0.

Raw private inputs, quote timestamps, comparison script and JSON receipt are
outside Git under E: oct22-entry-funnel-0933.json,
oct22-entry-funnel-quotes.json, compare_oct22_entry_fix.py and
primary-oct22-entry-fix-comparison.json. No order, cancel, account refresh,
collection, live-code promotion or new alarm was run for this review.

Rollback before any future guarded deployment: revert the preflight argument
correction and its regression together; preserve orders/positions/ownership.
Any live rollout still needs the ordinary exact-source/profile, account,
BUY-fence and rollback process. This review does not itself establish deployment.

## Verified deployment follow-up, 11:00 KST

User explicitly authorized deployment. Full guarded handoffe5210aa959 completed
10:56:33 exit0 after integrating the known publisher's original ancestry; tested
runtime code and all admission checks were preserved. Primary verified four
exact-source healthy services, installed correction bytes, no BUY brakes,
actual real cycles99860→99864 and matching current/consumer profile. No cycle,
quote or account-sync errors; pending/open0. Both short-term lanes are enabled,
chart worker ready and its unchanged opening window closed. Long-Term's single
refresh completed10:59:46 with current-source/current-profile v3plan and eight
HOLD_NO_ADD actions. Holdings/ownership/costs,832orders and84LT ledger entries
were preserved. No test order, threshold relaxation or repeated collection.
Evidence: E/primary-oct22-final-trading-normalization.json; details and receipts
are in docs/daily_history/2026-10-22.md. No actual post-change submission/fill is
claimed. Revert the correction and its regression together through the existing
guarded deployment/rollback path if a concrete regression is established.

## Authorized ATR setup calibration, October22

Historical Git1324e36eff8df69c0db7f0acdade6003fa94df7e changed the ATR
definition on August6; its parent trade-plan file and numeric ceilings were
unchanged. Primary independently checked paired completed OHLC bars from the
current public3ddabd19 data:166,747training observations through2025 and384,846
held-out2026observations,140warmup bars, no future bars. This surviving accepted
universe is not point-in-time membership and carries survivorship bias.

The pre-specified2x setup-ceiling candidate is conservative relative to the old
proxy acceptance rate: training breakout84.32%→81.23%, pullback86.75%→85.04%;
holdout58.30%→49.24% and62.43%→54.49%. Thus pullback now allows standardATR<=6%,
breakout<=5.6%, while still requiring their original shapes, prices, score and
nearest structural target. This is an approximate distribution calibration,
not an exact unit conversion, universal optimum, or promise of more orders.

The separate reboundATR>=4% brake is deliberately retained. A broad4→8candidate
admitted118000 on March5 into a25.86% hypothetical loss including assumed costs
in the daily OHLC sensitivity. Corporate-action adjustments were not separately
audited, and this is not an actual order/fill. That broader candidate was rejected. Standard
ATR stops, both size reductions, score55, RR1.5, maximum stop width12%, context,
cash/ownership/loss and live-price gates are unchanged. Chart has no legacy
2.8/3entry ceiling; neither its window nor Long-Term policy changed.

Primary reconstructed the missing20/60/120bar highs from the same completed
daily data and reproduced all324old setup/status decisions before comparing
plans.30plans change; static score/RR/status-ready remains0→0. For S&K폴리텍,
ATR5.0488 now identifies breakout instead of the rebound fallback; nearest-target
RR rises0.53→1.03, still below1.5, so it waits. NICE평가정보 changes rebound to
breakout, RR0.28→0.88, while score54.54 still fails55. CS홀딩스 remains rebound,
RR0.12 and wait. No historical live quote is fabricated and no fill is inferred.

Cost/drawdown sensitivity used48symbols fixed by code hash,2496weekly signal
prefixes,140warmup, fixed historical RS60 for both versions, next-open entry only
inside the band, stop-first daily ambiguity, gap-aware stops,20bar horizon,
40bps roundtrip costs (existing evaluator default) and independent1/48cash sleeves.
Training2trades in both versions: net-0.091%, daily MDD0.091%. Holdout3→1trades:
net-0.034%→+0.138%, daily MDD0.173%→0%. Too few trades, constant RS and an
approximate lifecycle mean these numbers do not establish profitable edge or
model actual intraday fills, partial exits, account competition, corporate actions
or taxes exactly.
The policy was not selected by a return grid. The remaining limitation is open.

82tests/54subtests cover the two bounded ceilings, real ATR stop widths, retained
rebound brake, standardATR calculation, runtime risk gates and independent chart
lane. Raw paired data, code and receipts remain outside Git in E:
primary-oct22-atr-unit-calibration.json, primary-oct22-atr-policy-comparison.json,
primary-oct22-atr-rejected-broad-conversion.json. No collection/order/alarm was run.

Rollback: revert only the two setup ceilings and their boundary regression via
the existing guarded exact-source/profile full release, preserving positions,
orders and ledger. Do not change stored position ATR or remove fences by hand.
Keep BUY fences through a rollback until candidate plans have been recomputed
under the restored policy; changing image/profile labels does not invalidate
serialized trade plans. The normal scan owner performs that recomputation.
Deployment status and actual post-release consumers are recorded below when
verified; local tests alone do not establish activation.

### Actual rollout and source-matched LT plan

Guarded full907db0e2e9948da91c59cc2694ed0d0483482ffd ran12:31:39–12:37:39
exit0. Primary verified four exact-source healthy services and installed ATR
code bytes, no five deployment/BUY brakes, realcycle100002 with48live/14required
quotes and no cycle/sync/profile errors; pending/open0,12holdings and832orders
preserved. Fresh GPT profile2613d9c7, AI45/10/30/15, is compatible with existing
public scoring/config/calculation and exact completed snapshot. Active/consumer
profile19c6a055 matches. Public morning collection remains the07:16success.

The scheduler's observed transient exit was the existing normal guarded-monitor
stop/start path at deploy-harness3940/2229, exit0/noOOM; actual normal loop and
readiness resumed without a recovery retry. No timeout/admission change.

LT refresh once12:39:53–12:40:47 exit0 produced matching v3plan
ltp_02ad1745029d141ddb832f0c/source907/current LT profile/Oct21prices,
eightHOLD_NO_ADD (watch7/minimumholding1). Action IDs, ledger84 and SELL episodes
verified unchanged; realSTcycle100008 was observed12:41:15 without errors.
However, actual cached ST plans still reflect the12:25source scan. The30minute
normal refresh, due12:55:33, must rebuild them before claiming the new ATR
policy is consumed. Source labels/profile summary alone are insufficient proof.

### Actual ATR consumer verification,12:58KST

The existing scan owner ran12:55:33–12:56:31 (58.406s),120/120targeted symbols,
no provider-overload failures and24daily caches refreshed without failure. This
is ordinary trading freshness work, not a duplicate whole-universe collector or
manual refresh. New candidate plans were built12:56:36. Primary independently
captured and checked actual12:58:05 realcycle100032 under907, live48/48 and
required14/14, no cycle/sync/profile errors; pending/open0 and no BUY pause.

Actual S&K폴리텍 is nowbreakout/ATR5.05/RR1.03/score75.58, excluded by RR rather
than the old ATR-based rebound fallback. NICE평가정보 is nowbreakout/RR0.88,
score54.54; CS홀딩스 remains rebound/RR0.12. Nine observed supported setups are
above the retired2.8/3ceilings. Current actionable0 is not an inactive engine.
Installed code, active/expected-consumer profile and new scan identity match;
chart worker907ready with1973frames/Oct21 and its opening window correctly
closed. Both ST instances remain enabled with shared account limits and exclusive
symbol ownership. Long-Term retains its own scope/profile/plan/schedule.

LT plan/action IDs/current profile/price dates validated,8HOLD_NO_ADD; holdings,
832orders,84ledger entries and SELL episodes preserved. Public www/apex still
match data3ddabd19/assets50bbc884/sourcee521; no redundant full collection,
upload, test order, missed-window replay or new alarm. The current source907
publisher also retains the UI. Future orders/fills are conditional, unobserved.

Primary checked remote result.log: source_handoff_exit=0/child_completed=1/
succeeded=1 and full result=ok. Rollback source/compose backup exists at
`/home/ubuntu/kstock-deploy-backups/deploy-20261022T033204Z`. Full and LT jobs are
terminal; no continuing supervisor is needed. E/primary-oct22-atr-trading-normalization.json
and E/oct22-atr-normal-refresh-evidence.json hold the safe summaries; raw captures
remain outside Git. Operator-guide wording was checked, but its changed note has
no new rendered-browser proof because browser file-protocol access was denied.
