# KIWOM AI Context

## December 10 — service stopped by the user

The user stopped KSTOCK because server cost exceeded its revenue. Both trading
engines are STOPPED (2 broker holdings remain unmanaged, 0 pending orders), all
five N95 KSTOCK containers are stopped, and the boot unit and browser timer are
disabled. Images, data, ledgers and settings are retained; USED PICK on the same
host was not changed. The shutdown notice is on main (`ea56475d3`) but was not
deployed: another user-requested chat removed the kstockclock.com Pages domains
and turned off domain auto-renewal. Unmerged local
work is preserved on `codex/backup-20261210/*` branches, not on main. See
December 10 history for the restart path and the unverified old Lightsail cost.

## December 2 — N95 owns KSTOCK; unattended reboot verified

At 14:01:21 KST, the sole KSTOCK owner moved to NUCBOX_G3S (N95), running
Linux Docker in Windows KstockUbuntu at `/home/ubuntu/Kstock`. AWS KSTOCK is
stopped and persistently fenced with recovery data retained. This migration did
not stop or reconfigure other AWS projects. Runtime/images stay on
59f23d22471fd1f9ec0ac0d72be9a08b24f4c6fe,
with the original four-file Compose chain and unchanged strategies/weights.
The fresh N95 account matched three holdings, zero pending orders and journal 496;
the real engine completed an OK cycle and transfer-owned pauses were cleared,
restoring the original unpaused/non-sell-only policy. No test order was sent.

WSL idle shutdown exposed a failed native task-retry setting. The same existing
Windows keepalive task now runs the protected, tracked PowerShell wrapper;
actual distro termination recovered automatically in 8 seconds. A full Windows
reboot at 14:05:42.5 restored WSL, Docker, all four healthy exact-image services
and fresh scheduler/real-engine cycles without interactive login or manual
start; independent readback passed at 14:07:55. Publisher preflight passed
source/IP, Git read and Cloudflare project access at 14:03, submitting no
publication. The 14:10:13 runtime audit passed with zero critical failures and
zero warnings, both readiness flags true and short-term/long-term RUNNING.
Tomorrow's scheduled work and a new N95 public deployment remain
unobserved. N95 power/internet must stay on; the controller and chat are not
runtime dependencies. Current paths, maintenance stop order and host authority
are in [the operations contract](docs/process/aws-operations-strategy.md#current-production-host);
evidence and the completed audit are in `docs/daily_history/2026-12-02.md`.

## November24–25 — publisher holds fixed; evening research moved

Root cause chain: the shared `kstock.slice` (5GiB, no swap) OOM-killed the
publisher's Pages upload at 20:36 on 11/09 and 11/23, while the trading
scheduler's 20:30 preclose-outcome review allocated. The killed upload left (1)
the publisher's sticky `OOMKilled` flag, which blocked public source handoff so
the 11/24 morning run republished the old UI, and (2) `public_deploy_verification`,
which made the publisher skip every later post-close (11/24 16:20 skipped; same
as 11/09–11/11). Fixes on main: handoff ignores the publisher's own OOM flag and
health (re-proven by `up --wait`) but keeps private OOM/identity checks
(`57e4fbccc`, `86aa207af`); a later successful upload from the other event
releases the verification hold without re-uploading the old bundle (`86aa207af`).
Publisher installed `f24ce358` (main `b9a92aae7`) 11/24 23:50; it started the
missed post-close 23:51. With user approval, research-only trading jobs moved via
`linux_autotrade.env` to 21:40/21:50/22:00 (scheduler recreated 11/25 00:10,
same image; rollback file `linux_autotrade.env.pre-evening-shift-20261125`).
UI on Pages `049ddd8c5`: no-trade quotes show reference price + last trade
date; chart state is seven grouped rows without the auxiliary signal; detached
panels fit content unless the user resized them. Trading services stay
`28a950aef4`. Open checks and evidence: `docs/daily_history/2026-11-25.md`,
`docs/process/aws-operations-strategy.md` (evening schedule section).

## November18 — direction-correct illustration deployed

The user reported a rising leader linked to a falling follower in the synthetic
example and authorized review/remake/deployment. Code now centers older follower
history independently of recent state tails and draws follow arrows only across
at least two consecutive same-direction observed steps. Matched segments are
emphasized; unsupported/nonpositive-R examples use a neutral lag ruler. Exact
lag-aligned daily Pearson R, current-ending calendar and actual data remain.
Five existing tests, native development QA and the final sealed desktop/mobile
browser harness passed. Reviewed main4f44aa15f is deployed as Pages3bc483a3;
www/apex/Pages independently match its source, assets and latest production data
fabd817d. Scheduled pipeline202381 completed normally before this release; its
new data was preserved. Public source PLAN/APPLY completed once with effective
7d5faee0e/imagee047f368. Independent installed-source checks passed for Git blobs,
image-owned authority, scheduled readiness, public-browser and preserved private
services/shared28a checkout. Production desktop QA confirms matching arrows,
zero-R neutral lag, unchanged actual R/paths and empty warning/error log. The
production browser viewport override had no effect; mobile evidence comes from
the sealed390px harness and prior native development QA, not that failed override.
Current task evidence/status is under
`C:/DeVelop/Kstock/.local-data/ui-releases/2026-11-18/lead-lag-direction-review`.

## November17 — local folders consolidated; unique evidence preserved

Local raw evidence now lives in `C:/DeVelop/Kstock/.local-data`, excluded from
Git and Docker builds by code commit `db6eb9c92`. The old `C:/DeVelop/KIWOM_Data`
path is one hidden compatibility junction to the same files, preserving existing
commands and evidence links. Keep tracked `data/` source code separate.
The external `Kstock-wt` checkout was recycled with its branch retained; three
clean internal worktrees were removed with all source refs retained. Five fully
SHA-256-matched duplicate data payloads (3,459,989,098 bytes) and 3,031 source-backed
bytecode files were recycled. Canonical payloads and parent receipts remain;
five local junctions preserve the duplicate paths. Unique source, accepted
concepts, trading/market/recovery evidence and pending UI work are preserved.
A preview lock caused a partial move; it was completed after closing only that
HTTP preview, then the same port4276 preview was restored. Both4275/anomaly and
4276 return200. Protected release-file identity and sample hashes match through
old and new roots. See November17 history for receipts. Cleanup introduced no
runtime deployment or new test/timer. On November18 the R release owner completed
its jobs and released main after final record faada58ac. Cleanup code db6eb9c92
and docs bd579f7af are included in remote main through merge b92dc08fb, preserving
the completed source/UI changes. The temporary cleanup heartbeat was deleted;
see November18 history for Git completion.

## November17 — paired comparison dialog deployed and verified

Approved popup replaces the conditional stock-cell disclosure with a dedicated
comparison action column on every row. Single-line title carries leader→follower,
lag and published R. The upper deterministic illustration preserves aligned R
and uses forward curved arrows; the lower chart loads two verified public price
histories on demand and shows raw daily returns on the same real date calendar.
Raw curves are labelled daily returns, not the industry-adjusted inputs of R.
Missing R does not hide the button or the actual chart. Leader rows offer their
available followers; missing pairs remain explicit. Score, pair choice, dates,
public data bytes and trading behavior are unchanged. Unpaired rows retain their
actual unknown/insufficient-sample status. Mobile arrow labels are separated from
axis labels. Two focused actual-series tests and the existing illustration test
pass; public typecheck/release build and sealed ui-fast browser smoke pass.

Final UI commit aa6c27d43 is on remote main and Pages49e7fda6. Dataedb9a2ec is
byte-identical to the preceding production bundle; assetsb21d45c6. Primary verified
www/apex/immutablePages identities, scanner bytes, live desktop/mobile popup,
Samsung's missing-R actual history and the unconfirmed036460 empty-pair state.
Twenty buttons share one position/86px width, within0.5px of row centers.

Public-only source APPLY completed: effectiveceb9bc560fe084fc8f12c1454e8d916619e95403,
image35478e031d882ae60b4433a624f6276ace3b4bd31391bab56ba572d3f9a4b548.
Parent verified six running-image UI sources against aa6c27d43, matching
public-browser image, all four services healthy, installed_source_verified,
private three process/image/configuration/protected files and shared28a checkout
preserved, read-only/startup switches unchanged, and no recovery marker.
No collection or private activation was forced. Existing scheduling remains.
Temporary heartbeat r is disabled. Earlier inline/b439/AE notes are historical.

Final evidence: `C:/DeVelop/KIWOM_Data/ui-releases/2026-11-17/lead-lag-comparison-popup/final`:
`release-result.json`, `source-operation/aa6c27d43/apply/receipt.json`,
`primary-production-verification.json`, `primary-source-verification.json`,
`production-dialog.jpg`, `production-mobile.jpg`. No new workflow step, service
or permanent timer; added two public-source allowlist paths, five local input/
identity validations and two focused tests, removed zero.

## November17 — final R UI and scheduled publisher recovery verified

Final code2f3370be4 is on remote main. Public source APPLY for approved main
ff8a4d216 succeeded: effective publisher b56edfb825a2d573860e2d49ec8b90b95d5376e9,
image236e8964; installed_source_verified, four healthy services and matching
public-browser image. Private three process/image/configuration/protected files
and shared28a checkout were independently verified preserved by this public
handoff. Actual image probes confirmed RS/scan R fields, export bridge and the
unchanged9ae040eb calculation seal. No collection or private activation was run.

Pages20719ff2 is deployed fromff8a4d216 with dataedb9a2ec and assetsc07c1da5.
Primary fetched www/apex/Pages markers and scanner bytes and verified the live
Rcolumn and both controls/curves in the browser. Fresh November17 scanner and
November16 prices remain. All159 cohorts were assessed:150 reproduced exactly,
1616/1616 original rows matched,1156 R observations now publish; unavailable
cohorts/leader-self/no-evidence rows remain null. Example217820 retains score86.28,
leader071280,lag4,R0.201482. Earlier Pages-only/28-observation limitations below
are historical and superseded. No unverified claim that the next scheduled run
already occurred: installed producer/bridge/image identity and current publication
are verified. Normal existing schedule remains. No new service/timer/gate/test.

Receipts/capture: `C:/DeVelop/KIWOM_Data/ui-releases/2026-11-17/lead-lag-r-recovery`.
Prior955/7fc attempts stopped before image build/upload when parallel engine
recovery documentation advanced main. Reviewed doc-only updates were retained;
the same static build was resealed and uploaded once, without a frontend rebuild.
Temporary recovery heartbeat is disabled after these independent checks.

## November 17 — scheduled publisher overwrote the R UI; recovery in progress

At07:32 the old installed public publisher103b4f276 rebuilt the site with fresh
November17 data and old frontend assets, overwriting the verified manual Pages
releasefe42d2f9. User observed the regression and explicitly requested final main
publication and stable operation. The prior Pages-only success is superseded as
current operational state. Preserve new prices/scores/pairs; do not restore old
November16 R values. Existing public-only source promotion now has four healthy
services after the separately authorized scheduler recovery. This chat is the
single public-source/Pages owner in coordination with 점수변경.

The source allowlist now carries only the ten reviewed optional R observation
paths into the publisher image (private three service images remain unchanged).
The exporter bridges verified raw-public-snapshot R into same-pair/time/industry
API rows so an older public API reader cannot erase it. Canonical scoring source
identity remains9ae040eb in baseline28a and main. No scores/weights/order behavior
changes. Recovery evidence and existing job identities live under
`C:/DeVelop/KIWOM_Data/ui-releases/2026-11-17/lead-lag-r-recovery`.

## November 17 — selected-pair R and optional lag example

The public `/rs` table places R beside the trading-day lag. `자세히 보기` then
`예시 이미지 보기` reveals one representative graph with both actual pair names,
a visible lag span, daily-movement/date axes and no repeated helper paragraphs.
The deterministic synthetic series has the selected lag-aligned Pearson R;
it is not a price-history reconstruction. Missing R stays unavailable, never
inferred from relation scores. Optional `lead_lag_correlation` carries the exact
winning follower pair observation through model/snapshot/public readers;
leader/self rows have no R. Scores, role selection and trading behavior retain
their existing semantics. This chat owns the public release after coordination
with `점수변경`; private scheduler/source admission remains separate.

Public static release `fe42d2f9` is now deployed from `e0f6716f8`; full data
validation, sealed desktop/mobile smoke and primary production UI inspection
passed. www/apex/Pages markers agree (data `fe8eb246`, assets `c07c1da5`).
Current R coverage is28 verified followers in one31-member industry; all31
original scores/roles/lags reproduce. Other cohorts remain unavailable. Original
scanner November16/price November13 timestamps remain. The optional observation
source is committed, but AWS publisher/API images were not promoted by the R
release. Do not claim future scheduled R persistence
until that separate source integration is actually installed and verified.

## November 17 — storage exhaustion recovered and bounded cleanup installed

The shared host's full disk stopped both schedulers and the last public export.
Old untagged/unreferenced Docker images and aged unused build cache were removed;
over52GiB is free. The reviewed bounded cleanup is installed in the existing
host browser-reconciler tick; no new timer was added. Tags, container/recovery
references, data and USED PICK remain protected. See `docs/process/aws-operations-strategy.md`.
After the user's separate recovery instruction, both original schedulers were
started without source/config changes. At02:17 KST all four primary services
were running/healthy, both scheduler heartbeats were fresh, the private engine
was PAUSED/outside its normal start window and USED PICK was healthy. This
supersedes earlier stopped-scheduler snapshots; it is not an AWS source promotion
or proof of future morning publication. Image-internal new capacity admission
and persistent R still need their corresponding source activation. Recovery
receipts and rollback locations are in `docs/daily_history/2026-11-17.md`.

## November 15 — final product ads and landscape chart fix deployed

The accepted ads rotate only Train Gallery, 우리여정, USED PICK and Jira Obsidian;
K Stock self-ad and review/discarded products stay excluded. Train Gallery and
우리여정 always use Play, USED PICK alternates Play/web on each same-slot return
with stable paused links, and Jira uses Marketplace. Woori uses approved diary/map
UI with Photon/OpenStreetMap credit; Jira labels its code-based issue-link scene
as an example. Rejected generated signature artwork is removed. The user selected
Sol after Claude authentication was unavailable; do not report Claude execution.

Phone/tablet detail ads remain320x50 in a separate59px row across orientation,
above overflowing chart paint. Short landscape/coarse-pointer chart layouts now
scroll internally to the date axis and close; chart min-height, calculations and
SVG gestures remain. Desktop formats, ad rotation and destinations remain.
Actual Edge844x390/932x430 preview and production checks passed with no page errors;
the existing sealed ui-fast build/browser checks passed. Full catalog/feature QA
was not repeated for this CSS-only follow-up, and no new tests or monitors exist.

UI99156 deployed approved mainca19beb9b73b1561f92efccd3c841c6d73c31ba5 to
Pagesdf800247 with unchanged datafe8061e2. Public source APPLY12391 exited0;
installed projection103b4f2764d63ffb97fddc933a24e801c2fae98c and public browser
use the same verified image. Primary independently confirmed installed_source_verified,
four healthy Compose services, shared28a/private3/protected configuration preservation,
no recovery-required markers and unchanged www/apex/Pages release identities.
UI/source jobs are consumed; do not replay them for this documentation-only advance.
Historical rejected/failed runs and bounded retired-image recovery remain in the
[November14/15 history](docs/daily_history/2026-11-14.md), with exact receipts,
captures and rollback. No task monitor remains active.

## November 14 — event focus and checkbox alignment

The user reports rebound-zero validation and019770's120-day MA-change display
now agree; their general24/pattern21 review remains partial, with no confirmed
overall total, complete mobile coverage or recovered missing screenshots.
Production reproduction on192390 with three actual scanner-generated20-session
event criteria confirmed that focusing one drawing left all three boxes checked.
Fix87460d301 derives checkboxes and deltas from actual overlay visibility; manual
checkbox/legend changes retain the focused drawing state instead of reviving
hidden drawings. The ordinary previous-display button still restores the prior
selection. No new persisted state, gate or automated test was added. TypeScript
passed. Actual preview and production PC1440/mobile390 verified one drawing/one
checked row, previous display restoration and direct checkbox changes; preview
also verified legend changes without reviving hidden drawings. UI45218 exited0
and deployed reviewed main65610d898 to Pages247a67ca with unchanged datafe8061e2
and assets9a0f1473; www/apex/Pages agree. Source PLAN72815 and APPLY63435 exited0;
publisherf25a98ef8193 is the public projection of65610d898, retaining the two
private handoff scripts at28a950aef. Primary independently verified private3
process/image/configuration and shared28a preservation, four healthy Compose
services and matching/running public browser. UI/source jobs are consumed; do
not repeat them for the final docs commit. PNG captures after settled AX
observation are final proof; intermediate JPG frames are not used. See today's
history and event-focus evidence for receipts, screenshots and rollback.

## November 13 — compact, resizable watchlist workspace

WatchlistPage removes its visible title/header and new-stock add form. New items
come from scanner stars; list removal and undo preserve the existing v1 data.
The list starts collapsed, with its search inside the expanded sidebar. A desktop
divider supports pointer capture and Arrow/Home/End resizing; width and selection
stay in this window's React state, with no new persisted preference. Mobile stock
selection closes the list. PageMeta keeps `관심종목 | K Stock` as the window title.
Collapsed lists do not subscribe to quote queries. Local PC1440/mobile390,
actual drag, keyboard bounds, stock switching, undo and window reuse passed;
TypeScript and 11 existing storage/window checks passed. The22:00 one-time
attempt was deferred and its reservation removed; full evidence remains in the
November13 history. Another owner subsequently published this UI on832adfd56;
it remains included in the November14 release65610d898 above. The old17b bundle
and removed22:00 reservation must not be repeated. See the November13/14
histories and watchlist-workspace evidence for the earlier deferral and recovery.

## November 13 — score grouping and duplicate-control removal

Directly selected scores share one expanded `점수` group in Search Settings.
Other repeated manual filter types also share a heading; named combinations
keep their separate collapsed groups. Individual edit/remove and type-group
removal reuse the existing source-preserving handlers. Duplicate buttons and
their unused handlers/styles are removed. Query/storage/scoring are unchanged.
TypeScript and the existing17 focused checks passed. Production PC1440/mobile390
show one score heading, five criteria and no duplicate actions. UI0d0b16c26617
is live on Pagesa1482197 with unchanged data. Publisher408024e00a0f is the
public projection of approved main526274aa5577; the three changed private
evaluator/scheduler paths retain their17b baseline blobs or absence. All private
services and protected configuration retain17b. UI1175 and source84466 exited0
and are consumed; do not repeat them for this documentation-only advance.
Earlier attempts stopped on concurrent main changes; today's history preserves
their failure/rollback evidence and the final receipts/screenshots.

## November 13 — selected-combination grouping refinement

Search Settings now renders each chosen default/custom combination as a collapsed
name in the left panel; expanding it exposes its actual criteria for editing or
removal. Group removal releases only its own rule/flag sources, keeping criteria
still required by another combination or a manual choice. Individual removal
marks the group modified, and an empty/deleted group loses its selected identity.
The catalog exposes custom rename/delete actions with undo. Combination, item
and industry search share one toolbar input. Browser v1 storage, query matching
and stock-detail evidence are preserved. Focused17 checks and production
PC1440/mobile390 interactions passed. Approved main046668ff781f is live on
Pages00ecd80e with the existing production data preserved. Publisher4558e91888b1
is installed/healthy; the three private services keep17b9943fd and their
process/image/configuration identities. UI78869 and source apply36146 exited0
and are consumed. Do not repeat them for this documentation-only advance.
See today's history for receipts, screenshots and rollback.

## November 13 — saved combinations and separate watchlist deployed

The current UI change moves watchlists to `/watchlist`, opened from navigation
in a separate window. It reuses v1 browser storage and the existing stock detail
view; opening or editing the watchlist does not change the scanner query.
Search Settings has one default/custom saved-combination catalog and a
collapsible leftmost selected-filter panel. Named combinations group outer
scanner chips; individual criteria remain in detail evidence, and edited
criteria show a modified label. Legacy saved watch queries remain readable.
MA-change headings now use the same published observation as the list, and
zero rebound has a field-specific error. Parsing, scoring and trading behavior
are unchanged. Focused58 checks, PC1440/mobile390 interactions and the actual
019770 list/heading/observation at−9.4432% passed. Shared preset/manual rule
owners survive removing a saved combination. Approved main4b4518518a3b is live
on Pagesae50998f with the November13 production data preserved. Publisher
a5ccc7f8c9dd is installed/healthy; all three private services keep17b9943fd
and their original process/image/configuration identities. The earlier account
readiness health warning recovered before activation and remains recorded as
an observation, not a UI repair. UI78242 and source apply96395 both exited0
and are consumed. Do not repeat them for this docs-only advance. See today's
history for markers, screenshots, source receipts and rollback.

## November 13 — page-specific Bongbong poses deployed

Support, about, changelog, privacy, terms and disclaimer titles now show their
prepared Bongbong poses. All six routes were checked in production at PC1440
and mobile390, including decoded images, title spacing and the new changelog
disclosure. Existing contact/footer/404 poses and policy text are preserved.
Approved main78d4399d4d3a is live on Pages8aea8bdb with unchanged production data.
Public publisher88b2af1baa65 is installed/healthy; the three private services
remain17b9943fd with unchanged identities and configuration. UI52472 and source
apply66604 exited0 and are consumed; do not repeat them for this documentation
advance. See [November13 receipts, screenshots and rollback](docs/daily_history/2026-11-13.md).

## November 12 — original PNG mascot correction deployed

The compact promotion now uses the original Moa PNG face and texture, with
only its paw/dumbbell animated offline in Remotion. KSTOCK and USED PICK serve
the same finished MP4/PNG; no Remotion runtime was added to either website.
Desktop height140 and the small mobile still are preserved. Production PC/mobile
checks and matching media hashes passed on both sites; changelogs are updated.
KSTOCK Pages9183879f serves approved main ba70e9c81b52 with unchanged data.
Public publisher4fe3ef4982e3 is installed/healthy, and its installed-source check
passed. The three private services remain17b9943fd with unchanged IDs/images.
UI session38831 and source apply42357 both exited0 and are consumed. Do not
repeat either command for this documentation-only advance. Source, receipts,
evidence paths and rollback are in [November12 history](docs/daily_history/2026-11-12.md).

## November 12 — saved lists, industry comparison and Moa motion released

The saved-filter and watchlist tabs now show searchable stored entries at the
top. Browser storage and filter draft/apply behavior are preserved. Industry and
stock detail share the same three-series return projection using unrounded
observations; explicit stock URLs retain the requested company. Moa dumbbell
motion is verified on KSTOCK and USED PICK. KSTOCK Pages6569696f serves approved
source fac049b15d44 with unchanged production data; public publisher50666952e4
is installed and healthy. The three private services remain17b9943fd unchanged.
Both one-shot invocations are consumed; do not rerun publication from a docs-only
advance. See [November12 receipts, screenshots and rollback](docs/daily_history/2026-11-12.md).

## November 6 — industry graph preferences and publisher release completed

The later user request keeps graph series and absolute/relative mode across
company/industry changes and reloads. One optional browser-local preference
replaces separate company/averages banks; explicit sort URLs still take priority.
The focused 15 tests, typecheck, canonical preview and desktop/mobile behavior
passed. The graph fix is live on Pages `e38296e8`, code `768fac0e5`, with unchanged
production data; the primary verified Pages/www/apex and real desktop/mobile
persistence. The original 07:54 KST morning job ended 09:42 at public_web_build,
before upload: its projection retained an old PublicInfoHint incompatible with
DetailHelp. The exact helper is now included, and the actual projected image's
TypeScript check passed before activation. The single apply PID `1314529`
completed with exit0; public source `2ef0ae4a1` was promoted at10:37 KST.
The primary independently verified all four healthy services, unchanged private
source/settings/processes, and no recovery marker. The original morning failure
is preserved; this did not rerun collection or publish new morning data.
See [today's receipts and rollback](docs/daily_history/2026-11-06.md).
Both deployment invocations are consumed; subsequent documentation-only commits
do not require replaying the release.

## November 6 — resumed industry and detail UI publication completed

The November 5 public UI work is now deployed together: approved main
`c04fcf9a9`, public publisher projection `ccadb10c2`, and Pages `144f3e41`.
The prior post-close job completed at 00:43 KST. The public-only publisher
handoff completed at 01:20, and the same sealed UI build was published at 02:03
after recovering a stalled npm/Wrangler preflight. Production data was preserved.
The primary verified Pages/www/apex identities, live desktop/mobile behavior,
and all four healthy AWS services. Private runtime source and protected settings
were preserved; this is a public UI/source release, not a private trading rollout.
See [November 6 history](docs/daily_history/2026-11-06.md) for receipts, rollback,
the original failed preflight, and the separate stock-query selection observation.

## November 5 — unified detail UI and shared publication harness

The unified detail UI is live, and the public-only publisher handoff completed.
The November 5 morning collection was published at 12:24 KST through the existing
cache-only lane; live charts now end November 4, while supply data retains its
separate November 3 basis. The November 5 session was still intraday at verification.
Codex and Claude use the same existing site/publication harness and receipt;
`CLAUDE.md` imports `AGENTS.md` rather than maintaining another policy.
The recurring morning publication failure was a touch-only `tap()` in a
touchless feature test, confirmed in the retained server stack. Installed checks
use normal clicks and separate bounded publication smoke from full feature QA.
Data integrity, private-field boundaries and sealed artifact identity remain
required. UI builds consume verified data directly without renaming the source
directory. Private trading services and their approved profile are unchanged.
The follow-up publisher now verifies cached-source receipts once and checks
sealed copies without recomputing chart geometry; full source-quality validation
remains. The installed verifier passed against the existing production source.
See [the November 5 history](docs/daily_history/2026-11-05.md) for actual UI,
publisher and latest-data deployment receipts; do not infer data freshness from
successful code deployment or rerun an already consumed release.

## October 31 — repaired source released and independently verified

After the failed bf8939bfbf attempt, sealed recovery reconciled the date-only
rollback and preserved its original evidence. The new full handoff70470 exited0
at02:01 KST with `source_handoff=ok`, source23ecc43ab7. All four services are healthy.
Primary postflight applied the current sealed profile (weights45/10/30/15),
verified expected/active/consumer parity, regenerated the v4 long-term plan and
confirmed1,973 new long-term facts with original price provenance. Orders841,
holdings5 and pending0 are unchanged; no trial orders were sent. Deployment fences
are cleared by the successful harness. Normal new BUY/fill linkage remains
unobserved; historical unknown facts remain unknown. Read
[today's recovery and release record](docs/daily_history/2026-10-31.md) for exact
receipts, limits and rollback. Never rerun either consumed prepared invocation.

## October 30 late evening — six-defect repair under release verification

User authorized fixes, validation, harness/wiki/operator docs and actual AWS
release. The active worktree is `.worktrees/lt-runup-loss`. Local entry-evidence
validation passed798tests/146subtests (5environment skips); final holding sync
passed76tests/14subtests separately. Original long-term price provenance and
PIT15tests and33wiki routes passed. Approved quantity/risk numbers are retained.
Historical incomplete fills/chronology remain unknown; do not infer profitability
from partial totals. Read [the follow-up audit](docs/strategy_reviews/2026-10-30-entry-evidence-release-verification.md)
and today’s history for actual release versus local-validation status. Another
server memory-budget change is being coordinated by source/receipt inspection;
never overwrite its newer source or run a duplicate handoff.

## October 30 evening — release verification found gaps

The e7cf464896 implementation is already deployed; do not repeat that release.
Independent review reran742tests/128subtests (5environment skips) and33wiki routes,
but reproduced BUY fill/holding reconciliation, waitlist soft-risk sizing and
incomplete-fill statistics gaps. The real evening outcome job completed, yet all
1,981 mature long-term samples lack price-basis evidence. Completion is withheld;
see [the bounded audit](docs/strategy_reviews/2026-10-30-entry-evidence-release-verification.md)
for exact paths, reproductions and operational limits. No trading code or runtime
was changed by this review. New BUY/fill evidence remains unobserved.

## October 30 — approved entry evidence and risk implementation

Solo implementation in `codex/longterm-runup-loss-guard`; no delegated agents.
The October29 agreement includes legacy quantity reductions and long-term
completed-session runup holds, daily selected-waitlist review and conditional
exit/loss confirmation. Exact policy belongs in the
[strategy catalog](docs/strategy_memory/strategy-catalog.md#approved-entry-quantity-and-long-term-risk-policy).
Immutable private BUY facts and actual average-cost analysis are defined in
[the record contract](docs/strategy_memory/entry-evidence-and-performance.md).

The corrected [October29 review](docs/strategy_reviews/2026-10-29-strategy-performance-and-score-alignment-review.md)
withdraws “77 fully closed trades” and unsupported causal claims. Historical
entry states remain unknown where original evidence is absent. A ledger residual
remains unresolved. Preserve old/new evidence and never restore trading ledgers
to an old backup during rollback.

Code2b6a019bad/docs e7cf464896 reached main and the normal full AWS handoff
completed on e7cf464896 at00:44KST. Four exact-source services are healthy.
Independent readback repaired stale consumer/session bindings through the existing
API and normal cycle: expected/active/consumer/seal59a86a08 match, policy ready.
Normal close produced the verified v4 planltp_72060f1bc8c86fb073273f6a on current
source/profile and completed October29 data; SELL3/HOLD_NO_ADD2 are intentions.
Actual private DB has2077facts/2031candidate samples across all three owners,
14119events and a verified online backup;12036future horizons remain pending.
No trial order was sent and normal new entry/fill/SELL confirmation remains open.
Use [October30 history](docs/daily_history/2026-10-30.md) for receipts, maintenance
warnings and preserved account/holdings/pending evidence. Later documentation-only
receipts may advance main without restarting or redeploying the e7 runtime.

## October27 — ADX reading refinement and direct-reference workflow

ADX/DMI and split charts are live through b0c938c. The user then approved
simultaneous ADX/+DI/−DI readings, precise DI/ADX period names and collapsed
calculation help; desktop/mobile site checks passed. See the October26 history
for its release receipt.

For new chart interactions, apply the evolution skill's actual TradingView use
and restoration procedure, review relevant official video when available, and
carry actions/results/captures plus viewed URL/time range into the existing
feature-agent explain brief. Video/menu presence is not an applied-feature test.
Reuse recent valid evidence for small refinements; preserve research-only scope.

## October26 — strategy instances deployed and trading review completed

User clarified: prepare for future additional short-term strategies; do not add
or activate trials now. Current two IDs/flags stay intact. Registry-driven
consumers separate owner identity and family, sharing account limits and one
chart producer. Long-term remains singleton. See today’s strategy review/history
for supported filters, recovery and evidence. Actual full deploymentb0c938c
completed native98933 exit0/source_handoff=ok. Public440a6977 has October26 data
f07219fa/assets4b8af881, including approved ADX/DMI and split charts;
primary www/apex markers match. All four services are
exact b0/healthy; existing2registry rows,10positions with full qty/owners,
834orders/85LTledger are preserved, pending0 and all deployment fences released.
Chart live producer is ready/current source/current session. Previous8030/3dbe
failed on implicit5s browser waits and rolled back; the common expect/page
budget fix passed retained and actual full sealed browser checks. Consumed
receipts remain historical and must not be rerun.
Independent postdeploy verification caught old expected/active/consumer profile
state left by rollback. One existing premarket/weights apply using the validated
b0 seal, followed by its normal cycle boundary, made all three match c89d18e9
with policy ready/consumers_current=true and no orders. Normal active LT close
refresh46027 completed21:48:26: planltp_689035f5b10d96ae87fb3734/current b0 and
October26/c89d profile, allocation ready, SELL159of052300/SELL99of093380/HOLD5.
These are next-session intentions, not fills. Primary21:49 verified unchanged
holdings/orders/ledger, flags and profile parity. No test order or new strategy.
User requires automatic data refresh; do not start extra collection. Temporary
30-minute automationkstock was deleted after completion; other schedules stay.

Substantive October26 forensics: LT238200 entry2,615→exit2,340 on9shares gives
gross−2,475 before fees/tax; the governing October23 non-rebalance plan correctly
required SELL9. Other7 were watch-only. ST14:33full scan had72setups→20score→4RR,
none immediately ready. Fresh14:42preclose had47/47quotes and5pullbacks, all below
score55/RR1.5; account drawdown−428,117 versus−300,000 and cycle BUY cap0 also
blocked, with0attempts. Freshness expiry was later, not the cause of that zero.
Upstream drawdown includes LT; final execution excludes explicit LT. Preserve
policy while recording the scope ambiguity. 143240 stop15,322 versus daily
low/close15,200 with8shares unliquidated is an unresolved protective-SELL concern:
the eligible live-quote crossing time is not retained. Do not call all trading
normal, but do not infer a skipped cycle from600-second log samples. Source data,
entry/exit comparison and missing evidence are in today’s detailed review.

## October26 — timeframe search navigation released

At this earlier release, public product was3b6a32cf85, Pagesf0f06672, data195b1aa3;
the completed b0 full release above supersedes that deployment identity.
Chart and filter use one compact timeframe selector; weekly/monthly patterns use
diagrams. Pattern results group by the searched timeframe, using tabs only for
multiple groups. Activating a pattern restores its own timeframe; numeric daily
indicator evidence opens its matching daily date. Empty search menus, global
show/hide and the separate RSI shortcut are removed. Full sealed harness and
primary production PC/mobile navigation, patch images and www/apex markers pass.
Public publisher546a3be/main retains this UI on scheduled releases; private
processes/config are unchanged. See October26 daily history and delivery skill.

## October26 — chart range measurement released

User approved the completed preview. Measurement is live at producta350cff975,
Pagesbba9ffde, preserving production data195b1aa3. Existing full sealed harness
and primary www/apex checks,8measurement cases and PC/mobile patch notes passed.
Installed public publisher27869ce/main retains the feature on future scheduled
releases; private processes/config remain unchanged. See October26 daily history.
At that earlier point only measurement was complete. ADX/DMI and split charts
have since shipped in the b0 full release above. Do not re-recommend released
features as missing; the other owner's later ADX refinements remain separate.

## October25 — research memory and separate Git commits

Daily TradingView research is recommendation-only. Its committed skill, candidate
ledger and dated observations are routed from `docs/project-map.md`. Do not repeat
completed RSI/MACD/BBW, daily/weekly/monthly chart or weekly/monthly pattern search
as missing features. Public release16b814 was verified October25; raw evidence is
external, and today's research does not constitute a new deployment.
The user authorizes reviewed task-scoped code and documents to be pushed in separate
commits without routine confirmation, including useful partial notes. Preserve
other work and sealed release targets; see the existing Git workflow in
`docs/process/operating-system.md`.

## ATR setup calibration — October22, deployed and consumed at12:58

User explicitly requested ATR correction and deployment. Legacy setup recognition
now uses standard Wilder ATR% ceilings: pullback<=6.0, breakout<=5.6, replacing
the inherited close-movement3.0/2.8 values. This conservative2x candidate was
checked against551,593paired daily observations with a2026holdout, not optimized
for returns or a desired BUY count. Rebound's ATR>=4brake, sizing, stops, score55,
RR1.5, chart and LT gates remain unchanged. Broadly converting the rebound brake
to8was rejected after a real gap-loss counterexample. Frozen324plans reproduce
the old plans before comparison;30change, static-ready0→0.82tests/54subtests pass.
The48symbol/2496signal cost-aware sensitivity has too few trades to establish
edge; see the existing October22 entry review for limits and rollback.

Full907db0e2e9948da91c59cc2694ed0d0483482ffd completed12:37:39 exit0; primary
verified four exact-source healthy services, installed ATR bytes, no BUY brakes,
real cycles/live48/required14, pending/open0 and12holdings/832orders preserved.
Fresh GPT2613d9c7/current active-consumer19c6a055 match. LT refresh ran once
12:39:53–12:40:47 exit0: v3planltp_02ad1745029d141ddb832f0c/source907/Oct21,
HOLD_NO_ADD8; current profile/action IDs and84ledger/sell episodes preserved.
Actual ordinary scan refresh12:55:33–12:56:31 completed58.406s/120symbols,
zero provider failures; candidate plans rebuilt12:56:36 under907. Primary12:58
capture independently verifies S&K폴리텍 nowbreakout/ATR5.05/RR1.03 rather than
the old rebound/ATR brake. It still waits for RR>=1.5. NICE평가정보 nowbreakout,
RR0.88/score54.54; CS홀딩스 unchangedRR0.12. Nine observed supported setups exceed
the retired ATR ceiling; actionable0 remains condition-driven. Realcycle100032,
48/48live and14/14required quotes, no cycle/sync/profile errors, pending/open0.
Both ST instances enabled, chart worker907ready/Oct21 and normal opening window
closed. LT remains active/current plan; holdings,832orders,84ledger/episodes
preserved. Public morning receipt, both live data/assets and UI are preserved.
No forced refresh, engine stop, duplicate full collection/publication, order or
alarm. The transient scheduler exit was the existing guarded-monitor stop/start,
exit0/noOOM. Source/profile labels alone were insufficient until the normal
scan rebuilt serialized plans; retain fences on rollback until restored-policy
plans are verified. Evidence E/primary-oct22-atr-trading-normalization.json.

## Trading normalization verified — October22 11:00 KST

Full deployment e5210aa95993e7e81f08dfd8fa4f8eda3d2f58b6 completed10:56:33
exit0. All four immutable sources and reviewed code hashes match; fourhealthy,
all BUY/deployment brakes absent. Actual real cycles99860→99864,48live quotes,
14/14required context, no cycle/sync/profile-consumer errors. Active, expected
and consumer profile1e2c9bdb match. Holdings4short-term/8Long-Term, quantities,
costs, ownership,832orders and84LT ledger entries preserved; pending/open0.
The two short-term engine IDs share account capital; Long-Term uses its own
scope, plan and schedule. Chart worker is ready on the new source; its unchanged
09:15–09:18 BUY window is closed, protective monitoring remains active.

LT refresh ran ONCE10:59:04–10:59:46 exit0. New v3plan
ltp_ea2cc0ee7f06ddf56930674a matches e521/current LT profile/Oct21 completed
prices and has8HOLD_NO_ADD (watch7/minimumholding1). READY_FOR_NEXT_SESSION is
active/live-enabled, not a stopped engine. Plan/action identities verified;
ledger and SELL episodes unchanged. Next scheduled close18:05, openOct23 09:01;
no replay/test order or fill claim. No new alarm or continuing supervisor.
Evidence: E/primary-oct22-final-trading-normalization.json.

The earlier d3 claim failed before mutation because publisher projection0789798
was absent from shared Git. Primary recovered its original Git bundle; its only
difference from already-integrated approved611548 is a non-runtime skill file.
The e521 merge preserves the entire tested runtime tree and integrates that
ancestry. Normal ancestor/source/account/rollback gates were retained.

## Short-term entry review — October22

Actual09:31funnel:324legacy candidates, score>=55 on34, RR>=1.5 on8,
intersection0. Chart has1new signal (삼립), actual09:18invalidated_quote,
later10:13price40100 below40180 and entry window closed. An omitted runtime
score and pre-risk entry-candidate input made the existing isolated-loss recovery
branch unreachable; corrected with73tests/50subtests and deployed on e521.
Frozen100real live rows remain0→0actionable. No thresholds or chart gates relaxed.
Old numeric ATR ceilings survived the standard-ATR migration;35shape candidates
fail them, but calibration/performance evidence is needed before changing them.
Details and rollback: docs/strategy_reviews/2026-10-22-shortterm-entry-funnel-review.md.
No thresholds, ATR limits, chart windows or position-size policies were relaxed.

## Chart indicator interaction — October22

Selected chart indicators use the existing top legend as visibility toggles,
including hidden entries for reactivation. The 지표 menu owns adding/settings.
Workspace RSI/MACD/BBW each show their own lower pane only while enabled.
No calculation/data/trading changes. Published00:23:40KST as42cd77cf/source
d16143d1b/assets50bbc884, preserving data68bef4be. Primary verified both live
aliases and actual desktop/mobile toggle/shared-date/resize behavior. Evidence
and the resolved local Vite folder-lock failure are in docs/daily_history/2026-10-22.md.
The old publisher's morning release overwrote those assets. Restored as848cf37f
at the e521 source with SAME morning data3ddabd19 and assets50bbc884; both aliases
and actual1440/390 toggle/pane/shared-date behavior verified. Publisher now also
uses e521, including the UI, so subsequent scheduled builds retain it. No new
collection; the07:16 successful morning receipt remains unchanged.

## Final integration verified — October21 23:31 KST

User-requested industry multi-select (OR, no duplicate stocks) and RSI right-axis
hover/click tracking without redundant date controls are on final main. Actual
Pages release cf075c8c/source5837057/data68bef4be/assets8fd00be7 remains verified
on www/apex after server promotion; its UI bytes match code target611548de3.
Full sealed desktop/mobile checks passed. Static upload took89seconds and no
collection. Historical UI/date-control descriptions below are superseded.

The public-only source handoff ran ONCE23:12:25–23:28:44 exit0. Primary read actual
remote receipt status=source_promoted, approved main611548de3ccaf79a981dd3608c5acfe11de8c72c,
effective image0789798a6c1d299666063b955e57ed3859d0ac66. The only retained non-runtime
path is .agents/skills/kstock-feature-delivery/SKILL.md. Installed scheduler bytes
match611548; no active collector/history process or active publisher event. No
private/full redeployment, new collection, static upload or LT refresh is needed.
Build delay was Python/Playwright installation and image-layer commit: legacy
builder reused steps2–7 but rebuilt step8; prior runtime image used BuildKit.
No host resource changes or builder installation were made.

Duplicate-collection fixes are DEPLOYED: adopt a valid canonical completion before
marker scheduling; a collection actually begun after19:00 fulfils late-data
reconciliation; a verified same-day close does not become a new collection merely
at240minutes. Morning/trading freshness, stage/member/anomaly integrity and date
checks remain.94 tests/65subtests passed. Original19:43 post_close completed22:53;
old publisher's22:58 redundant scan was stopped by primary at23:07 after exact
process/container validation. Ordinary owner recorded failed/rest_scan_core/exit1;
that genuine interrupted duplicate receipt is preserved, not rewritten as success.
Original scan SHA remained unchanged and original successful release evidence is
preserved separately. No manual marker, brake, position or ledger changes.

Primary passive23:29:05: fourhealthy; private3 same container/image/source70ca;
all five BUY brakes absent; actual23:29:01 real cycle has no cycle/live-sync/profile
consumer error, pending/open0. Twelve holdings preserve quantities/cost/ownership;
orders, sealed/active profile and LT state hashes unchanged. LT Oct21 plan
ltp_66e60696340e88071cdf0784 remains READY_FOR_NEXT_SESSION, active/live/order-enabled,
BUY0/SELL0/HOLD_NO_ADD8, ledger84. Installed public calculation/profile binding to
private70ca validated with decision context and Oct21 profilea8cc7abf/AI45/10/30/15;
these weights are AI-selected, never a permanent retained constraint.
Next actual scheduled preparation Oct22 08:20 and LT open09:01. Tomorrow's data,
orders and fills are not observed in advance; do not promise unconditional buys.
All five app alarms remain deleted; do not create new alarms or end solely for
pending work. Completed handoffs must not be rerun.
Evidence in E: primary-oct21-final-runtime-verification.json,
primary-oct21-installed-duplicate-fix-verification.json,
primary-oct21-installed-publisher-profile-verification.json,
primary-oct21-final-ui-preserved.json and oct21-final-main-611548d-handoff-receipt.json.
Raw private evidence stays outside Git. Older pending/failure sections below are
historical, superseded by this verified completion.

## Final main integration — October21 22:16 KST

UI owner finished actual release2b7e2f9b297393fec9d515e9d4363b92634db3b7 at22:13,
https://3649b671.kiwom-public-web.pages.dev, and live1440/390 date/industry/help
verification with no page errors. Primary directly checked www/apex against the
actual sealed receipt: dataf519 preserved, assets1fd778 updated. UI/docs commits
c544/2b7/e8ed are merged with duplicate-collection fixa845 and exact CSS allowlist
fix8e08; both owners' daily history was preserved. All20 changed paths from
private70ca are public-eligible; canonical scoring blobs and deployed UI source
are byte-identical. E/primary-oct21-final-main-ui-verification.json records this.

The isolated reviewed public handoff tools are prepared and hash/import verified
at /home/ubuntu/Kstock/tmp/oct21-final-main-tools-8e08c74/scripts/.
This includes chartIndicators.css; do not run the older installed helper or omit
that stylesheet. No new handoff has run. Integrate this record into final main
without force and bind the next source bundle to that exact final commit.

Existing AWS post_close pipeline3920067 exported successfully21:58:50 and passed
quality22:09:32 (642.257s); now public_release_receipt_write. Existing operator
supervises its terminal evidence only. After real lock release, promote only the
existing publisher through the reviewed public handoff. Private3/shared checkout
remain70ca, profile5d0693 and Oct21 LT plan stay unchanged. Then independently
verify canonical receipt adoption/no new collection and final production UI;
old70ca's still-running publication may overwrite the UI and needs comparison
after completion before deciding whether another static release is necessary.
No full private preparation, new collection, LT refresh, forced orders or alarms.
The UI owner's historical daily-alarm wording does not recreate deleted alarms.

## Publisher duplicate-collection fix — October21 21:49 KST

User requests correction of the remaining duplicate collection. Primary fixed
canonical successful-receipt adoption before marker-based scheduling and before
19:00 provider-lag reconciliation. Actual collection start after19:00 counts as
that late-data check; slow publication alone does not.93tests/58subtests passed.
Targeta8454ad843574ac7b76a0f5d869821837a7654bb is pushed to main/workbranch; only
public-allowlisted code/tests/docs differ from deployed private70ca. No private
profile, trading gates or schedules changed.

ONE existing public-only source handoff launched21:17 remotePID3933017,
localSSHPID42684/session74355 and ended21:47:01 exit1: idle wait expired on
linux_morning_pipeline.lock. Primary directly read remote exit/receipt and local
stderr: receipt stayed preflight, no source/image/service mutation. Output remote
output/operational-recovery-20261020-public/oct21-publisher-reuse-a8454ad;
E/oct21-publisher-reuse-handoff-{preflight,launch,exit}.json/stdout/stderr.
The1800second admission budget expired; it was not a collection/build timeout.
The handoff is finished: do not describe it as running. Original ordinary19:43:51
pipelinePID3920067 remains exporting (exporter3925756). Existing operator only
collects a stage-change/terminal callback for that actual job; primary decides
any next handoff after real lock release. Do not duplicate/restart/cancel it,
edit markers or create alarms. No automatic retry of the failed handoff.
Eventual success must verify publishera845 while
private3/sharedcheckout/profile remain70ca, preserved service identities and
consumer state, and canonical completed receipt reuse without another collection.
Latest primary passive21:48:53 (ordinary short cycle21:47:39): fourhealthy70ca,
same four containers, allBUYbrakesabsent, matching profile5d0693, no consumer/cycle/
live-sync error; LT19:57plan stillready. Orders/profile/LT state hashes unchanged;
12 holdings retain all fields except normal synced_at/updated_at timestamps.
Actual next events remain Oct22 08:20 preparation and09:01 LT open. Next-session
quotes/orders/fills are not yet observed. The older normalization receipt below
is historical verified baseline, not proof that this new publisher fix is deployed.
Evidence: E/primary-oct21-publisher-admission-failed-2149.json (private raw, no Git).
The final-main integration above supersedes a845 as the next standalone target;
preserve current owned edits until the active UI release's source checks complete.

## Current recovery — October21 19:59 KST

The user requests primary direct review and normalization through trading. This
includes necessary fresh Oct21 collection, diagnosed repairs, standard deployment
and final verification. Earlier approval waits/no-new-prepare instructions are
superseded; do not ask routine approval again. Primary owns diagnosis, code changes,
recovery decisions and independent verification. The existing operator only runs
reviewed commands, gathers evidence and returns completion callbacks.

All five app alarms were deleted. The automatic wait/heartbeat/turn-ending policy
was removed from superpowers-aggressive-operator, its agent prompt and global/project
operating guidance. Keep one actual job owner and its identity, use bounded waits,
and continue authorized work. Do not create alarms or end merely because work is
pending. Historical dated sections below are evidence, not current instructions.

### Current execution and next action

- Standard full execute target70ca2ec8ea1c1bb25f2025303fc7307a4673e787,
  PID87488/session3103, completed19:44:18 exit0. Actual prepared claim ok=true;
  source handoff result=ok. Do not rerun the consumed prepared receipt.
  Backup /home/ubuntu/kstock-deploy-backups/deploy-20261021T092048Z.
- Primary independently verified all four containers healthy with exact label and
  embedded source70ca; all five deployment/rollback BUY-brake files absent. Twelve
  holdings preserve membership/quantity/cost/ownership; only market marks and sync
  times changed. All832 order records and84 LT execution-ledger entries preserved.
  Evidence E/primary-oct21-current-close-postdeploy-1944.json and
  E/primary-oct21-deployment-independent-verification.json (private raw data stays E).
- New public release https://08217df1.kiwom-public-web.pages.dev completed19:39:53.
  Primary fetched deployment/www/apex release markers: source70ca, data SHA
  f519c0548c1f75eddbf9a99e46f286b831d49ac735875ca308ada0ad7e3aeea3.
  Accepted1974/rejected7 is an observed quarantine result, not a fixed count gate.
  Full stages succeeded: export1402s,quality329s,receipt373s,build160s,distverify454s,
  seal139s,smoke1158s. Public-web processing coupled to full deployment caused much
  of the delay; this is not repeated strategy learning or changed AI weights.
- Primary found same-day prior expected runtime fingerprint93aa... remained while
  actual sealed/current runtime was5d0693a8bcc2a1c6c0c5e8ab990be0f35dc2928a0f477d264888b8f627cdafcd.
  Recomputed strict runtime profile from actual candidate seala8cc7a... and verified
  source/Oct21. ONE existing POST /api/autotrade/premarket/weights with that exact
  prepared_profile_fingerprint completed19:51:32. Primary parsed the raw response:
  expected/active/consumer allmatch,applied=true,policyready,consumererrornull,
  ordersreadytrue,orderssubmitted0. No new AI choice or manual state/brake mutation.
  E/oct21-current-close-consumer-apply-1-{launch,result,exit}.json; do not repeat.
- Actual chart load_signals inside trading-api passed19:45:39: source70ca,Oct21,
  freshheartbeat,policy/manifestidentity valid,1973frames/1signal,decision_only.
  Both legacy and chart-no-symmetric-v1 registries enabled; no test order.
- ONE standard LT close refresh completed19:57:12 exit0 (SSH child118544).
  Primary actual runtime verification: planltp_66e60696340e88071cdf0784,identityv3,
  sessionOct21/source70ca, READY_FOR_NEXT_SESSION, active/live-approved/ordersready.
  Runtime/allocation/consumer profiles match5d0693. Eight HOLD_NO_ADD decisions:
  seven watch_only_state, one minimum_holding_period_not_met; BUY0/SELL0. All eight
  prices are positive/currentOct21 and sectors match shared industry_groups.json.
  SELL policy industry-state-price-weakness-v1, score-only SELLfalse, episodes0;
  20-session cadence retained with remaining20/rebalance_duefalse. Do not refresh again.
- Actual ordinary ST cycle19:57:34 ran after consumer reconciliation: no pending
  runtime profile, weight_state_eligible, no cycle/live-sync/price errors,12positions,
  pending0/open0. Both strategies remain enabled. BUY closed at15:15 and chart
  opening window closed: normal afterhours skips, not retained deployment fences.
  API new_buys_paused=false/sell_only=false; no new/manual/test order was submitted.
- Primary final evidence E/primary-oct21-trading-normalization-verification.json and
  private E/primary-oct21-normalized-runtime-1958.json confirms12 holdings material
  fields,832 historical order records and84 LT ledger entries preserved. Raw private
  payloads remain outside Git. Scheduled LT next open isOct22 09:01; existing ST
  schedule remains. Next-session live quotes/submission/fills and historical45second
  readiness success are not proven by evening verification. Do not recreate alarms.
- Publisher independently began scheduled post_close19:43:51, overwriting canonical
  last.json after full success. Primary found today's post_close and reconcile done
  markers absent; current source only checks success reuse when done marker exists.
  This extra collection is not a new primary launch or evidence full deployment
  failed. No manual cancellation/marker edit or duplicate publish command was made.
  Public success remains proven by actual deploy log/sealed receipt/three markers.
  Do not recreate alarms or claim that publisher receipt adoption is fixed.

### Verified baseline and failure provenance

At18:19 primary passive E/primary-oct21-current-close-predeploy-1820.json confirmed
four healthy services, private8dff/publisher42fb, fresh live sync without errors,
12positions/open0/pending0, shorttermPAUSED with handoff BUY fences. Historical orders
832 and LT ledger84 are preserved as predeploy evidence. Scheduled18:05 LT event
ran=false/rebalance_interval_not_reached, still Oct16 planltp_ffe84c4588ca808ddda0471a.
At that baseline the fresh source/Oct21 plan refresh was incomplete; the19:59 verification above supersedes this status.
Next normal LT open09:01 tomorrow. Preserve canonical trading schedules; no app alarms.

The15:12 e6 execution ended15:20:41 exit1 on preclose freshness after its real15:15
submission deadline; rollback was independently verified. Target70ca repairs that
audit mismatch. Prepare15:34 failed before handoff when the latest completed session
becameOct21; its partial directory has no executable receipt/claim. The first fresh
collection failed before collection on primary's wrong API origin. Primary verified
shared netns/loopback and corrected it. The loopback run then failed only three daily
provider service errors; primary repaired exactly016580/018310/018700 through the
existing read-only client, all now validateOct21. Current execution reuses those
validated caches; no force-full-refresh. Earlier45sec readiness failures and exact
historical-cause limits remain recorded in today's daily history.

W is this managed worktree. E=C:/DeVelop/KIWOM_Data/operational-recovery/2026-10-20/engine-health.
Use existing credentials without exposing them. No manual order/position/ledger/brake
or marker edits, timeout expansion, degraded/adopt bypass, cost/shared-cap/cohost
changes. Protected recovery archive and old staging/images/profiles remain intact.
Detailed chronology: docs/daily_history/2026-10-21.md. Current operational memory:
docs/strategy_memory/agent_state.json current_contract.oct21_release_recovery.

## October20 late evening — retained export checkpoints blocked upload

The retry completed export, quality, build and sealed browser smoke, but actual
Wrangler upload failed23:07:56:23,992 files exceed its20,000-file allowance.
Two retained public/.data-staging-* trees contributed13,886 copied files;
accepted dist/data itself has7,902 files. No new deployment URL or receipt exists.
The failed dist and source checkpoints remain preserved. See engine-health/
post-close-upload-file-inventory.json and today's history.

The build now excludes only top-level exporter staging/backup/failed directories
from public-file copying, preserving all source recovery data and normal assets.
An actual Vite fixture build and TypeScript check passed. This change supersedes
the prepared5c90 receipt: do not execute it. The unnecessary degraded-public
option was subsequently rejected; use the latest recovery decision above and
retain account preparation/reconciliation and all existing order fences.
The health review found no defect to patch: live-position sync is not a complete
financial snapshot. Full handoff must establish fresh account readiness.
Deployment, close-plan refresh and October21 actual open checks remain pending.

## October20 evening — post-close export OOM; activation still pending

Morning recovery actually published3d1 at15:47 and all three release markers
matched; the existing publisher restart consumed that successful receipt.
The scheduled post-close collected October20 daily/scan/research and valid
October19 anomaly data, completing all four stages18:38. Its exporter was
killed by the shared kstock.slice memory limit19:57, after all stock files were
generated. The existing scheduler resumed19:58 without recollecting those stages.
At21:22 the retry is live, with no second OOM. Private8dff cycles advance, but
intermittent broker/API health failures and a public-data BUY pause are observed.
Do not report complete activation or silently duplicate the retry.

The reviewed4a9 session20 handoff was prepared but never executed. A small
public calculation repair now uses a disk-backed JSON handoff to release the
Python payload before Node parses it; formulas and payload bytes are unchanged.
This reduces one known memory peak, not proof that every OOM cause is resolved.
Reprepare the new exact source before deployment; the4a9 receipt is historical.
No resource limits, cohosted application, trading rules or job were changed by
this repair. Evidence and rollback notes are in today's history.

## October20 — approved industry-state long-term exits implemented locally

The user explicitly requested implementing the existing shared-industry/trend
strategy. Classification, entry scores/weights and allocation limits remain.
`price_sell_confirmation` confirms stock weakness from two negative returns among
5d/1m/3m, requiring all three finite and both price/feature dates matching the
completed session. State `exit` can liquidate before the minimum holding period;
`trim_hold` retains that minimum and one original half-position target per
weakening episode. Fresh buy-eligible recovery or a new holding ends the episode;
missing data does not. Daily close reviews exits while BUY retains its cadence.
The existing state file/ledger own targets, partial fills, reconciliation and
exact historical-order lookup. Code/tests/docs are local, not activated.
277 related checks passed, including final planner cleanup. Frozen October19
inputs: rebalance BUY3 unchanged, SELL0→1 (238200,9shares); daily review BUY0/SELL1.
This is plan parity, not a new order or profitability evidence. The horizon
evaluator shares the price decision but does not replay daily exits/fills.
Morning public3d1 recovery completed; the separate evening work is described above.
Private8dff remains unchanged. User-requested heartbeat kstock-2 was deleted.
See today's history and strategy catalog for limitations and rollback.

## October20 morning — historical engine verification and recovery diagnosis

The user requested one Git-managed record for code, strategy and harness
instructions. Start at `docs/strategy_memory/strategy-memory-guide.md`; ownership
and the no-duplicate-document workflow live in the operating system. Historical
review corrects the claim that long-term sell rules never existed: July code
had state/allocation SELL paths; August1 commit706031fbc added the currently
unsatisfied price-confirmation gate. Approval provenance is still under review.
See the long-term strategy-catalog entry before proposing new rules or reporting
complete engine health. No trading rule is changed by this documentation work.

At that morning inspection both short-term strategies were enabled and live cycles
advanced without sync/price errors or BUY fences. Later health and pause findings
are recorded in the evening section above. No-trade evidence matched existing gates.
Long-term scheduling is active and its20-session cadence correctly retains the
prior plan. This does not imply continuous long-term intraday exit protection;
see October20 history for the existing sell-evidence limitation.
Morning trading data is fresh, but public export exceeded its3-hour bound after
generating the manifest. Public-only changes remove repeated ATR-prefix work
and a regenerated-timestamp checkpoint mismatch. Targeted tests and real-data
output parity passed; publication subsequently completed as recorded above.
Evidence is under `KIWOM_Data/operational-recovery/2026-10-20/engine-health`.

## October19 — runtime repairs deployed and engines restored

The user approved fixing chart metadata lookup, Korean partial-fill counting,
official delisting removal and the public delay label, while retaining trading
conditions and weights45/10/30/15. Astra independently reviewed the changes and
supervised the existing operational commands; no service or timer was added.
Source8dff40c3f is healthy on all four AWS services and the public site.
The existing full startup completed12:13:53; quick private activated12:19:34
with matching account/pending receipts and all deployment BUY brakes released.
At12:37 the short-term cycle is OK, chart worker running, required context14/14
live,48 live prices and no price/sync errors. Its elapsed chart opening window
remains closed. Automatic long-term scheduling/live flags are enabled.

The12:21:53 close plan `ltp_ffe84c4588ca808ddda0471a` matches the new source,
current sealed profile and October16 completed session. BUY1/SELL0/HOLD8:
Rayence's previously planned BUY95 became HOLD95 after today's confirmed fill;
the other eight actions are unchanged. READY_FOR_NEXT_SESSION is the normal
post-close-refresh active state, not a stopped engine. All84 execution-ledger
entries and832 orders are preserved. Holdings12 retain quantities/ownership;
only current valuations and sync timestamps changed during normal operation.

Only officially delisted005030/005110 were removed: active107d20c81c and its
matching source shadow contain1,981 unchanged surviving metadata rows.
The12:36:34 cached public publication is a6b23ca5; deployment/www/apex markers
match source8dff, data85af3dad and asset89627b78. Browser shows1,974 stocks and
October16 daily data without the previous delay warning. Seven insufficient
history artifacts remain explicitly quarantined; their raw scan rows remain
accounted for by the manifest and are excluded by the public accepted reader.
See October19 history for receipts and the separate source/metadata rollback.
The temporary completion heartbeat kstock-2 is PAUSED after success.

## October19 — original market-open diagnosis

Read-only verification at09:22 KST confirms the first post-repair long-term
order: Rayence228850 BUY95 at8,350, broker-confirmed FILLED95/remaining0.
445680 was skipped by the unchanged103% next-session price guard; seven HOLDs
were non-actionable. The short-term engine is advancing, but all four current
chart signals lose their existing group because the chart path looks up metadata
only in the legacy bullish-filtered candidate list. This is a confirmed lookup
defect, not proof that four orders would otherwise pass every entry condition.
Partial-fill open-order counting also misclassifies Korean status `체결` before
checking positive remaining quantity. The observed order is now fully filled.
Morning public publication succeeded07:24 onb1e318151. The site's delay warning
comes from two delisted symbols retained in the active universe, not a failed
morning job. No trading/source/deployment changes were made in this review.
See `docs/strategy_reviews/2026-10-19-market-open-runtime-review.md` for evidence,
limited repair recommendations and distinctions from the older observations.

## October18 — official industry metadata repair

The user approved repairing missing official metadata before considering any
sub-industry trading rule. KIND industry values now survive collection, shadow
selection and active-universe construction. The existing promotion owner has a
metadata-only repair mode: exact current artifact, code and market are checked;
membership, prior approval and existing populated metadata are preserved. The
existing immutable release and atomic pointer provide rollback. API snapshots
also invalidate when metadata changes without membership changing.

Matched frozen inputs repaired189 missing industries with unchanged1,983 members:
BUY0→2, SELL0, all seven holdings retained. An offline sub-industry experiment
produced10 BUYs, five in singleton cohorts; it is not promoted or profitability
evidence. Weights, entry thresholds and parent-industry caps are unchanged.
Official metadata also changes189 common RS peer identities, so deployment must
include the normal full scan, public publication and close-plan refresh. The
comparison held numeric RS inputs fixed and does not prove that rescan's outcome.
See October18 history for actual deployment receipts and recovery status.
Completed October18: full collection/RS scan/public publication finished02:41 KST
on source98e02363e; all three production markers match. Runtime sourceb1e318151
is healthy on all four AWS services, with actual activated receipt and no BUY or
scheduler deployment brakes. Two small existing-harness fixes wait for scheduler
health and preserve the original stage token across guarded starts;94 tests and
61 subtests passed (four platform skips). No new service or deployment lane.
The12:42:05 close plan `ltp_4746c9c7dcfe192f3f792c27` matches the new runtime and
current sealed profile, using October16 data: BUY2/SELL0/HOLD_NO_ADD7. All1,983
official classifications and24 parent groups match, missing0; holdings, orders
and83 execution-ledger entries are unchanged. Automatic long-term flags are on,
next open October19 09:01. These are plan/readiness facts, not new orders or fills.
Public source remains98e because later changes affect only the deployment harness,
tests and documentation. Final receipts and rollback paths are in October18 history.

## October17 — shared public and live long-term industry definition

The user approved using the public parent industries for long-term trading,
matched-input before/after plan comparison, and automatic operational deployment
after validation. `config/industry_groups.json` is now the single definition;
the public readers and long-term board resolve the same official labels. Global
and short-term group keys, score weights, budgets and SELL conditions stay intact.
Missing classifications form no trading peer group. Existing research metadata
and review conditions remain per stock. The current-input comparison is not a
profitability backtest. See October17 history for validation and deployment status.
Cached boards are checked against current input classifications; stored plans
from another source require the existing close-cycle replan before execution.
The board, anomaly overlay and trading policy share the existing current sealed
profile loader; a previous-day active-profile cache must not create a different
fallback identity after deployment. Source, date and fingerprint checks remain.
Final AWS source `a941b969e` and the23:33 KST close plan were verified together:
all four services healthy, automatic long-term execution enabled, seven holdings
retained and no current BUY/SELL actions. A source handoff must finish with the
existing close-refresh and an actual matching plan receipt, not deployment exit
status alone. Preserve the execution ledger when recovering or replanning.

## October17 — broader public industry comparisons

The user approved replacing overly fragmented long-term comparison cohorts with
reviewed KSTOCK parent industries. `config/industry_groups.json`
maps exact official labels; official sub-industries remain visible and filterable.
Filtering changes the visible stock list, never the parent comparison baseline.
LongTermPage and stock-detail performance use the same projection; input JSON,
research scores and private trading classifications remained unchanged in that
initial public-only release, superseded by the approved integration above. Unknown
official labels remain visible pending mapping; unclassified stocks retain no
peer comparison. See the public-web implementation notes and October17 history
for verification/publication status.

## October16 midday — engine running, no eligible entries observed

Separate13:06 check confirms the long-term engine is active/RUNNING with enabled
scheduler/live flags. Its09:02 execution submitted0/rejected0/skipped9: two price
guards and seven non-actionable decisions. Today's allocation recovery passed;
the old close-plan allocation is historical. "Two strategies" below refers to
legacy short-term plus chart, not a synonym for long-term/short-term. See the
same review's separate long-term section and passive receipts.

At12:56 KST the private3e304c2fe engine continues completed OK cycles, successful
account sync,48 live quotes, holdings11/pending0 and BUY pausefalse. The latest
356 candidates all have existing static blockers; the chart worker has0 signals
and its morning entry window is closed. A suspected stale323280 row was refreshed
by the existing cycle at12:51:59; its fresh score/setup is ineligible. No persistent
refresh starvation was established and the proposed local priority change was
discarded. No live controls, orders, thresholds or source deployment changed.
See docs/strategy_reviews/2026-10-16-market-open-runtime-review.md for counts and
the limits of local order evidence. Earlier "handoff pending" catalog statements
are historical; both strategies were deployed successfully on October15.

## October 16 market open — current runtime verified, fills not proven

Read-only09:34–09:35 KST inspection confirms private services remain healthy on
3e304c2fe, both strategy BUY flags enabled, real engine active, no BUY/deployment
brakes, gateway connected and synchronized holdings11/pending0. Cycles95300 to
95301 advanced with completed RUNNING/OK; PRICE_WARMUP is quote collection, with
48/48 required live-watch quotes and no quote errors in the observed cycle.
Legacy candidates356/actionable0; chart worker ready with valid20261015 input
and no current entry signals. Its opening window is09:15–09:18:59, not09:00.
Retained records contain no today's orders/actions/fills, but no independent
broker fill-history query was made; sampled logs cannot prove each opening-window
cycle. See docs/strategy_reviews/2026-10-16-market-open-runtime-review.md.
Public publisher source alone was promoted to13e13b3ae at12:44 KST; no private
service was replaced. Independent readback confirms the tested browser-script
hash7ac7d52b... and all four services healthy/restart0. Native browser waits now
cover initial score readiness, exact sort direction and reload; the old15-second
predicate timed out even though its failure screenshot already showed numeric
scores. The focused server parity check passed in155seconds. The subsequent
full browser and seal checks completed successfully at12:19 KST in about23minutes;
the optional ad device matrix warned on timeout. The manual outer client had
already timed out at20minutes, so that bounded invocation did not pass. The
existing pipeline smoke default/maximum is now30minutes, verified installed,
with its process-group timeout cleanup unchanged. No explicit server override
was set. Six focused timeout/source/publication tests pass. Final independent
readback at12:46 confirms publisherabf0173d..., effective1800seconds, unchanged
browser/data hashes and all four services healthy/restart0. The full browser
run was not repeated for the budget-only change; the next scheduled end-to-end
publication remains unobserved. See smoke-budget-handoff-receipt.json and
smoke-budget-independent-readback.json in the recovery directory below.
The base-image build's existing limit is30minutes after two cold builds exceeded
20minutes while progressing; no new setting, timer or private behavior changed.
The morning accepted data previously passed the full sealed browser harness and
was published from the clean release worktree. Both
production aliases independently match68dcee925/data5376568f...176ec/assets
7a05002f...1662d5. Native production inspection confirms the right160x600 ad,
10/15 latest daily candle, Korean industry route and equal-industry wording.
Exact network/CPU delay attribution remains unproven; the next scheduled server
publication has not yet been verified. Publication evidence is under
operational-recovery/2026-10-16/dot-release-68dcee925, and the browser/build recovery
receipts are under operational-recovery/2026-10-16/publisher-sort-recovery.

## October 15 22:17 KST — two-strategy production handoff succeeded

The user's fourth execution completed successfully for
3e304c2fef70ae4e8a19597f41067cad6a4a1556. Source handoff130214Z has the
source_handoff=ok marker and the local execution receipt has ok=true.
Independent reads confirmed host HEAD and all four running/healthy services'
label and embedded source revisions match that target. Both legacy and
chart-no-symmetric-v1 are enabled; the chart worker is running/ready and its
1,975 completed-session20261015 frames pass source/policy/session/integrity
admission. This count is an observation, not a required universe size.

The engine is active in real mode, gateway connected/live-orders enabled,
BUY pause and durable brake false; holdings11, pending/open orders0. Recovery
and deployment pause markers are absent. Detailed observations are in
KIWOM_Data/operational-recovery/2026-10-15/two-strategy-control-fix-3e304c2fe.
The final22:28 KST independent observation confirms all four services healthy,
cycle94926->94929, last completed22:26:49/OK/no error and sync22:28:00/OK.
The pause reason is the normal15:15 new-buy cutoff; deployment BUY pause remains
false. Scheduler advanced to outside_start_window at22:26:49 with fresh heartbeat.
A transient unhealthy interval exposed Connection reset by peer retained by
the REST adapter until a complete account read. One existing account-prepare
read/reconciliation succeeded in16.1 seconds (all queries/auth/sync ready,
holdings11/open orders0); subsequent passive healthchecks recovered without
restart or changes to engine/fence/order controls. Gateway errors are now null.
The reset's original cause and future recurrence are not established. Initial
6m30 inter-cycle latency was observed; night checks do not certify market-hours
latency. No further execution of the consumed deployment command is needed.
Audit warnings include ctx_feed_not_live, partitioned
research failures/unknowns and non-fatal host cleanup lacking pandas. Night
verification does not prove next-session entries/fills. Earlier failure and
undeployed statements below are historical checkpoints, superseded by this
actual handoff receipt; the registry's implementation_status text is descriptive
and stale, not an activation gate. No duplicate deployment was launched.

## October 15 late evening — third operator attempt rolled back

The already-started1251b1df0 source handoff (20261015T123741Z) failed before
account preparation: its fresh control-state GET timed out after15 seconds.
Runtime rollback and source restoration completed to2ee507f9b. All four saved
service images are healthy; engine STOPPED, BUY pause true, pending/working0,
no cycle error. The remaining rollback marker says restored_brakes_retained
with no failed steps; it is not a retry_required recovery failure.

Private handoff control reads now reuse the existing staged-control90-second
budget; the drain loop remains bounded by its180-second deadline. No cached
state substitution, retry or weaker pause/STOPPED/drain check was introduced.
The cause of the transient API delay remains unproven. The1251 prepared attempt
is consumed and failed; source correction is not production deployment proof.
The user requests automatic routine deployment and verification rather than
repeated terminal commands. Do not generalize the earlier operator-only task
agreement into a permanent rule for every deployment. This full command also
starts real execution and releases BUY fences; no new invocation was performed.

## October 15 evening — second operator handoff failed before account receipt

The operator's21:02 KST cbf7b299b attempt failed at pre-handoff-account-read:
the account POST exceeded the harness's60-second deadline. Four previous
service images are healthy again and host HEAD was independently read back as
2ee507f9b, but this is not two-strategy deployment success. BUY fences remain
and the engine is STOPPED. Fresh fenced recovery completed successfully at
current-recovery.20261015T121917Z under the evening backup: holdings11, working
orders0, orders submitted0. Recovery markers were archived, not erased; no
monitoring was started. See today's history for the exact receipt location.

The prepared harness now budgets the sequential REST reads and forced sync
using at least180 seconds, scaled from the existing broker request timeout.
It does not retry or skip account checks. Failed local invocations now persist
invocation_failed/requires_reconciliation while retaining the one-attempt claim.
The specific source of server slowness is unproven; do not call the timeout
budget correction a verified production fix until the real handoff succeeds.

## October 15 latest — operator handoff failed; compatibility fix

The operator executed the prepared f8f9e4767 release at14:35 KST. It failed in
pre-handoff-dated-history: historical engine_id=longterm / strategy_scope=longterm
holdings conflicted with the new ledger's legacy account projection. Source and
images returned to2ee507f9b (the publisher retains its separately saved image),
but missing-pre-receipt reconciliation left failure markers and BUY fences.
The observed engine is STOPPED; container health is not trading completion.

Snapshot comparison now recognizes that exact historical longterm lane as
legacy ownership, retaining its stored lane and protective context. Scoped
execution and canonical order identity checks are unchanged; chart/unknown
ownership conflicts still fail. The narrow recovery helper now accepts an
already STOPPED baseline, compares each service with its own saved revision,
and still binds the private API to the rollback commit. Recovery keeps every
BUY fence and compares fresh account/holdings/orders/journal receipts. Actual
recovery evidence and corrected preparation are recorded in today's history.

## October 15 current — operator-executed deployment preparation

The user requested completed code, verification and prepared deployment inputs,
then one final command for the user to run. Do not invoke the source handoff in
this task. The checked-in registry now enables both strategies for that release;
GitHub auto-handoff remains0, and production has not received this revision.
The prior disabled/unfinished statements below describe earlier checkpoints.

Current source recovers chart entry/partial sessions from an exact positive
dated KRX day-order fill, bound to account, canonical order and current entry key.
It never reconstructs an exact first-fill timestamp. The existing owner table
has one nullable entry_key linking the current holding cycle to the canonical
BUY; null/old claims are not backfilled from a latest same-code order. Missing
OrderStore context remains unknown. Startup candidate fallback and synthetic
quantity-only order completion are legacy-only. A confirmed partial's earliest
session controls next-session break-even; same-day stops stay unchanged.

The existing release wrapper now supports --prepare-only --prepared-dir and
--execute-prepared with an expected receipt SHA. Preparation uploads sealed
inputs without invoking handoff, changing runtime flags or restarting services.
Final operator execution rechecks artifact identity, source ref and completed
market session, then uses the existing authenticated, fenced deployment harness.
Prepared inputs expire when the completed KRX session advances. Actual production
operation still requires the real handoff/runtime receipt, not these tests.

## October 15 continuation — dated order-history query correction

The source no longer labels date-unfiltered ka10076 responses with a historical
request date. Explicit non-current KST dates use the existing kt00007 dated
query, and the general client avoids querying those same details twice. A
current-day response crossing KST midnight is rejected for retry. This fixes
order-session identity only: order dates/times are still not authoritative
first-fill timestamps. Fill-session recovery and private deployment remain
unfinished. The chart entry-cycle source is on main at `24b0c8a5a`.

## October 15 continuation — chart entry cycle prepared, not deployed

The API source now routes sealed chart candidates into the same existing BUY
cycle. Its bounded quote list interleaves the two rankings after holdings,
pending orders and market proxies. Chart eligibility is checked again after
quote IO and at the execution boundary in the existing risk window's first four
minutes. Chart entries receive first consideration in that short window, then
legacy candidates retain their existing order and exact order keys. Both routes
share capital, cash, risk limits and the cycle cap; accepted/unresolved pending
BUYs also consume a slot. Chart rank never becomes a legacy quality score.
Known snapshot group mapping, existing context brakes and profile-based sizing
are required. Chart pullbacks keep no fixed profit target: the first obstacle
is used only for entry risk/reward, and confirmed structure drives the stop.
An existing chart holding cannot inherit legacy minimum-notional top-ups or a
different event's position context. The registry remains disabled; no server or
live-order controls were changed. Broker first-fill session reconstruction and
production deployment remain unverified/incomplete.

## October 15 continuation — decision worker ownership prepared

Scoped SELL-cycle composition is on main at `f9fd9fde5`; decision-worker
ownership is on main at `521e62022`. This source now
lets the existing private API cycle own the existing Node chart decision worker,
using its already-mounted read-only public data and shared decision output.
Only an enabled validated registry composes it; per-strategy new_buys=false does
not remove the inputs needed by existing chart holdings. A live child is reused,
a dead child can restart, and shutdown closes the exact child and prevents late
cycle threads from restarting it. Broker credentials and Node preload options
are excluded from the inherited environment. Start failure does not abort
protective monitoring; sealed source/policy/session/heartbeat checks still admit
frames, and missing input retains the stored stop. No new service/timer/mount or
configuration was added. Tests passed109 with31 subtests. This source connection
is not a deployment. The subsequent entry-cycle slice is described above;
exact first-fill session recovery remains unfinished and the registry is disabled.

The user explicitly prioritizes the final engine over public UI corrections.
Fresh AWS read-back at 10:21 still found both private services on `2ee507f9b`,
with no strategy registry in the host checkout. At 10:22:45, the cycle count had
advanced to 94716, last completed cycle 10:22:05 OK, account sync 10:22:31 OK,
zero pending orders and 48/48 live quotes. This confirms the existing engine,
not the new strategy. At that inspection the API did not pass chart decision
frames into its BUY path; the later source connection above is not installed.
Broker observation/order times also cannot establish first
execution session; do not manufacture dates to enable holding-age exits or
next-session stop promotion. No live deployment or activation was performed.

## October 15 market-open read-back

Read-only AWS verification at 10:01–10:04 KST confirms that the private API and
trading scheduler still run source `2ee507f9b`; the final two-strategy engine has
not been installed. Local HEAD is `9217a3171`, with further scoped SELL-cycle
work uncommitted. The registry remains disabled and chart entries/decision
worker composition are unfinished. Do not describe this as two-track production.
The existing engine is running: last completed cycle 10:04:19, status OK,
zero pending orders, 48/48 live context quotes and zero actionable candidates.
The existing scheduler cleared the data BUY pause at 08:40:30; this audit did not
change any runtime controls. The account-synchronized local ledger contained two
SELL fills today at the 10:01 read-back; no independent broker query was made.
Public automation is now verified: overnight post-close finished 02:41:48 and
the regular morning run finished 07:55:36. Both production aliases return source
`69c223b4a` with the same sealed data/asset identities and 1976 accepted stocks,
7 quarantined. PC production browsing displayed an actual Kakao AdFit banner.
The public list still reports delayed daily-candle coverage (10/12–10/14).
Evidence and limitations: `docs/daily_history/2026-10-15.md`.

## October 14 evening — two-strategy implementation in progress

Local code now records definitely pre-transport failures as `NOT_SENT` in the
existing journal while retaining replay keys. Post-transport ambiguity remains
unresolved; pilot single-use arms remain consumed. An explicitly composed general
adapter can reserve shared cash/symbol ownership atomically with the canonical
journal and recheck it before transport. The production factory now reads the
existing registry and planning-capital setting; the registry remains disabled,
so this does not enable a second strategy or change live authority. Scoped SELL/cancel paths
now preserve strategy identity; distinct later cancellation attempts can recover
after a definite NOT_SENT result. The optional adapter projects account-checked
ownership from the existing journal into holdings after restart, with conflicting
cached ownership rejected before saving. The chart 20-completed-session exit now
uses the common scoped sell loop after quote/window/pending/sellability/stop
checks; unknown holding age or missing stop cannot trigger it. Chart account
resync no longer infers target_1 completion from reduced quantity or candidate
flags; it preserves the cached confirmed partial session and keeps unknown entry
age unknown. Structural exits also use the common engine, accepting only a
completed-session frame and a confirmed prior-session partial for break-even.
Missing/broken frame input retains the existing stop. Confirmed immediate fills
record the KST partial session without lifting that day's stop. When the registry
is enabled, WebShell composes scoped legacy/chart SELL monitors in the same cycle,
sharing stores, broker, clock and runtime config while retaining the original BUY
service and its exact preclose keys. The chart frame loader is cached per cycle;
missing input retains the stop. State writes delegate to the original engine so
scoped monitors cannot overwrite its lifecycle. Worker input generation, chart
entry-cycle composition and asynchronous broker-fill reconstruction remain unfinished. These
changes have not been deployed. See today's history for validation and runtime
read-back; do not mistake adapter tests for an operating second strategy.
The per-instance new_buys flag may be off while existing holdings exit. A disabled
or absent whole registry still rejects chart orders; owner recovery grants no authority.
Account sync now restores chart target_1 completion only from positive strict
broker fill evidence matching the account, owner, scenario and position entry.
New SELL records retain that cycle identity. Observation timestamps are explicitly
not first-fill dates, so asynchronous partial-session reconstruction remains
unfinished and unknown dates cannot promote break-even.
Holdings now recover exact-account journal ownership even when the admission
registry is absent or disabled. A missing position cache therefore cannot turn
a known chart holding into legacy or invent its entry time. This does not wire
production decision workers or enable strategy admission.
Without a registry, the adapter also rejects non-legacy order keys and actions
against journal-claimed chart holdings during authorization, atomic reservation
and final pre-submit. Missing configuration cannot bypass strategy ownership.
Linux Docker smoke38569644819 passed on sourcec051ba797:159 rehearsal tests,
14 scan-release checks and three isolated paper containers. Downloaded receipts
independently match the image/source, report hash, cash/holdings, same-day stop
and restart state. This is CI evidence, not an AWS engine replacement.

## October 14 public automation repair

Evening read-back found the old post-close upload retry still failed: its
October13 start remained unchanged while each retry refreshed finished_at on
October14. The shared dist had been rebuilt by the morning run, so the sealed
identity check correctly refused upload. Main now binds upload-only retry to
the original start session, allowing the existing next-session collector to run
instead of treating the old release as today's work. Same-session integrity and
uncertain-upload reconciliation guards remain unchanged. Public source handoff
completed at21:09:49 KST from approved main4edabf4fa, installing publisher source
69c223b4a. Independent read-back verified the actual code/image, unchanged private
configuration and the other three services. The ordinary scheduler started a new
post-close collection at21:11:09 KST; publication has not yet been verified.
Merge3c792358f integrates the exact deployed public lineage without changing the
main tree. The private engine remains on2ee507f9 and is not a deployed two-track engine.

Today's morning collection completed (1983 source rows, scan07:58 KST), and the
public site was refreshed at12:58:43 KST after the repair. Publication had been coupled to current
remote main rather than its installed source; browser checks also stopped on
optional ad iframe/resize waits. Repair code separates scheduled data publication
from source promotion and binds upload retries to installed source/dist/browser
receipts with deployment read-back. Public projection can install approved main's
allowlisted publisher changes while retaining all other active-runtime blobs;
its derived commit is explicitly different from full main. Optional ad timeouts
are explicit incomplete warnings; mandatory page usability and private boundaries
remain blocking. Upload-only retry validates the final quarantined dist rather
than comparing it to the larger source inventory. Both public domains now match
the sealed1976-stock release; live UI shows October14 refresh and one remaining
lagged candle series. At13:51:39 KST the publisher source promotion completed:
approved main `e0d62b8e5`, derived runtime `a4c21ce64`, image `07bf46e1f19e`.
Primary read-back verified the actual image/source,1200-second browser budget,
06:20/16:20 clocks, disabled startup/private events and preservation of the other
three services. The next regular publication has not yet been observed.
Private trading remains on2ee507f9 with the existing BUY brake. At14:36 the
existing intraday owner successfully refreshed120 rows in `latest_scan_partial.json`;
the full morning baseline correctly stayed unchanged. The scheduler incorrectly
required that full baseline to refresh within240 minutes. The main correction
validates the same-session daily prerequisite separately from the engine's
per-row30-minute/live-quote checks; it adds no collector, timer or configuration.
Tests and read-only evaluation against unchanged server inputs passed, but this
private correction has not been deployed or used to release the BUY pause.
At16:08 its sealed implementation bundle (`f9ef79d61`) was uploaded and verified
in AWS `/tmp`, without changing the running source or services. The publisher's
derived projection was subsequently verified and integrated into main history
by merge `f2b6e0724`, preserving the previous main tree exactly. At16:43 both
existing parent/child ancestor checks passed on AWS against the actual service
revisions and uploaded bundle. The pre-merge target failed both, reproducing the
conflict. No identity check was weakened and no new operational control added.
This resolves the lineage conflict only; the private containers were not replaced
and full deployment/account/activation checks have not been executed.
The second live strategy also remains unfinished.
Actual receipts and recovery are recorded in
[today's log](docs/daily_history/2026-10-14.md).

## October 13 single-main consolidation

Latest paper-engine code is `7f5d073af`: Linux Docker run `38410732505`
passed 149 rehearsal and 14 scan-release tests, plus a separate three-container
paper deployment. Downloaded inspect/report receipts match that image/source and
local cash, fill, owner and quantity results. This is synthetic CI deployment,
not operating-server or real-account activation. The latest documentation-only
commit can be newer than this tested image. See today's receipts below.

Local and remote now retain only `main`. Reviewed changes and the disabled
prototype were pushed as `ca6da3055`; Linux Docker smoke run `38403987592`
passed 135 rehearsal and 14 scan-release tests, with no broker credentials or
live orders. Production was not redeployed. Historical branches are recovery
refs/tags and worktrees retain their files in detached state. See
[today’s completion receipts and recovery](docs/daily_history/2026-10-13.md).

## October 13 later request — same-account strategy preparation

The user superseded separate-account review and 50:50 allocation: both strategies
should use the existing KRW50m planning base without halving limits. Promised
deposits count only after broker synchronization. Preserve the existing shared
account ceiling and actual cash/risk checks; this is not KRW100m cash. Existing
positions stay legacy-owned. Separate decision workers still need a single
account execution authority and exclusive symbol ownership through reconciliation.

Main connects both strategies to the existing execution engine in an isolated
**synthetic paper account**. The live registry remains disabled and production
factories do not use these hooks. A separate three-container Docker rehearsal
has no credentials or network; it is not a second live strategy. See
[preparation and gaps](docs/strategy_reviews/2026-10-13-no-symmetric-validation.md#same-account-preparation).

## October 13 chart research integration

The user requested merging the separate chart-structure strategy work through
`6417249bf` into current main, retaining the completed recovery below. The lane is
offline research only: no broker, account activation, live strategy imports or
production Compose service. See the [research evidence](docs/strategy_reviews/2026-10-13-no-symmetric-validation.md)
and [dedicated launcher](deploy/chart-validation/README.md). The prior AWS replay
completed at 12:54 KST; its follow-up automation is paused. No-symmetric structural
exits returned +2.39% in sample, but removing the largest winning trade from the
reported P&L leaves -69,875 KRW; this does not authorize live promotion.

Integration hardening binds research runs to the existing 3397 MiB
`kstock.slice`, at lower OOM preference than trading, while retaining isolated
network/files/credentials. The prior 12:54 run was outside that pool. The revised
launcher from merge `f069c102a` completed an actual AWS replay at 13:32:46 KST:
process cgroup inside `/kstock.slice`, exit 0, all 24 portfolio/4 paired-exit
cases matched, and raw result hashes matched the remote receipt. Before/after
production identities/health/restarts and OOM were unchanged; engine cycles
92985→92986 progressed. Production source remains `2ee507f9b`; this research
addition did not recreate its services. See [today's history](docs/daily_history/2026-10-13.md).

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

## Historical context through October 12

The dated notes below describe their observations and authorization at that
time. Their pending/deferred state is superseded by the October 13 record above;
use today's daily history for the completed deployment, site and memory checks.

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

## October11 — publication integrity and recovery evidence

The compact-row UI was actually published on both public aliases; the underlying
data stayed hash-identical. Manifest-based download had correctly omitted seven
rejected stocks' unlisted chart-analysis files, making its whole-tree hash differ
from the production seal. That UI release used the exact verified production
cache, not a relaxed hash check. Quarantine now removes a rejected stock's exact
analysis file as well as its index reference before sealing future releases.
Deployment EXIT/signal and final-audit output are retained in existing evidence
logs; the previous late failure's original trigger remains unproved. An external
uncommitted AWS Compose memory-limit edit was preserved as an owner-only backup
and patch, then the exact old source was restored with user approval. Fresh
recovery receipts matched historical account/holdings/pending/journal evidence,
with zero submissions and fences retained. Recovery is not final activation;
the ordinary sealed full handoff remains the authority for completion.

The next preparation failed before source handoff: the large daily-input reader
shared the resident public API's memory cgroup and was killed with exit137.
Read preparation now uses that exact immutable image in a separate bounded,
network-disabled, read-only container, without resident environment or broker
authority. Existing API limits and all selection/source/activation checks remain.

The actual full handoff subsequently passed account/runtime gates. Cache-only
publication then reached the deploy gate but its explicit standalone Compose
file omitted the normal publisher's approved GitHub read-only mounts. That lane
now projects only those mounts and strict SSH settings into its public one-off,
checks actual canonical main and keeps all broker settings out. No new key or
authority is created; source/receipt/smoke and actual upload remain mandatory.

The next full handoff rolled back safely because its audit treated the failed
cache-only publication receipt as failed collection, masking the real successful
post-close receipt. Audit now keeps both records: latest genuine collection drives
collection health, while cache-publication failure remains a warning and separate
evidence. Missing/failed actual collection still blocks the full audit; no source,
publication authentication, order or recovery gate is removed.
The integrated e5 full AWS handoff actually succeeded. Its subsequent public
smoke stopped before upload because the browser test still selected fixed legacy
`software`, while the UI now displays stored official industry identities.
That test now selects a real sealed-snapshot industry and checks exact URL
identity/retention; it does not change the UI, data, score or publication gates.

## October11 — report corrections and public industry source

Public industry display/filter options prefer the stored industry identity in
`rs_group_key`, while shared legacy `group_key` retains its private risk role.
Hyundai Marine is 보험업; legacy auto/shipbuilding errors must not drive new
public classification. Saved event IDs now own chart overlays, selected flags
carry their verified OR-branch evidence into search results, score sorting takes
priority over query relevance, and category lookup ignores letter case.
Recommendation summary counts and constituent criteria counts have distinct
labels; complete preset bounds are grouped for explanation only. Wrong-way first
breakouts explain the actual termination without changing scores. Keep the
compact + rows and removed isolation shortcut. See
`docs/process/modules/public-web-service/IMPLEMENTATION.md` and October11 history.
The public long-term comparison reader joins those same industry identities and
regroups already-published returns for coherent peer means/excess/ranks. Existing
collection-time research scores are labelled separately; stale industry-turnaround
values and conflicting inherited category themes are suppressed in this view.
Raw public JSON, private grouping, and scoring formulas remain unchanged.

## October11 — compact chart evidence rows

Search-results and chart-analysis evidence rows keep checkbox, condition name,
and + disclosure on one line. The per-row overlay-isolation shortcut is removed;
checkboxes still control chart visibility, not search matching. Match/current
status, dates, measurements and explanations remain inside native disclosure.
Collapsed caution remains visible; opening a truncated name reveals its full text.
This presentation-only change does not alter scoring, data or order authority.

## October11 — explicit early-handoff recovery and fresh public collection

The October10 full handoff stopped before a private pre-receipt could exist:
the old API ignored stop requests in inactive `ERROR`. Explicit stop now calls
the canonical engine transition for ERROR without submitting/cancelling orders
or erasing the original cycle error. `recover_aws_failed_handoff.py` verifies
the restored old source/images/configuration and owned fences, then compares a
NEW recovery-before ERROR receipt to a recovery-after STOPPED receipt. It never
reconstructs the missing historical pre-receipt; original failure markers are
archived only after exact current reconciliation, and BUY fences remain held.
Full source handoff may explicitly use `--refresh-public-data` to collect and
publish new evidence before its normal release gates. The existing pipeline
locks, source guard, public seal/QA and private final audit remain mandatory.
Public publication and private activation have separate receipts: a successful
public release alone is not proof of private completion. See October11 history
and the AWS operations guide; actual completion is established by run receipts.
The later 629769154 run reached a real guarded monitor but incorrectly reused
prebuild health before collecting; its rollback monitor also hit the old box
contract bug. Pre-collection checks now retain exact image/tag/source identity
and verify current authenticated fenced monitoring/heartbeat directly. A
monitoring-restore-only recovery requires matching real pre/post/rollback and
current stopped receipts, retains every fence and says `requires_fixed_handoff`.
It is not a declaration that monitoring or public publication is complete.

## October10 operational recovery — candidate contract

The user authorized finishing guarded server recovery and actual publication.
An independent API read found real account readiness restored, but the engine
retained `ERROR` from the candidate serializer passing `box_status` to a
dataclass without that field. The optional field is now preserved in the
candidate contract, including legacy/missing null values. No score, setup,
order permission or risk gate changes. Focused candidate/start/health tests
pass; actual deployment remains separate and must use the normal fenced
four-service transaction and publication receipt.

## October 10 — absent short-sale observations are informational

The user approved the same partial-source policy for public pages, the site
harness, and server/operator consumption. A verified empty or stale `ka10014`
history stays `missing` with null metrics/risk score; it is not proof of zero
short selling and no longer fails the whole morning pipeline or discards other
observed rows below 90% coverage. Zero observed codes is acceptable only with a
verified data/absence response, reconciled counts and full-universe rows. The
anomaly page shows collected / active-universe counts, independent of filtering.
Authentication, malformed responses, all-source failure, identity/freshness,
paired snapshots and independent loan checks remain enforced. Live anomaly
penalty remains shadow/0; no order, BUY, SELL or risk authority changed.
The user requested valid changes on main while preserving branches/backups;
historical distinct Git patches are not blanket approval to revive obsolete
trading behavior. See October10 history and the AWS operations guide for the
diagnosis, validation, deployment status and rollback.

## October 7 correction — AI judgment on every source deployment

The user reaffirmed autonomous AI selection of bounded candidate weights at every
source release. A successful review may choose the same weights. Input validation
or AI failure must stop the new release before source handoff, preserving the
running source/profile; it must not silently rebind the prior seal. Explicit
operator retention still requires a successful fresh AI review. The generator
now validates the scan's completed session before rebuilding proposal factors and
records that session independently of the morning scan timestamp. The previous
47dc handoff failed during input validation, before the AI call; the earlier
description of an attempted AI call was incorrect. See the runtime guide and
October7 daily history for tests and actual deployment receipts.

## October 7 completed shared-score production release

AWS and both public domains now serve source `47dcf069158a8262f82ab098041edac80962399e`.
The10:27 KST audit is ready/live-order-ready with no critical failures or warnings;
all four services are healthy and deployment fences are released. Public modelv2,
policyv3 and server chart/trend factors agree on1919 valid current-session stocks.
Unavailable totals remain null;1977 stocks are accepted and6 stale chart artifacts
are quarantined. Decision-input validation failed on that handoff, so the validated
45/10/30/15 weights were retained under a new exact-source seal. See October7 daily
history for receipts, preceding rollback incidents and remaining nonblocking cleanup
warnings. Routine authorized deployment execution/waiting now defaults to one
supporting agent; primary owns edits, recovery decisions and final verification.

## October 7 superseding approval — shared server chart factors

After the public release, the user explicitly authorized operational review and
full guarded deployment of the same chart/trend formula into server recommendations
and BUY ranking. `shared/analysis/chart_factors.py` calls the pure TypeScript engine
once per batch, from 120 completed daily candles. Model `candidate-four-factor-v2`
replaces the active legacy chart-type/MA score paths. Missing, stale or mismatched
factors cannot enter BUY ranking. Existing setup context, order/risk/SELL safeguards
remain independent. Public JSON keeps `public_comparison_only`; browser sliders
cannot alter the sealed source-deployment profile. The existing daily schedules
compute factors automatically; each source release selects bounded outer weights.
Policy `chart-comparison-v3` fixes pre-break flag correction-extreme failure and
keeps level responses valid through day20. Scored characteristics are visible even
outside the recent-search window; opposing dated evidence is intentionally netted.
Implementation/testing and actual deployment receipts are separate in
`docs/daily_history/2026-10-07.md`. The older public-only paragraphs below describe
the first release and are superseded for this subsequently authorized server work.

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
`docs/daily_history/2026-10-06.md`. October7 the user explicitly authorized final
production publication and AWS public publisher promotion; exact receipts belong
in October7 history. Server recommendation/live execution remains unchanged.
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

## October 10 desktop advertising state

The desktop right rail (viewport >=1360px) now uses the approved Adsterra
160x600 placement for kstockclock.com. The PC chart's 300x250 placement now uses
the approved Adsterra placement 31644189, replacing Adcash Display zone 12271226;
compact/list and mobile/tablet chart placements retain AdFit. Adsterra provider
snippets run in sandboxed iframe documents so each placement keeps an independent
global options object. The old Adcash component and static loader shell are removed.
See October 10 daily history for the current evidence and rollback.

## October 4 five-year chart boundary

Five years expands public price/volume viewing only. It does not expand saved
condition/pattern analysis, lead/lag, short/lending, scoring or trading inputs.
History lives in `cache/public-chart-history`, separate from `cache/daily`.
Availability is per stock in the current public manifest; rollout is gradual,
not a promise that every stock already has five years. Use the
[public history contract](docs/process/modules/public-web-service/IMPLEMENTATION.md#five-calendar-year-price-history-2026-10-04)
and [chart-history verification bundle](docs/process/task-validation-matrix.md#public-chart-history-bundle).
The wiki's [runtime flow](wiki/flows/linux-docker-pages-autotrade.md) routes the
same distinction. Do not treat the old shorthand “143 days” as a common window
for all features. Actual publication/automatic-run evidence belongs in dated
history; a local test pass alone is not AWS deployment or scheduled-run proof.

## October 1 public ad device separation

Browser device signals select the reporting bucket, independently of viewport
width. Desktop lists use the existing 160x600 right rail at 1360px or wider;
compact desktop lists use the approved 728x90 unit
`DAN-Uv3alcRAev4IbHur`. Mobile/tablet lists and charts use the approved 320x50
`DAN-BSqyibr7MQgFxk0p`. A narrow desktop must never fall back to a mobile ID.
Omit a horizontal placement when usable width cannot fit its native size;
collapse on no-fill. Query/filter changes must not remount ads. Do not restore
the deleted 300x250 or obsolete 160x600 units or a shared chart-ID override.
Old mixed reporting cannot be retrospectively split; separation starts at release.
Cloudflare visits/soft-navigation page views are not AdFit viewable impressions.
See `docs/daily_history/2026-10-01.md` for unit mapping and release evidence.

## October 4 detail workspace display

The approved image keeps three information tabs and adds per-tab content-group
visibility settings. Desktop + opens the rail; mobile has one top scrolling row
ordered search results, chart analysis, stock information, then chart tools.
Full-chart views omit range/Recent/zoom buttons on every device; the separate
desktop panel + remains. Mobile uses pinch (6 to all loaded candles) and pan,
with analysis overlays initially off. Detail charts automatically load that stock's
verified five-year history while retaining the initial recent viewport. Wheel/pinch
can reach all loaded bars without a period selector; history arrival preserves the
current view. Omit the redundant daily/bar-count and header close-date labels.
Mobile has one bottom chart ad; desktop detail ads remain beneath the rail.
Desktop uses Adsterra 300x250 placement `31644189`, while mobile retains its
approved AdFit 320x50 device unit. Never resurrect the deleted AdFit rectangle
ID or replaced Adcash zone. See `docs/daily_history/2026-10-10.md` for the current
verification/publication status.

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

Historical deployment below predates the dedicated partial-snapshot path. See
the October14 correction above for the current mismatch and pending private fix.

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
retired. Recovery keeps one verified compact prior generation; older automatic
deploy backups and source-upload bundles are retention-managed.
The retention source is merged to canonical `main`, but the AWS checkout still
runs `47cd730d`: source handoff stopped before upload because the 14:35 KST scan
does not prove the latest completed session. Activate only through the normal
four-service handoff after a valid completed-session decision scan exists.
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
- `scripts/run_aws_release_handoff.py` retains the existing source-release
  contract: completed-session numeric evidence, local GPT profile sealing and
  exact source/data binding before upload. Public feature-tape precomputation
  and transfer are no longer part of a source release. Select the validated
  [current-host transport](docs/process/aws-operations-strategy.md#current-production-host)
  explicitly; the legacy AWS filename does not select the frozen AWS host.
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
