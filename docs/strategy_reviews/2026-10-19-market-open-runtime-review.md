# October19 market-open runtime and public-delay review

## Scope and confirmed observations

The user requested current long-term/short-term trading status and the reason
for the site's delay warning. Three read-only Astra reviewers covered strategy
edge, recommendation quality, execution safety, QA evidence and official source
claims. The primary independently checked saved server/broker evidence, deployed
source, public markers and the rendered site. No order, cancel, broker sync,
prepare, engine control, source change or deployment was invoked.

At09:22:34 KST the engine is RUNNING, cycle96953 completed09:22:29 with no error,
BUY pausefalse, pending/open0. All four services are healthy on
`b1e318151aa7958529b8c48029edcea6b9de8ea7`. Prior observations showed48/48 live
quotes, no required missing quotes and account sync successful. Health alone
does not establish that every strategy's entry path is working.

## Long-term execution and partial-fill counting defect

- Scheduler execution started09:01:17 and returned09:01:36: submitted1,
  rejected0, skipped8, using plan `ltp_4746c9c7dcfe192f3f792c27`/October16 inputs.
- Rayence228850 BUY95 at8,350 was submitted09:01:36. Latest saved broker
  confirmation (`ka10076`, session20261019, sync09:21:23) is FILLED95/remaining0.
  The earlier94/1 partial state is historical, not an unresolved current order.
- 445680 was skipped: observed72,000 exceeds reference68,200 times1.03=70,246.
  Seven other actions were HOLD/non-actionable. The800,000 daily budget reserved
  793,250 for the submitted order; remaining6,750. No threshold changed.
- Current active/consumer/expected profile fingerprints agree; plan lane profile
  `longterm-default:80105b5b78db4e57` matches. The next scheduled close is18:05.
- During the partial state, saved `ka10075` said status `체결` and remaining1,
  yet live open-orders count was0 while local pending count was1. In
  `platform/api/web_shell_service.py:843`, `_is_working_open_order` treats this
  Korean status as terminal before testing positive remaining quantity. A pure
  AST extraction of the actual function reproducesFalse for that saved shape.
  Its reuse is broader than a single display; do not assume the defect is UI-only.

## Short-term chart metadata lookup defect

The latest observed ordinary strategy has435 candidates and0 actionable entries.
The partial refresh completed09:18:25 with120/120 rows. Static blocker counts
overlap and must not be summed as independent stocks. Today's retained orders
show no new short-term order; no separate historical broker query was performed.

The four actual chart signals005300,051500,035080,018250 have full-scan groups
`auto`, `retail`, `retail`, `chemical`, respectively. This records existing values,
not an endorsement of those legacy group semantics. All four areNEUTRAL in the
legacy scan and absent from the filtered435 reference candidates.

`web_shell_service.py:3643` builds the chart reference lookup from that filtered
list and copies `reference.group_key`; line3671 rejects the resulting blank
as `chart_group_mapping_missing`. The legacy bullish filter is at5118. The full
scan still contains metadata (`snapshot_store.py:205` maps `group` to `group_key`).
This branch uses the original short-term groups, not the recently shared
long-term parent-industry configuration. Missing metadata is manufactured by the
lookup boundary, not missing from the official-industry source.

At09:20:49 the existing chart entry window had closed (09:15 through09:18:59).
Fixing lookup does not prove that all four signals would pass price, risk,
account and other admission conditions. Do not reopen the window or submit a
test trade. A separate stale-row concern for003380 is unconfirmed: the bounded
refresh uses existing holding/group/score priorities, and this review does not
prove persistent starvation or the precise reason for its current `wait` state.

## Public delay is isolated to two retained delisted stocks

Today's morning job ran06:20:14–07:24:21 successfully. Scan timestamp is06:38:34;
publication completed07:24:15. Actual receipt URL:
https://dedcd868.kiwom-public-web.pages.dev . Release URL, www and apex match
sourceb1e318151, data SHA
`f89471ed3a82c4596cf703722fb1da0a941bc87adad8efd99d77cd9a4220b9c8`.

The browser shows1,976 accepted stocks and `일봉10.12–10.16 · 자료 지연`.
Its help discloses latest completed session10/16, two delayed stocks and two
daily-bar errors. There are1,974 normal rows matching that completed session,
two old invalid comparisons and seven quarantined stocks. The unfinished10/19
daily bar is not required on10/19 morning.

- 005030 부산주공: last cached bar10/12,18won, zero volume. Official delisting
  date10/12, final settlement trading10/08:
  [KIND notice](https://kind.krx.co.kr/external/2026/09/21/000549/20260921001443/68051.htm).
- 005110 한창: last cached bar10/15,11won, zero volume. Official delisting10/15:
  [KIND delisted-company list](https://kind.krx.co.kr/investwarn/delcompany.do?currentPageSize=30&method=searchDelCompanySub).

Both remain in the active universe with the prior August membership approval;
the October18 metadata-only repair intentionally preserved membership. Today's
REST responses lack enough usable rows, so the existing fallback keeps cached
charts. Collection reports zero API/transport failures,1,974 reused latest caches
and nine insufficient-history fallbacks. Seven other old artifacts were quarantined.

`verify_public_data_quality.py:562` allows up to seven calendar days for a public
detail. `comparisonScoring.ts:245` separately invalidates a comparison whose last
bar differs from the completed session; `usePatternScan.ts:35` counts it as stale.
`PatternControls.tsx:202` shows generic `자료 지연` for any positive stale count.
Thus a partial coverage warning reads like a global collection failure.

## Verdict, bounded follow-up and limits

Verdict: useful_now for repairing chart metadata lookup and positive-remainder
order classification, then using the existing sealed universe owner to remove
confirmed delisted entries and showing the affected count in the header. Keep
the strategy filters, price guards, budget and membership approval path intact;
do not add a service, retry-all pipeline or new management layer. This review
does not apply those changes. Required repair verification is the real four
chart inputs through all downstream gates, partial/terminal broker row semantics
and unchanged terminal fill reconciliation. A future deployment must use the
existing staged source/image/profile rollback; no rollback was needed here.

Runtime timeline and market clock are the timestamps above, not an exhaustive
session event ledger. PnL reconciliation, realized/unrealized returns and account
equity deltas were not requested or measured. The filled order establishes
execution, not profitability. No market-loss, sizing-loss or missed-profit claim
is made. Market context is limited to official KIND delisting evidence; no news
or academic research is used as an order trigger. Counterfactual: valid group
lookup should let chart signals reach their own existing gates, and positive
remaining quantity must remain working absent confirmed cancellation/closure.

Continuity: distinguish engine health, actual decisions, submitted orders and
broker fills, and distinguish partial public coverage from a failed publication.
AI_CONTEXT, agent_state and today's history record these findings without
changing strategy policy. No new follow-up automation was created.

## Evidence

Raw evidence directory:
`C:/DeVelop/KIWOM_Data/operational-recovery/2026-10-19/market-open-review/`.
Use `final-orders-primary.json` for the final order (the initial
`runtime-primary.json` used an incorrect timestamp key for its order filter).
Other evidence: `orders-primary.json`, `open-order-count-repro.json`,
`chart-group-lookup-primary.json`, `pipeline-primary.json`, `public-delay.json`.
The earlier partial order capture is retained, never overwritten as a final fill.

Authoritative remote files under `/home/ubuntu/Kstock/`: `cache/orders.json`,
`cache/autotrade_state.json`, `cache/longterm_engine_state.json`,
`cache/active_trading_parameter_profile.json`, `cache/latest_scan.json`,
`cache/strategy-inputs/chart-no-symmetric-v1/signals.json`,
`cache/active-universe/current.json`, `tmp/linux_trading_orchestrator.last.json`,
`tmp/linux_pipeline_morning.last.json`, `tmp/public_longterm_daily_rest_refresh.last.json`.
