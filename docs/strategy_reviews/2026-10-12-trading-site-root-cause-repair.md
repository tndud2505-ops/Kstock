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
