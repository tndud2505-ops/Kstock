# KIWOM AI Context

## October 13 recovery — deployment and site verification recorded

These are timestamped observations, not a continuously refreshed health report.
The actual all-service deployment of `2ee507f9b73529db71d1e411ae967164faa32137`
finished at 12:42:53 KST. Its source handoff returned exit 0,
`child_completed=1 succeeded=1` and `source_handoff=ok`. At 12:44, all four
embedded/image revisions matched, all services were healthy with restart count
0, and deployment/recovery markers were absent. The later documentation-only
commit records that deployed revision; it does not claim another deployment.

The shared Kstock parent is applied at 3397 MiB (3562012672 bytes), with zero
OOM/kill counters in the readback. Both persistent Compose selectors place the
pool override last; the boot drop-in requires and checks the slice. APIs have
OOM preference over bulk analysis, not a guarantee of uninterrupted service.
USED PICK was not changed. The earlier recreation deferral was superseded by
the user's explicit full rollout approval. Do not restore the old 425 MiB cap.

The 12:43:17 real engine cycle was OK and not stalled, with LIVE 48/48 quotes,
12 positions and one working/pending order. The external BUY pause was false;
the existing risk-off rule set the new BUY cap to zero after consecutive stop
losses. Today's two normal SELL fills were confirmed before the final rollout;
they do not prove a new post-rollout fill or authorize forced orders. Long-term
was active/READY_FOR_NEXT_SESSION with no cycle error; its existing October 12
A026 plan had zero actionable rows and was not recreated by this check. Its
missed entry window was not extended; the next owners were October 13 18:05 and October 14
09:01. Short research returned 503 for incomplete/aged full-source evidence;
long research was 200/complete/fresh. Do not claim every research path is ready.

Today's actual public publication completed at 12:01:57 on source `52dbd9e74`:
https://8e8a4906.kiwom-public-web.pages.dev. Both public domains and 28 assets
were verified. Browser checks confirmed October 13 refresh, 1976 accepted
stocks, other menu/search 189/189 and ESTEC's explicit saved-filter mismatch.
Seven stale charts remain quarantined because broker daily requests returned
zero rows and no newer cached candles existed. Suspension is unconfirmed.

The e884 partial-writer repair keeps bounded refreshes outside the full source.
After exact restoration from the protected morning generation, the 12:44 proof
still showed the complete 11:10:47 full snapshot and a separate 12:16:21 partial
file. Live BUY freshness uses each row's own time; old rows are never relabeled.
Source handoff also preserves committed runtime/source on caller-pipe loss.
Related behavior tests passed 196 cases/36 subtests and 119 cases/6 existing
skips respectively. The Pages file-boundary repair passed 23 tests/1 existing
skip; its official 25 MiB limit retains hash and oversize rejection.

The local site harness exited 0 at 12:41:49 with full validation,
`verified_deployed_bundle` and no sync warning. It used today's sealed data;
rendered anomaly and 005930 search checks passed with no console errors. The
preview uses the dirty root frontend and was not a separate public deployment.
Owned implementation was committed from the isolated memory-pool worktree;
do not overwrite or broadly commit unrelated changes in the primary checkout.
Computer shutdown is cancelled; no deferred automation was created.

See [today's evidence and remaining limits](docs/daily_history/2026-10-13.md),
[AWS operation and rollback](docs/process/aws-operations-strategy.md), and
[trading source rules](docs/strategy_memory/trading-operations-strategy.md).
Raw receipts remain in `C:\DeVelop\KIWOM_Data\operational-recovery\2026-10-13`.

## Earlier local recovery notes

The following dated entries are historical; the verified October 13
record above supersedes their pending deployment or authorization state.

## October13 midday — e884 verified; final validator deployment active

Actual e884 full handoff finished12:15:15 KST with exit0/source_handoff=ok.
All four exact revisions are healthy/restart0 under persistent shared3397MiB,
OOM/kill0 and no deployment brakes. At12:20:43 the protected complete11:10:47
morning full scan was restored exactly under the existing writer lock, retaining
the displaced mixed file. Full SHA feb1b36fd7ca31f4d781bac246d373d57fd05ca27fe003dd9b950477268fbd63.

Final main is now2ee507f9b73529db71d1e411ae967164faa32137, committed from the
isolated memory-pool-preparation worktree. This small follow-up fixes an incorrect
24MiB artifact rejection to Cloudflare's real25MiB limit. Tests23pass/1skip and
independent review passed. Source-bound preparation passed with retained
weights45/10/30/15. Actual canonical full handoff PID2308985 is running at
/home/ubuntu/Kstock/tmp/approved-full-2ee507f9b735; no final receipt yet.
Local transfer metadata is tmp/approved-limit-release-20261013 in the isolated
worktree. Do not duplicate or interrupt the existing deployment.
The local canonical site sync is running once (session2072, log
tmp/site-harness-final-20261013.log); await its fresh c9947c8570 bundle receipt,
not the earlier stale fallback JSON. Do not duplicate either job.

Seven old-chart stocks were explicitly quarantined after the broker returned
zero daily rows; raw cached history has no newer dates. Do not manufacture fresh
prices or assume suspension. Root's unrelated changes remain preserved; only
the two matching validator constants were narrowly ported for this local sync.
USED PICK remains unchanged and shutdown remains cancelled.

## October13 earlier midday — morning published; e884 deployment active

Morning PID2275661 completed12:01:57 KST with exit0/ok and actual verified
publication at https://8e8a4906.kiwom-public-web.pages.dev. Both custom domains
and28 assets matched; dataSHA c9947c85704d74713594dbc0377e4184e1f7dc21824d1c0f4816b8e0b5bbae77.
No OOM/kill or service restart occurred; parent max-pressure delta6127 is not
an OOM. Fresh browser confirms other menu/search189/189, ESTEC's official
audio/video classification and10/13 11:10 data refresh (completed price date12).

Reviewed e884224b9 was then pushed to remote main and the task branch without
force. Actual canonical full handoff PID2295232 is running in
`/home/ubuntu/Kstock/tmp/approved-full-e884224b9de0`; do not duplicate it.
Inspect result.json and source-handoff receipt before claiming deployment.
The canonical local4275 harness is synchronizing/building today's publication.
After the fixed runtime is verified, inspect the canonical full source; if old
partial writes mixed it, use the protected11:10:47 full backup in
`tmp/approved-full-52dbd9e74682/morning-full-scan.json`, preserving its exact
bytes/timestamps and displaced file. Never overwrite a newer valid full scan.
Root's unrelated changes remain preserved. Computer shutdown remains cancelled.

## October13 11:19 KST — reviewed follow-up waits for active publication

The partial-scan/full-source repair is committed as e884224b9 in the isolated
memory-pool-preparation worktree. Tests196pass/36subtests and final independent
review passed. It is NOT deployed yet; remote main intentionally remains52db
until the current morning PID2275661 finishes source-bound publication. Full
scan and long-term research passed; stock export1983/1983,failed0. Do not start
a duplicate. Root code backport did not apply because contexts differ; preserve
root changes and use the isolated reviewed commit for AWS deployment. Computer
shutdown remains cancelled.

## October 13 10:52 KST — full 52db deployment verified; morning recovery running

Remote main and all four AWS services now run
`52dbd9e746827a5b7c982183685ce7ccdfd6b804`. The actual source handoff finished at
10:45:05 KST with exit0, child_completed=1 and succeeded=1. Primary readback at
10:47:46 verified labels plus embedded commits, healthy services, restart0, the
persistent3397MiB shared parent, OOM/kill0 and no deployment/recovery markers.
Both Compose selectors keep the pool override last; USED PICK remains unchanged.
The existing optional pandas cleanup warning did not undo the committed runtime.

The real engine has fresh OK cycles and LIVE48/48 quotes; two normal SELL fills
were observed today. BUY remains under the scheduler's
`public_trading_data_not_ready` pause, separately from the unchanged loss limit.
A true current-day canonical morning collection was launched once, remote
PID2275661 in `tmp/approved-full-52dbd9e74682`; inspect `morning-result.json` and
the canonical morning status before any retry. The prior public receipt is still
October12 until that run publishes. Do not claim the morning recovery complete
from the AWS source-deployment receipt. No computer shutdown or forced orders.
The first preflight used unauthenticated host Git and stopped before collection;
its artifacts are retained as `morning-preflight.failed.*`. The corrected worker
uses the publisher's canonical authenticated current-main check and reached
`rest_scan_core` after a successful daily stage. Never remove the flock file by
interpreting its stored PID across namespaces.

## October 13 continuation — source completion and caller-pipe recovery

The user cancelled shutdown. Overnight A026 publication actually succeeded at
23:58:01 and all four healthy A026 containers share the persistent3397MiB parent,
with no new OOM/kill or automatic restart. Source handoff nevertheless exited141
before its in-memory child-complete flag, restoring host d8 while retaining A026
runtime and deployment fences. Today's SELL stops were rejected by that global
pause; the long-term09:01–09:10 owner also missed its window.
Bounded recovery verified fresh equal account/holdings/pending/journal receipts,
restored host source and two env pins to A026 without recreating containers or
republishing, and archived the exact source marker. Guarded release is separately
audited. Actual SELL054050 filled49 at10:30:15;10:31 other orders were still
reconciling. BUY risk-off cap0 is a strategy gate and is not overridden.
Production industry menu/search both189 and ESTEC's saved-link mismatch display
were verified in the browser. New deployment code protects operational logs from
caller-pipe loss and reuses the existing marker for an audited runtime commit;
later cleanup cannot restore old source over that committed runtime. See today's
daily history and source-completion receipts; do not confuse A026 recovery with
deployment of this subsequent code. No USED PICK changes or forced orders.


## October 12 latest authorization — full AWS rollout and shared pool

The user explicitly superseded the publisher exclusion/recreation deferral and
approved all four services on final main plus aggregate3397MiB activation.
Reviewed remote main is a026de40b, after publication-environment, rollback
authority, transaction-read and mounted-backup retention fixes. USED PICK is unchanged.
Existing main checkout/source changes outside this task are not staged or reset.
The first handoff stopped in Linux tests before runtime replacement. The d739
resume put all four healthy images under aggregate3397MiB with no OOM/kill or
restarts, but failed before the upload CLI: unified-source Git environment None
replaced the upload dict. Automatic rollback restored host d8/old images but its
resolved base retained target execution pins, blocking scheduler/account checks.
BUY fences and original failure markers stayed held. Bounded, sealed recovery
completed22:04 with canonical STOPPED/inactive, pending/working0, unchanged
holdings14/journal466, exact original environment/health and shared public NetNS.
Original failure markers were archived behind fresh original-pre/account proofs;
BUY fences remain held. Original849MiB API OOMs at21:56/21:59 are outside the pool.
Handoff account reads now omit unused recommendation analysis; full runtime audit
remains. The ce3 replacement was interrupted by the original849MiB API OOM
at22:29. Its automatic rollback restored the actual old environment and health.
A reversible3397MiB transition cap let the next build finish, then pruning
stopped on an unreferenced root-owned empty Docker bind remnant. The wrapper
restored the exact old cap/swap. That empty remnant was archived without deletion.
Backup cleanup now preserves actual container bind dependencies so a restored
API's Git provenance cannot be pruned. Actual a026 full handoff is running.
Primary23:00 proof confirms all four exact embedded/label revisions healthy
under /kstock.slice, aggregate3562012672bytes, swap0, restart0 and parentOOM0.
Public API and morning share the actual network namespace. USED PICK's parent
limit is unchanged. Long close22:59 generated a version2 Oct12/a026 plan and
is READY_FOR_NEXT_SESSION with no cycle error. BUY fences are still held until
the final runtime/publication checks. Fresh post_close22:59 is collecting;
publication and default boot selection must still be proved before completion.
Record source/cgroup/publication receipts before success. Prep-only notes are history.

The old849MiB trading API cap caused further kernel-confirmed OOMs at18:48,
19:02,19:20,19:29. The restarted public API and unchanged morning-pipeline
have different actual network namespace identities despite the Docker linkage;
post-close collection failed fixed-IP preflight. The approved full recreation
must restore actual shared namespace and verified collection/publication.
Source-bound GPT review retained current45/10/30/15 weights; no new numeric
strategy proposal was activated. Handoff now preserves the final process selector,
requires the pool, restores prior boot guard on rollback, checks boot selection
and reads OOM counters again after final audit. Rollback now seals actual Config.Env
as well as resource limits. Research-only shortterm503 used a truncated scan hash;
it now checks canonical full score-input identity at the allowed source path.
These repairs passed139tests/70subtests with7environment skips. Long-term close
planning was normal, while research PIT raw inputs/benchmarks and today's missing
premarket anchor are separate incomplete evidence. Do not synthesize that anchor
or alter live risk/rank to hide it. Raw receipts are in operational-recovery.

## October 12 trading/site repair — deployed recovery

The stale September21 local bundle was replaced with verified public data; the
default preview now synchronizes data in every ordinary browser profile. Root
dev/schema compatibility was repaired while preserving unrelated dirty work.
Full freshness validation and canonical4275 browser checks passed at12:14 KST.
Corrective source is isolated and promoted to remote main on the recovery branch.
It fixes actual long price-session/calendar guards and independent long profile
identity. Existing18:05 planning remains the owner; no discretionary orders,
strategy-weight changes or SELL-rule changes were made.
First activation rolled back after a kernel-confirmed public-export OOM. It
retained BUY fences and preserved account/14holdings/journal466/pending0 evidence.
The public adapter now retains only the scorer's canonical120OHLCV instead of
all420bars per stock; thirteen score/cache/history tests passed. Guarded private
recovery completed on d8a7386a6. Public-only promotion preserved private services
and caps. Actual4c62 publication completed14:16:57, verified at its deployment
URL, both domains and28 browser assets. An OOM-killed Wrangler child had returned
false success; bounded Pages batches and publication proof now prevent that.
Existing memory caps and temporary scheduler8GiB remain preserved;
the deferred aggregate pool is not activated. See
[repair evidence](docs/strategy_reviews/2026-10-12-trading-site-root-cause-repair.md).

Public industry menus and search now use the same resolved official identity.
`other` excludes stocks with an official industry even when their private legacy
group is `other`; saved/direct links disclose a current classification mismatch.
ESTEC069510 belongs to audio/video equipment manufacturing. Legacy trading
groups and research scores are unchanged. Publication of this follow-up must be
proved separately from the actual4c62 deployment receipt above. The subsequent
479077c public smoke failed from a kernel-confirmed Chromium cgroup OOM before
upload; the browser now derives its V8 budget from the existing container cap.
Aggregate3397MiB remains preparation only; do not activate the deferred pool or
restore the scheduler425MiB cap during this follow-up.

Final root preview passed14:50:59 with verified deployed data, no sync fallback,
and data SHA256 matching production. The missing1,972 history descriptors were
backported to the primary checkout; history cache/atomic rollback integration
passed. Native UI shows refresh10/12 and short-sale reference10/08; anomaly source
remains10/11. At14:48 real engineRUNNING;14:49 active/cycleOK/quotes48/48/pending0,
no BUY pause,181 candidates/0 actionable. Fresh14:50 broker history confirms
today's earlier INVENI SELL14@14,490, not a post-repair fill; post-repair count0.
New long18:05 plan and next-session execution are future evidence, not completion
claims. Optional disclosure endpoints still produce warnings. No forced trades.

## October 12 memory pool — prepared source, NOT applied

Read-only AWS baseline16:53 confirms MemTotal8005632KiB, the requested OS reserve
1024MiB and project budget3397MiB. USED PICK's parent is active at that budget;
Kstock has no installed/active capped parent. Its actual limits remain public640,
trading849, publisher1483MiB and temporary scheduler8GiB. Today's scheduler10:44,
tradingAPI14:37 and publisher15:37 OOMs are historical observations; all four are
currently healthy. Do not restore scheduler425MiB or infer a new cap from RSS.

The isolated `codex/memory-pool-preparation-20261012` candidate adds the prepared
slice/override, boot check and resource/Compose-selection preservation to the
existing guarded private deploy/rollback path. It is not merged to main, installed
on AWS or activated. No BUY change, trading restart or USED PICK mutation occurred.
Future rollout still requires separate recreation approval, verified parent first,
exact source and order reconciliation, engine quiescence and actual cgroup/OOM
readback before existing gates are released. Use the shared-memory preparation
section in `docs/process/aws-operations-strategy.md`; do not run standalone Compose.

Industry04e46cb65 is committed and local browser QA passed. Actual production is
still4c62; public-source479077c smoke failed before upload. Latest17:00 private
cycle isOK,14positions/pending0, but new BUY is paused for public data readiness.
No post-repair fill is observed. The public-publisher recreation exception is
awaiting the user's response to the latest recreation-deferral instruction.

## October 12 initial read-only check — superseded by recovery above

The initial AWS source4a460 had active short monitoring, live context quotes48/48,
14 holdings and zero pending/working orders. The prior October3 BUY pause is
superseded by fresh October12 evidence. Long-term's persisted profile guard
requires a new close plan; order-enabled flags are not a usable plan. Today's
public publication failed remote-main source admission. Local pre-deploy data
was September21 at that initial check. The repair evidence supersedes this state.
The review found stale-warning, initial mobile industry-filter and quarantined
detail-link issues. Scan refresh and other runtime state can change during review;
use fresh receipts. See [the operational review](docs/strategy_reviews/2026-10-12-trading-site-review.md)
and [the separate loss analysis](docs/strategy_reviews/2026-10-12-loss-autopsy.md).
This review changed no live behavior or publication; profitability is unproven.

## October 6 chart comparison — public preview implementation

The user approved an extensible public-only comparison replacing the two browser
chart/trend factors. October7 supersedes the opt-in UI: the public site always
uses the new saved scores, including old browser settings and reset. Retired
fixed-type sliders/basis selection are removed; server/live scores stay unchanged.
The earlier blanket statement that
saved geometry has no score effect now applies to legacy/current mode only.
The new authority is `public_comparison_only`, never broker/recommendation authority.
Read [the approved contract](docs/research/classic-chart-patterns.md#approved-public-comparison-contract)
and [verification scope](docs/process/task-validation-matrix.md#chart-comparison-agreement-bundle).
TradingView supplies pattern meaning, not numeric weights or success probabilities.
The registry, pure TypeScript engine and saved public artifacts are implemented. Verification receipts and preview status are recorded in
`docs/daily_history/2026-10-06.md`; production publication is excluded.
Pre-implementation checkpoints on main: research `d20172138`, changed guidance `d3a9975a9`.
User UI correction: keep existing score names and compact scanner rows. Keep
five settings groups: chart, trend/location, lead/lag, short/loan penalty, quality.
A separate sortable chart score column sits beside the chart shape. The four
positive factor weights still total100; short/loan remains a separate deduction.
Show per-pattern component evidence in stock details, not an extra row line.
Follow-up correction: comparison expiry is terminal even before a late breakout.
Comparison search, chart overlays and score help now use the same saved 120-bar
events, including their exact anchors. The archived legacy calculator is not a public UI mode.
Five directional states are explanatory categories, not five fixed score knobs.
Returned-but-alive and ended/unavailable states remain explicit. No recurring
review schedule was authorized; the user clarified immediate review/improvement.

## September 29 public ad coverage

Eligible list routes use one approved 320x50 AdFit placement below the header
below 1360px, and retain the existing 160x600 rail on wider screens. Full stock
charts retain their own thin placement. Query/filter changes must not remount
ads. The inline placement collapses on no-fill and is omitted when usable
viewport width is below 320px; never scale or crop a registered creative.
Cloudflare visits/soft-navigation page views are not AdFit viewable impressions.
See `docs/daily_history/2026-09-29.md` for the diagnosis and validation scope.

## September 21 chart static integration

Chart detection is a data-export task, not a visitor-side scan. The public reader
uses a manifest-verified summary shared by scanner/detail, caches by content hash,
and refuses missing/mismatched saved results without re-detecting in the browser.
Keep compact copy and all status inside the unified chart filter. Do not restore
the unreferenced browser-job files as a fallback. Score/trade meaning is unchanged.
Implementation and actual publication status: `docs/daily_history/2026-09-21.md`.

Last updated: 2026-09-24 KST

## September 24 daily publication and rejected-reservation recovery

AWS's four services are healthy on `16c02022ff410d1809ab26ac6354dccc8917cefc`.
Definitive REST rejections now close their reservation with durable response evidence
while preserving the no-replay key. Ambiguous responses remain blocked. The approved
legacy reservation repair retained backups and submitted no order/cancellation.
Deployment fences and rollback markers are cleared; the real engine is active in its
normal after-hours PAUSED state, with the existing 45/5/35/15 profile retained.
Public release receipts now admit validated chart-analysis artifacts. Full deployment
can resume a recent failed public publication behind BUY fences before the final audit,
using the existing collection evidence and canonical pipeline. Production www/apex
publish September 24 scanner data (1,981 accepted; two stale-chart quarantines), and
all merged regression-slope/freshness UI changes. The 06:20/16:20 server schedules remain
the owners; the `kstock` Codex heartbeat checks outcomes daily at 09:00/19:00.
See `docs/daily_history/2026-09-24.md` for exact receipts and known exclusions.

## September 18 public scanner clarity and search flow

Recommendation items now toggle independently in the condition-search dialog;
all selected presets, trade characteristics and numeric/line rules combine with
AND. Identical predicates retain source ownership and apply once; removing one
recommendation preserves predicates shared by another or a manual choice.
Actual preset predicates can be inspected and edited. Conflicts are warned about
without silently clearing selections, and URL restore retains the materialized
rules rather than rebuilding one inferred preset. Detail navigation carries the selected conditions and actual scanner values
as explicitly dated search-time evidence, and returns to the same filter URL.
The public detail plot and metric rail now both use the scanner detail's 40-bar
quantile box (high p82 / low p18), never the chart payload's incompatible range.
Legacy `slope20/slope60` filters retain close-regression semantics with accurate
labels; separate `ma20_slope/ma60_slope` filters expose actual one-session MA
changes. Crossing-plus-current-side operators do not imply uninterrupted holding.
Exact per-MA consecutive durations and prior-rise-then-pullback sequence filters
need new public historical features; do not approximate them from event ages.
No data formulas, score weights, engine or order behavior change in this work.

## September 17 intraday trading-data continuity correction

The user approved removing a false short-term BUY pause caused only by the
morning pipeline receipt aging past 240 minutes while the canonical intraday
scan remained current. A same-KST-session successful trading-data receipt may
now remain usable when `cache/latest_scan.json` is freshly refreshed and the
existing required-stage, exact tradable-membership, anomaly receipt/schema/hash,
and provider-session checks all still pass. A prior-session pipeline, stale or
missing scan, failed required stage, membership mismatch, or invalid anomaly
evidence still fails closed. This changes only scheduler ownership of the
`public_trading_data_not_ready` pause; the engine's independent 30-minute scan,
BUY-window, score, setup, account, risk, budget, price, pending-order, and broker
gates are unchanged. Public pipeline/publication freshness remains separate.
The correction is deployed on AWS source
`02709b2ba2d14c91ad1de53582f3e43efd354733`. Guarded stage and activation
finished with zero deployment-window submissions; all four services report the
exact source and healthy state. The real short-term engine reached `RUNNING`
with 11 positions, zero pending/open orders, live quotes 48/48, and no BUY
brake. The deployment-selected 45/5/35/15 weights were retained. The unrelated
long-term close-plan/profile sequencing issue remains a separate correction.
After activation, the normal protective loop sold `016920` at its stop for a
5,360 KRW realized loss; the broker/local terminal rows match, leaving 10
positions and zero pending/open orders. Final audit again passed. The late
preclose preparation itself remains defective: a 1,983-symbol default scan ran
from 14:36 to 15:19:57 (2,567 seconds), missed the 15:15 submit cutoff, and
produced no preclose order. This must be corrected before the next session.

## September 15 intraday execution continuity correction

The user approved correcting two safe-but-inactive paths without changing
scores, setup eligibility, risk limits, allocation caps, price guards, SELL
meaning, or broker authority. The bounded live-price watch set now keeps
positions, pending orders, and market proxies first, then prioritizes unblocked
`now` candidates with supported pullback/breakout/rebound setups before
score-only watch rows. Long-term next-session execution may recover BUY
quantities only when the sealed close plan contains an approved buy decision
but was sized to zero solely because close-time allocation was unavailable and
the current matching allocation is ready. Recovery retains the close decision,
target weight, reference price, plan identity, stable idempotency, shared
short/long budget, cross-scope ownership, current-price 103% guard, and all
submission gates. It cannot create a new signal or recover a SELL.

## September 14 combined holdings-goal deployment check

Every actual Git source handoff runs an offline combined-account replay before
deployment. It keeps separate 24-slot short-term and 16-slot long-term caps and
records each scenario checkpoint's holdings, the 30–40m planning goal,
shortfall, lane values, and BUY blockers in an immutable exact-source receipt.
Goal outcomes are recorded without becoming deployment warnings, and the check
has no historical-report dependency; broken source/replay/account integrity
blocks. This check cannot authorize orders,
force activity, or lower score, risk, cash, price, sizing, and broker gates.
The receipt also keeps the same fields and that day's blocker counts for every
one of the 40 replay sessions.

AWS source `77a6ac58cf9860fab2dbbd6a5fbb9fad499697fa` is the verified
deployment. Its immutable receipt
`b61a6dace9c4e4a42b263075151049fedd70b23b59926139430b8c112b22f2d1`
contains 40 daily rows for each of five structural scenarios. All four services
are healthy; the post-deploy audit reports ready/live-orders, 11 positions,
zero pending orders, and three pre-existing same-day orders. Short-term is
paused after its order window and long-term is running. The after-hours CTX
feed remains contextual runtime evidence, not evidence of strategy profitability.
The historical-goal lookup and partitioned-research top-level warning were
removed; the research result remains available in detailed diagnostics.

## September 10 short-term execution release

The September 10 execution change kept its then-active candidate weights,
live anomaly penalty `0`, setup ownership, and broker/order authority boundaries
unchanged. The later verified source uses `40/5/35/20`; this section describes
only the approved short-term execution semantics:

- target 1 first uses MA20/box/20-60-120-session resistance; structural RR below
  `1.5` blocks a BUY, while `1.5R/2.5R` remains fallback only when structure is
  unavailable
- sizing is never raised by exposure targets or economic minimums; the general
  path has a hard `1,000,000 KRW` order ceiling
- confirmed SELL proceeds restore rolling net-BUY room from the next actual KRX
  session and only for the explicit matching strategy scope
- normal scan freshness is 30 minutes, all new BUY ends at 15:15, and protective
  SELL monitoring remains through 15:20
- protective SELL repricing begins after 60 seconds only before 15:15, waits for
  exact cancellation reconciliation, and preserves holding-session/MFE/MAE
  evidence in the terminal journal

The September 8 public data used for the 13-stock static review is stale for live
orders on September 10; those scenarios verify logic only and do not authorize a
BUY. Profitability remains `needs_evidence`.

## Current public surface state

The current public source at `main 635e1782` repairs the user-facing explanation
surfaces. General table headers expose
help through the full label without visible question marks; stock-detail help
uses real, scrollable buttons. The scanner inactive-sort label regression is
fixed by applying the 16px arrow width only when a second arrow span exists.

The standalone `이용안내` navigation and `/methodology` page are retired at the
user's request. `/methodology` and `/manual` are 404 routes, and the field
formulas remain beside the active scanner, RS, anomaly and stock-detail metrics.
The canonical pre-deploy review route is `/anomaly`.

Maintain the approved score profile and live anomaly cap0. These public changes
do not alter broker, account, order, allocation, stop, SELL, scheduler or private
runtime authority. Verify Git main, the sealed release receipt and the deployed
marker before reporting a production publication complete.

## September 14 score-availability and long-term recovery change

The user approved correcting two inactivity causes without lowering the
55-point short-term threshold or bypassing order gates. Raw daily lead/lag zero
is treated as neutral 50 only when its point-in-time status is
`relationship_unconfirmed` or `insufficient_sample`; confirmed `caught_up` and
`relationship_departed` zeroes stay zero. Replay and feature tape v3 preserve
that status. Long-term quality-core scenarios may admit soft risk-review names
only at the existing small-new-buy multiplier, while data/classification,
liquidity, ATR, overheat and chase risks remain hard exclusions. A changed
long-term runtime profile forces a new close plan before ordinary cadence, but
only from a board carrying the same current profile. These changes do not grant
order authority, relax price/account/pending/risk gates, or activate automatic
long-term SELL.

## Four-factor release — deployed and consumers verified

The user approved replacing candidate weights with lead_lag/chart_type/
trend_structure/quality (45/10/30/15 safety defaults), local GPT selection for
each Git source deployment, and suspension of weekly 37-grid auto-selection.
08:20 validates the deployed seal only; account allocation, order authority,
BUY sizing and SELL rules are not GPT inputs or outputs. Live short/loan penalty
remains zero. This is a temporary ranking policy, not a proven profitable strategy.

The dirty primary checkout remains user-owned; strategy work was isolated before
rebasing onto the deployed public `main`. The next AWS handoff must use the exact
merged source commit across four services with matched pre/post pending receipts
and zero deployment-window submissions. The retired public research container stays
retired. Recovery follows the existing three-generation retention.
The source-bound GPT seal retains50/10/25/15 from September8 completed-session
evidence; profile fingerprint is
`49e5b1e3f08bea939033b8f7a3bc2225d051b0991f1d671aefc75904248bf02a`.
The initial startup refresh was stopped after verifying that the latest September8
anomaly receipt was already valid but the partitioned path recollected it. The source
fix reuses the existing receipt validation before that early stage; it does not skip
new scoring or weaken freshness/integrity checks. Orphaned simulation-only CSS was
also removed with all surviving rules preserved and rendered UI checks passing.
Cloudflare publication completed at03:22 KST on September9, followed by guarded
activation. Deployment-owned BUY brakes are released; normal schedules remain.
At03:34 the stopped trading API, runtime consumers and candidate cache matched the
same seal/source/data identity, with no pending orders and zero profile-application
submissions. The legacy active-profile file is not the current authority: the loader
prefers the current valid deployment seal. No manual profile write was needed.
Actual numeric-only GPT selection succeeded with `gpt-5.6-terra` in the preceding
source stage. The final generation attempt rejected missing completed-session
metadata and retained that selection with its original evidence; it did not obtain
a fresh GPT proposal. No model-retirement date was independently confirmed.
Production browser checks passed desktop/mobile sorting, browser-only settings and
simulation404. There are1983 scanner rows and1982 accepted details;082640's old
chart was explicitly quarantined. R2 simulation objects remain disconnected and
retained pending reviewed, unreferenced-key cleanup after rollback expiry.
See `docs/daily_history/2026-09-09.md` and the current override sections in the
short-term runtime guide and AWS operations strategy. Older public-replay and
weekly-selection descriptions below are historical, not this release's authority.

## Purpose

KIWOM is a Korean-stock research, recommendation, review, and autotrading
system. It includes public read-only market research, a private operator UI,
strategy engines, broker/execution boundaries, AWS automation, and durable
review memory.

This file is the compact current-state entrypoint. It is not a command runbook,
full file map, or strategy specification.

Read in this order:

1. `AI_CONTEXT.md`
2. `docs/project-map.md`
3. `docs/process/operating-system.md`
4. the task-specific strategy, process, module, code, and test paths selected by
   the project map

Code and explicit user-approved decisions win when a document disagrees.

For the September daily lead/lag agreements, start at
`docs/strategy_memory/strategy-catalog.md` (Agreed contract and evidence routing),
then `docs/process/task-validation-matrix.md` (Daily leadlag agreement bundle).
`python scripts/run_test_suite.py leadlag` reuses existing regression tests;
it is neither training, deployment nor order authorization. The wiki flow routes
to these owners instead of maintaining another independent operating policy.

## Current Product And Runtime Shape

- The staged recommendation RS slot now uses daily temporal
  leader/follower scoring (`industry-lead-lag-daily-role-max-v1`), not a new
  realtime entry engine. Fixed internals, adjustable outer weight; snapshots,
  preclose reuse, official-peer partitions, training and browser replay must
  preserve the same model identity. Older RS descriptions below are historical.
  See the release status above for current public-data and activation progress.
- Local compute reuse now persists date/official-industry factors in
  `cache/daily_lead_lag`; identical inputs reuse scores, while outer-weight
  candidates still rerun trades and capital accounting. Tape preparation checks
  source prefixes and calculation identities, including same-session repairs.
  Public API static/in-memory base and summary reuse now also checks consumed
  OHLCV/symbol metadata and transitive calculation identities, with daily-file
  revisions memoizing the input check. API replay is cut off at the scan's KST
  date. Full historical bootstrap/retraining and AWS rollout remain pending.
- The isolated one-year historical bootstrap hit its eight-hour timeout at
  observed AWS 2026-09-08 07:54:04 KST (exit124, no OOM), before completing its
  first partition. It preserved13,779 fixed-factor cache entries but produced
  no final tape or weight-validation result. The study ends August31 with all
  members and no synthetic bars; it has no live promotion/deployment authority.
  Live histories were separately restored from verified older backups without
  inventing missing provider dates. See September8 history and external receipts.
- Observed AWS September8 KST normalization reached `13.125.31.116` on exact
  hotfix `dd49a536cd67be26a41deb8d2ed7c466599ae30d`. Five services were healthy;
  the existing guarded activation verified positions/pending/profile consumers
  and released its owned brakes. At08:47 the private audit had ready/live-orders
  yes with ordinary pre09:15 PAUSED; current intraday claims need fresh evidence.
  The public resume reused completed collection and uploaded at08:44:02, with
  actual manifest/scan/profile projection verified. That archived release used
  legacy RS; it is superseded by the four-factor source status above.
  See `docs/daily_history/2026-09-08.md`;
  retain the older September7 review as history, not current runtime status.

- `KIWOMWEB` is the private/local trading-engine console. Its only active route
  is `/autotrade`; every unknown local path redirects there. Scanner, anomaly,
  RS, simulation, long-term research, and stock-detail browsing live only in
  `public-web`.
- `public-web` is the public read-only KSTOCK product. Public-safe data must not
  expose account, order, position, execution, broker, or private research state.
- `ui-shared` owns public read-only scanner, anomaly, RS, simulation, long-term,
  methodology, and stock-detail UI primitives, plus generic display primitives
  reused by the local engine console. Shared code does not grant a local route,
  public route, or execution authority.
- Public methodology is canonical at `/methodology`; `/manual` is a permanent
  redirect. `/anomaly` is enabled; `/news` remains disabled and returns a real
  404.
- Public collection/deployment and private trading are separate services and
  trust boundaries. See `docs/process/aws-operations-strategy.md`.
- Public static release now uses one quality pass and one sealed release build.
  An isolated malformed stock detail/chart is quarantined and the coherent
  non-empty accepted subset may publish. Coverage is recorded as a warning and
  becomes a gate only when a special release explicitly requests a floor.
  Unreadable core indexes, private-field leakage, zero accepted output, and
  seal/hash mismatch still block. This publication tolerance does not change
  the exact source calculation universe or grant trading authority.

## Current Trading And Safety Truth

- September 8 holdings-capacity implementation: the 50m planning base targets
  30-40m combined stock exposure in favorable strength 75-100, with a 40-session
  soft pace. The ready seed_50m lane derives funded short-term slots up to 24;
  long-term capacity is 16. The 20-session BUY caps now support that pace.
  Actual cash and the 1m single-BUY ceiling remain unchanged. Short-term sizing
  uses its own cost/reservations, not long-term exposure; combined cash/target
  checks still include both. The watch set has room for 40 holdings plus pending
  orders. These are capacity settings, not guaranteed fills or returns. See the
  September 8 daily-history deployment receipt for actual activation status.

- Real short-term execution now uses a fixed `50,000,000 KRW` strategy-planning
  base and stops new BUYs when exact remaining strategy capital is at or below
  `500,000 KRW`. Holdings at average cost and working BUY reservations consume
  that capital. Broker orderable cash remains the independent hard ceiling, and
  score, RR, stop, time, daily money and order-authority gates remain unchanged.
  The ready funded `seed_50m` profile uses the capacity described above;
  without that ready profile, the legacy defensive six-position overlay remains.
- The default private Linux execution composition is
  `kiwoom_rest_live_general`. The one-symbol/one-share REST pilot and Windows
  OpenAPI Gateway are rollback/diagnostic lanes, not the normal provider story.
- Live order capability remains fail-closed behind explicit enablement, account,
  host, commit, symbol-scope, reconciliation, idempotency, cap, and pre-submit
  gates. Public-data collection never grants order authority.
- The canonical private clock and service ownership live in
  `docs/strategy_memory/trading-operations-strategy.md` and
  `docs/process/aws-operations-strategy.md`. `morning-pipeline` owns public data
  collection/deployment; `trading-scheduler` owns the private trading clock.
  At the autotrade start clock, a failed public pipeline no longer prevents
  the confirmed private scheduler from connecting the gateway and refreshing
  account/order/position caches. Public readiness remains a hard gate for
  engine start and every new BUY, and a scheduler pause prevents even the
  private readiness calls.
- `scripts/run_aws_release_handoff.py` is the local-first AWS release entrypoint.
  It may seal current AWS public inputs and precompute the public feature tape
  in a credential-free, network-isolated Linux Docker image built from the
  exact target commit. The server adopts a transfer only after exact commit,
  session, active-universe, membership, daily-prefix, profile, and logic checks
  under the existing heavy-work lock. Missing or rejected precompute evidence
  falls back to the existing server calculation without changing the named
  morning-pipeline stage. This adds no service, timer, environment authority,
  manual date, broker access, or order authority.
- The checked-in short-term candidate fallback is the source-bound four-factor
  `45/10/30/15` seal. The legacy latest-63-session outer search remains archived
  research and cannot
  promote itself. A separate, explicitly user-approved internal-weight canary
  runs Sunday at 21:00 on one sealed replay of at most 1,000 symbols, after the
  public pipelines. The current sample contains 946 symbols; that observed
  count is not a separate configured requirement. The legacy RS canary searched
  outer, gap/similarity and quality weights. In the pending daily lead/lag model,
  gap/similarity are retired inputs and the temporal formula stays fixed; outer
  and existing quality research remain separate. Its sealed OOS/promotion lane
  is not the isolated partitioned study's authority. Non-positive development
  evidence may still open the OOS under the recorded operator approval, but
  live packaging now requires the candidate to have strictly higher net return
  and objective than the exact checked-in baseline, with no worse drawdown, on
  the same sealed evidence. The external grid is the complete positive
  10-point simplex: 36 combinations from 10 through 80, plus the checked-in
  45/40/15 baseline for 37 exact evaluations. Absolute drawdown above
  20%, stale/tampered evidence, low host memory, worker RSS above 700 MiB, or
  any runtime-profile mismatch rejects the candidate. A valid
  candidate is prepared at 08:20 with base canary limits of four total
  positions, one new BUY per day, and one per cycle. The existing daily market
  overlay now targets weak/neutral/strong zero/three/five short-term BUYs per
  day under operator-owned limits (2026-09-07 approval). Stabilization may apply
  fewer, and readiness failure applies zero. The checked-in strong threshold
  is 80; learned per-cycle base remains one and the seed overlay is separate.
  The advisory50m/40-session30-40m stock-holdings goal is linked to the account
  harness, not live risk-limit authority; see the parameter inventory for its
  synthetic-evidence and top-up parity limitations.
  A weekly activity-only replay compares exactly 27 combinations
  of strong threshold 70/80/90, minimum score 53/55/57, and minimum
  risk/reward 1.5/1.8/2.0 without adding a scheduler. Historical market
  strength uses the sealed session gap20 breadth proxy because intraday cycle
  timing is not present in the replay base. Parameter application
  never grants broker or order authority; the normal account, brake, readiness,
  allowlist, price, risk, and activation gates still own every order.
- Filled-order cost learning runs after close. It records adverse fill and fee
  basis points, keeps 40 bps as a non-decreasing evaluation floor, and never
  changes a live order price. With no fills, the report remains `no_evidence`.
  The current sealed AWS calculation and execution membership contains 1,984
  symbols. A separate Sunday 12:30-20:30 research lane evaluates that dynamic
  membership in partitions under a 700 MiB child RSS ceiling. Its report keeps
  live apply, promotion, runtime connection, and order authority disabled; the
  production membership was activated through the separate deployment and
  execution-allowlist path. PIT membership and physical low-memory Android
  evidence remain limits on historical and browser claims.
- Long-term next-session BUY uses a current-price limit order and blocks prices
  above 103% of the plan price. REST execution uses the sealed general broker
  path, not the operator-liquidation gateway; non-REST providers retain their
  existing gateway reservation path. A daily-budget reduction is authorized
  only as a sealed down-only quantity. Only the exact historical no-submit
  operator-route block may retry with the same action identity; normal rejected
  or ambiguous results remain protected from duplicate submission.
- The broad premarket path loads, validates, activates or stages a runtime
  profile and feeds short-term scoring, quality, anomaly, minimum-score, RR,
  WAIT, allocation, execution, and risk inputs. WebShell calls
  `ExecutionService.apply_runtime_parameters`, which forwards to RiskService;
  parameter application reports `orders_authorized=false` and submits no order.
  `recent_window_best_applied` identifies a candidate that passed the exact
  fallback comparison; `fallback_applied` remains the missing, invalid, tied, or
  non-improving rollback. A readiness failure
  zeroes BUY caps, clears the premarket policy and consumer-current marker, and
  makes real start/restart fail closed; the activated candidate profile remains
  stored, so state rollback is not whole-snapshot. The preview now reports
  `shadow_only=false` and derives `live_applied` from the actual consumer marker.
  Broker authority and SELL rules are unchanged.
- `fallback_applied` still activates continuous net-equity allocation when
  readiness passes; fixed defensive/neutral/good KRW bands are used only when
  runtime allocation is inactive. At 20,000,000 KRW, strengths 25/75/100 have
  uncapped curve limits of 200,000/600,000/800,000 KRW, but executable
  60-session caps from cash are about 50,000/183,333/233,333 KRW. The actual
  cap is the minimum of that ramp amount, the curve limit, remaining target
  gap, and ceiling room. Actual spend can be lower or zero; 700,000 KRW is not
  a guaranteed good-day spend.
- Market regime, short-sale/lending pressure, recommendation rank, or research
  state must not force a SELL. Short-term exits remain owned by explicit stop,
  target, trailing, or break-even rules. Long-term trim/exit also requires an
  explicit price-trigger field; no production producer exists yet, so long-term
  automatic SELL remains disabled rather than falling back to score-only exit.

## Common Calculation Universe

- Stage 1 collection starts from `data/tradable_core_reference_kr.json`. A
  successful full scan atomically becomes the active scan snapshot; scanner,
  recommendation, RS, short-sale/lending risk, short- and long-term research,
  trading-candidate evaluation, simulation, and export then require that exact
  run membership and fingerprint. The count is always derived, never fixed.
- Smaller counts are downstream score, signal, or eligibility results; they do
  not define another universe.
- `data/reference/manual_universe_kr_2000_reference.json` is recovery evidence
  only. Runtime, export, deployment, and tests must not read or restore it into
  active calculation without a separate reviewed decision.

## Short-Sale And Lending Contract

- Current calculation/scoring versions are `kiwoom-rest-anomaly-v3` and
  `short-value-loan-composite-risk-v3`. Readers remain compatible with v1/v2
  artifacts; those artifacts keep their legacy short-ratio/lending meaning and
  do not synthesize v3 value evidence.
- Kiwoom `ka10014` supplies short-sale trade quantity, trade value, and average
  price. `ka10015` supplies the same-day total trade value denominator. The
  current short-value ratio is short trade value divided by total trade value.
- The 5-session and 20-session short ratios are averages of exactly 5 and 20
  observed trading days. The value-spike input compares today's short trade
  value with the average of the prior 40 observed days. That 40-day comparison
  is a KSTOCK internal metric, not an official KRX 40-day ratio.
- Default short evidence is quantity-ratio flow 70%, current value ratio 15%,
  and the prior-40-day value spike 15%. The final mix is short evidence 85% and
  five-session lending-balance change 15%; lending contributes only after
  observed short evidence confirms pressure.
- Missing windows or evidence keep their fixed denominator share; weights are
  not reallocated. Public research and simulation cap the defensive deduction
  at 10 points.
- Reported net short balance and KRX short-sale-overheat designation are
  uncollected and excluded. Executed short flow and lending balance are not
  remaining net short positions.
- Public research screens expose browser-local window, short-evidence,
  short/loan, conversion-range, and maximum-deduction candidates. The deployed
  profile supplies reset values, but these research controls never mutate it.
- These browser controls recompute public comparison and simulation results
  only. They do not alter the approved runtime profile, broker configuration,
  order authority, or live scoring contract.
- Live candidate consumers run the v3 overlay in `shadow` mode with
  `live_max_penalty=0`: they retain requested score/penalty evidence for review
  but apply zero points to ranking and eligibility. Any non-zero live cap needs
  a separate reviewed change, replay/post-market evidence, and a rollback to
  `shadow` plus zero.
- The result is a defensive recommendation/research deduction. It is not a
  direct BUY block, SELL trigger, forecast, or proven alpha source.
- Current v3 requires one `risk_pressure` row per common-universe code; TOP20
  arrays are compatibility projections only.
- Historical production evidence from 2026-08-02 is v2: short-flow coverage
  903/946 and lending coverage 946/946 for the observed dynamic membership.
  Cloudflare deployment `55335620-9f02-437d-a389-95829109cf10` published
  artifact hash
  `d4161e8208dd4f2ea85f63d927626bcb83e7c918ab817538fcdaab6d6db65917`.

Detailed ownership belongs in:

- `docs/strategy_memory/premarket-parameter-inventory.md`
- `docs/strategy_memory/trading-operations-strategy.md`
- `docs/process/modules/public-web-service/IMPLEMENTATION.md`

## Strategy Evidence Boundary

- Short-term live setups are pullback, breakout, rebound, and the constrained
  preclose pullback exception. The runtime guide owns their exact conditions and
  blockers.
- Preclose broad preparation keeps unavailable collected rows in the daily
  lead/lag computation. They receive the model's explicit versioned
  `insufficient_sample` zero contribution instead of leaving an unversioned row
  that invalidates the entire recommendation build.
- Simulation/replay is descriptive evidence. Current-core survivorship, missing
  point-in-time membership, fees/slippage, and incomplete historical anomaly
  evidence prevent claims of unbiased performance.
- Short-sale/lending data is a defensive risk input. Lending balance is not
  equivalent to actual short selling.
- Fixture replay, one fold, local benchmarks, or a good recent result is not
  proof of durable live edge.
- Long-term public outputs remain research-only unless code and an explicit
  decision prove a separate execution path.

Strategy sources of truth:

- menu and implementation/evidence status:
  `docs/strategy_memory/strategy-catalog.md`
- exact short-term runtime behavior:
  `docs/strategy_memory/shortterm-autotrade-runtime-guide.md`
- trading clock, order meaning, and trust boundaries:
  `docs/strategy_memory/trading-operations-strategy.md`
- parameter ownership and promotion status:
  `docs/strategy_memory/premarket-parameter-inventory.md`

## High-Risk Areas

Use explicit verification and a rollback path before touching:

- broker login, account, order, cancel, pending-order, position, or live engine
  behavior
- risk caps, BUY budgets, sizing, stop/target/SELL behavior, or long-term
  next-session orders
- AWS services, credentials, fixed-IP assumptions, scheduler ownership, or
  production deployment
- public/private data boundaries and generated static-data promotion
- session/Gateway restart behavior while real state may exist

Do not run readiness, login, account-prepare, order, cancel, service restart, or
deployment commands unless the user request authorizes that operation.

## Knowledge Architecture

- Internal Vault: repository root, currently `C:\DeVelop\Kstock`
- reusable external knowledge: `C:\DeVelop\Common_Knowledge_Vault`
- raw logs, screenshots, CSV/JSON, and large evidence:
  `C:\DeVelop\KIWOM_Data`
- `.workbench/`: validation and review support only, excluded from default reads

Durable layers:

- routing: `docs/project-map.md`, `wiki/`, `00_Hubs/`
- operating rules: `docs/process/operating-system.md`
- decisions: `docs/decision_history/`
- daily change evidence: `docs/daily_history/`
- strategy review evidence: `docs/strategy_reviews/`
- repeated lessons: `docs/strategy_memory/durable-strategy-memory.md`
- open hypotheses: `docs/strategy_memory/review-curriculum.md`
- compact next-session state: `docs/strategy_memory/agent_state.json`
- operator communication: `project-communication/README.md` and
  `70_Communication/00_Hub.md`

The active reusable trading-review procedure is
`.agents/skills/kiwom-trading-review-agent/SKILL.md`.
`docs/strategy_memory/strategy-skill-library.md` is a retired reference, and
`preset-change-log.md` is an inactive template unless a real preset promotion
uses it.

Runtime review evidence is now bounded. Python runtime events are written to
daily `cache/runtime-events/YYYY-MM-DD.jsonl` files with redaction, record and
daily limits, retention, and healthy-cycle sampling. Reviews must query them
through `scripts/search_runtime_events.py`; retired high-volume per-module
debug JSONL files must not be loaded into model context.

## Current Gaps And Required Evidence

- Reconcile the remaining runtime-profile migration gaps. Runtime production,
  deploy verification, and focused contract tests use `runtime_profile:*`, and
  execution/risk consumers are wired. The 2026-07-29 authority decision still
  describes the removed operator source. Readiness failure is fail-closed for
  live entry through zero caps and a cleared consumer marker, but it leaves the
  candidate profile stored rather than rolling back the entire state snapshot.
- `validate_runtime_profile` now verifies session/config/fingerprints, configured
  search-domain values, lane semantics, and cross-field constraints. The current
  all-lane `fallback_applied` artifact directly validates. Non-fallback live use
  remains blocked by insufficient point-in-time evidence and the unamended
  2026-07-29 authority record, not by a missing semantic validator.
- Prove the new strict cache-only release path on AWS end to end. It must read
  the sealed source receipt, run source quality, build, validate `dist`, verify
  the same receipt and whole-bundle tree, then upload; it must perform zero
  Kiwoom/KRX/scanner/public-API export calls.
- Keep the automatic 08:20 runtime-profile authority fail-closed: activate the
  exact all-lane profile only after current-session semantic, evidence, and
  consumer checks; otherwise apply the complete checked-in fallback so stored
  candidate state cannot be mistaken for live application.
- Build point-in-time constituent, cost/slippage, and historical anomaly
  evidence before claiming broader simulation promotion quality.
- Collect enough long-term and short-term out-of-sample outcomes before
  promoting broad parameter profiles or continuous allocation.
- AWS stage-only state was directly inspected on 2026-08-08: five containers
  were healthy on exact commit `6a6c2c95956726296db5498632c6ceab1b14c5f3`,
  the trading engine was inactive, API/stage-owned/durable BUY brakes were
  retained, three positions and zero open orders were reconciled, and the
  effective weights remained 50/35/15. A server-safe manual cache run evaluated
  all 36 profiles on 63 sessions and selected 40/45/15 over fallback by
  objective, but both profiles lost heavily. The cache is reusable; the next
  real 08:20 application and 08:30 activation remain future evidence and must
  not be reported as proven.

## Preferred Workflow

1. Classify the request with `docs/process/operating-system.md`.
2. Read only the relevant sources selected by `docs/project-map.md`.
3. Separate code facts, document facts, runtime evidence, inference, and unknowns.
4. Challenge trading benefit before changing money behavior.
5. Prefer warning/scoring/review-first changes before execution blocks or
   automatic promotion.
6. Verify with the smallest relevant tests, contracts, data checks, and rendered
   UI checks.
7. Update decision history when the why changes; update daily history for
   meaningful feature, strategy, operations, or governance changes.
8. Keep `agent_state.json` compact and do not copy raw logs into durable docs.
