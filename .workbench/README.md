# Workbench

This folder supports development work without becoming a second project
knowledge system.

Start with [`content-map.md`](content-map.md) when a task explicitly needs
workbench support. It routes to the smallest validator, review, result,
site-specific support, candidate, or promotion file for the current task.

## Core Rule

- Source of truth remains code, tests, and the existing project docs.
- Use `.workbench/` for repeatable validation, review notes, and unpromoted
  workflow or routing candidates.
- Do not duplicate durable memory, strategy rationale, or decision history
  here.
- The wiki/project-understanding layer is `wiki/`; `00_Hubs/` and
  `10_Project_Truth/` through `70_Communication/` remain compatibility and
  vault-entry lanes. `.workbench/` is only the validation, review, capture, and
  candidate support layer.

## Primary Folders

- `validators/`: repeatable checks and checklists
- `results/`: saved validation outputs worth keeping
- `reviews/`: concise review notes for important changes
- `skill-candidates/`: repeated workflow ideas that may become project skills
- `ban-harness-candidates/`: legacy compatibility folder name for repeated
  forbidden-pattern candidates that may become validators, guards, or hard
  stops
- `routing/routing-candidates/`: repeated routing ideas that may become formal
  rules later
- `sites/`: site-specific validators and review artifacts for public-facing
  products such as `kiwom-public-web` and local web surfaces such as
  `kiwom-local-web`
- `external/`: third-party research snapshots kept only for comparison or
  scouting; not repo truth and not part of the normal reading path

## Optional Folders

- `events/`: append-only traces for incidents, live-session safety work, or
  other high-risk tasks that need explicit chronology
- `memory/`: pointers and retained historical promotion evidence; no active counters

## Promotion Boundary

Use candidate records to propose promotion into the correct durable layer:

- `.agents/skills/` for project-local repeatable skills
- global skills when the rule should travel across repositories
- `AGENTS.md` or operating rules when the rule is project governance
- strategy memory when the rule is a durable strategy or operator contract

Do not auto-promote directly into any durable layer without explicit approval.

## Operational Commands

- Recommend whether to save a workbench artifact:
  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\recommend_workbench_capture.ps1 -ChangedFiles 3 -Format json`
- Capture a completed review into workbench artifacts + memory, and opt into
  daily history only when the change is durable enough:
  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\capture_post_review_artifacts.ps1 -Slug example-review -Title "Example review" -Date 2026-05-28 -ChangedFiles 4 -Validation "build passed||browser console clean" -ChangeSummary "operator copy clarified" -RemainingRisk "fresh-state visual pass still pending" -FollowUp "After the next fresh scan, confirm fresh candidate rows still render cleanly." -SaveReview -SaveResult -UpdateDailyHistory -Format json`
- Validate the workbench:
  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\validate_workbench.ps1`
- Validate the local/public web split:
  `powershell -NoProfile -ExecutionPolicy Bypass -File .workbench\validators\validate_web_surface_split.ps1`
- Validate the local operator site only:
  `powershell -NoProfile -ExecutionPolicy Bypass -File .workbench\sites\kiwom-local-web\validators\validate_local_web_service.ps1`
- Validate the public read-only site only:
  `powershell -NoProfile -ExecutionPolicy Bypass -File .workbench\sites\kiwom-public-web\validators\validate_public_web_service.ps1`
- Create a result draft:
  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\new_workbench_artifact.ps1 -Kind result -Slug example-task`
- Create a review draft:
  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\new_workbench_artifact.ps1 -Kind review -Slug example-task`
- Create a skill candidate draft:
  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\new_workbench_artifact.ps1 -Kind skill-candidate -Slug example-candidate`
- Create a ban-harness candidate draft:
  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\new_workbench_artifact.ps1 -Kind ban-harness-candidate -Slug example-ban`
- Create a routing candidate draft:
  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\new_workbench_artifact.ps1 -Kind routing-candidate -Slug example-route`

## Capture And Promotion

The policy owner is
`docs/process/operating-system.md#workbench-rule`.

- Default: no extra artifact and no paperwork approval question.
- File count and repetition flags are compatibility inputs only.
- Safety/recovery work warrants one review; reusable results need explicit
  selection. Routine passing validation does not cause extra files.
- `capture_post_review_artifacts.ps1` saves a review for `-HighRisk`,
  `-RollbackNeeded`, or `-SaveReview`; results require `-SaveResult`.
  Daily history remains opt-in with `-UpdateDailyHistory`, and real next-session
  risks remain opt-in with `-FollowUp`.
- Automatic promotion counters and count-triggered candidate creation are
  retired. Existing ledgers and candidates are retained, not erased.
- Draft a candidate through `new_workbench_artifact.ps1` only when independent
  evidence and demonstrated benefit warrant a reusable rule. Permanent
  promotion still requires explicit approval.
- The validator reports optional folder and prose-format gaps as warnings.
  Invalid JSON and missing core checkout entrypoints still fail.

Site-specific validation remains in the appropriate local/public site folder;
cross-surface checks continue to protect the public/private boundary.
