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
