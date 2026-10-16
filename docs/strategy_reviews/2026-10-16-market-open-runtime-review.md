# October 16 market-open runtime review

## Separate long-term check at13:06 KST

"Two strategies" in the previous deployment review meant legacy short-term plus
chart-no-symmetric-v1, not proof about the separate long-term engine. The user's
explicit long-term/short-term question prompted a separate passive check.

The long-term engine state is RUNNING/active, with live execution flags enabled
in both API and scheduler. The scheduler recorded today's opening execution as
successful; its result at09:02:55 has submitted0, rejected0, skipped9. Two actions
were skipped as `price_above_next_session_guard`; the source compares current
price with reference price times1.03. Seven were `non_actionable`, with the stored
plan describing watch-only or minimum-holding-period conditions. This is a
successful decision pass without a submitted order, not a broker rejection.

The previous close-plan allocation says not ready, but today's execution receipt
explicitly records successful recovery to the current ready allocation and two
recovered actions before the price guard. Do not interpret the old planning
allocation as today's unresolved execution blocker. No parameter changed.

Short-term concurrently reports cycle95392 completed13:06:08 OK, sync13:06:36 OK,
BUY pausefalse,356 candidates/0 actionable, holdings11/pending0. The available
runtime evidence supports operation as configured and condition-driven no-entry
at these observations. No broker fill-history call or order test was performed.
Evidence: `longterm-shortterm-status.json`, `longterm-skip-reasons.json`, and
`longterm-allocation-status.json` in the same recovery directory as below.

## Midday follow-up at12:50–12:56 KST

The engine is advancing without a current execution error. Primary independent
readback at12:56:45 confirms completed cycle95384 at12:55:39 RUNNING/OK, next
cycle already in quote collection, account sync12:56:12 OK, BUY pausefalse,
holdings11/pending0,48 live-watch quotes and no missing required quotes/errors.
The ordinary BUY window is open and the current regime permits new BUYs; these
conditions alone do not make a candidate eligible. Both strategies remain on the
verified3e304c2fe runtime. No start/stop, broker sync, order or deployment was run.

The12:54 cached candidate evidence contains356 candidates, all with existing
static blockers:263 unsupported setups,52 below score threshold,37 execution
status blocked and4 below reward/risk threshold. These are mutually exclusive
first reasons, not a full accounting of every possible downstream blocker.
The chart worker independently has0 current signals and its opening entry window
is closed. This explains the observed0 actionable candidates; it does not prove
there was no eligible entry at every earlier moment today.

An initial stale-row hypothesis was resolved by waiting for the already-running
refresh. At12:50,323280 was watched live but its analysis row still dated06:39.
The existing refresh completed and the resulting120-row partial snapshot includes
that symbol at12:51:59. Its new candidate is chase_forbidden, score48.7, below the
ordinary55 score threshold. The24-symbol targeted daily-cache subset is not the
same set as the120-row output; membership in the smaller subset cannot prove
that a symbol was omitted from the final analysis refresh. The latest cycle sees
fresh analysis. No persistent starvation was demonstrated.

A proposed local selection-priority change reproduced a synthetic capacity
case, but its offline replay on the fresh server candidate input changed no
selected codes. It was discarded after the real refresh evidence contradicted
the current-failure hypothesis. Source and tests remain unchanged; no strategy
threshold, entry window, refresh cap or broker permission was relaxed.

The separate read-only order audit at12:53 finds no October16 submitted, rejected
or filled records in the retained cache/journal. Both sources predate today;
all83 historical submitted journal references match terminal cached orders.
No broker history query was made, so this remains absence of local evidence,
not independent broker confirmation of today's fills or their absence.

Evidence in the existing market-open-review recovery directory:
`midday-candidate-static-summary.json`, `midday-refresh-selection-input.json`,
`midday-refresh-selection-replay.json`, `midday-independent-cycle.json`.
Current source/runtime inspection found no operational repair to apply. Preserve
the existing strategy conditions; a healthy engine is not a promise of entries
or profit. The next real accepted order/fill still needs its own receipt.

## Confirmed at09:34–09:35 KST

- Read-only SSH inspection: private API, trading scheduler and public API remain
  on3e304c2fef70ae4e8a19597f41067cad6a4a1556, healthy with the same container
  identities as the previous successful deployment. The public publisher alone
  is now68dcee925d6dd249a2a8c27ff279fbd9b5d48b22 and healthy.
- Both legacy and chart-no-symmetric-v1 registry entries allow new BUYs. Current
  real engine is active, not stalled; gateway connected, live orders enabled,
  financial snapshot ready, durable/API BUY brakes false, deployment/recovery
  markers absent. Current synchronized holdings11 and open/pending orders0.
- Cycle95300 advanced to95301. Completed09:34:55 cycle was RUNNING/OK without
  error; sync09:35:21 was OK. PRICE_WARMUP is the intervening quote-collection
  lifecycle state, not evidence of a stopped engine. All48 required live-watch
  quotes were available, context LIVE, required missing0, price errors empty.
- Latest completed cycle:356 candidates,0 actionable, no BUY/SELL actions.
  Snapshot built09:22:50; age12.031minutes. These observed counts are not gates.
- Chart worker is ready with valid completed-session20261015 input,1975 frames
  and fresh heartbeat; signal admission reports no error. Current entry result
  is chart_opening_window_closed. Deployed code starts the ordinary BUY window
  at09:15 and permits chart entries only in its first four minutes, through
  09:18:59; quote IO is followed by another entry-window check.

## Orders and opening-window limits

- Read-only journal/cache review found no October16 submitted order, order-action
  event or confirmed fill in the retained records. The order cache was last
  written October15 at23:57:29 KST, so its absence of today's rows is not an
  independent broker fill-history query. All83 historical SUBMITTED intent rows
  matched terminal broker-cache records; none was an unmatched working order.
- Sampled09:02/09:10/09:23/09:30 cycle summaries each had zero BUY/SELL actions.
  Public-data BUY pauses were09:06:23–09:08:53 and09:22:13–09:23:19, outside
  the chart window. The current chart worker contains zero entry signals.
- Cycle summaries are sampled once per600-second bucket. Missing09:15–09:19
  evidence does not establish a skipped or13-minute cycle. No per-cycle start
  history was retained. The current raw candidate cache cannot establish the
  runtime-decorated reasons for all356 candidates being non-actionable.

## Limits and next evidence

This verifies current runtime and data readiness, not profitability or a filled
trade. Current worker/input health cannot establish its state during09:15–09:19.
do not manufacture a trade or widen the window merely to demonstrate operation.
The public morning pipeline failed its browser score-sort check; scheduler
explicitly reports fresh trading data independently of that public-site failure.

Evidence: C:/DeVelop/KIWOM_Data/operational-recovery/2026-10-16/market-open-review/
runtime-observation-1.json and cycle-observation-2.json. No engine settings,
orders, account-preparation calls or runtime services were changed by this review.

Final passive read at09:52:03 KST: cycle95314, last completed09:51:05 RUNNING/OK,
no cycle error, sync09:51:28 OK, BUY pause false, context48/48 live, holdings11,
pending0. The latest cycle still has0 actionable candidates and no order actions.
See cycle-observation-final.json and order-fill-review.json. The later public
release was verified separately; it did not replace the private trading runtime.
