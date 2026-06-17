# Capture Triage Notes

Use this before creating new thin-harness artifacts for ordinary development
work.

Primary recommendation command:

- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\recommend_harness_capture.ps1 -ChangedFiles 3 -Format json`

Decision rule:

- `auto_create`: high-value capture; create the recommended draft now
- `ask_user`: useful enough to ask once, but not strong enough to auto-save
- `skip`: do not add thin-harness paperwork

Good automatic capture triggers:

- high-risk or rollback-sensitive changes
- broad multi-file changes
- verification worth preserving for regressions
- repeated workflow or repeated failure pattern candidates

After a review is already complete, use
`scripts\capture_post_review_artifacts.ps1` instead of manually writing the
same review/result/follow-up into multiple places.

Good skip triggers:

- tiny one-off edits
- routine green checks with no reuse value
- changes already fully represented in durable docs without extra validation need
