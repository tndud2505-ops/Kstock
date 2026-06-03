# Documentation Review Notes

Primary docs/path check:

- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\validate_thin_harness.ps1`

Capture-decision check:

- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\recommend_harness_capture.ps1 -ChangedFiles 3 -Format json`

Post-review capture check:

- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\capture_post_review_artifacts.ps1 -Slug example-review -Title "Example review" -Date 2026-05-28 -ChangedFiles 4 -Validation "build passed||browser console clean" -ChangeSummary "operator copy clarified" -RemainingRisk "fresh-state visual pass still pending" -FollowUp "After the next fresh scan, confirm fresh candidate rows still render cleanly." -Format json`

This catches:

- path existence
- stale reference checks
- structure consistency
- basic handoff completeness
