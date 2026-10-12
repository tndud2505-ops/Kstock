# October 12 trading and site root-cause repair

User authorized correcting all findings from the trading/site review, specifically
the September 21 data that remained in the local site. Source changes are isolated
from the dirty primary checkout. No discretionary orders or strategy-weight changes.

## Confirmed causes and correction

- The default `ui-fast` preview skipped production-bundle synchronization. It
  reused tracked September 21 JSON. All ordinary browser profiles now synchronize
  the hash-verified, freshness-checked public bundle. A download failure triggers
  full validation of the retained bundle. Explicit sealed-build replay still
  intentionally uses that build's bytes. Verified cached artifacts are reused;
  changed/corrupt replacements cannot overwrite the last good bundle.
- Age warnings previously compared calendar days only. Equally old timestamps
  escaped the warning. Route-specific age checks now mark delayed or invalid
  sources, and stale long-term fallback snapshots report stale status.
- Long-term public candidate links could include quarantined stock details.
  Projection now intersects the accepted visible scanner membership. Mobile
  starts with the existing main-branch `전체` filter and labels the displayed
  metric `업종 3개월 수익률`.
- The October 12 public upload failed because publisher source `4a4603949…`
  differed from actual remote main `06976d488…`. Git authentication succeeded.
  Preserve canonical-main admission and promote the reviewed source; do not waive
  the source guard or repeat completed data collection unnecessarily.
- Long-term planning used board regeneration time as a price-session fallback.
  It now uses actual candidate bar dates, requires the latest completed KRX
  session, and excludes stale BUY/deferred-BUY rows. Existing SELL rules remain.
  Next-session engine and final broker authority also check the KRX calendar and
  the valid source session. October 9 was a holiday; October 8 was the correct
  completed price session before October 12 close.
- Long profile ID previously included the global short-score seal. It now hashes
  the effective long parameters; full source/evidence/consumer seals remain
  separate and exact. A new runtime commit still requires the existing 18:05
  owner to create a newly sealed close plan. No second pre-open planner is added.
- Scheduler restarts now retain long-term receipts and valid retry timestamps,
  without turning failed attempts into successful day markers.

## Verification and limits

Critical engine/profile/broker tests: 130 passed, three subtests. Long scheduler
owner/restart cases: seven passed. Atomic bundle replacement and long PIT evidence:
11 passed. Pipeline contract file passed in the broader run. Canonical full site
harness exited zero, full freshness validation passed, and the actual served
sealed marker matched. Browser verification passed desktop/mobile routes with
zero runtime writes. Optional disclosure 404/500 responses remained warnings.
Manifest: October 11 03:08 KST, 1,983 scanner members, 1,976 accepted details,
seven explicit quarantines. Native rendered mobile inspection confirmed `전체`,
mixed industry states, and the corrected return label.

The legacy whole scheduler test file still exercises retired weekly optimizer
behavior and missing runtime-source fixtures. Two representative failures were
reproduced using the unmodified remote-main scheduler in memory; this repair does
not rewrite those unrelated tests or claim the whole suite passed.

Publication/private activation require actual receipts, to be appended after
the guarded release. Preserve live memory limits and the temporary 8 GiB scheduler
limit; the deferred aggregate memory-pool design is outside this repair.
Rollback uses the normal source handoff's prior source, images, profile, runtime
environment and account/order receipts. Do not remove fences on uncertain rollback.
The next scheduled long plan/order event is future evidence, not a proven fill.
Profitability remains unproven; short trading refresh was healthy and no new
entry/exit, sizing or risk strategy was introduced.

## First activation and memory root cause

The first full handoff reached the target images, with identical account,
14 holdings, journal count 466 and zero local/broker pending orders before/after.
Public export then died with SIGKILL. Kernel evidence at 12:13:34 KST identifies
`CONSTRAINT_MEMCG`: the exporter Python process had 952,860 KiB anonymous RSS
inside the unchanged 1,483 MiB pipeline cgroup, alongside its resident owners.
Rollback restored source4a460 and all four healthy services; before/post/rollback
account/order receipts agreed. BUY fences remained engaged for guarded recovery.
Evidence: `deploy-20261012T025300Z` backup and
`tmp/source-handoff.20261012T025253Z` on the host.

The public chart adapter retained all 420 bars for every accepted stock, although
the shared scorer consumes only the last 120 completed OHLCV bars. It now applies
the exact existing normalizer per stock before retaining inputs and releases
that map after scoring. Original charts and full canonical ATR seeds remain
available to dated search-history generation. Score/cache identity and history
precision tests passed (13 cases). No memory cap was raised and no shared memory
pool was activated. The accepted universe/precision/price formulas are unchanged.

The primary checkout also had missing dev dependencies and older public schema
readers/build helpers. Those were repaired without replacing its unrelated dirty
chart/UI/docs work. Old public data was preserved in
`C:/DeVelop/KIWOM_Data/operational-recovery/2026-10-12/pre-repair-root-public-data`.
Root full freshness validation passed; the same data was sealed after frontend
build, and the canonical full browser harness passed at 12:14 KST on4275.
That sealed smoke alone is not the freshness proof; the separate full quality
receipt has `strict_freshness=true`. The root legacy browser fixture now recognizes
the public reader's supported four-factor versions, preserving its actual parity
checks. Current corrective source is released from the isolated worktree.

## Public uploader false success

The d8a7386 full private handoff completed and all four services became healthy.
However, its public uploader stopped at `Uploading... (2057/9968)`: kernel
evidence at 13:04:52 KST identifies a Wrangler Node process killed by the same
pipeline memory cgroup. Its npx wrapper returned zero, so the old Linux pipeline
incorrectly recorded publication success. Independent reads of both production
aliases still showed source4a460 and the October11 bundle. That receipt is not
publication proof.

The upload step now bounds V8's heap to512MiB, preserving the existing container
cap, accepted universe and sealed dist. Actual memory improvement remains to be
verified by the next upload. Publication success now requires the emitted exact
deployment URL, matching sealed markers on that URL and both production aliases,
and matching browser asset byte counts/hashes. Missing proof records a distinct
verification failure that is excluded from automatic re-upload/resume. There is
no upload retry loop.

Public-only source promotion now retains an installed external memory-only
overlay only when its limits exactly match the actual healthy services. Other
configuration changes remain rejected, private services/source/configuration
remain untouched, and the aggregate memory pool remains deferred.

The corrected Linux pipeline and publication receipt tests passed:60 cases,
21 subtests, four platform skips. The separate legacy public fast-gate contract
still references deleted simulation surfaces/formulas in two tests; its code
and resolver were not changed by this repair. Final publication is pending.

The first bounded-heap upload still exceeded the cgroup at13:43. Installed pinned
Wrangler4.111.0 confirms both root causes: its Pages uploader concurrently builds
three40MiB buffers/base64/JSON payloads, and its launcher maps a child's null exit
status (signal termination) to0. See the official pinned
[Pages uploader](https://github.com/cloudflare/workers-sdk/blob/wrangler@4.111.0/packages/wrangler/src/pages/upload.ts)
and [launcher](https://github.com/cloudflare/workers-sdk/blob/wrangler@4.111.0/packages/wrangler/bin/wrangler.js).

A repo-owned wrapper now retains that exact upstream uploader/protocol but runs
one8MiB target bucket at a time, with a direct512MiB Node child and faithful
signal/nonzero propagation. It changes only two uniquely identified Pages
transport constants in a temporary sibling copy; Worker transport, files,
hashes, manifest and existing upload retries remain unchanged. A single larger
allowed asset may exceed the bucket target and is uploaded alone. Unexpected
upstream source/version fails before upload. The upload Git environment now
uses the publisher's public-only Git identity, avoiding the old shared checkout's
missing-target warning. Both upload failure and verification failure are
excluded from automatic resume; read-back reconciliation precedes another
operator-authorized attempt.62 tests and21 subtests passed, including an offline
fake-package/real-child invocation and exact asset/marker verification.

## Actual production and trading receipts

The canonical cache-only release completed at14:16:57 KST. Its verified receipt
binds public commit4c62a5a9caf9ee674d720d4948015cb1ee0eb44b to
`https://9d6f7c18.kiwom-public-web.pages.dev`, both production aliases and28
sealed browser assets. Independently reread both aliases: data SHA256
`ca6170c7fcaa4f1787d8792735c612a59ed9646fd532600068877d20396055ad`
and asset SHA256
`b397e9a1de01efe8134d344ac4bd8544b4716a14fb5119f34cac716ee7774124`
agree. Accepted1,976/source1,983 with seven explicit quarantines. The publisher's
unchanged1,483MiB cgroup recorded `oom=0`, `oom_kill=0`; its filesystem cache still
reached the cap, which is not evidence of ample unused memory. No cap was raised.

The manifest was generated at12:48:41 KST onOctober12. Scanner/long-term source
snapshots areOctober12 06:38; anomaly snapshot isOctober11 02:35. These are
separate from the latest completed daily-bar/short-sale reference dateOctober8.
Do not call every source today's data merely because the file was regenerated.

Private source d8a7386 remains active. Public-only promotion preserved the shared
checkout, private services/configuration and installed memory limits exactly.
The passive private audit with `--require-live-orders` passed, with no critical
failures or warnings. At14:24:22, actual control state showed active real engine,
cycleOK at14:23:48, live quotes48/48,14 positions, zero pending/working orders and
no BUY pause. A real cycle evaluated666 candidates; zero passed all entry guards,
the BUY window was open and there was no technical BUY gate reason.

Fresh broker order history at14:24:22 confirmed INVENI(015360) SELL14 at14,490KRW,
order time10:16:24, residual0. Its broker order identifier exactly matches the
local FILLED row/filled_qty14. This is today's actual fill, before the repair;
post-repair fill count is0. Do not present runtime readiness or that earlier fill
as proof of a new post-repair trade. Long-term remains active with the existing
18:05 close-plan owner and next-session09:01-09:10 order window; future plan/order
events are not yet observed.

Evidence: host`tmp/linux_pipeline_morning.last.json`; public promotion receipt
`tmp/public-source-recovery-20261012T045236Z/receipt.json`; passive audit
`tmp/real_kstock_harness.audit.last.json`; external sanitized live proof
`C:/DeVelop/KIWOM_Data/operational-recovery/2026-10-12/trading-site-repair-live-proof.json`.
The last local rendered pass is being recorded separately after a Windows
cp949 diagnostic-print failure; the preview harness now enables scoped UTF-8
Python output. That local QA change does not advance deployed remote-main source.

## Final local site and real-engine verification

The last remaining local sync failure came from omitting `chart_history.stocks`
from the root checkout's descriptor collector. The October12 manifest declares
1,972 history files; the incomplete collector downloaded5,936 artifacts and then
failed strict history validation, retaining the previousOctober11 bundle.
The published4c62 source already includes this inventory; the primary checkout
now includes it too. History code/membership/digest-derived paths, bytes and
SHA256 remain checked. Atomic replacement preserves the previous good bundle
on failure. The focused integration check includes installed history, independent
repair of a corrupt cached history, cache reuse and failed replacement rollback;
it passed in both primary checkout and isolated worktree.

The complete sync installed7,908 declared artifacts plus manifest, with strict
freshness/quality true, zero quality issues and85 warnings, including legitimate
no-trade recent candles. Seven independent stock quarantines remain explicit.
Canonical root preview passed at14:50:59 on4275: `verified_deployed_bundle`,
`bundle_sync_warning=null`, new build rather than sealed old replay. Its data
SHA256 exactly matches production `ca6170c7…`. Browser verification passed and
the served assets matched the sealed local build. Optional disclosure404/500
warnings remain; that endpoint availability is not repaired by this release.
Native browser reload visibly shows `자료 갱신10/12` and `공매도 기준10/08`.
The local source keeps the user's unrelated dirty chart/UI work; its asset hash
therefore differs from the isolated production source, while data is identical.

At14:48:38 the real engine wasRUNNING, cycle14:48:32OK, quotes48/48,
14 positions and zero pending/working orders. At14:49:59 it was in its transient
PRICE_WARMUP phase, remained active, and cycle14:49:29 wasOK; cycle counter
advanced92031→92062. Latest181 candidates produced zero actionable entries,
BUY window open, no technical BUY gate and no new-BUY pause. This is current
monitoring and eligibility evidence, not an instruction to lower the strategy's
conditions to manufacture trades.

Fresh broker history at14:50:00 again contained today's single confirmed
INVENI015360 SELL14 at14,490KRW, order10:16:24, residual0; the local order is
FILLED14 at10:18:01. Post-repair fills remain0. No new live submission/fill or
new long-term close plan has been observed after recovery. Long18:05 planning
and next-session09:01-09:10 execution remain future evidence requirements.

Final evidence: `tmp/recovery-root-sync-latest.log`,
`tmp/kstock_site_harness.json`, `tmp/public_pages_quality_report.json`,
and external `trading-site-repair-final-engine.json` in the same operational
recovery directory as the earlier sanitized proof. Actual production publication
is complete; no monitoring automation or duplicate trading/planning job was added.


## Follow-up review before industry repair

## Public industry follow-up and second browser failure

The unchanged accepted public snapshot reproduced menu `other`189 versus
filter235. The menu resolved official `rs_group_key`; legacy `group_key=other`
added46 officially classified stocks in search. `other` now requires the same
resolved identity as its menu. ESTEC069510 is `industry:영상 및 음향기기 제조업`;
the raw trading group stays untouched. Its old `?industry=other` direct link
preserves the requested filter and discloses current category/condition mismatch.
Counts are observations, not fixed-universe regression gates. Synthetic Node
tests check membership parity dynamically, legacy compatible bookmarks, absent
official identities and direct-link wording. TypeScript and4276 browser QA passed
at15:40:44; Root4275 harness also passed15:58:59. Native4275 shows189 other,14 official audio/video rows including
ESTEC, and the corrected direct-link text. The Root harness's obsolete software
fixture was replaced with an identity derived from the current public rows.

Public-source promotion479077c preserved private source d8a7386, services and
caps. Its subsequent cache-only publication failed before upload in `public_smoke`.
Kernel evidence15:37:22 killed `chrome-headless` inside the1483MiB publisher
cgroup; `memory.events` reported oom1/oom_kill1. This is a second failure mode,
separate from earlier Wrangler buffering. The browser now derives its V8 old
space budget from the existing finite cgroup cap, leaving nominal native-process
headroom. This is not a totalRSS ceiling. Screenshot capture errors no longer
mask the original verification error. Actual full smoke and new OOM counters
must confirm this mitigation before reporting follow-up publication completed.
The aggregate memory pool remains deferred. New memory work is preparation only.

### Earlier follow-up runtime and disclosure evidence

At15:07:54 the real engine remainedRUNNING/cycleOK, quotes48/48,14 positions,
zero pending/working orders and persisted BUY pause/sell-only bothfalse. The
passive private audit again passed ready/live-orders. Dedicated preclose rerank
finished14:45:25 with190/190 quotes, no blockers/errors and zero attempts.
Its15-minute evidence expires15:00:25, before the15:15 absolute order deadline;
the subsequent default snapshot correctly cannot authorize preclose BUYs.
A cache `built_at` does not refresh its older `scanned_at`. These bounds are
unchanged. No extra rerank timer, forced order or weaker freshness gate was added.
A retained resume reason can be misleading in the generic cycle reason; the
specific `preclose_snapshot_buy_block_reason` records the actual source block.

The last disclosure warnings were traced to optional absent static files and a
static preview attempting its API proxy when no publicAPI listens on8100.
Static-only disclosure reads now stop after the optional static lookup rather
than calling that proxy. A missing payload shows `자료 미제공` and the DART search
link; only a valid empty payload says `최근 공시 없음`, and pending is separate.
The canonical4276 harness passed on production-identicalOctober12 data, and
native ESTEC info-panel inspection confirmed the unavailable message. Missing
optional static disclosure404 remains an availability observation, not proof of
no corporate filings. No credential or disclosure collector was fabricated.
