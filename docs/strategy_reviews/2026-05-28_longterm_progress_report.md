# Long-Term Progress Report

Date: `2026-05-28`
Scope: `longterm_research_only`
Mode: `paper_only`

## Summary

- Current long-term universe: `1,142`
- Current ready-for-12m-review names: `1,135`
- Current unready names inside the active universe: `7`
- Realistic filtered expansion ceiling: `2,535`
- Additional common-equity candidates after filters: `1,395`
- Practical expansion rule: move through the pending queue in fixed `200-name` batches, not a blind jump to `3,000`

## Manual Mapping Focus

- The current active `1,142`-name universe already has `taxonomy_alias_coverage_pct=100.0`.
- The real manual-mapping workload is now concentrated in the `1,395` expansion queue.
- First `200-name` KIND-enriched batch reference:
  - `180` names can move straight to `prepare_daily_cache`
  - `20` names stay blocked at `review_taxonomy_then_prepare_daily_cache`
- This means the immediate operator target is not "finish all 1,395 at once".
- The realistic operating target is:
  - clear `180` taxonomy-ready names first
  - separately review the blocked `20`
  - then move to the next `200-name` batch

## Operating Rule

- Keep the long-term lane `research-only` and `order-disconnected`.
- Do not score expansion names until both are true:
  - `12-month daily cache` exists
  - `taxonomy/theme mapping` is ready
- Use `200-name` batches as the fixed weekly or rolling work unit.
- Treat each batch as two queues:
  - `prepare_daily_cache`
  - `review_taxonomy_then_prepare_daily_cache`

## Batch Commands

Run from repo root:

```powershell
$env:PYTHONIOENCODING='utf-8'
.\.venv\Scripts\python.exe .\scripts\export_longterm_daily_backfill_batch.py --include-kind --batch-size 200 --batch-number 1
.\.venv\Scripts\python.exe .\scripts\export_longterm_daily_backfill_batch.py --include-kind --batch-size 200 --batch-number 2
.\.venv\Scripts\python.exe .\scripts\export_longterm_daily_backfill_batch.py --include-kind --batch-size 200 --batch-number 3
.\.venv\Scripts\python.exe .\scripts\export_longterm_daily_backfill_batch.py --include-kind --batch-size 200 --batch-number 4
.\.venv\Scripts\python.exe .\scripts\export_longterm_daily_backfill_batch.py --include-kind --batch-size 200 --batch-number 5
.\.venv\Scripts\python.exe .\scripts\export_longterm_daily_backfill_batch.py --include-kind --batch-size 200 --batch-number 6
.\.venv\Scripts\python.exe .\scripts\export_longterm_daily_backfill_batch.py --include-kind --batch-size 200 --batch-number 7
```

Expected queue shape:

- Batch `1` to `6`: `200` names each
- Batch `7`: remaining `195` names

## Output Convention

- Batch 1 keeps the original filenames:
  - `output/longterm_daily_backfill_batch_<date>.json`
  - `output/longterm_daily_backfill_batch_<date>.csv`
  - `output/longterm_taxonomy_review_batch_<date>.csv`
- Batch 2 and later use numbered filenames:
  - `output/longterm_daily_backfill_batch_<date>_batch_02.json`
  - `output/longterm_daily_backfill_batch_<date>_batch_02.csv`
  - `output/longterm_taxonomy_review_batch_<date>_batch_02.csv`

## Recommended Weekly Loop

1. Export the current `200-name` batch with `--include-kind`.
2. Split rows by `next_action`.
3. Finish `prepare_daily_cache` rows first.
4. Review `taxonomy` blockers with official-source priority.
5. Keep blocked names out of long-term score input.
6. Move to the next batch only after the current batch has a clean status update.

## Weekly Search And Classification Rule

- Keep a separate weekly `issue/theme discovery` loop; do not mix it into the batch queue.
- Search should prioritize `official_policy`, `official_contract`, and `issuer_event` evidence before broad news.
- Classify every new theme into one of:
  - `structural_theme`
  - `official_policy_theme`
  - `contract_order_theme`
  - `supply_chain_theme`
  - `cycle_turn_theme`
  - `rumor_theme`
- Map linked stocks into:
  - `direct_beneficiary`
  - `value_chain_beneficiary`
  - `reference_only`
- Only `direct_beneficiary` names with ready taxonomy and ready `12-month daily cache` can move toward long-term score input.
- `sector_news` and `rumor_theme` rows stay `watch-only` unless later upgraded by official or issuer-tier evidence.

Reference policy:

- `docs/strategy_reviews/2026-05-28_longterm_2500_expansion_operating_plan.md`
- `config/longterm_issue_classification_policy.json`
- `docs/strategy_reviews/2026-05-28_longterm_ai_issue_queue_plan.md`

## Next Target

- Strategic ceiling: `2,535`
- Current active universe: `1,142`
- Remaining expansion queue: `1,395`
- Operational target: keep clearing `200-name` slices until the queue is exhausted
