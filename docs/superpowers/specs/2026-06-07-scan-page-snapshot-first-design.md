# Scan Page Snapshot-First Design

**Goal:** Make the recommendation/scan page open from the last saved snapshot immediately, without forcing operators to refresh the scan every time they enter the page.

## Agreed Behavior

- The scan/recommendation page shows the last saved snapshot immediately.
- If the snapshot is stale, the page still shows it and marks it as stale instead of hiding all results.
- If no snapshot exists at all on first page entry, the page may trigger one automatic scan attempt.
- After that first empty-state bootstrap, rescanning belongs to the autotrade screen manual refresh flow.
- Real autotrade start-time safety refresh remains unchanged.

## Why

- Current UI hides all results when `snapshot_is_stale` is true, which makes the operator feel forced to rescan before they can even review prior candidates.
- The backend recommendation APIs already read saved snapshot data, so the frontend can safely show stale snapshot content with warning copy.
- The user wants scan refresh to be an explicit operator action from the trading console, not an implicit page-entry side effect.

## Intended UX

- Normal entry:
  - Open page
  - See latest saved candidate list immediately
  - If stale, see a warning banner/copy, but rows remain visible
- Empty bootstrap:
  - No snapshot timestamp and no rows
  - Trigger one automatic scan refresh attempt
  - Reuse the returned snapshot after the refresh completes
  - If the attempt fails, show a clear empty/error state without retry looping

## Scope

- Frontend scan/recommendation page state handling
- Reuse existing `/api/autotrade/refresh-scan` bootstrap path only when no snapshot exists
- No live order, broker, risk, or autotrade execution logic change

## Risks

- Reusing the autotrade refresh endpoint from the scan page could blur ownership if it runs too often, so the bootstrap must be strictly one-time per empty page mount.
- Showing stale data can mislead if the stale state is not obvious, so the stale notice must stay prominent.

## Verification

- Build frontend successfully
- Confirm stale snapshot still renders rows
- Confirm missing snapshot triggers one automatic refresh attempt only once per mount
- Confirm failed bootstrap does not infinite-loop
