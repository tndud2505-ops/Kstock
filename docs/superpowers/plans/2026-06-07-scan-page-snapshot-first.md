# Scan Page Snapshot-First Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show the last saved scan snapshot immediately on the scan page, allow one bootstrap auto scan only when no snapshot exists, and keep manual rescans in the autotrade screen.

**Architecture:** Keep the backend recommendation APIs snapshot-based. Change only the scan page gating so stale snapshots remain viewable, then add a one-time frontend bootstrap that calls the existing autotrade scan refresh endpoint only when the page has no snapshot metadata and no rows.

**Tech Stack:** React, TypeScript, TanStack Query, existing FastAPI autotrade refresh endpoint

---

### Task 1: Document and verify current scan page gating

**Files:**
- Modify: `C:\DeVelop\Stock_Trading\KIWOMWEB\src\pages\ScanPage.tsx`

- [ ] Confirm the page currently hides rows when `snapshot_is_stale` is true.
- [ ] Confirm the page currently loads rows from `/api/scan/results` and snapshot metadata from `/api/meta/snapshot`.
- [ ] Confirm no dedicated scan-page refresh action exists today.

### Task 2: Keep stale snapshot rows visible

**Files:**
- Modify: `C:\DeVelop\Stock_Trading\KIWOMWEB\src\pages\ScanPage.tsx`

- [ ] Remove the `snapshotStale` gate from the visible-row calculation so rows are hidden only for loading or request failure.
- [ ] Replace the stale-only empty state with inline stale warning copy while still rendering the normal table/filter workspace.
- [ ] Keep the stale timestamp and snapshot status obvious in the page summary.

### Task 3: Add one-time empty bootstrap refresh

**Files:**
- Modify: `C:\DeVelop\Stock_Trading\KIWOMWEB\src\pages\ScanPage.tsx`
- Modify: `C:\DeVelop\Stock_Trading\KIWOMWEB\src\api\scanApi.ts`

- [ ] Add a small API helper that reuses `/api/autotrade/refresh-scan`.
- [ ] Add a one-time page bootstrap effect/mutation that runs only when:
  - snapshot timestamp is missing
  - scan rows are empty
  - page requests are otherwise loaded
- [ ] Prevent retry loops by tracking whether the bootstrap was already attempted for the current mount.
- [ ] On success, invalidate the scan snapshot and scan results queries.
- [ ] On failure, show a clear empty/error state and stop retrying automatically.

### Task 4: Update operator-facing empty/stale states

**Files:**
- Modify: `C:\DeVelop\Stock_Trading\KIWOMWEB\src\pages\ScanPage.tsx`

- [ ] Distinguish these cases in copy:
  - loading
  - filter/meta failure
  - bootstrap-in-progress because no snapshot exists
  - stale snapshot available
  - no rows after successful load
- [ ] Make it clear that later refresh belongs to the trading/autotrade scan refresh flow.

### Task 5: Verify and record

**Files:**
- Modify: `C:\DeVelop\Stock_Trading\docs\daily_history\2026-06-07.md`

- [ ] Run `C:\DeVelop\Stock_Trading\KIWOMWEB> npm run build`
- [ ] Record the behavior change and verification in daily history.
