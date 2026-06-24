# Smoke Validation Notes

Quick end-to-end check:

1. Ask whether the work is worth saving:
   `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\recommend_workbench_capture.ps1 -ChangedFiles 5 -VerificationWorthSaving -Format json`
2. Capture a post-review artifact bundle:
   `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\capture_post_review_artifacts.ps1 -Slug smoke-check -Title "Smoke check" -Date 2026-05-26 -ChangedFiles 5 -Validation "validator passed" -ChangeSummary "smoke flow exercised" -RemainingRisk "manual content review still recommended" -FollowUp "Re-run the smoke flow after the next workbench workflow change." -Format json`
3. Validate the workbench:
   `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\validate_workbench.ps1`

Use this when you changed workbench templates, helper output, or candidate rules
and want a fast real workflow check.
