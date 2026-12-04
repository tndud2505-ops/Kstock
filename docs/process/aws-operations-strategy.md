# KSTOCK Operations Strategy

## Current production host

On December 2, 2026 at 14:01:21 KST, KSTOCK operating ownership moved to the N95
`NUCBOX_G3S`: Windows runs `KstockUbuntu`, which owns Linux Docker.
The production checkout is `/home/ubuntu/Kstock`, external configuration is
`/home/ubuntu/.config/kstock`, and research data is
`/home/ubuntu/kstock-research`. Use the pinned Windows SSH transport and
explicitly enter that distro; this endpoint is not the former Ubuntu SSH host.
Existing AWS-named scripts and this file keep their names, not an AWS target.

The restored runtime and four images retain source
`59f23d22471fd1f9ec0ac0d72be9a08b24f4c6fe`; this host transfer does not
change trading strategy or weights. Keep the installed four-file Compose chain,
in this order:

```text
/home/ubuntu/Kstock/compose.yaml
/home/ubuntu/.config/kstock/public-source.compose.json
/home/ubuntu/.config/kstock/recovery-memory-preserve.compose.json
/home/ubuntu/.config/kstock/memory-pool.compose.json
```

The imported image IDs were retained and given the original source aliases.
Do not append a separate N95 image/resource overlay: public-source promotion
expects the existing Compose contract. The inherited 5 GiB pool, credential
permissions and 27 bind mounts were verified during preparation.

AWS KSTOCK containers remain stopped with restart policy `no`, and its five
start/publication/browser/activation units remain persistently masked.
Recovery data stays on AWS. This migration did not stop or reconfigure other
AWS projects.
The repository variable `KSTOCK_AWS_AUTO_HANDOFF=0` remains in place, so the
legacy automatic AWS handoff is disabled. Keep it disabled while N95 owns
production; an AWS restart requires the reconciled reverse handoff below.
Restoring AWS ownership requires a reverse handoff using the last writer's current
account and journals, not restarting its frozen copy beside N95.

Windows continuity reuses the single existing
`KSTOCK - KstockUbuntu boot keepalive` task. Its action now runs the protected
`C:\Program Files\KstockServer\keep_kstock_wsl_alive.ps1`, tracked as
`scripts/keep_kstock_wsl_alive.ps1`. The S4U principal and boot trigger remain.
The unsuccessful native three-retry setting was removed; the Windows wrapper
keeps one WSL client alive and retries after it exits. Actual distro termination
recovered in eight seconds without a manual start. For deliberate maintenance,
first stop this scheduled task and then run
`wsl.exe --terminate KstockUbuntu`; stopping the task alone can leave its child
running. Restart the same scheduled task after maintenance. Do not add a second
boot owner. N95 power and internet must remain available; the controller PC and
conversation are not runtime dependencies.

Independent account reconciliation at 13:58:02 KST matched the stopped AWS
receipt: three holdings, zero broker/local pending orders and journal count 496.
The real engine completed an OK cycle at 14:01:04; the transfer-owned pauses
were cleared and the original unpaused, non-sell-only policy was restored.
Both schedulers started at 14:01:11–12. No validation order was sent.
The full Windows reboot passed: the new boot began at 14:05:42.5, the existing
task ran at 14:05:51, and WSL was observed through Windows at 14:06:19 before any
Linux observation command, with no interactive user. All four containers
returned healthy on the exact images, with no OOM, and both scheduler heartbeats
advanced. Independent readback at 14:07:55 confirmed a fresh real-engine OK cycle,
original unpaused/non-sell-only policy, broker/account/financial readiness and
no durable BUY brake, without a manual post-reboot start.

Publisher preflight passed at 14:03: source, outbound IP, Git read access and
Cloudflare identity/project access for `kiwom-public-web` were verified.
No publication was submitted by that check. The consolidated runtime audit
at 14:10:13 returned `verdict=ok`, zero critical failures and zero warnings,
with both readiness and live-order readiness true. Short-term and long-term
engines were RUNNING, with three positions, zero pending orders, zero orders
today and journal count 496. The inherited 5 GiB/no-swap pool had no max/OOM
events. Windows AC sleep and hibernation idle timeouts were both zero.
The existing public site was verified healthy/fresh from its pre-migration
morning publication. Tomorrow's scheduled execution and a new N95 public
deployment remain unobserved.
The [December 2 history](../daily_history/2026-12-02.md) and its private receipts
record verification and subsequent completion. Dated AWS observations below
retain their historical context and do not override this current host.

## Entry evidence preservation

The existing full source handoff now takes a SQLite online backup of the private
EntryEvidenceV1 store **after** engine quiescence, broker/local pending
reconciliation and the existing order-journal backup, **before** activation.
The store resolves `KIWOM_STRATEGY_RESEARCH_JOURNAL_ROOT`, including the existing
`linux_autotrade.env` setting; trading-api reads only that path key from the
read-only mount. Default: `cache/strategy_parameter_research_journal/entry_evidence.sqlite3`.

The rollback directory holds `entry-evidence-backup.json` and, when present,
`entry_evidence.forensic.sqlite3` with private permissions. Python SQLite backup
includes committed WAL pages and checks integrity. An absent pre-migration store
is reported as absent. Existing runtime logs/cache replacement do not rotate this DB.

Rollback restores prior executable source/policy and preserves the **current**
evidence DB, orders, fills, holdings and intent journals. The forensic snapshot
is investigation evidence, never an automatic account-state restore. Prior code
ignores additive reference fields; normal SELL still uses its original ledger.

For this approved release use `run_aws_release_handoff.py --retain-candidate-weights`
with the exact branch ref and existing full-handoff gates. This retains verified
numeric weights after the standard tool-free model review. Do not substitute
`--reuse-installed-profile`. Afterward compare actual source, active/consumer
profile fingerprints and newly generated long-term identity v4; inspect
`review_entry_evidence.py --status` and a normal close/candidate capture.
Keep pre-existing pauses intact. No validation BUY is permitted.
[Contract](../strategy_memory/entry-evidence-and-performance.md) and
[release evidence](../daily_history/2026-10-30.md) own the detailed checks.

## Prepared operator handoff (October 15)

For the user's requested final-command workflow, the existing
`scripts/run_aws_release_handoff.py --prepare-only --prepared-dir NEW_DIRECTORY`
prepares the current decision profile, advisory holdings receipt, source bundle
and target-version handoff script. It uploads and verifies these inputs but
does not invoke source handoff, stop services, change BUY fences or install an
activation timer. Stage-only is a deployment and must not be used as preparation.

The wrapper returns prepared-handoff.json and its SHA-256. The operator invokes
the same wrapper with `--execute-prepared RECEIPT --prepared-sha256 SHA`.
It checks the sealed files, exact target ref and current completed KRX session,
then invokes the existing verified-FD handoff with the sealed options. Full
preparation includes `-- --require-live-orders`; no manual Compose shortcut is
needed. If the session or source changes, prepare again. Deployment failures
retain the existing rollback evidence/BUY fences; never erase order journals.
Source-ready flags and successful preparation do not establish runtime success.

A full deployment cannot pass between the regular close (15:30) and the end of that
day's post-close collection: the latest completed session advances while the
premarket receipt still names the prior session, so `verify-anomaly-v2` fails
(`premarket data receipt mismatch: expected_as_of_date`) and rolls back with brakes
retained (2026-11-11 15:32). Deploy before 15:30 or after the post-close receipt is
`ok`. A deployment after the evening plan retires it; the scheduler's 18:05–23:00
close tick and the 07:30–09:01 morning catch-up rebuild it from the same session.

Last updated: 2026-10-14 KST

Public-only source promotion requires a healthy public API, all four existing
services running, and no OOM failure in the three private services. The
publisher's own health is re-proven on the new container by `up --wait`, so
an unhealthy publisher stays replaceable for its own fix (2026-11-24).
The publisher is the intended OOM victim (+500) and the handoff recreates it,
so its own retained OOMKilled flag does not block replacement (2026-11-24: the
flag from a killed 11/23 evening upload blocked the handoff and the next
morning publication reinstalled the previous UI). Private health remains visible
in before/after receipts; a prior account-refresh failure or normal recovery
does not by itself block replacement of only the publisher. Private container
identity, image, start time, restart/OOM evidence and host configuration remain
exact preservation checks. Full private-runtime deployment keeps its own gates.

## Evening schedule: post-close upload vs. trading research (2026-11-25)

The post-close 19:00 exact-data retry runs about 80 minutes, so its Pages
upload lands near 20:30. On 11/09 (19:19 start) and 11/23 (19:16 start) the
upload was OOM-killed at 20:36 while the trading scheduler's preclose outcome
review (then 20:30) was allocating in the shared `kstock.slice`. The killed
upload left `public_deploy_verification`, which held every later post-close
until the scheduler fix `86aa207af`: a later successful upload from the other
event now releases that hold without re-uploading the older bundle.

With user approval, the three research-only trading-scheduler jobs moved out of
that window through `linux_autotrade.env` (image and code unchanged):
`KIWOM_PRECLOSE_OUTCOME_AT=21:40`, `KIWOM_EXECUTION_COST_LEARNING_AT=21:50`,
`KIWOM_PAPER_50M_AT=22:00` (windows still end 23:30). Applied 2026-11-25 00:10
by recreating only `trading-scheduler` with `--no-build --no-deps --wait` from
the installed `COMPOSE_FILE`; image, memory, cgroup parent and OOM score, and
the other three containers were unchanged. Rollback: restore
`/home/ubuntu/kstock-deploy-backups/evening-shift-20261125/linux_autotrade.env.pre-evening-shift-20261125` and recreate the scheduler the
same way. Receipts: `tmp/runtime-operations/evening-shift-20261125/`.

## Short-sale absence policy (October10)

Verified empty or stale per-symbol `ka10014` histories no longer block the
morning pipeline, publication, site harness, or operator scoring reader merely
because recent short-sale coverage is below90%. Missing quantities and scores
remain null, every active code remains in the full-universe snapshot, and the
anomaly page shows collected / universe counts independently of search results.
Even zero collected codes may be published when verified empty/stale responses
exist; an all-source/API failure is not a valid absence snapshot. Authentication
and read-only authority failures propagate, omitted/malformed REST list fields
remain errors, and per-symbol diagnostics retain reason, row count and latest
source date. Source/schema/freshness, count and membership/fingerprint integrity,
paired artifact checks and the separate lending coverage policy remain intact.
An explicit positive short-coverage floor is a special-run option, not the
production default. Missing short evidence never creates a loan-only score.

This is a server/data change, not UI-only publication. Use the ordinary guarded
source handoff with a fresh successful AI profile review, exact canonical source,
BUY fences, order/account reconciliation and rollback evidence, then verify the
ordinary publisher's actual receipt. Rollback uses that handoff's saved prior
source/images/profile and artifacts; do not remove BUY brakes on an uncertain
rollback. Restoring the old source also restores its90% short gate. Live anomaly
penalty stays shadow/0, and execution safeguards are unchanged.

### October11 recovery and publication integrity

The actual public post-close release succeeded despite per-symbol short-sale
absence. Public and private completion still require separate receipts. The
later private rollback matched real historical pre/post/rollback and fresh
current STOPPED receipts; recovery retained all BUY fences before the next
normal full source handoff. Uncommitted host Compose edits must be preserved,
not silently discarded or exempted from source-identity checks. The October11
memory-limit delta is preserved under the failed deployment backup as
`external-compose-preserved.*/compose.yaml` and `compose.patch`; it is not
implicitly adopted into the reviewed release.

Quarantine removes a rejected stock's exact stored chart-analysis artifact
alongside its index reference before sealing. Otherwise a manifest-complete
download differs from a production tree containing undeclared files. A UI-only
release may reuse the actual hash-verified production cache but must never
ignore this mismatch or fabricate inventory entries for rejected stocks.
Final-audit output, original EXIT status and received deployment signals stay
in the existing deployment/source-handoff evidence logs. The earlier late
failure had no original exit/signal receipt, so interruption is only a
hypothesis; the monitoring-restore HTTP500 was a separate rollback failure.

## Collection and dated-order repair

The publisher checks the canonical event's validated successful receipt even when
its per-day completion marker is absent (for example, recovery finished while the
scheduler was already running). It adopts that result into its ordinary status and
completion marker instead of launching collection/publication again. Failed,
unfinished, future-dated, stale or integrity-invalid artifacts are not adopted.
Before the conditional19:00 provider-lag reconciliation, it also recognizes a
successful collection actually started after that clock; slow publication of an
earlier collection does not substitute for the late-data check. Private trading
readiness, clock windows and order permissions are unchanged.

### Optional public chart archive (2026-10-04)

Keep the current 8 GB host and 06:20/16:20/conditional 19:00 owner. After a
successful public publication and due regular actions, the public-only morning
scheduler performs a bounded sequential chart-history pass. Its own compressed
archive is under `cache/public-chart-history`; recent trading daily files are
read-only inputs. Partial/failure receipts stay informational and cannot turn a
completed publication into a failure. The next export publishes verified history.

The child RSS monitor stops optional work above 700 MiB; its 0.5-second sampling
is not a cgroup hard cap. Available host memory below 2 GiB defers/stops this
optional work. Disk free space below 10 GiB is a warning, not a service shutdown.
Before a symbol, reserve at least 256 MiB or twice the current public JSON tree
plus 64 MiB, whichever is greater, for replacement/recovery. Insufficient space
defers history. This is a bounded workspace estimate, not proof of total peak
host capacity. Do not make daily copies of the complete archive.

The 2026-10-04 pilot tried 20 scanner members: 19 passed, one was quarantined;
60 REST pages, 17.02 seconds, measured child peak RSS 117.19 MiB, compressed
archive directory 466,400 bytes. All canonical daily files and latest scan
matched their pre-run SHA-256. This observation excludes concurrent peak load;
measure later receipts rather than treating the pilot as a whole-host guarantee.

Owned backup dry-run with the existing keep-three policy found only three
matching deploy generations and reclaimed zero bytes. Manual backups and other
projects are preserved. Shared Docker prune is outside this task. The separate
USED WEB prompt is `used-web-storage-handoff-2026-10-04.txt`; it is not sent by
this task. Use the public-only data/source handoff and ordinary full publication,
not the UI-only completion lane, for this change.

Collection validates the clean image-owned source, main branch, HEAD and input
integrity without treating a cached origin/main ref as current GitHub truth.
Scheduled production publication and upload retry use the immutable installed
source admission described below. Manual source promotion still verifies actual
remote main. A stale local remote ref is never evidence of current GitHub identity.

The standalone cache-only publisher projects only the installed repository
read-only key/verified-host mounts and strict `GIT_SSH_COMMAND` from the managed
`public-source.compose.json` into `public-release`. It first verifies current
canonical main using that existing identity. No private environment, broker
mounts, memory policy or service settings are copied. The temporary auth-only
overlay is removed on exit; keys remain external and read-only. Without an
installed managed reader, the normal unauthenticated Git check still applies and
private repositories fail closed. Never trust a stale origin/main or waive auth.

The full private handoff retains BUY fences, scheduler stop, engine quiescence
and exact pre/post account and working-order receipts. Before the pre receipt,
`enrich_private_handoff_history.py` runs from the newly built sealed image with
live orders disabled. It verifies freshly resolved broker account identity and
applies dated terminal evidence through canonical OrderStore. The target client
must then pass its actual account/journal preflight and WebShell account prepare
before the ordinary receipt gate; an old ready flag is never synthesized. The
old API is stopped after its control snapshot, and the helper owns the canonical
runtime lock during reconciliation. No journal keys are
deleted, replayed or reclassified. The enriched report remains private in the
existing backup directory. Normal coherent-image rollback remains available;
uncertain old-runtime reconciliation retains brakes rather than fabricating a
terminal outcome.

The full source handoff and ordinary activation staging check non-interactive
systemd permission before altering source or pausing trading. The order-store
permission step uses the existing runtime identity when it already owns the
file. A rollback that recorded boot-guard absence can use the existing
current-state reconciliation path after root verifies the restored effective
systemd state, if its historical pre-handoff receipt is missing. Recovery
preserves the original failure evidence and retains the BUY and scheduler brakes
until a verified source handoff restores normal operation.

## Bounded public source admission

Scheduled startup/morning/post-close publication uses the immutable installed
image commit plus the existing clean-source and sealed data/dist/browser guards.
A newer remote main does not revoke an installed collector's daily publication
authority. Manual/UI source publication and promotion still require current
canonical main. The existing scheduler retries only a sealed failed upload during
market hours, under the existing pipeline lock; it never starts collection there.
Successful retries require deployment URL, production markers and asset hashes.
An upload timeout or uncertain read-back stays unresolved and cannot be retried
as another publication automatically.
Upload-only retry is bound to the original pipeline start session. Retry finish
timestamps do not extend an old release into a new trading day; the existing
scheduled collector handles the new session. During publish-only intraday checks,
an older receipt still cannot start collection. Dist mismatches are never uploaded.

When main also contains undeployed private changes, the explicit
`--public-projection` option builds a derived Git tree: allowlisted public paths
from verified main, every other path from the active runtime baseline. The
receipt lists retained paths, approved main and effective image commit. This is
not a full-main runtime deployment and never advances the shared checkout or
private services. Rollback remains the saved prior publisher image and Compose
configuration. Ordinary scheduling stays06:20/16:20 with19:00 reconciliation.

Markdown agent skill notes under `.agents/skills/` count as public documentation
for the public-only path check (October29 `13fec53846`), so other chats' notes
alone no longer force a projection. Executable files there stay private. The
handoff runs from the AWS checkout, so this applies after the next full deploy.

Until a projected commit is integrated into canonical main history, ordinary
UI/full-release ancestor checks cannot use it as their ancestry base. Scheduled
data-only publication from the installed image remains independent. When
rejoining main, import the exact image-owned projected commit and verify its
parent, complete tree and existing proof against the baseline and approved main.
If that approved main is already in current main history, record an integration
merge that preserves current main's tree exactly. The standard bundle then
contains the deployed commit and both existing ancestor checks pass naturally;
do not relax the gates or relabel the derived commit. October14 merge `f2b6e0724`
used this path and passed the actual parent/child gates on AWS without activation.

Since November 13 (`528b1b16b`) the full handoff no longer needs that manual
merge for the morning-pipeline service. When its runtime revision is not a main
ancestor, `aws_public_source_snapshot.py --verify-runtime-projection` reads the
projection from the server import store and admits it only if both recorded
commits (approved main, retained private runtime) are ancestors of the target,
its parent is the retained runtime, its public paths equal approved main and its
private paths equal the retained runtime. Any missing object or difference still
refuses. Transient account reads (timeouts, 408/429/5xx, rate-limit codes) are
retried three times within one minute. Real reconciliation mismatches still fail
at once.

The UI-only lane (`run_public_ui_release.py`) reuses production data
byte-for-byte, so since November 14 it blocks only paths that build the static
site or compute public data (the existing sensitive list, public paths and
`ui-shared/`). Private runtime paths such as `domains/execution/`, deploy
scripts and `tests/` no longer block a UI release.

An ad-hoc `--reuse-current-cache` republish must use its own `--status-path`
under the operation's evidence directory. Do not use `linux_pipeline_morning.last.json`
or another canonical collection event receipt: private trading readiness consumes
those files, and an in-progress cache-only receipt can trigger its data brake.
Keep the genuine collection receipt in place while publication is verified.

The existing `run_aws_public_source_handoff.py` accepts an optional
`--wait-for-idle-seconds` admission budget. Default zero preserves fail-fast
behavior. A finite positive budget waits for the same deployment/runtime/pipeline/
heavy-work locks in the same order, with one shared monotonic deadline. It never
interrupts an owner, removes a lock, starts another collection, or schedules a
new service. Timeout releases acquired locks without source/service mutation.
This repairs repeated ordinary publication retries starving an approved public
source promotion. Exact canonical-main/bundle checks, healthy-service admission,
private checkout/profile/service preservation and existing publisher rollback
remain unchanged. Source promotion is not a publication receipt; verify the
ordinary owner's actual public_deploy completion afterwards.

## Four-factor release — operational

October7 authorized migration targets `candidate-four-factor-v2`: canonical
completed-session chart/trend factors replace old type/MA ranking. Initial bootstrap
recomputes the latest private scan's chart vector from daily cache in the public-api
service (no broker credentials), then uses the existing local GPT seal. Do not retain
a v1 weight seal across this model transition. Linux/Windows source identities
normalize line endings. No runtime activation is implied by a local proposal;
the ordinary full handoff receipts and rollback gates below remain mandatory.

The approved target has four services: public-api, trading-api, morning-pipeline,
trading-scheduler. `public-research-scheduler` is retired. Earlier five-service,
public replay and automatic weekly-weight passages below describe the old release.
The September 10 integrated source release keeps the source-bound `50/10/25/15`
seal and live anomaly penalty `0`. It adds structural-target RR gating, no-uplift
order sizing, fill-session/strategy-scoped rolling net-BUY accounting, a hard
`1,000,000 KRW` general order ceiling, 30-minute normal scan freshness and the
15:15 new-BUY cutoff. These execution changes require the ordinary four-service
guarded handoff; they are not a UI-only Pages deployment.

Postchecks must prove four healthy services, exact source/profile/candidate-cache
identity, broker/local working-order agreement, zero deployment-window submissions,
and restored schedules. Also inspect the next-session short-term rolling-5/20
budget receipt: same-session SELL must recycle zero, and only an explicitly scoped
filled SELL may restore its matching lane. Cancellation reconciliation must retain
the original broker order number and must not manufacture fill quantity.

Before08:20, `verify-automatic-premarket` can confirm only the scheduled next run.
Do not present that receipt alone as actual consumer agreement. Inspect the trading
API's applied runtime fingerprint, consumer state and candidate deployment identity.
The runtime loader prefers the current valid deployment seal over the legacy
active-profile file; do not overwrite that file merely because it still looks old.

`scripts/run_aws_release_handoff.py` requires successful local GPT selection from the latest
completed numeric scan evidence, uploads a hash-verified sealed candidate profile,
and runs the exact target-commit source-handoff parent from an owned verified FD.
This avoids executing an old Bash parent's five-service postchecks after checkout.
Automatic data-only runs never invoke GPT. No valid four-factor seal means no release.
The proposal rebuild records the verified completed session separately from the
scan's generation timestamp, including morning scans; stale/future/contradictory
sessions remain invalid. Input validation fails before invoking GPT. AI failure
stops before source handoff/upload and preserves the currently running release;
it never silently rebinds the prior weights to a new source. Choosing the same
numbers after a successful current-context AI review remains a valid decision.
Regression owner: `tests/test_candidate_score_deployment_profile.py`.

October 27 user-approved rule: the default preparation still runs a fresh
current-context GPT review for every source release, so the AI keeps choosing
weights from the latest completed-session market state. A sealed profile is bound to its
scoring calculation identity (`calculation_id`, the hash of
`shared.analysis.chart_factors.SOURCE_PATHS`), the premarket config fingerprint
and the score model version; its `source_commit` is provenance. Validation
accepts another revision only when that revision's scoring files hash to the
identity recorded in the reviewed completed-session context. For a release
that leaves all three unchanged, an operator may explicitly pass
`--reuse-installed-profile`; it is never selected automatically. It carries the
installed seal without GPT review or the completed-session wait; it refuses any
scoring/config/model change, which must use the normal preparation. It does not
skip upload, exact-target, BUY fence, pending-reconciliation or activation gates.
The chart-pattern TS files under `public-web/src/features/chartPatterns/` are
scoring files, so editing them is a scoring change.

Publication (`scripts/public_release_source.py::verify_remote_main`) now accepts
a commit contained in the actual remote main, not only its exact head. The
image Git directory is read-only, so the probe fetches main into a temporary
repository that borrows its objects; any probe failure still blocks publication.

For an explicitly weight-preserving source release, the same local handoff accepts
`--retain-candidate-weights`. It still requires successful current-context GPT review; a valid
proposal is recorded separately, while the current validated numeric selection and
original decision evidence remain authoritative. Missing/invalid previous evidence
blocks retention. Source rebinding changes the seal identity even when weights stay
the same. This option is not the default for ordinary source selection and does not
skip any upload, exact-target, BUY fence, pending-reconciliation or activation gate.

Deployment input preparation resolves the one running public API's exact container
and immutable image, then reads its mounted inputs in a separate `docker run`
with read-only mounts/root, no network or copied runtime environment, 0.5 CPU,
700 MiB memory/swap ceiling and128 PIDs. It does not use `docker exec` for this
large reader: an October11 preparation was killed with exit137 inside the
resident API's425 MiB cgroup while the API remained healthy. Kernel evidence
confirmed the input child, not collection or short-sale coverage, caused that
failure. Isolation preserves operating service limits; it grants no broker/order
authority and does not waive source, completed-session or GPT selection checks.

`run_aws_deploy_harness.sh` verifies the proposed seal without replacing the active
one. It backs up the old seal (or absence) in the existing owner-only deployment
backup, engages BUY fences, quiesces the engine and reconciles pending orders before
installing the new seal. Rollback restores the old seal before restoring old services.

`scripts/retire_public_research_service.py` captures the exact primary Compose
container/project/image/source and its original running state. Stop occurs only
after the pre-handoff receipt and just before public-api replacement. On rollback,
the old research image is recreated against the restored public-api namespace;
unexpected replacement containers are not touched. A successful parent postcheck
removes only the captured stopped container. Rollback images/receipts remain in the
existing bounded retention system. Never use broad orphan deletion.

Full/stage-only source handoff retains normal automatic collection/publication and
the existing guarded activation timer; do not add `--no-auto-activate` by default.
Completion still needs exact source and profile-consumer agreement, four healthy
services, zero deployment-window orders, reconciled pending orders and restored
automatic schedules. A source/profile or authority mismatch remains fail-closed.

The trading scheduler publishes its completed autotrade observation before profile
application and other scheduled work. Both `started` and `already_active` carry
the boolean trading-data readiness consumed by the deployment harness. Heartbeat
freshness alone does not establish readiness. A false result preserves the data
BUY pause; a missing observation still fails deployment and retains recovery brakes.
This status correction does not change order gates or treat an unfinished start
request as a completed observation.

R2 migration is disconnect-first: new manifests contain no simulation descriptors,
summary, candidate-weight policy or replay references. Do not delete old R2 objects
during this release. After the rollback generations that reference them expire,
enumerate their exact keys and delete only the reviewed, unreferenced inventory.
No recursive prefix purge and no fixed elapsed-time guess replaces that check.

## Definitive REST rejection recovery (September 24)

Broker rejection responses now pass through the durable result recorder. A matching
reservation becomes `REJECTED` with its response retained; its idempotency and
authority keys remain consumed. This terminal row does not block handoff or later
independent orders. HTTP timeout/server error, malformed or contradictory responses,
and persistence failures remain unresolved and cannot trigger automatic replay.
The journal extension is transactional and retains the v1 columns/indexes and version
for the previous runtime's rollback reader; the added evidence column has a default.
Back up SQLite using its backup API before operator repair of existing reservations,
preserve the local rejection evidence, and reconcile fresh broker/account evidence
behind STOPPED and both BUY/scheduler fences. Do not invent a broker order number.
Pre-submit account/final-guard failures remain fail-closed reservations; this change
does not reinterpret them as broker rejections.

The existing server schedulers own daily execution. The Codex thread heartbeat
`kstock` checks outcomes at 09:00 and 19:00 KST, reports actionable failures/recovery,
and does not duplicate an active pipeline or authorize changes to trading state.

A full four-service deployment now resumes a recent failed public publication before
the final all-scope audit, after coherent target images and exact private reconciliation.
It shares the scheduler's collection-resume eligibility and runs the canonical production
pipeline synchronously behind BUY fences. It cannot skip source/seal/publication gates,
turn stale or failed collection into an implicit full collection, or waive the final audit.

## Purpose

This document owns current-host runtime, deployment, snapshot, token, audit,
and rollback policy. Start with the [current production host](#current-production-host)
before using a transport or deployment command. Trading meaning and strategy clocks belong in
`docs/strategy_memory/trading-operations-strategy.md`.

## Runtime Ownership

Current ownership is N95 `NUCBOX_G3S` / `KstockUbuntu` at
`/home/ubuntu/Kstock`; AWS KSTOCK remains fenced. Use the
[current host contract](#current-production-host) for paths and restart owners.
The dated AWS measurements below are retained historical evidence.

### Daily-factor cache and retained capacity evidence

`domains/rs/daily_lead_lag_cache.py` stores disposable, atomic date/official-industry
factor results in `cache/daily_lead_lag` (the existing `/app/cache` runtime volume).
Daily collection still runs. A new date requires new factors; identical historical
dates do not repeat pairwise lead/lag work for every deployment or weight candidate.
Weight optimization still reruns ranking, BUY/SELL and portfolio/cash accounting.
This does not require a local PC for every release, but a cold server cache still
pays the initial calculation cost.

Tape receipts include actual OHLCV prefix hashes and calculation-source identities.
Identical inputs reuse the sealed release. Default incremental preparation repairs
a same-session correction into a new content-keyed release after existing history
and price checks; the old release remains intact. `reuse-only` cannot rebuild, and
stale bootstrap output cannot silently pass as current. Cache corruption/write
failure falls back to computation, never a readiness bypass. Roll back with a
previous coherent code/data/profile release; never mix models or delete the shared
cache merely to force deployment.

Public API static/in-memory bases and summaries now carry per-symbol consumed
OHLCV/metadata hashes and a replay calculation identity, including imported price,
signal, plan and anomaly formula sources. Input checks use the actual loader's
daily directory and memoize by file revision; unchanged requests do not refit
daily factors. A concurrent source change rejects the read/build rather than
publishing mixed inputs. Public API rebuilds exclude daily bars after the current
scan's KST date. Packaged partition metadata preserves the same provenance.

This daily-factor implementation is deployed. A source-only capacity probe remains available at
`scripts/benchmark_daily_lead_lag_cache.py`; run it only in a separate resource-
limited, network-disabled container with read-only active-universe/daily inputs
and an empty disposable output cache. It measures daily factors, not a complete
historical replay or weight optimizer. Cache disk growth and full-bootstrap /
retraining runtime still require evidence before rollout.
On September 7, the isolated actual AWS probe completed 1,983 symbols / 345
industries / two dates in 669.498s cold and 60.651s warm, with exact result parity
and 241.95 MiB peak process RSS under 700 MiB / 0.75 CPU limits. All five original
services remained healthy. This is a daily-factor feasibility receipt only;
one-year initialization and candidate-portfolio optimization were not measured.
See `C:/DeVelop/KIWOM_Data/strategy-reviews/2026-09-07-aws-leadlag-factor-capacity.json`.
No new scheduler, order authority, private readiness relaxation or service restart
is introduced. Source-handoff enablement and private runtime recovery stay separate.

The user-approved initial historical job started at 23:54 KST on September 7:
`kstock-leadlag-bootstrap-20260907`, external directory
`/home/ubuntu/kstock-leadlag-bootstrap.kaXaTe`. The read-only source/input and
private cache/output worker has 700 MiB/no swap, 0.75 CPU, 128 PIDs, no network,
no credentials and an eight-hour timeout with no automatic restart. The current
input cannot seal as September 7: two stocks retain only 120 bars and lag the
modal date. Research copies restore older rows from an existing backup only
after exact overlapping OHLCV equality, then retain every member through the
latest common observed date, August 31. This does not repair live data or create
a current-session deployment artifact. Full tape generation precedes the existing
63-session research-only weight search; neither stage promotes or deploys.

Inspect `docker inspect` state/exit/OOM and `docker logs --tail 20` for that exact
job, plus `results/research-status.json`, `results/prepared.json` and
`results/weight-validation.json` under its external directory. `work/` holds
sealed input and original/backup/derived lineage. Partial fixed factors remain in
the private `cache/daily_lead_lag`; an interrupted tape is not a valid release.
The stage receipt alone cannot prove completion after a kill. Live source and
the five existing services stay untouched; remove this one-off container only
after collecting its terminal receipt. No follow-up automation was created.

### Automatic weights versus automatic publication

Weekly37-grid selection is suspended. The08:20 consumer validates and applies the
source-bound GPT deployment seal. `scripts/export_trading_parameter_defaults.py`
publishes its sanitized four-factor projection without changing the private runtime
or reselecting weights. Old weekly artifacts cannot replace the deployed seal.
Collection/export retains its release checks but publishes no simulation inputs or
browser candidate grid.

The isolated partitioned report does **not** write those canonical promotion
artifacts: `run_partitioned_internal_parameter_shadow.py` fixes promotion, live
apply, runtime connection and orders to false. Initial research completion is
therefore not automatic weight adoption or new-model site deployment. A valid
evidence handoff into the existing canonical lane and a coherent source/data
rollout remain required; do not create a direct research-to-live override.
GitHub source handoff is a third, independent setting and remains disabled.

### Scheduled owners

| Owner | Responsibility | Must not do |
|---|---|---|
| `morning-pipeline` | 06:20 and 16:20 public collection, validation, static build, Cloudflare Pages deployment; one conditional 19:00 exact-session reconcile | Run the weight-grid research loop or submit orders |
| `trading-scheduler` | Private 08:20, 08:40, 09:01, 13:50, 14:40, 18:05, and 20:30 events | Run the multi-hour public pipeline |
| `trading-api` | Private account, position, order, strategy, and broker adapter state | Export private state into public JSON |
| `public-api` | Read-only public projections | Load broker credentials or execution services |

`KIWOM_LINUX_EMBEDDED_TRADING_EVENTS_ENABLED=0` keeps the public scheduler
from duplicating private trading events. `morning-pipeline` also overrides both
`KIWOM_LINUX_PIPELINE_RUN_ON_START=0` and
`KIWOM_LINUX_AUTOTRADE_RUN_ON_START=0`. Prior failures do not override those
settings because `KIWOM_LINUX_PIPELINE_RECOVER_ON_START=0`; a container
recreation waits for the next 06:20/16:20 schedule instead of launching an
unrequested collection at startup. Set the recovery flag to `1` only for an
intentional immediate retry after the underlying failure has been fixed.

## AWS Boot Automation Contract

The AWS boot owner is `deployment/kstock-public-pipeline.service`. Despite the
legacy service name, its `ExecStart` runs the full checked-out Compose stack with
`docker compose up -d --no-build --wait` under `tmp/aws_runtime_recreation.lock`.
That stack must include `public-api`, `trading-api`, `morning-pipeline`,
and `trading-scheduler`.

`morning-pipeline` owns the public data and Cloudflare Pages release cadence. In
the production Compose path it must not pass `--skip-deploy`, and it must keep
`KIWOM_LINUX_EMBEDDED_TRADING_EVENTS_ENABLED=0` so public deployment never
duplicates private trading events.

`trading-scheduler` owns the private engine clocks. It may start or recover the
short-term and long-term lanes only through their existing readiness, pause,
commit, account, reconciliation, idempotency, and explicit live-confirmation
gates. Repository defaults and public deploys must not silently turn live order
authority on.

Local workstation URLs such as `http://127.0.0.1:8000/autotrade` are operator
verification aids only. They are not AWS boot, deployment, or live-readiness
receipts.

The ordinary `morning` event may start or retry only before the existing 08:40
autotrade start clock. Once private trading owns the day, an aged scan does not
start another full public collection; it waits for the existing 16:20
post-close event. Explicit startup recovery remains a separate operator-owned
path. This prevents public REST token and CPU work from competing with live
quotes, position monitoring, and the 14:40 preclose rerank.

Private account readiness is not a public-pipeline success condition. At the
08:40 autotrade clock, `trading-scheduler` may health-check and reconnect the
private gateway and refresh account/order/position caches even when the current
public pipeline artifact is failed or missing. That path still requires the
explicit Linux autotrade and live-confirmation flags and is disabled by the
scheduler pause file. A failed public trading-data pipeline must keep new BUY
paused, but it must not stop an already active engine from obtaining live quotes
and monitoring existing positions for protective SELL decisions. The daily
refresh marker is revalidated against connected, resolved-account,
financial-snapshot-ready gateway state; failed refreshes use their own cooldown
and do not consume the engine-start retry.

The October14 main correction separates daily prerequisites from individual BUY
freshness. It is tested but not yet deployed to the private runtime. A complete,
successful same-KST-session trading-data checkpoint remains usable after240
minutes when required stages, exact tradable membership, anomaly receipt/schema/
hash and provider-session checks pass. Future or prior-session timestamps,
failed stages, incomplete membership and invalid anomaly evidence still fail
closed. The full morning snapshot is not rewritten by intraday refresh: the
existing API saves targeted rows to `latest_scan_partial.json` and overlays only
newer row timestamps at read time. The engine still requires each ordinary BUY
row to be within30 minutes and a live quote; this daily checkpoint alone cannot
make stale candidates executable. Public publication retains its existing age
limit. No new timer, collector, service or configurable freshness limit is added.

The public partitioned feature tape is simulation/site output, not a trading
data stage. Its failure cannot block live monitoring or contaminate trading
readiness when the daily, scan, anomaly, long-term, and exact membership gates
are coherent. Scheduled `startup`, `morning`, and `post_close` runs may reuse a
last-known-good tape only under the bounded exit-42, no-order-authority, exact
identity, coherent-count, mismatch, and age checks. Manual runs remain strict.

In live-order mode, current-price reads must reuse the REST execution adapter's
verified OAuth token. The read-only market-data delegate remains available for
daily bars but must not issue a second token for live quotes inside the trading
process. A separate collector token failure remains a collection failure and
retains the scheduler-owned BUY pause; it does not justify stopping position
monitoring or manually releasing the pause.

Staged activation may finish while the scheduler has re-engaged a data pause
only when the engine is real, active, and non-stalled, the durable brake is
released, and the API pause has the exact owner
`linux_autotrade_scheduler` and reason `public_trading_data_not_ready`. Any
other pause owner/reason combination remains an activation failure.

### Candidate profile selection and public export

The public research scheduler and its26-combination cache are removed. No public
simulation API or replay artifact is requested by collection, export or UI checks.
Public export consumes the source-bound four-factor deployment seal without writing
the private runtime profile.08:20 owns the dated runtime application. Profile and
consumer fingerprints must agree; an old weekly result cannot replace the seal.

For the initial schema transition use the existing staged preparation boundary:
source handoff in `stage-only` (keep its automatic activation timer), then a single
canonical collection/scan/public build-and-deploy run with live order flags forced
off and the normal startup pipeline receipt path, then guarded `activate-staged`.
Use `scripts/run_real_kstock_harness.sh startup --deploy`; it preserves credential
verification and runtime-recreation locking and writes the real startup receipt.
Do not use `deploy_cached` to migrate score semantics: it cannot generate new scans.
Do not synthesize or copy success receipts. The existing pipeline must write its
own verified receipt consumed by the normal scheduler. A source-only healthy stack
does not prove four-factor cache or Cloudflare deployment completion.

### Preserved private research worker (automatic selection suspended)

The worker below remains available for later offline research. It is not scheduled
to choose or promote candidate weights in this release.

- The Sunday short-term weight search and first-session catch-up are launched
  by `trading-scheduler` as bounded child workers. The long-lived scheduler
  does not build the replay input or evaluate the 37 profiles (36 configured
  combinations plus the checked-in fallback) in its own
  process, so the research RSS is reclaimed when each child exits. Catch-up
  builds the semantic input in one child before the parent claims the exact
  evidence fingerprint, then runs the search in a second child only when the
  coordinator authorizes launch.
- The child receives only a small runtime environment allowlist. Broker,
  account, AWS, and Cloudflare credentials are not inherited, and all live
  execution flags are forced off. This is a process credential boundary, not
  an OS-user or mount sandbox; the worker still runs as the scheduler's user.
- A timeout, non-zero exit, malformed result, or failed report leaves the
  Sunday marker absent or the catch-up state failed and preserves the
  checked-in fallback path. Weekly parameter calculation never grants order
  authority.
- Reference-mode input inspection no longer reparses the replay into expanded
  observation dictionaries. The recent-window harness materializes only the
  latest 63 completed sessions, and canonical evidence hashes are streamed
  without constructing one large JSON string.
- On the local 946-symbol sealed replay, the complete 36-profile run selected
  normally at 287.01 MiB peak RSS. This is local engineering evidence, not an
  AWS 2,000-symbol capacity approval; the archived 2,000-symbol reference
  remains restoration-only until a separate shadow capacity gate passes.

### Maximum-safe partitioned research schedule

- Sunday 12:30-20:30 KST: `morning-pipeline` may start one maximum-safe
  current-membership research child after the public and outer-weight research
  windows. It targets up to 2,000 classified symbols, accepts a smaller safe
  count, stores no output inside the production checkout, and partitions every
  child tape at 1,000 symbols or fewer.
- The child receives the external Kiwoom read credential only through its
  owner-only mounted credential file. Broker order, account, R2, Pages,
  Cloudflare, and AWS credentials are stripped, and every live execution flag
  is forced off. The output root is the external `/research/automated` mount.
- Capacity gates require at least 768 MiB host `MemAvailable`, terminate above
  700 MiB child RSS, and stop at the earlier of the eight-hour timeout or the
  end of the Sunday window. The shared lock makes the 21:00 internal canary
  defer instead of competing for memory.
- One global date-level TOP-N and one portfolio are evaluated after merging all
  storage partitions. Partition returns are never added or averaged. The
  sealed result always reports `live_apply_allowed=false`,
  `promotion_allowed=false`, `runtime_connected=false`, and
  `orders_authorized=false`.
- A failed or negative run leaves the success marker absent and retries only
  within the normal bounded window. It is reported as a research warning, not
  as proof that the active trading engine is unhealthy. No R2 publication
  is attempted because production has no feature-preview R2 credential store.
- Current membership is not PIT membership. This lane cannot expand the public
  site, simulation pointer, runtime profile, execution allowlist, or broker
  order universe. Rollback is disabling
  `KIWOM_PARTITIONED_RESEARCH_ENABLED`; the existing sealed execution and
  bounded internal-sample paths are not rewritten.

## Snapshot Policy

- `cache/latest_scan.json` is the canonical recommendation snapshot.
- `cache/latest_scan_preclose.json` is a near-close refresh, not a replacement
  for the canonical public snapshot.
- `cache/preclose_rerank/YYYY-MM-DD.decision.json` is the immutable daily
  current-price rerank decision.
- `cache/preclose_rerank/YYYY-MM-DD.outcome.json` stores next-session evidence.
- Private account, position, order, and long-term engine state stay outside
  public exports.
- Do not delete all caches to fix one stale or corrupt artifact. Resolve the
  exact file, preserve the last good public deployment, quarantine corrupt
  data, rebuild the smallest affected layer, and verify counts and timestamps.
- A pipeline failure must not replace the last good Cloudflare Pages release.
- A short public-chart fallback must not truncate longer verified daily history
  or append dates after the requested cutoff. Historical public replay may reuse
  an integrity-checked tape with its actual as-of/age when the existing partial
  calendar-lag fallback applies; age alone is not a whole-site release gate.
  Current-session trading readiness and profile adoption remain independent.
  During source handoff the scheduler uses the existing transition marker to
  defer retries without overwriting successful collection/resume evidence.
  An in-progress public build/export/upload is not a trading-data failure:
  the private scheduler rechecks the completed collection checkpoint using its
  actual completion time, required stages and current sealed inputs. It never
  changes the public run to successful or infers readiness from progress alone.
- The active universe count is read from the current common reference. Public
  static scan, cache scan, anomaly public/private snapshots, and the execution
  allowlist must have exact code membership and fingerprint parity; no fixed
  count is a deployment contract.
- Current anomaly publication is a paired public/private contract. v3 carries
  the `ka10014` short trade fields plus the `ka10015` total-value denominator;
  v1/v2 remain readable compatibility artifacts with legacy short-ratio/lending
  meaning.
  A partial public/private write is not usable and keeps automatic BUY blocked.
- Current live candidate consumers still cap anomaly deduction at zero in
  `shadow` mode. A fresh v3 pair makes the evidence observable; it does not by
  itself authorize non-zero live ranking changes. Rollback is `shadow` plus
  `live_max_penalty=0`.
- Kiwoom short-sale/lending data can publish one completed KRX session behind
  the daily/scan close. Pipeline reuse and private trading-data readiness use
  the existing `ANOMALY_MAX_PROVIDER_SESSION_LAG` bound of one session. Exact
  paired hashes, receipt identity, schema, membership and wall-age still apply;
  daily/scan and required collection-stage freshness remain separate checks.
  The receipt's `trading_session_ready=false` means the anomaly pair has a
  provider-date lag, not that the canonical trading-data validator failed.
  A validated pair does not itself authorize orders: account, source/profile
  consumer, prices, budgets, risk and execution authority remain mandatory.
- A successful lagged 16:20 publication is complete for the public lane and
  must not trigger a full retry every 15 minutes. At 19:00 KST the scheduler
  makes one bounded same-evening reconciliation attempt. Exact data is
  republished when available; otherwise the next 06:20 run remains the ordinary
  premarket recovery point and revalidates the bounded provider lag.
- After a successful AWS deploy, the harness keeps the newest one timestamped
  rollback image tag per service and removes exact KSTOCK-owned older rollback,
  completed prebuild, public-source, and retired one-off tags. It does not run
  unbounded host-wide image or builder-cache pruning because AWS is shared with
  USED PICK. The November17 storage recovery adds a separate bounded path:
  `prune_kstock_docker_artifacts.py --mode storage --execute` removes only
  untagged, unreferenced images and unused builder cache older than seven days.
  It preserves every tag, every running/stopped container image, retained
  recovery image IDs and unresolved transition markers. It reuses existing
  deployment/runtime locks and refuses active builds or another handoff.
  The existing host browser-reconciler tick attempts this maintenance only when
  filesystem free space falls below 10GiB; no additional timer or scheduler was
  created. Its installed helper runs as the project owner. A failed/busy cleanup
  is recorded in the existing service journal and does not stop the browser or
  trading runtime. Before image builds and public collection, the same capacity
  floor rejects new heavy writes while retaining the last published site.
  Public projections include the shared helper for the disk-only admission;
  importing it never invokes Docker or cleanup inside the publisher.
  The cleanup receipt in
  the deploy log records before/after Docker usage, reclaimed disk bytes, and
  cleanup duration. Running container images are never force-removed.
- A successful public-source-only promotion runs the same exact KSTOCK image
  cleanup after its transition marker is cleared. It keeps the newest public
  rollback tag while removing completed content-addressed build aliases. A
  subsequent full deploy removes that older public-source rollback because the
  full deploy has sealed its own replacement rollback generation.
- The immutable source revision label is applied after dependency installation
  in the Dockerfile. A source commit change must rebuild copied application
  code and the receipt, but must not invalidate apt, pip, or npm dependency
  layers.
- A full-universe replay larger than 24 MiB is deterministically gzip-packaged
  as one hashed artifact before upload. Cache-only release first verifies the
  prior sealed tree, atomically swaps only the packaged tree, writes a new
  receipt, and then reruns strict quality validation. Browser decompression and
  JSON parsing occur inside the replay Worker; no symbols or observations are
  removed. Any public artifact still above 24 MiB fails before Wrangler starts.
- `scripts/public_r2_release.py` verifies the sealed replay and creates
  deterministic content-addressed gzip shards plus a canonical receipt. It is
  still local-only. `scripts/upload_public_r2_release.py` is the separate
  one-shot publisher: every object uses `If-None-Match: *`, then exact
  `HEAD`/`GET` byte, header, metadata, and SHA-256 verification; the receipt is
  uploaded last. It has no delete, copy, overwrite, or Pages pointer operation.
- The APAC Standard bucket `kstock-public-data` and GET/HEAD CORS for
  `https://kstockclock.com` and `https://www.kstockclock.com` were created on
  2026-08-08. `data.kstockclock.com` is connected and enabled; Cloudflare
  ownership and SSL are active. The first sealed 946-symbol release contains
  ten shards plus its receipt under release ID
  `4ce9a6b6d2f7e1f52b803dc69ad5404cee2408b807c683e0daf9a01d910f8c0b`.
  All eleven objects were create-only uploaded, then verified through the
  anonymous custom domain for exact bytes, headers, and SHA-256; the receipt
  was written last. The first canary used a secret-protected temporary Worker
  bound only to this bucket and release prefix because the operator was mobile.
  Its R2 `put` used `If-None-Match: *`, and the Worker was deleted immediately
  after verification. Permanent R2 credentials were not copied into the repo,
  chat, build environment, or trading runtime.
- Production Pages activated sealed R2 release
  `60dc72a2e8db9d747dc4a8831ce42c4cd3e459b70b323378dfc9f2bb52c088c6`
  in deployment `e24fc90c-b79c-4cf5-bdb6-bf7815863d9c` on 2026-08-10. The
  public simulation worker fetches and verifies ten shards sequentially and
  restarts from the full Pages replay on any shard failure; if both lanes fail,
  the existing static summary remains available. Production browser evidence
  confirmed all ten R2 requests, zero Pages replay requests, and zero public
  simulation API calls. The Pages manifest remains the only release pointer.
- R2 S3 credentials belong only in an ignored copy of
  `public_r2.env.example`; never add them to `public_pipeline.env`, broker/AWS
  credential files, build subprocesses, or chat. The one-shot CLI requires
  that file through `--credential-file`, accepts only its narrow R2 key set,
  forces EC2 metadata lookup off, and binds `--bucket` to the configured bucket.
  The producer remains capped at 1,000 symbols, so the archived 2,000-symbol
  reference is still blocked pending streaming browser support and
  target-capacity shadow evidence.

## Kiwoom REST Token Policy

Kiwoom error `8005` means the access token is no longer valid even if a local
expiry timestamp says otherwise.

- Read-only requests may invalidate the cached token, obtain a new OAuth token,
  and retry exactly once.
- Order submit and cancel requests must never be replayed automatically after an
  ambiguous response or token error.
- Submit/cancel ambiguity is reconciled through order/account reads and the
  durable order journal.
- Authentication endpoints return a structured fail-closed response; token
  failure must not become an unclassified HTTP 500.
- The daily account-refresh marker is only a rate-limit hint. The scheduler
  revalidates passive gateway connectivity, resolved account, and financial
  snapshot readiness before accepting it; token/account degradation forces a
  new refresh even when that day's marker already exists.
- A successful HTTP status with an empty, HTML, or otherwise non-JSON token
  body is an authentication protocol failure. Read-only OAuth retries are
  bounded and diagnostics record only status/content type/body byte count,
  never response content or credentials.
- Docker restart is not the normal token-renewal path. The API process owns
  ordinary OAuth renewal and read-only retry.
- The container health guard may terminate only `trading-api` after three
  consecutive `8005` observations within four minutes when the engine is
  `STOPPED`, `PAUSED`, or `ERROR`, working orders are zero, and no scheduler
  pause or durable BUY brake exists. Docker's `unless-stopped` policy then
  recreates the process with the same image and external credential file.
- Self-restart has a 15-minute cooldown and a rolling maximum of four attempts
  per 24 hours. Missing engine/order state, an active engine, a working order,
  a brake, or an exhausted limit fails closed without restart.
- This recovery must never become a daily restart schedule and must never retry
  order submit or cancel.

## Credential Persistence Policy

The production App Key and App Secret must not depend on a file inside the Git
checkout.

- The canonical host file is
  `~/.config/kstock/secrets/kiwoom.rest.env`, mode `600`, inside an owner-only
  directory.
- `~/.config/kstock/runtime.env` contains only the absolute
  `KSTOCK_KIWOOM_REST_ENV_FILE` path. systemd loads that file before Compose.
- `scripts/manage_kiwoom_credentials.py install` performs an atomic install or
  rotation and creates a timestamped owner-only backup before activation.
- `scripts/manage_kiwoom_credentials.py verify` rejects missing, placeholder,
  checkout-local, path-mismatched, symlinked, or group/world-readable
  credentials without printing their values.
- `compose.yaml` has no checkout-local fallback. `trading-api` and
  `morning-pipeline` cannot be created unless the external path is configured.
- `deployment/install_kstock_service.sh` and the real harness run the verifier
  before service start or audit. A reboot therefore reuses the host store, and
  a lost runtime path fails visibly while leaving the credential and backups
  recoverable.

This prevents accidental loss during source replacement or deployment. It does
not prevent Kiwoom from revoking or expiring an App Key; an operator-provided
replacement is still required in that case.

## Atomic Source Handoff

The unhealthy trading-scheduler recovery path is state-based, not a market-clock
exception. It requires a fresh scheduler heartbeat, an API BUY pause before and
after fresh complete account preparation, the same resolved account and zero
broker/local pending. It admits only the existing source transaction: durable
fences, engine quiescence, exact pre/post receipts, source identity and rollback
remain mandatory. Do not clear a stale gateway error by editing a status file
or weaken normal live health checks.

One primary-session account bundle reuses its freshly queried account list
within that request, so repeated account resolution cannot reset its completed
query set. Failed/incomplete reads still invalidate readiness. An already-active
engine now recovers explicit account errors through existing account preparation
with a 60-second request bound and the existing cooldown. It neither restarts
the engine nor resubmits orders or releases an operator-owned pause.

Never run a manual `git checkout` on the active AWS checkout while containers
still execute another commit. A new Git bundle is activated only through:

```bash
./scripts/run_aws_source_handoff.sh /tmp/kstock-COMMIT.bundle \
  refs/heads/codex/aws-autotrade-recovery \
  full --require-live-orders
```

The handoff verifies the bundle, fast-forward relationship, clean
execution-critical paths, current HEAD, and the four primary runtime revisions.
Before handoff, the services do not have to share one revision: a
read-only morning-pipeline or another independently promoted service may be
newer than the active source checkout. Each running service must still be
healthy, its OCI revision must exactly match its embedded source commit, its
rollback image must exist, and that revision must be an ancestor of the sealed
target. An unrelated, invalid, or forward-incompatible revision blocks the
handoff. After `stage-only` or `full`, all four services must again identify the
exact target commit.
The child deploy harness applies the same rule while an authenticated,
deploy-owned source-handoff marker is active. Direct harness runs without that
marker retain the stricter same-revision preflight. This prevents the child
preflight from rejecting a lineage-safe mixed runtime after the parent has
already validated it, without weakening ordinary deployments.
If an initial stage-only source handoff fails before activation, its durable
BUY-brake file can legitimately be empty while the exact stage pause token and
handoff evidence remain. A restage upgrades that empty, owned brake to a new
handoff provenance token atomically only when those receipts match; it never
releases the brake during recovery.
Automatic `deploy-YYYYMMDDTHHMMSSZ` rollback directories retain the newest
one copy by default (`KSTOCK_DEPLOY_BACKUP_KEEP`). The retained rollback source
is a verified shallow checkout of the exact prior commit instead of a duplicate
of the multi-gigabyte Git object history. Pruning runs before a
new source bundle is written and again after the backup is complete, so a full
disk cannot turn normal backup growth into a deployment outage. Named manual,
credential, DNS, and source-handoff evidence directories are outside this
automatic retention rule.
It then writes the deploy-owned scheduler pause and durable BUY brake before
changing the execution commit pin or checkout. The official four-service
`full` or `stage-only` harness owns build, reconciliation, audit, and brake
release. Failure restores the prior checkout and execution environment while
retaining the brakes for operator inspection.

### Local GPT profile and source handoff

Select the [current host transport](#current-production-host) explicitly before
invoking a source release. N95 uses Windows SSH into KstockUbuntu; an AWS-named
wrapper does not make Lightsail the default target or authorize releasing the
frozen AWS owner. The Lightsail example and GitHub-to-AWS lane below apply only
to an explicitly selected AWS destination, not the current N95 production host.

`scripts/run_aws_release_handoff.py` wraps, but does not replace,
`scripts/run_aws_source_handoff.sh`. Before source upload it attempts local GPT
selection from completed-session numeric evidence, seals the proposed profile,
and binds the immutable upload to the exact source and data identities. Public
feature-tape precomputation/transfer is no longer part of a source release.
Content-addressed Git bundles under `/tmp` are deleted after a successful
handoff. Before a new upload, owned bundle and partial-upload files older than
24 hours are pruned by exact filename pattern; a cleanup warning cannot relabel
an otherwise completed deployment as failed. While the handoff locks remain
held, Git auto-compaction uses a one-pack threshold so repeated bundle fetches
cannot rebuild duplicate multi-gigabyte pack history.

Each non-preflight source handoff also runs
`scripts/check_deployment_holdings_goal.py` against the exact target checkout.
It replays a single cash account with separate short-term 24-slot and long-term
16-slot limits and uploads an immutable receipt below
`tmp/deployment-holdings-goal-checks/<commit>/`. Structural integrity, target
source identity, arithmetic, and no-order-authority violations fail closed.
Being below or above the 30–40m goal is a scenario result, not a deployment
warning, and never relaxes score, risk, cash, price, or broker gates. The check
does not fetch or require a historical goal report. `--preflight-only` validates prerequisites but does not create
or publish this deployment receipt. The receipt keeps a 40-session daily ledger
of holdings, lane values, target range, shortfall, cash/reservations, and that
session's BUY blockers in addition to the final checkpoint summary.

For the retained AWS-specific lane, check reachability with read-only preflight:

```powershell
.\.venv\Scripts\python.exe scripts\run_aws_release_handoff.py `
  --ssh-host ubuntu@CURRENT_LIGHTSAIL_IP `
  --ssh-key $env:USERPROFILE\.ssh\LightsailDefaultKey-ap-northeast-2.pem `
  --target-ref refs/heads/main `
  --mode stage-only `
  --preflight-only
```

This validates local inputs and remote prerequisites only. It does not build,
upload, invoke source handoff, recreate services, deploy Pages, or touch broker
state.

GitHub `main` publication is not itself a production runtime activation or public
Pages deployment. `.github/workflows/aws-release-handoff.yml` provides the
optional GitHub-to-AWS lane, but it is fail-closed by default: main-push handoff
runs only when repository variables set `KSTOCK_AWS_AUTO_HANDOFF=1` and
`KSTOCK_AWS_AUTO_HANDOFF_CONFIRM=KSTOCK_AWS_HANDOFF`, choose
`KSTOCK_AWS_AUTO_HANDOFF_MODE=stage-only` or `full`, and the
`KSTOCK_AWS_SSH_HOST` and `KSTOCK_AWS_SSH_KEY` secrets are present. Manual dispatch
defaults to `--preflight-only`; a non-preflight dispatch requires the exact
`KSTOCK_AWS_HANDOFF` confirmation input. For an explicitly selected AWS
destination, source changes enter through this lane before its systemd/Compose
owners run `morning-pipeline` and `trading-scheduler`. Keep this automatic AWS
lane disabled while AWS KSTOCK is fenced; it is not N95's deployment transport.

Use `scripts/configure_github_aws_handoff.ps1` to install those GitHub
variables/secrets after the current Lightsail SSH target is known. It defaults
`KSTOCK_AWS_AUTO_HANDOFF` to `0`; enabling automatic handoff requires
`-EnableAutoHandoff -ConfirmProductionHandoff KSTOCK_AWS_HANDOFF`. Use
`-RunPreflight` first so the workflow validates SSH and remote prerequisites
before any real source handoff.

If the current Lightsail IP is uncertain, use
`scripts/discover_aws_lightsail_kstock_host.ps1` from an environment with AWS
CLI credentials. It only calls `aws lightsail get-instances`; with
`-RunPreflight` it then calls the existing release wrapper in `--preflight-only`
mode for discovered candidates.

Profile and target-parent script uploads use create-only, owned regular files and
SHA256 checks. Git bundles include the source commit and transport SHA256 in their
names because repeated Git packing may produce different bytes for one commit.
Verified uploads use0600; a foreign owner, link or altered object remains a hard
failure. Input or GPT failure blocks the new source handoff before runtime mutation.
The prior runtime/profile stays intact; it is not relabeled as a fresh AI decision.

Internal feature-tape generation and parameter evaluation remain available for
future research. `scripts/materialize_internal_feature_tape.py` materializes only
private inputs and rejects public-data destinations. Their results have no automatic
promotion or order authority in this release.

## Deployment Sequence

Public collection and partitioned tape maintenance use two distinct locks.
`linux_morning_pipeline.lock` prevents duplicate morning/post-close pipelines;
`partitioned_heavy_work.lock` is acquired only around each heavy collection
stage and by the internal tape builder itself. Tape maintenance is not a public
release stage. If a same-day run finishes daily bars, anomaly, global scan, and
long-term research but fails at a publication stage, the scheduler seals those
collection receipts and resumes publication. A missing, stale, cross-event, or
membership-mismatched receipt fails closed and permits no partial resume.

1. Acquire the deploy and runtime-recreation locks, verify rollback images, and
   build sealed replacement images while the old runtime remains unchanged.
2. Create the deploy-owned
   scheduler pause, engage the durable BUY brake, and confirm the API BUY pause.
3. Capture whether monitoring was active, quiesce the engine to `STOPPED`, and
   require the lightweight control-state to show a terminal receipt for any
   cycle that was already in flight. BUY pauses do not change SELL strategy
   meaning; the bounded runtime replacement is the only monitoring interruption.
4. Reconcile the current real account under the old runtime from the fresh
   `account_prepare` holdings/open-orders/order-history bundle. Apply terminal
   broker history through `OrderStore` before reading local pending state, then persist an
   owner-only receipt containing the account fingerprint, current KST session,
   exact holdings, broker working-order identities (number, original number,
   code, side, order quantity, remaining quantity, price, and type), exact local pending identities, and
   order-journal watermark. Missing, malformed, ambiguous, reused, or
   cross-session identity fails closed.
5. Set short-term and long-term live flags off.
6. Run the external credential verifier and back up owner-only environment
   files without copying secrets into logs or Git.
7. Confirm the intended branch, commit, clean execution-critical paths, and
   rollback commit.
8. Start the services with the new code.
9. Reconcile the same account under the new runtime before starting the trading
   scheduler. The pre/post receipts must match exactly; a broker transition
   during replacement is safe but requires a new transaction after fresh
   reconciliation.
10. Run the passive runtime audit against the already-running services.
11. Verify exact dynamic universe membership across public/static/cache/anomaly/
   allowlist and exact parameter-profile fingerprint across the active artifact,
   scheduler result, API consumer, and deploy verifier.
12. Verify public health, private health, scheduler heartbeat, token recovery,
   account reconciliation, live position count, working orders, and journal
   continuity using read-only requests.
   A passive gateway health read may use a cached financial snapshot only when
   the broker is currently connected and the cached account exactly matches the
   currently resolved account. It must not probe, reconnect, or refresh merely
   to make a container healthcheck pass.
13. If the prior engine was active or holdings/working-order obligations exist,
   restore guarded monitoring while every BUY fence remains engaged.
14. Remove the durable and deploy-owned scheduler brakes only after the audit is
   clean, then remove the API BUY pause last. Enable short-term and
   long-term authority independently; long-term remains off until its own
   evidence gate passes.
15. Re-run the audit with live-order requirements only when live authority is
   intentionally enabled.

Rollback is the reverse: restore every BUY fence first, disable live flags, restore
the prior execution, allowlist, scheduler, and host runtime environment backups,
recreate only affected services from the tagged prior images, retain every
new-BUY brake, and write `tmp/private_runtime_rollback.required` with the prior
commit/override identity. A later ordinary rebuild must not be treated as
reactivation: source/commit alignment and read-only reconciliation are required
before that marker or any BUY brake is removed. Rollback must reproduce the
same exact private handoff receipt; only then, and only with no earlier rollback
failure, may prior guarded monitoring be restored behind the retained fences.

The rollback environment is reconstructed with the commit captured from the
prior trading container. It must not combine an old image with the new deploy's
execution or allowlist commit pin. Service restoration is best-effort across
the complete affected set: one failed API pause or container recreation must
not prevent attempts to restore the remaining services. The durable rollback
marker records status, failed steps, backup/override paths, and each service's
expected and observed image ID. Only complete per-service image verification
may record rollback success; incomplete rollback remains `retry_required` with
all BUY brakes retained. Rollback is armed immediately after the prior runtime
is captured, before the authority environment or build can change. If the
primary marker path cannot be written, the same atomic marker is persisted in
the owner-only rollback backup directory; failure of both paths is a hard
deployment error and must never be reported as a clean rollback.

## Source-Lineage Recovery

The current AWS checkout has no configured Git remote and its historical
commits do not share a merge base with the canonical GitHub `main`. Do not
paper over that state with `reset --hard`, an unrelated-history merge, or a
source-directory copy over live generated data.

Until a planned maintenance window establishes one canonical clone:

1. Push and verify the intended source commit on canonical GitHub `main`.
2. Build a Git bundle whose deployment commit has the current AWS `HEAD` as
   its parent and the exact canonical source tree as its tree.
3. Verify the bundle prerequisite and SHA-256 before transfer.
4. Create an AWS backup branch. Preserve `public-web/public/data` in both an
   owner-only archive and Git stash before the first tree transition.
5. Fast-forward only. Restore generated public data after the transition and
   verify that all remaining worktree changes are generated-data paths.
6. Record both identities: canonical source commit and AWS deployment commit.
   The live execution env must name the actual AWS deployment commit.
7. Rebuild all Compose services after the public pipeline finishes so
   container source, mounted Git metadata, and the execution commit agree.

The durable fix is an authenticated canonical remote and a fresh AWS clone,
performed while trading is paused and public generated data, caches, journals,
environment files, and rollback artifacts have explicit backups.

Until that maintenance is complete, the transactional source handoff is the
only supported AWS source transition. It holds both deployment locks before
changing the execution env or Git refs, writes a durable transition marker
before mutation, and fast-forwards the local production `main` branch.
Production must not remain on detached HEAD because the Pages source guard
requires `main`. A failed child deploy restores runtime first but retains the
source-owned marker; only the parent handoff may remove it after the previous
env, `main`, and worktree are restored and verified. A postcheck failure after
a successful child keeps the coherent target source/runtime and re-engages all
new-BUY brakes instead of mixing target containers with prior source.
An explicit recovery handoff may accept only `morning-pipeline` as degraded
when its heartbeat is fresh, no collection child is active, the last failure
is a recorded public event, private account refresh is not failed, and the
handoff has provenance-owned both the durable and API BUY brakes. All other
services and source identities remain hard gates. The target commit and
bootstrap SHA are verified before source mutation.

The same ownership handoff is valid for `stage-only`: success must retain the
durable BUY brake and stage-owned scheduler pause, then retire only the
temporary source-transition adoption marker. Failure restores the adopted
brake token from the handoff evidence directory.

Public pipeline success and process health are separate signals. A completed
collection failure is reported as `degraded_public_pipeline`; it blocks public
promotion and live BUY readiness but does not by itself mark private account
refresh, private deployment, or the scheduler process as failed. Private
authentication or account-refresh failure remains unhealthy.
An independent `deploy_cached` retry failure does not revoke a genuine successful
collection or the previously verified published site. It is warning-only for
runtime readiness; broker authorization, account/order reconciliation, current
trading-data freshness and all actual publication gates remain separate checks.
Never report the failed retry as a successful release.

## External Credential Store Deployment Evidence

Applied on 2026-07-24 after the market order windows had closed.

- Canonical source commit:
  `5855c7867df531c1cb9ce8e515ca679e3b0d4047`
- AWS deployment commit:
  `43b2d55b80c43fa01989d4c7e04289e577262015`
- Shared source tree:
  `c72023bbac9d70c7ca34e401fca76edbb763098d`
- Rollback branch:
  `backup/aws-pre-43b2d55b8-20260724`
- Owner-only deployment backup:
  `/home/ubuntu/kstock-deploy-backups/credential-hardening-20260724-1630`
- External host store:
  `/home/ubuntu/.config/kstock/secrets/kiwoom.rest.env`
- systemd restart completed with the credential preflight guard enabled and all
  four containers healthy. Both private containers mounted the external file
  read-only, and the checkout-local credential file was moved into the
  owner-only rollback directory.
- The strict passive audit at `2026-07-24T16:37:02+09:00` had zero critical
  failures with `ready=true` and `live_order_ready=true`. The only warnings
  were candidate-weight and CTX freshness outside their required order windows.

## Canonical Harness

Passive audit; it does not start or recreate services:

```bash
./scripts/run_real_kstock_harness.sh audit
```

Audit with explicit live-authority requirements:

```bash
./scripts/run_real_kstock_harness.sh audit --require-live-orders
```

Windows equivalent:

```powershell
.\scripts\run_real_kstock_harness.ps1 -Event audit
.\scripts\run_real_kstock_harness.ps1 -Event audit -RequireLiveOrders
```

The audit is a readiness and consistency report. It is not proof that an order
was submitted or filled. Order proof requires a current journal row, broker
order identifier, and reconciliation result from the same execution session.
Pre-submission blocks such as `PREVIEW_BLOCKED`, `LIVE_SUBMIT_BLOCKED`, and
`ORDER_NOT_AUTHORIZED` are reported separately and are never counted as broker
orders or fills. Operational checks consume the API's date-scoped summary;
the legacy JSON store is parsed once per unchanged file and reused in-process,
while all records for the current date remain included in buy-budget checks.
The harness prints only a compact secret-free operator summary by default.
The complete JSON remains at the reported container path and the full command
output remains at the reported host log path.
Repeated pre-submission blocks are compacted by code/action/status/reason with
an attempt count; they are not broker orders and do not reserve buy budget.
Budget calculation receives only the latest 20 dated sessions. Successful
deploys compact both this order journal and the long-term review journal while
retaining broker-facing rows and the newest review evidence.

Deployment uses one of two explicit harness modes:

```bash
# Full: tests, all four images/services, systemd registration, reconciliation,
# and final audit.
./scripts/run_aws_deploy_harness.sh full --require-live-orders

# Quick: only one bounded service group, reconciliation when private, and
# final audit.
./scripts/run_aws_deploy_harness.sh quick public
./scripts/run_aws_deploy_harness.sh quick private --require-live-orders
```

A new source commit must enter AWS through `run_aws_source_handoff.sh`. Direct
`run_aws_deploy_harness.sh` use is only for an already checked-out source whose
execution pin and running revisions already agree. `quick public` must not
advance the shared checkout while private services still run an older commit.

Source handoff and rollback preserve `public-web/public/data` in place, even
when those generated files differ between Git commits. Only source paths are
restored; the detached Git index then advances to the target before the existing
compare-and-swap production-branch update. The runtime directory and its file
contents/inodes are not replaced, so existing Docker mounts retain the collected
generation. Tracked artifact history is not a source deployment gate. Publication
still requires the existing quality, exact file/hash receipt, sealed build and
browser checks; this preservation does not mark data fresh or authorize orders.

`quick` is not a weaker safety mode. It skips unrelated service rebuilds and
the full regression suite, but keeps credential, Compose, exact-commit, pause,
health, reconciliation, and final-audit gates. A failed private deployment
leaves the pause marker in place. `quick private` and `activate-staged` use the private audit
scope: trading API/scheduler, account, journal, source commit, and brakes remain
hard gates, while a separate public collection or Pages failure is a warning
and cannot prevent the already staged trading runtime from being activated.
The normal/full audit keeps those public findings critical.
Collection health uses the latest genuine collection receipt, not the separate
`deploy_cached` operation. Cache-only publication does not collect or invalidate
the existing verified data; its failure remains `cache_publication_failed` with
the failed receipt/error visible. Both latest records are reported separately,
and missing/failed actual collection remains critical in the full scope. Pages
publication still requires authenticated canonical main, sealed integrity, smoke
evidence and actual upload; this distinction never turns failed publication into
success or clears its receipt.
Private full/quick and source-handoff `stage-only` admission are independent of
the wall clock. All use the
same BUY-fence, engine-quiesce, pre/post exact reconciliation, rollback, guarded
monitoring, and API-BUY-pause-last transaction.

Every path that can recreate a service shares
`tmp/aws_runtime_recreation.lock`. Build and source transitions additionally
hold `tmp/prebuild_image_tag_restore.required` until runtime and mutable Compose
refs are coherent. Ordinary morning/post-close and cache-only harness runs use
the already verified image with `docker compose run --no-build`; they must not
move a long-running service's mutable tag. The systemd unit performs its marker
check and `compose up --no-build` while holding the same lock, and stopping the
boot/reconcile unit does not tear down running containers.

### Fenced handoff recovery and session rollover

Private handoff account preparation performs sequential REST account reads and
then a forced positions/orders reconciliation. Its POST deadline is at least
180 seconds, scaled to twelve times the existing REST request timeout; the
follow-up auth-status GET remains60 seconds. This is a bounded operational
budget, not a guarantee for every paginated response. Timeout still fails closed
without replaying the POST or releasing fences. A local prepared invocation
exception records `invocation_failed` / `requires_reconciliation`; an SSH error
alone cannot establish the remote outcome or successful rollback. The one-attempt
claim remains, so inspect remote receipts before preparing another attempt.

An inactive `ERROR` is not a confirmed stopped engine. Explicit API stop now
performs the canonical STOPPED transition for ERROR while retaining the cycle
error; it never submits or cancels broker orders. Ordinary handoff and rollback
still require a real STOPPED receipt. If quiescence failed before the historical
pre-receipt was captured, do not invent that receipt or remove failure markers.

`scripts/recover_aws_failed_handoff.py` is the narrow current-state recovery for
`rollback_exact_reconcile` with a missing historical pre-receipt. Run the reviewed
script and validator from an owner-only sealed staging directory, with the
explicit project root and validator SHA-256. Its default is preflight;
`--execute` is the actual recovery. It holds both deployment/recreation locks,
checks prior image/tag/source/configuration identity, disabled activation timer,
owned full scheduler pause and durable/API BUY fences. Fresh account preparation
reconciles in the API process; recovery receipt validation is read-only. It
accepts only an inactive ERROR or already STOPPED missing-pre baseline. For ERROR
it stops the API before calling the canonical execution stop in the exact old
image, isolated with no network; an already STOPPED API is left running. Each
service revision must match its saved inspection, with the private API also
bound to the rollback commit, so a separately published morning image is not
mistaken for source drift. It restores the same old containers and compares
new before/after account, holdings, pending identities and journal watermark.
It preserves error evidence and archives the original markers only after those
checks; it does not release BUY fences or claim the old rollback instant was
proven. Failures retain fences and failure evidence, and never restart the
scheduler against an unverified API.

The same tool also admits the single `restore_guarded_monitoring` failure only
when the real original pre, post and rollback receipts agree exactly and the
fresh stopped recovery still matches them. This reconciles service identity,
not monitoring availability: its receipt says `requires_fixed_handoff` and all
BUY fences remain. It must not restart an old API known to fail candidate
conversion or claim an active monitor; the subsequent fixed source handoff
must actually start and verify that monitor. Non-empty durable fences require
their exact source-handoff ownership token.

An existing-pre `rollback_exact_reconcile` failure is also recoverable when the
real pre/post/rollback receipts prove a date-only rollover. All three must show
STOPPED and identical account, holdings, sellable quantities, journal count and
watermark. Cross-session comparisons require zero broker working and local
pending orders on both sides. Each session date must match its timezone-aware
KST observation; dates and observations cannot move backward. Missing or malformed
identity remains a blocker. Recovery uses the latest real rollback receipt as
the baseline for fresh account comparisons, never reconstructs old facts, and
archives markers only after the existing checks pass. The validator is extracted
from the SHA-verified staged harness so recovery does not import unsealed code.

Full/all publication can take long enough for the earlier account observation
to become stale. After publication recovery and immediately before the paused
live audit, perform one bounded account preparation through the owning API.
Verify the same API/scheduler containers and both BUY fences before and after;
do not run a host OrderStore writer against the active API. A failed preparation
retains the fences. The strict authentication/readiness audit is unchanged:
an ongoing broker error is still a release blocker, with no automatic retry loop.

The ordinary four-service source handoff can then resume with
`--resume-owned-full-brakes --require-live-orders`. Only for an explicitly
authorized public-data repair, additionally use `--refresh-public-data`. This full-only explicit
option verifies the owning handoff and four exact target image/tag/sealed
identities. Before collecting, the trading scheduler is checked against its
fresh heartbeat and the authenticated, fenced, zero-pending private runtime
with an actual fresh successful real monitoring cycle (or STOPPED with no
positions). Do not reuse quiescent prebuild health rules after starting the
monitor or demand an old failed public receipt succeed before repairing it.
Other services must be healthy; normal scheduler health and all final gates
are still required after the new receipt. The option runs
with distinct source-transition and scheduler-fence nonces: both must bind to
the exact target source, and the scheduler pause/owner pair must match exactly.
Guarded monitoring legitimately releases/reclaims the scheduler fence with a
new nonce; timestamp equality with the parent handoff is not an identity gate.
It runs
one fresh canonical public pipeline behind BUY fences before anomaly/audit
release gates, and disables completed-collection reuse for that run. It selects
the scheduler's existing event identity, writes a real newer event receipt, and
restarts only that same morning scheduler so its existing constructor adopts
the completed result. It never edits global scheduler success/heartbeat data.
For an explicitly requested fresh full collection, the local SSH client waits
for the server's deployment result. Each pipeline stage has its own deadline.
Default full deployment still only attempts bounded publication resume; it
does not automatically turn a failed collection into a long deployment job.

Public publication is read-only and has its own source, integrity, accepted-
subset and browser checks. Its successful receipt may precede final private
activation. If a later private gate fails, retain/restore the fenced private
runtime and report partial completion; do not call the entire deployment
successful from the public receipt or fabricate a rollback of public content.
The existing coherent public release remains available while private recovery
continues. Full completion requires the source-handoff postcheck and private
final audit in addition to the actual Pages receipt.

When `quick private` inherits an old stage-owned scheduler pause, it releases only that provenance-matched pause long enough to complete a current engine monitoring cycle behind the API and durable BUY brakes, then reclaims it. After all audits it removes the durable brake, releases the scheduler pause, and releases the API BUY pause last. A manual pause never follows this path.

`stage-only` rebuilds and force-recreates all four Python runtimes because the
public API, trading API, collection scheduler, and
trading scheduler share the same baked source tree. The engine and every new-BUY brake remain stopped or
engaged. The morning scheduler remains active: it may collect evidence and run
the separately quality-gated public deployment path, but it has no order
authority. The staged postcheck requires all four healthy containers to use
the exact deployed Git commit recorded in the OCI image revision label and the
image-owned `/opt/kstock/source-commit` file outside `/app`'s Git worktree.
This keeps clean-worktree verification exact without a provenance-file exclude.
BuildKit may assign different image IDs to
service-specific builds, so cross-service image-ID equality is not a valid
source-lineage check. A failed stage still restores and verifies each service
against its own saved prior image ID before rollback can be reported as
successful. Rollback image capture must select only the primary Compose
container (`com.docker.compose.oneoff=False`, container number 1). Exited
`docker compose run` research or repair containers may remain as evidence and
must never be interpreted as the service runtime.

A recreated morning scheduler does not clear or relabel a same-session terminal
startup failure. When the persisted failure came from the production source or
deployment preflight, the new scheduler reruns the current production preflight.
Only when that guard is now clean does it start a real startup pipeline, even
though the normal Compose run-on-start switches remain off. While that attempt
is active, health reports `pipeline_running`; its completed result then replaces
the old failure. If the guard is still broken, the container remains unhealthy
and fail-closed. This recovery path has no order authority and does not release
any BUY brake.

Execution cleanliness is content-based. A rollback mounts Git metadata from a
separate checkout, so its read-only index stat cache can have different mtimes
from byte-identical files in the saved image. Porcelain stat records are not an
execution gate. Tracked working content is checked with `git diff --quiet`,
staged content is checked against `HEAD`, and untracked files are listed with
`git ls-files --others --exclude-standard`, retaining only the narrow existing
non-runtime path exclusions. `tests/` is one of those exclusions because it is
deliberately omitted from AWS images by `.dockerignore`; it remains mandatory
in the pre-deploy regression suite. Runtime and production Pages source guards
share this exclusion so the same image cannot pass staging and then fail the
cache-only upload guard solely because test fixtures are absent. Modified,
deleted, staged, and untracked runtime source still fails closed without
treating index metadata as source changes.

Before any new `stage-only` runtime mutation or build, the staged-activation
timer and service are disabled. They are installed and enabled again only after
the new four-service stage passes all source, health, engine, order, and brake
checks. Any failed restage leaves automatic activation disabled.

The existing source-handoff option `stage-only --no-auto-activate` forwards the
same option to the child harness and leaves that timer/service disabled after a
successful stage. It replaces the services but keeps the engine stopped and BUY
brakes engaged; it is not restored trading operation. It does not bypass pause
ownership or reconciliation. Do not silently substitute it for an authorized
request to restore normal engine operation, or report a staged receipt as live
activation. Full and activate-staged completion can release order authority.

October14 evening code preparation (not deployed) distinguishes a definitely
unsent order from an ambiguous submitted request in the same order journal.
`NOT_SENT` is recorded only after reservation and before the order HTTP call,
with matching key/authorization and failure evidence. The no-replay key remains.
Failures after entering order transport stay unresolved unless the existing
definitive broker-rejection rule applies. A failed NOT_SENT write also keeps the
reservation unresolved. Old RESERVED rows are never retrospectively relabelled.
The pilot arm remains consumed and may still require its existing reconciliation;
closing an unsent journal intent is not rearming the pilot or enabling BUYs.

The first production `quick private --require-live-orders` run completed on
2026-07-24:

- Canonical source commit:
  `4458d6cad3eeb07c83d9f56c2bdebd52bbc9aa43`
- AWS deployment commit:
  `7b1b3bad0cc7f5ec453e2da01f402028b774f9ec`
- Shared source tree:
  `1a8a6cf9cdc3333668ef75c438d13bdb0dbd18a1`
- Rollback branch:
  `backup/aws-pre-7b1b3bad0-20260724`
- Owner-only backup:
  `/home/ubuntu/kstock-deploy-backups/deploy-harness-20260724-1645`
- Result: four healthy containers, no pause marker, credential guard ready,
  strict audit with zero critical failures, three holdings, zero pending
  orders, and zero current-session submitted intents.

## Weekly Internal-Weight Canary Automation

The operator approved a bounded internal-weight canary on 2026-08-10. This is
an operational trial, not a claim that the learned profile is profitable.

- Sunday 21:00 KST: `trading-scheduler` starts one credential-stripped child
  process after the public pipelines. The child receives no broker, R2, Pages,
  or live-order credentials.
- Capacity gates: do not start below 512 MiB host `MemAvailable`; terminate the
  child above 700 MiB RSS or after two hours. The worker is serialized with the
  other Sunday research clocks.
- Research contract: one sealed sample of at most 1,000 symbols, exact
  outer/RS/quality search, sealed walk-forward/OOS evidence, and a conservative
  fill-cost report. The current sample contains 946 symbols; that observed
  count is not a second configured control point. The recorded operator
  approval may open the sealed OOS when development positivity gates fail; the
  ordinary shadow CLI still leaves that OOS unopened.
- Monday/first session 08:20 KST: a fresh valid canary report is preferred over
  the shadow-only outer report. The runtime profile is bounded to four total
  positions with a base limit of one new BUY per day/cycle. The existing daily
  market overlay maps weak/neutral/strong markets to zero/one/two effective
  short-term BUYs per day, with checked-in strong threshold 80, but never raises
  the per-cycle limit above one. The same weekly harness evaluates the exact
  27-case activity grid (strong threshold 70/80/90, score 53/55/57, risk/reward
  1.5/1.8/2.0) after the existing outer-weight grid. The historical activity
  replay uses sealed gap20 breadth as a market-strength proxy and does not claim
  intraday cycle-timing parity. Missing, rejected, stale, or invalid evidence
  writes the complete checked-in fallback.
- 20:45 KST on weekdays: filled orders update an evaluation-only execution-cost
  artifact. The 40 bps floor may rise but never fall automatically. It does not
  change broker order prices.
- Activation remains separate. Account preparation, fresh live sync, profile
  consumer parity, anomaly/session freshness, all BUY brakes, execution
  allowlist, current price, cash/risk, and the staged-activation audit remain
  mandatory. Parameter application reports `orders_authorized=false`.
- Rollback is automatic profile fallback plus retained BUY brakes. The current
  2 GiB AWS host is approved only for the serialized partitioned research lane
  above, not for a 2,000-symbol live runtime or concurrent full-object build.
- First production bootstrap evidence on 2026-08-10: exact 946-symbol report
  `auto_live_ready`, worker peak RSS `640.68 MiB`, broker/R2/Pages credentials
  absent, orders authorized `false`, and 107 eligible historical fill rows with
  the conservative 40 bps floor retained. The staged runtime remained stopped
  with zero deployment orders and both BUY brakes engaged.

## Cloudflare bot control and server-side site checks (November 12)

The operator enabled Cloudflare bot control on the `kstockclock.com` zone
(`www`, apex and `data.kstockclock.com`). Dashboard settings are owned in
Cloudflare and are not mirrored in this repository. Observed behavior on
2026-11-12 10:40 KST:

| Request from | User-Agent | Result |
|---|---|---|
| AWS host (13.125.31.116) | none / Python `urllib` default | 403, body `error code: 1010` |
| AWS host | `HeadlessChrome` | 403 managed challenge (`Just a moment`) |
| AWS host | named harness agents, desktop browser, `python-requests` | 200 |
| Operator home PC | every tested agent, including GPTBot, CCBot, curl and empty | 200 |

`robots.txt` is unchanged (`Allow: /`). Real Googlebot/Yeti verification was not tested.

Harness rules:

- Every server-side request to the production domains sets an explicit
  `User-Agent`. Existing owners already do: `KSTOCK-sealed-release-check/1`
  (morning/post-close `public_deploy_verification` through
  `verify_sealed_public_preview._fetch`), `kstock-runtime-audit/1`,
  `KSTOCK-ui-release/1` and `KSTOCK-local-bundle-sync/1`. A new fetcher
  without one fails with 1010 from AWS while passing on the operator PC.
- Server browser checks stay on the sealed `127.0.0.1` preview
  (`public_smoke`) or the immutable `*.pages.dev` deployment URL. Do not point
  headless Chrome on AWS at the production domain.
- A 403 with `error code: 1010` or a `Just a moment` page is bot control, not
  an upload or data mismatch. Do not retry publication or relax a gate; fix the
  caller's `User-Agent` or the Cloudflare rule. After any bot-rule change, repeat
  the AWS probe above with the named harness agents before the next 16:20 run.

## KRW50m paper evaluation (November 13)

The trading scheduler runs `domains/execution/paper_50m_evaluation.py` once per
evening (20:50–23:30, marker `paper_50m`). It recomputes a KRW50m paper ledger
from the entry-evidence journal (read-only) and `cache/daily` bars, writes
`cache/paper_50m/report.json` and `last_paper_50m` in scheduler status. It has
no broker, order, risk, allocation or deployment authority and never blocks a
release. It complements `deployment-holdings-goal-check-v2`, whose synthetic
flat-price capacity replay cannot see an absence of real BUY intents. Runtime is
linear in recorded decisions (about 10 s for eleven sessions, five variants priced
at both session open and high, on production data); do not replace it with a
historical universe re-score. Concept, variants and adoption rules:
[KRW50m paper evaluation](../strategy_memory/paper-50m-evaluation.md). Manual run:
`python scripts/run_paper_50m_evaluation.py --output /tmp/report.json`.

## Fail-Closed Gates

- stale or missing `trading-scheduler` heartbeat
- missing or unsafe external Kiwoom credential store
- execution-critical commit or dirty-worktree mismatch
- broker token or gateway health failure
- stale or failed live account reconciliation
- unknown current positions or working orders
- missing durable journal continuity
- pause marker present
- requested live authority absent
- an entry allowlist that also blocks a verified held-position SELL
- a preclose entry outside the static allowlist without an exact same-session
  decision ID, selected code, runtime commit, and idempotency-key match
- a long-term entry outside the static allowlist without the exact persisted
  plan ID, action ID, source session, runtime commit, quantity, 103% price
  guard, `SUBMITTING` ledger row, and 09:01-09:10 KST window
- a real protective SELL attempt outside the 09:00-15:20 KST safety window
- a real new-BUY attempt at or after 15:15 KST
- a general-path BUY above 1,000,000 KRW or a quantity uplift used only to meet
  an economic minimum
- public bundle/data contract failure before deployment

Every morning-pipeline stage records `started_at`, `finished_at`,
`duration_seconds`, and `exit_code` in `tmp/linux_pipeline.last.json`. This is
the capacity baseline for increasing the universe or replay window; weekly
weight research keeps its separate per-combination timing artifact.

The partitioned daily tape is append-first. Previously sealed rows remain the
point-in-time record. If the daily-cache prefix changes, the append is allowed
only when the prior-session boundary differs solely in volume-derived
`vol_ratio`/quality/total scores, or when one symbol has one exact positive
OHLC scale across every retained session. The latter rebases only OHLC,
stop-loss, and target prices to prevent a false split return. Non-uniform price
changes, other score-axis changes, missing coverage, and calendar jumps fail
closed. The receipt binds every accepted partition drift and price scale.
A historical volume correction may cross a pattern-volume threshold. It is
accepted only when `vol_ratio` changed and every retained OHLC row remains
identical; the prior point-in-time score stays sealed and the receipt records
the affected codes.
Every live tape bootstrap or increment validates the complete latest-scan
membership and inherits its timezone-aware `scanned_at`. An execution-time
timestamp is never substituted for the source snapshot timestamp.
Post-collection resume evidence is valid for at most 12 elapsed hours. This
allows a sealed post-close run to finish after KST midnight without weakening
the stale-evidence boundary; future-dated and older receipts fail closed.

## Docker DNS Resilience

- The AWS host must configure Docker with the VPC resolver
  `169.254.169.253`; an optional resolver discovered from the host may follow
  it. Do not rely only on Docker forwarding through the host
  `systemd-resolved` stub.
- `deployment/install_kstock_service.sh` applies the resolver change under the
  canonical runtime-recreation lock. It preserves unrelated daemon settings,
  validates the candidate file, restarts Docker only after a real change, and
  restores the exact previous file if activation fails.
- The morning fixed-IP preflight retries transient DNS and timeout failures
  with bounded exponential backoff, then tries the allowlisted secondary IP
  service. A valid but unexpected outbound IP fails immediately; exhausted
  endpoints also fail closed.
- A DNS failure must identify `fixed_ip_preflight` in the status receipt. It
  must not be reported as a Kiwoom collection failure because no market-data
  stage has started at that point.
- Recovery keeps both BUY brakes engaged, restores held-position monitoring,
  reruns collection without live-order authority, and releases BUY last after
  a fresh passive audit. Never use a test order or cancel to verify DNS repair.
- Rollback: keep BUY brakes engaged, restore the newest owner-only Docker
  daemon backup, validate it, restart Docker, and rerun the passive audit. Do
  not delete order journals, account caches, or position state.

## Verification

- Interpret the audit against its reported KST phase. Premarket weights,
  intraday CTX freshness, and preclose snapshot freshness are hard requirements
  only in their actual order windows; outside those windows they remain visible
  warnings with the next scheduler event. Configuration and authority failures
  remain hard failures regardless of time.
- `tests/test_linux_kstock_runtime_audit.py`
- `tests/test_manage_kiwoom_credentials.py`
- `tests/test_linux_pipeline_health.py`
- `tests/test_linux_autotrade_scheduler.py`
- `tests/test_linux_trading_scheduler.py`
- `tests/test_kiwoom_rest_execution_adapter.py`
- `docker compose config --quiet`

## Long-Term Live Activation Evidence

Activated with explicit operator approval on 2026-07-23.

- Canonical source commit:
  `b736a0d32cc6f803c830c06dcbe59efe3c197fcf`
- AWS deployment commit:
  `c05ea05feff2c9ab63bb10c5850d4016cc9e6952`
- Shared source tree:
  `ac3623674073aa08545c7b1c7fc385e85be628b4`
- Rollback branch:
  `backup/aws-pre-c05ea05f-20260723`
- Owner-only rollback files:
  `kiwoom.rest.execution.env.pre-c05ea05f`,
  `linux_autotrade.env.pre-c05ea05f`, and
  `public-data-pre-c05ea05f.tgz`
- Both long-term flags are enabled in the private API and scheduler
  environments. The ordinary static BUY allowlist remains closed; only an
  exact long-term plan action receives a narrow dynamic exception.
- The close cycle was regenerated at `2026-07-23T20:19:54+09:00` under the
  deployed commit. Its source session is `2026-07-23`, readiness is clean, and
  it contains zero actions. Therefore the correct next-session long-term
  result is no order unless a later valid plan contains an action.
- The strict passive harness passed with no critical failures. Account
  authentication is ready, three holdings and zero working orders are
  reconciled, short-term monitoring is active in expected after-hours
  `PAUSED`, and the durable order journal remains zero.
- The remaining after-hours warnings are stale same-day weights and CTX. They
  were outside their required windows and must be verified at the next
  08:20/08:40/09:01 sequence.

## Shared-host memory pool — applied October 13

October30 expansion (implementation f46f52b2c6; actually applied at23:20KST,
then retained by the October31 23ecc43ab7 release): the user approved4096MiB rather than the historical3397MiB
equal-project split after a confirmed parent-cgroup OOM killed public export.
The existing resolved Compose ceilings own the requested common budget; all four
must agree, match the installed parent/children, retain no swap and leave at
least1GiB outside the pool. Cgroup identity and OOM-counter verification remain.
An enlarged parent alone fails the old boot verifier. Install compatible code
through the existing guarded stage, then resize the persistent parent and four
children under the existing locks, verify the actual runtime, and complete the
existing staged activation. Preserve the prior Compose/slice settings and never
shrink a pool below current use during recovery. This does not change USED PICK
or the isolated browser's2GiB ceiling and does not guarantee zero future OOM.

At the October 13 12:44 KST readback, all four services ran deployed revision
`2ee507f9b73529db71d1e411ae967164faa32137` under `/kstock.slice`, whose actual
`memory.max` was 3562012672 bytes (3397 MiB). The guarded full handoff completed
at 12:42:53 with exit 0 and `source_handoff=ok`. All four were healthy with
restart count 0; parent OOM/kill counters were 0. This is timestamped deployment
evidence, not an assertion of ongoing zero failures. USED PICK was unchanged.

Each child ceiling equals the project budget, so unused capacity is shared
under the aggregate parent. Public/trading APIs have OOM score -500, scheduler
-250 and morning analysis +500; preference does not guarantee uninterrupted
trading. Both the checkout `.env` and external `runtime.env` select this order:

October27 correction (production application verified October31): on
an equal score the kernel kills the larger RSS, which is normally trading-api,
so the public API must not tie the engine. The prepared order is trading-api
-500, scheduler -250, public-api 0, analysis +500. Production reads the external
`memory-pool.compose.json`; edit it immediately before a guarded full handoff,
keep the previous file, and restore that file together with any rollback. Do
not add a strict ordering check to `kstock_memory_pool.py`: the boot drop-in
runs it and would stop the public pipeline while the installed file is old.

1. `/home/ubuntu/Kstock/compose.yaml`
2. `/home/ubuntu/.config/kstock/public-source.compose.json`
3. `/home/ubuntu/.config/kstock/recovery-memory-preserve.compose.json`
4. `/home/ubuntu/.config/kstock/memory-pool.compose.json`

The installed `kstock-public-pipeline.service.d/memory-pool.conf` boot drop-in
requires `kstock.slice` and runs `scripts/kstock_memory_pool.py --require-pool`.
Keep the existing guarded source handoff for future transitions; standalone
Compose or a manual checkout bypasses source/account/rollback safeguards.
The deployed handoff retains its protected logs and the runtime-commit marker
so caller-pipe loss or optional late cleanup cannot restore old source over a
committed runtime. Completion still requires actual handoff/runtime receipts.

Final evidence is recorded in [October 13 history](../daily_history/2026-10-13.md)
and its retained raw receipts. The rollback backup is
`/home/ubuntu/kstock-deploy-backups/deploy-20261013T033437Z`. Documentation-only
follow-ups may be newer than this verified runtime revision; do not manufacture
a new deployment receipt or restart trading merely to record an existing result.

### Historical baseline — October 12 preparation

The initial scope allowed only inspection and preparation. It was later
superseded by explicit approval for all four services and pool activation, then
the actual rollout recorded above. The following measurements describe the
pre-activation host, not its current caps or permission state.

At16:53:39 KST the measured host MemTotal is8005632KiB, swap0. The rule is
`floor((MemTotal_KiB / 1024 - 1024) / 2)` MiB per project; currently3397MiB.
USED PICK's real `/usedpick.slice/memory.max` is3562012672bytes. Query1536,
statistics2501 and tunnel128MiB are active child ceilings; backup512MiB is
configured in the inactive `used-market-backup-storage.service`. Their ceilings
overlap; the parent controls their sum. USED PICK was not changed.

At that baseline, Kstock's implicit `kstock.slice` had no unit/control group
and reported MemoryMax=infinity. All four containers were under `/system.slice`:
public640, trading849, publisher1483MiB; scheduler's actual cap is8GiB. The
small old scheduler425MiB ceiling caused the10:44 OOM and must not be restored.
Additional kernel-confirmed cgroup OOMs affected tradingAPI14:37 and Chrome
publisher15:37. TradingAPI has restart_count1 and is now healthy; the publisher's
running container retains an OOMKilled flag without a container restart. The
last kernel OOM remains15:37 at the final baseline; no new host OOM was induced
by this preparation. Recreated-container counters alone do not erase history.

Prepared files are `deployment/systemd/kstock.slice`,
`deployment/compose.memory-pool.yaml`, and
`deployment/systemd/kstock-public-pipeline.memory-pool.conf`. All four child
ceilings equal the parent budget so idle capacity can be borrowed inside the
project. API OOM scores -500, scheduler -250, analysis +500 express survival
preference; they do not guarantee continuity. No new RSS-based ceiling was added.
The parent has no swap and MemoryHigh=infinity. Parent exhaustion can still
invoke OOM; prefer failing analysis over weakening trading/source integrity.
See [Docker OOM preference](https://docs.docker.com/reference/compose-file/services/#oom_score_adj)
and [kernel memory.max semantics](https://www.kernel.org/doc/html/latest/admin-guide/cgroup-v2.html).

The prior rollback used explicit `-f compose.yaml -f rollback.compose.yaml`,
which discarded external overlays. The prepared harness now seals the resolved
Compose base in the existing owner-only backup, then inserts captured actual
HostConfig memory/swap/parent/OOM values. Rollback uses that sealed base plus the
existing pinned-image/env override. It restores the previous persistent selector
and its effective runtime.env selector without overwriting unrelated env fields.
The snapshot contains private environment data: keep it mode600 inside the
existing mode700 backup; never publish or print it. Missing historical selector
or base snapshots require explicit recovery, not a guessed425MiB/default fallback.

`scripts/kstock_memory_pool.py` defaults to read-only config/parent checks. It
rejects missing/lost pool selection, validates real host budget and systemd/v2,
and verifies all four actual labels, cgroup paths, limits and OOM preference on
post-activation readback. Parent OOM counters are compared with the before receipt,
so past counts do not masquerade as a new failure. The existing private harness
calls it before activation and before BUY-brake release. Selector persistence is
only after runtime readback; the helper itself never installs a slice, recreates
a container or changes broker/BUY state. The conditional boot drop-in uses the
same check with an explicit required-pool expectation, so an interrupted rollout
cannot boot outside the pool. Existing boot selection is persisted before the
checkout selector. Rollback restores the prior boot-drop-in presence/content.
Keep its parent unit installed for the drop-in's lifetime; any future
deactivation/removal needs a separately guarded transition. Standalone service
installation for a requested pool is refused without the inherited deploy lock.
Public-only source promotion preserves actual installed parent/OOM settings along
with limits, and rejects resource overlays that change unrelated authority fields.

### Guarded rollout and recovery procedure

Subsequent resource transitions use the existing full private source-handoff lane.
Measure and capture their real before-state; the initial 8 GiB scheduler cap
below is historical, not a default rollback target. For initial pool activation:

1. Re-measure host budget and inspect current Compose labels/config hashes.
   Preserve `/home/ubuntu/Kstock/compose.yaml`, the external public-source override
   and current external recovery overlay; do not overwrite unrelated dirty work.
2. Seal/commit the reviewed source, validate exact target/authentication and
   establish the existing rollback evidence. Confirm no owner job is duplicated.
3. Install the reviewed parent unit, reload/start only the empty parent slice and
   verify its actual memory.max and swap.max before moving any container. Update
   both prepared capacities if the host was resized. This is not deployment proof.
4. Materialize the reviewed memory-only overlay as owner-only external
   `~/.config/kstock/memory-pool.compose.json`, matching the prepared YAML fields.
   Pass it LAST through process-only `COMPOSE_FILE` for the guarded rollout,
   after the current base/public-source/recovery files. Do not change persistent
   selectors before the old configuration has been captured. No standalone up.
5. Use the existing full private harness's BUY fences, exact broker/local pending
   reconciliation, engine quiescence and sealed-source gates. It owns recreation;
   the prepared checks do not replace these money/authority safeguards.
6. Verify actual `/kstock.slice/docker-*.scope` membership and parent3397MiB,
   all four child ceilings/swap/OOM settings, services, restart counts and OOM
   deltas. Preserve private account/positions/orders/cooldowns through receipts.
   The harness persists the successful selector and installs the conditional
   boot guard inside its inherited lock before completing the deployment.
7. On failure, use the existing captured rollback path. Recover the captured
   actual limits, including scheduler8GiB if that was the before state; retain
   BUY brakes until exact recovery/audit passes. Restore saved persistent
   selectors while in-process recovery checks use the captured rollback Compose
   files, so an incoming process override cannot switch the inspection target.
   Do not improvise defaults.

### Historical preparation checks — October 12

Preflight passed: actual AWS Compose merge with proposed override on stdin;
existing config hashes unchanged; planned four3397MiB/zero-swap fields and
priorities match. The Linux read-only probe reports requested=false and does not
claim an applied pool. Linux fixture admission accepts preserved pool fields
and rejects a changed OOM score. Local shell syntax passed, deployment contract
tests94 passed/5 environment skips/56 subtests; counter-reset/pool-loss and
incoming Compose selector fault checks also passed. No live workload stress or
activation was attempted. Raw evidence is under
`C:\DeVelop\KIWOM_Data\operational-recovery\2026-10-12\memory-*.json`;
use explicit before/after receipts during future execution.

### Full rollout authorization recorded October 12

The user explicitly authorized morning-pipeline plus the other three services
on final main and aggregate3397MiB activation. The earlier recreation deferral
and publisher exclusion are superseded. USED PICK remains out of scope.
Pass the reviewed final Compose chain and `KSTOCK_DEPLOY_REQUIRE_MEMORY_POOL=1`
in the REMOTE handoff process; the local release CLI does not forward local
environment variables through SSH. The sealed target parent preserves those
values across runtime.env. Keep prior selectors unchanged until readback.
The full harness checks the pool before releasing BUY fences and again after
the final live audit. A failed rollout restores prior limits, selectors and boot
guard; an interrupted selector transaction fails closed at boot.

## N95 Windows preparation — November 15 (not activated)

The user-selected destination is NUCBOX_G3S, Intel N95/7.8 GiB RAM, Windows,
with KSTOCK alone in scope. USED PICK and other projects remain on AWS. The
controller SUYONG3506 reaches Windows OpenSSH through the same authenticated
Tailscale network; the user-supplied server host key is pinned. Actual key-based
administrator login and its automatic return after a normal reboot passed.
WSL 3.0.5 and Ubuntu 24.04.5 (`KstockUbuntu`) are installed at
`C:\ServerData\Kstock\Ubuntu`; Linux PID 1 is systemd and cgroup v2 is available.
Use Linux Docker Engine in this distro, with app data and Docker storage in its
ext4 filesystem. Windows SSH commands must explicitly enter WSL; this endpoint
is not an Ubuntu SSH target for the existing AWS wrapper.

The initial Docker installer (supporting-agent exec85927, Linux Bash282) lost
connectivity during its first APT index update. After the user reported power
was on, actual SSH returned. Primary verified no remaining APT/dpkg owner and
the installed official packages, Docker29.9.3 active/enabled, Compose5.7.1,
systemd cgroup driver/v2 and `/var/lib/docker` on ext4. The installer was not
restarted. Its original exit/hello-world result remains unknown; installed
runtime verification is independent of that missing session result. No KSTOCK
application, credential, publisher or order engine was activated on N95.

Default WSL MemTotal was3,883,576KiB. Primary found AC standby900seconds and
hibernate10,800seconds, then disabled only those two AC timeouts. Display and
battery settings were preserved. The prior values are saved on the target in
`C:\ServerData\Kstock\setup\runtime-settings-before.json`. A new user-profile
`.wslconfig` sets `[wsl2] memory=6656MB`, a maximum rather than a reservation.
After verifying this was the only distro, with no containers or package job,
one WSL restart applied it. Linux MemTotal is now6,586,924KiB; Windows reported
5,820MiB free at a later idle readback. To undo, restore the saved AC values and
remove only this newly created config before a safely quiesced WSL restart.

Actual source containers retain a5GiB pool plus a separate1.5GiB browser
ceiling. Its existing OS-reserve arithmetic fits the enlarged Linux memory,
but current low RSS and an idle Windows sample are not peak-load proof. No
app pool/swap/OOM limit or hardware was changed. Normal Windows boot must also
start the distro; no boot task or monitor has been installed. Preparation and
actual collection/private-runtime activation remain separate.

AWS remains authoritative: the private runtime/shared checkout is
`28a950aef4da59cd90a270f5af514adb68615a55`, and the publisher/browser revision
is `103b4f2764d63ffb97fddc933a24e801c2fae98c` at the saved readback. All four
Compose services were healthy and the browser was running. Exact image IDs
were exported read-only to the controller without AWS temporary archives;
the archive SHA-256 was checked before one Docker load on N95. Primary then
independently matched all loaded image IDs, OCI revisions and Linux/amd64
platforms to the source. No production application was started. The first
helper verification rejected a readback parsing mismatch after a successful
load; do not repeat loading to repair that read-only check. The corrected
readback and one credential-free, network-none, read-only Python-version smoke
passed (Python3.11.2, exit0). Primary subsequently confirmed no remaining
containers. Raw inventory, import/verification receipts, readiness and the
original installer log are under
`C:\DeVelop\KIWOM_Data\server-setup\2026-11-15\`. Keep those private artifacts
out of Git and public hosting.

Before activation, resolve the existing harness's fresh-host restore gap and
use its source/account reconciliation, BUY fences and recovery receipts. Its
current source-handoff path expects existing containers; stage-only also starts
real services. Do not replace that gate with manual Compose up. Broker and
publisher credentials stay out of offline staging. Host-local locks alone do
not prevent simultaneous AWS/N95 token refresh, publication or orders; source
ownership must end before destination ownership begins. Verify the new egress
IP/allowlist and use the existing configurable Docker DNS resolver inputs
rather than the AWS-only default. On December 1 the Kiwoom portal showed both
the observed N95 egress and the existing AWS address on the allowlist. The N95
publisher overlay selects its own address. The December 2 receiver pre-grant
fence disables networking inside KstockUbuntu while leaving the pinned Windows
SSH management connection available. Its original Windows configuration and
hashes are recorded in the private boot receipts.

November16: the user explicitly paused migration until tomorrow and requested
normal shutdown of both N95 and controller. No migration job or container remains
active on N95. Retain AWS authority. Resume only after the PCs are powered back
on; no automatic power-on or follow-up timer was added. The shutdown request and
remaining work are recorded in the November16 daily history.

The [December 1 migration record](../daily_history/2026-12-01.md) identifies
the later AWS revision restored to the N95, the offline evidence directory and
the remaining operating-authority handoff. Use its verified source and image
identities when resuming that capture.

On N95 the assembled, inactive checkout is
`/srv/kstock-migration/2026-12-01/candidate` inside `KstockUbuntu`.
Its cache and research root contain rehearsal copies. The SQLite and JSON
captures have different timestamps. Refresh mutable state under the final
source fence before using this checkout for trading. The retained Windows
archives contain the Git bundle, images and market data. The private ledger
copies live in the Linux ext4 filesystem.

The December inspection found the AWS public-pipeline service and
public-browser timer enabled. The staged-activation timer was disabled, and
the GitHub automatic AWS handoff variable was off. Read these owners back at
cutover. Stopping only the four Compose services would leave boot and browser
owners capable of recreating work. Keep other AWS projects running.

`scripts/verify_host_handoff.py` reads both hosts over pinned SSH after a
guarded transfer or reversal. Supply both Linux checkout paths and machine IDs,
the last writer's original control-state file and quiesced pre-receipt, and the
restored host's post or rollback receipt. Each receipt stays on its own host.
The command compares account and journal identities, observes the former
owner's restart fences and verifies a completed sell-only cycle on the
restored owner. The command performs no transition itself.

The same-host deploy harness stops the engine before sealing its pre-receipt.
If account preparation fails in that interval, its rollback records
`rollback_exact_reconcile` and leaves automatic guarded monitoring recovery
pending. A fresh read while the old engine is active cannot fill that gap.
The December N95 rehearsal did not demonstrate restoring the three held
positions' protection across this failure window. AWS retained authority.
