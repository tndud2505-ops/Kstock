# October 16 market-open runtime review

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
