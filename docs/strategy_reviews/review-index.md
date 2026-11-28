# Strategy Review Index

Updated at: 2026-11-28 KST

This is the fast entrypoint for post-market review. Keep raw daily detail in each review file.

November28 [weekly trading and operations review](2026-11-28-postmarket-review.md) compares protective sell observations, evening memory exhaustion, allocation inputs and missing long-term research evidence.

November13 [long-term exit and capital utilization review](2026-11-13-longterm-exit-and-capital-utilization-review.md)
finds long-term BUY correctly idle in a broad decline (0/1981 eligible, 19/24 industries weak),
but loss exits late: three positions passed -15% and sold 4-15 sessions later near -20% because
the research decision stayed watch. Only 0.5% of the KRW50m plan is deployed; the holdings goal
check is a synthetic capacity test and cannot see the candidate-gate drought.

November5 [daily normal trading check](2026-11-05-daily-normal-trading-check.md)
finds trading running by rule: no orders on 11/04, one filled short-term rebound BUY
(004410) on 11/05 that exercised the intent link end to end for the first time. Long-term
168330 sits at -14.9%; its loss exit needs a research exit decision as well as -15%.

November3 [entry evidence recording check](2026-11-03-entry-evidence-recording-check.md)
finds facts, long-term price basis and the evening outcome job working, but few matured
samples. Short-term anchors were saved from provisional same-day bars (28 of 35 lost),
no BUY has exercised the intent link yet, and retries multiply long-term facts.

November2 [intraday no-buy review](2026-11-02-intraday-no-buy-review.md)
finds two causes. A chart-worker bug blocked the chart lane through its opening window:
two zero-volume pre-open bars set the as-of date. The legacy lane has had no buy since
October6: RR1>=1.5 on the nearest target is rarely met, and breakout/pullback history
(PF0.47, 0% wins) does not justify relaxing it. Only rebound (PF1.28) merits a shadow study.

October29 [strategy performance and score alignment](2026-10-29-strategy-performance-and-score-alignment-review.md)
measures legacy (77 closed entries, 21% wins, PF0.60), chart (first fill only) and long-term
(−6.7%p vs market, entries after sharp run-ups). Exit variants did not help; the four-factor
score shows no significant next-day separation. Site weights are browser-only. Proposals only.

October26 [strategy execution and future short-term instances](2026-10-26-strategy-runtime-and-extensibility-review.md)
confirms recent short-term stop and long-term state-exit fills, documents the late
preclose input gap, and adds configurable short-term consumers without activating
new trials. Long-term remains single-instance; profitability is not established.
The dated daily history records validation and the actual deployment status.

October18 [long-term industry BUY6→0 review](2026-10-18-longterm-industry-buy-review.md)
separates four missing-classification self-peers from two diluted game signals.
This was an offline comparison, not six cancelled orders. Runtime is ready;
post-release market execution and the changed cohorts' profitability remain unverified.

October 12 [three-month chart-entry simulation](2026-10-12-chart-regime-three-month-simulation.md) is complete: 1,983 current-universe codes, 60 sessions. Basic-cost uniform reference -5.55% vs structural exits -3.96%, with worse drawdown for the candidate. All accepted entries were breakouts; pullback/reversal profitability remains untested. Research only, no live promotion.

October 12 validation: [matched actual-entry exit comparison](2026-10-12-matched-exit-validation.md)
finds no support for blanket 1R protection/1.5R partial; 19 total / 16 with no
same-day exit, common October8 close, three cost assumptions and two OHLC paths.

October 12 follow-up: [chart-structure strategy redesign v0](2026-10-12-chart-structure-redesign.md)
implements an offline proposal evaluator and operator explanation. Six of 19 prior-close
entries have confirmed bullish patterns; three have geometric price plans with additional
trigger/cost/risk checks pending. No live policy change or profitability claim.

| date | real trade | engine started | deployed ratio | PnL | core cause | confirmed bug | unverified hypothesis | next-live gate | evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-10-12 | actual journal fills reviewed; today INVENI stop SELL14 filled | current READY/cycle OK;14 holdings;0 pending | current45/10/30/15; historical fills span profiles | Sep1+ gross realized-107,994; Oct+23,238; position-level unrealized-133,393 at10:36 | rebound15 entries/10 closed all losing; far T1 delays trailing; four risk-review long holdings unrealized-96,146 | observed behavior matches partial-dependent trailing and separate long exits; no new execution bug proven | target feasibility and risk-review entry/exit policy need PIT net-cost replay | analysis only; no trading change or deployment | docs/strategy_reviews/2026-10-12-loss-autopsy.md |
| 2026-10-01 | target1 SELL38 submitted14:34; official full cancellation15:48:42, zero fills | active real monitoring;662202807 earlier deploy complete; authorized new fixes locally tested | source-bound45/5/35/15 retained | Sep28-30 recorded realized-4,770 KRW; profitability unproven | stale cached source ref blocked collection; long plan/scan coupling; cancellation endpoint gap | collection/publication checks separated; scoped exact long-plan freshness; dated cancellation and guarded target prepare | new production data and next-session long execution not yet proven | latest guarded AWS receipt, current-session collection and matching close/open plan | docs/strategy_reviews/2026-10-01-server-trading-runtime-review.md |
| 2026-09-17 | short-term 3 BUY and 2 stop-loss SELL filled; long-term zero submitted; deployment added zero orders | exact `02709b2b` on four healthy services; final audit ready/live-orders with 10 positions and zero pending/open orders | guarded stage/activation passed; same-session freshness fix active with no BUY brake | realized -44,840 KRW; earlier observed unrealized about -42,330 KRW | morning receipt age caused a false pause; preclose full/default scan took 2,567s and missed 15:15; long-term plan/profile seal order conflicted | deployed fresh-scan extension; confirmed preclose snapshot-path/timing defect; public freshness unchanged | long-term sequencing fix and profitability remain unproven | fix bounded preclose snapshot before next session, then separately fix long-term sequencing | docs/strategy_reviews/2026-09-17-intraday-trading-data-continuity.md |
| 2026-09-16 | short-term 3 BUY and 3 SELL filled; long-term 14 BUY actions blocked before broker submit | exact `8af0990d` deployed; four healthy services, expected after-hours engine state, current pending zero | nine reconciled positions; zero pending orders; combined replay holdings 33.32m KRW; public bundle `7a4a46a3` live with 1,981 accepted details | short-term realized -12,189 KRW; current broker account PnL -59,445 KRW | internal long-term BUY used the operator-liquidation-only REST gateway; preclose retained unavailable rows after filtering them out of daily lead/lag computation | deployed general BrokerClient routing with exact legacy recovery and complete-set daily lead/lag; source-bound next profile sealed at 45/5/35/15; live public four-factor UI/browser verification passed | next live long-term fill quality and preclose recovery remain unproven | ordinary 08:20 profile application, one 09:01 owner event, then preclose prepare/rerank verification | docs/strategy_reviews/2026-09-16-longterm-rest-order-routing-fix.md |
| 2026-09-15 | one terminal short-term stop SELL; no BUY before correction | short and long engines RUNNING; ready/live-orders audit passed | 10 short-term positions, zero long-term positions, zero pending | realized -29,736 KRW; observed open unrealized about -41,458 KRW at 10:19 | live quote slots favored raw-score watch rows; close-time unavailable allocation froze long-term BUY decisions at zero quantity | executable supported-setup quote priority and next-session allocation-only quantity recovery | profitability and post-correction fill quality remain unproven | exact-source guarded deployment, account reconciliation, post-deploy audit, then bounded current-session observation | docs/strategy_reviews/2026-09-15-intraday-trading-continuity-fix.md |
| 2026-09-07 | one terminal SELL, no BUY; nine positions and zero pending after recovery | exact AWS `9008af81` active with live quotes; new BUY remains scheduler-paused for public data | 50m planning capital and 1m/order hard ceiling applied; defensive effective daily cap 866,538 KRW and one/cycle | today realized -3,100 KRW | public simulation calendar mismatch, duplicate live quote token ownership, and staged-observation false failure | final broker-boundary pause reload, trading/site readiness split, execution-token quote reuse, and exact scheduler-owned pause acceptance | separate public collector token issuance still returns HTTP 400 HTML | retain owner-only data pause until a qualifying current-session checkpoint; verify next public collection receipt | docs/strategy_reviews/2026-09-07-aws-trading-runtime-normalization.md |
| 2026-09-04 | long-term safely skipped two HOLD rows; short engine submitted two BUYs while data-unready and both later reconciled `FILLED` | exact `5cfb2dfe` runs five healthy services; short engine monitors ten positions with zero pending but keeps scheduler-owned new-BUY pause; long engine RUNNING | v3 public release: 1,983 rows, 1,849 collected, 134 excluded; sealed Cloudflare deploy `b07ea794` | retained 2026-08-25 profile evidence -3.44%; v3 research score is shadow-only for live and not profitability proof | fixed active-engine BUY pause, projected/raw readiness, stale promoted-profile age, shared-netns recreation, deploy quiescence race, and audit receipt selection | preclose/current-session outcomes and v3 net-of-cost edge remain unproven | preserve data-owned BUY pause until a qualifying current-session checkpoint; monitor 13:50/14:40/18:05/20:30 receipts | docs/strategy_reviews/2026-09-04-runtime-continuity-review.md |
| 2026-08-11 | no deployment order | no | pending | relative-only | asymmetric 5-point grid and baseline-losing v1 canary | quality capped at 30; v1 ignored baseline comparison | fresh v2 946 winner | deploy behind brakes, run exact v2 canary, apply only a strict relative winner | docs/strategy_reviews/2026-08-11-relative-winner-grid-review.md |
| 2026-08-10 | capacity only | no live change | n/a | synthetic only | partitioned 1,985/2,000 research capacity | global reducer and browser path remained bounded | PIT membership and physical Android safety | keep production 946 until remaining gates pass | docs/strategy_reviews/2026-08-10-partitioned-capacity-validation.md |
| 2026-08-10 | no broker submission | yes | 0% new BUY | realized 0 | old filled test order remained unresolved in the durable authorizer journal | exact terminal broker row was ignored; active engine was hidden while public pipeline ran | next actionable signal submits once | deploy equal fallback, then verify exact broker submission/fill journal | docs/strategy_reviews/2026-08-10-live-order-journal-and-fallback-review.md |
| 2026-08-04 | no | no | 0% new BUY | realized 0 / recorded unrealized -64,189 KRW | failed private deploy left an incomplete rollback and durable pause | rollback account prepare incomplete; token invalid; scan and sync stale; position monitoring inactive | standard ATR effect after deployment | complete rollback/account reconciliation, fresh scan/live sync, passive audit, active position monitoring | docs/strategy_reviews/2026-08-04-no-trade-runtime-blocker.md |
| 2026-08-03 | no autonomous fill | partial/guarded | 0% | realized 0 / unrealized unknown | three-week execution-funnel mismatch | caps were not activity floors; learned profile fell back; July 27 authority rejected actionable candidates | unsupported-setup conversion quality | three consecutive full-session funnels with broker-journal proof | docs/strategy_reviews/2026-08-03-three-week-no-trade-root-cause.md |
| 2026-08-02 | no | no | 0% | realized 0 / unrealized unknown | parameter evidence and release/AWS verification | cache-release rescan and fixed-membership coupling | next 08:20 consumer application | valid current-session profile plus brakes/orders proof | docs/strategy_reviews/2026-08-02-parameter-evidence-and-aws-status.md |
| 2026-08-01 | no | no | 0% | realized 0 / unrealized unknown | automatic premarket AWS verification | old health/provenance/stage-only defects | non-fallback edge | exact service/commit and next-session proof | docs/strategy_reviews/2026-08-01-automatic-premarket-aws-verification.md |
| 2026-07-31 | unknown | unknown | - | realized - / unrealized - | automatic profile and regime calibration | manual-authority drift | long-term outcomes | sealed all-lane evidence | docs/strategy_reviews/2026-07-31-automatic-premarket-parameter-application-review.md |
| 2026-07-30 | no | no | 0% | realized 0 / unrealized unknown | AWS scheduled-event review | runtime scheduling defects | next live fill quality | healthy exact staged runtime | docs/strategy_reviews/2026-07-30-aws-scheduled-event-review.md |
| 2026-05-21 | unknown | unknown | - | realized - / unrealized - | - | - | - | - | docs/strategy_reviews/2026-05-21-postmarket-review.md |
| 2026-05-27 | unknown | unknown | - | realized - / unrealized - | - | - | - | - | docs/strategy_reviews/2026-05-27-postmarket-review.md |
| 2026-05-28 | unknown | unknown | - | realized - / unrealized - | - | - | - | - | docs/strategy_reviews/2026-05-28-postmarket-review.md |
| 2026-06-05 | unknown | unknown | - | realized - / unrealized - | - | - | - | - | docs/strategy_reviews/2026-06-05-postmarket-review.md |
