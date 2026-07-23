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
- count repeated structural feedback in `.workbench\memory\promotion-ledger.json`
- auto-create a `.workbench\skill-candidates\` draft when the same promotion key
  reaches the repetition threshold
- treat `blocked-pattern` capture as a three-strike unblock-rule promotion flow
- treat `forbidden-pattern` capture as a three-strike promotion flow into
  `.workbench\ban-harness-candidates\`
- default the repetition threshold to `2` for `global-skill` and `agents-rule`
- default the repetition threshold to `3` for `project-local-skill` and `strategy-memory`
- allow `-PromotionThreshold` to override the default when a case is unusually clear or unusually noisy

Default behavior is intentionally conservative. Routine passing validation or
small wording work should not create review/result/daily-history files unless
the operator or reviewer explicitly opts in.
