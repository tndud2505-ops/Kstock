# Post-Review Capture Notes

Policy: `docs/process/operating-system.md#workbench-rule`.

Use the existing capture helper only when a completed review has safety,
recovery, decision, or reusable evidence worth retaining.

- `-HighRisk`, `-RollbackNeeded`, or `-SaveReview`: save one review.
- `-SaveResult`: explicitly save reusable validation evidence.
- `-UpdateDailyHistory`: append meaningful change rationale.
- `-FollowUp`: retain a real unresolved next-session risk without duplicates.
- `-ChangedFiles`, routine `-Validation`, and legacy `-Promotion*` arguments
  do not create extra artifacts or increment counters.

Example:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\capture_post_review_artifacts.ps1 -Slug recovery-review -Title "Recovery evidence" -RollbackNeeded -RollbackPoint "Restore the previous verified artifact" -Validation "recovery check passed" -Format json
```

Existing promotion ledgers/candidates remain historical evidence. New rule
candidates use the ordinary artifact helper after evidence review, not a count
threshold. Permanent promotion still needs explicit approval.
