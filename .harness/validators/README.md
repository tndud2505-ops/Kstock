# Validators

Store lightweight, repeatable development checks here.

Primary commands:

- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\recommend_harness_capture.ps1 -ChangedFiles 3 -Format json`
- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\capture_post_review_artifacts.ps1 -Slug example-review -Title "Example review" -Date 2026-05-28 -ChangedFiles 4 -Validation "build passed||browser console clean" -ChangeSummary "operator copy clarified" -RemainingRisk "fresh-state visual pass still pending" -FollowUp "After the next fresh scan, confirm fresh candidate rows still render cleanly." -SaveReview -SaveResult -UpdateDailyHistory -Format json`
- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\validate_thin_harness.ps1`
- `python -m unittest tests.test_thin_harness_scripts -v`

Use the focused notes in this folder when a change needs:

- a build-oriented check
- a test-oriented check
- a smoke run with draft artifact creation
- a docs/path review pass

Do not store:

- durable project decisions
- raw runtime logs
- duplicate copies of docs that already live under `docs/`
