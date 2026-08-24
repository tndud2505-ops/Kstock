# Preclose Live-Quote Overflow Review

## Verdict

`useful_now`: the failure was a batching-contract defect, not a broker or quote
provider outage. A per-request safety size was incorrectly enforced as a global
candidate limit.

## Evidence checked

- Production audit at `2026-08-19T14:57:20+09:00`
- Production preclose decision with 106 structured bullish candidates
- `platform/api/web_shell_service.py`
- `domains/execution/preclose_rerank_contract.py`
- focused preclose, execution, scheduler, and runtime-audit tests

## Confirmed findings

- The 106 candidates consisted of 100 rebound, 3 breakout, and 3 pullback
  setups.
- Only pullback is eligible for live preclose entry.
- The endpoint counted all 106 live and shadow setups against the unchanged
  48-symbol quote cap and returned before any quote request.
- This produced `live_price_count=0`,
  `eligible_universe_exceeds_live_quote_cap`, and the dependent
  `live_price_coverage_incomplete` blocker.
- No preclose order was attempted or accepted.

## Resolution

- Keep 48 as the maximum size of one quote request.
- Clamp any larger legacy environment value to 48 rather than creating another
  operator setting.
- Automatically process a larger universe in consecutive batches; the observed
  106-candidate case becomes `48 + 48 + 10`.
- Reuse that batching path in the later real-order price warmup instead of
  sending the complete preclose universe in one gateway request.
- Do not add a setting, button, manual retry mode, or second scheduler path.
- Require every batch and every quote to finish before the 15:15 deadline;
  otherwise retain zero order authority for the decision.
- Preserve 100% live-price coverage, 120-second quote freshness, the 15:15
  deadline, CTX, market-risk, price-range, account, budget, duplicate-order,
  group, and maximum-selection gates.
- Record candidate, batch, completed-batch, quote, and shadow counts in the
  rerank state for bounded diagnosis without a new operator control.
- Compare requested and resolved code membership by count and fingerprint;
  any omission or mismatch retains zero order authority.
- Preserve same-session order-attempt evidence across reranks and subtract it
  from the two-attempt session allowance.
- Preserve the per-code batch timestamp into the order decision so an early
  batch cannot borrow the final batch's freshness; persist each attempt before
  order evaluation so a failure or restart cannot reopen the allowance.
- Preserve the session date and attempted group identities through blocked and
  failed rerank results, preventing a reconnect or alternate code from
  reopening the session/group allowance.
- Apply the same preservation to the preparation phase because it writes the
  shared rerank state and must not erase a later session trace when called out
  of sequence.

## Verification

- Production-shaped regression: 100 rebound + 3 breakout + 3 pullback is sent
  to quote collection without truncation.
- The batching contract covers 106 codes exactly once as `48 + 48 + 10`.
- Crossing 15:15 before a later batch stops collection and leaves incomplete
- Crossing 15:15 before or during a batch leaves the decision blocked.
- A legacy batch value above 48 is clamped, and a requested code omitted from
  the resolved universe blocks the endpoint even if reported quote coverage is
  otherwise 100%.
- The decision contract still blocks incomplete or stale live quotes and
  limits selection to two rows and one row per group.

## Rollback condition

Rollback to production backup commit
`f2aa2ca84e5b2afceb40c4d6d6e0ccfbb5b148f8` if any non-pullback becomes
order-eligible, more than two rows are selected, a code is omitted or queried
twice, incomplete live quotes produce a ready decision, the 15:15 deadline is
crossed, or position/pending-order reconciliation changes unexpectedly.

## Deployment evidence

- Production source and all five healthy containers:
  `fb273c11895ada8310f0cd614f830c2a8246362d`
- Regression: 418 passed, 16 subtests
- Final audit: `ready=yes`, `live-orders=yes`, `auth=ready`, 3 positions,
  0 pending orders
- After-close short-term `PAUSED` is expected; the scheduler is running with
  next-session events registered for 2026-08-20.
