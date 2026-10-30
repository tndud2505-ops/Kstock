# Post-Review Capture Notes

Use this after a meaningful UI, contract, or runtime review when you want the
project to remember both the saved artifacts and the next follow-up.

Primary command:

- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\capture_post_review_artifacts.ps1 -Slug example-review -Title "Example review" -Date 2026-05-28 -ChangedFiles 4 -Validation "build passed||browser console clean" -ChangeSummary "operator copy clarified||stale empty state visible" -RemainingRisk "fresh-state visual pass still pending" -FollowUp "After the next fresh scan, confirm fresh candidate rows still render cleanly." -SaveReview -SaveResult -UpdateDailyHistory -Format json`

This flow can:

- save a `.workbench/reviews/` artifact
- save a `.workbench/results/` artifact when validation evidence is worth keeping
- append a next-session watch item to `docs\strategy_memory\agent_state.json`
- append a compact note to `docs/daily_history/YYYY-MM-DD.md` only when
  `-UpdateDailyHistory` is supplied

File counts and repetition do not create artifacts or promotion candidates.
Existing ledgers and candidates are preserved. Explicit `Promotion*` options
emit a compatibility warning and do not update them. Judge reusable lessons
from actual evidence and record them in the established durable documents.

Default behavior is intentionally conservative. Routine passing validation or
small wording work should not create review/result/daily-history files unless
the operator or reviewer explicitly opts in.
