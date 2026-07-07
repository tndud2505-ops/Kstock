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
- `memory/`: pointer-only support when the project already has an established
  memory layout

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

## Practical Thresholds

### Capture Decision Flow

- `auto_create`: the artifact is clearly worth keeping; create it now
- `ask_user`: the artifact might help, but ask once before adding paperwork
- `skip`: do not create a workbench artifact for this work

Use `scripts\recommend_workbench_capture.ps1` to drive that decision. The
intended workflow is:

- high-value work creates its own draft
- medium-value work asks the user briefly
- low-value work leaves no workbench record

For the web split, prefer this storage boundary:

- `kiwom-local-web/`: local operator screen reviews and validator evidence
- `kiwom-public-web/`: public read-only site reviews and validator evidence
- root `.workbench/validators/validate_web_surface_split.ps1`: cross-surface
  boundary enforcement

The local operator surface may reuse the same shell language and presentation
primitives as the public product, but that does not mean the same component
tree or content parity. Local workbench checks must still preserve the
autotrade/account/order/Gateway behavior boundary.

When a meaningful review is already complete, use
`scripts\capture_post_review_artifacts.ps1` to store the review/result only
when the recommender says `auto_create` or when you pass `-SaveReview` /
`-SaveResult`. It pushes real follow-up risk into
`docs\strategy_memory\agent_state.json` when `-FollowUp` is supplied. Pass
`-UpdateDailyHistory` only for meaningful durable project history.

When the same structural feedback repeats, pass promotion fields to
`scripts\capture_post_review_artifacts.ps1` so the capture flow can:

- count repeated occurrences in `.workbench\memory\promotion-ledger.json`
- classify the intended promotion layer
- auto-create a skill candidate draft once the repetition threshold is met
- treat repeated `blocked-pattern` capture as a three-strike auto-promotion
  flow for unblock rules
- treat repeated `forbidden-pattern` capture as a three-strike auto-promotion
  flow into `.workbench/ban-harness-candidates/` (legacy compatibility folder
  name)
- use `2` as the default threshold for `global-skill` and `agents-rule`
- use `3` as the default threshold for `project-local-skill` and `strategy-memory`
- allow explicit override with `-PromotionThreshold` when a case truly needs it

### Save A Result When

- the failure reason matters
- the artifact can help prevent regression
- the output is useful for later reproduction
- the output is useful for benchmark or before-after comparison

Do not save every routine success result.

### Promote A Skill Candidate When

- the same problem or workflow repeated enough to clear its target threshold
- the pattern is general enough to reuse
- it is not tightly bound to one file, one machine, or one person's situation
- real validation showed that the workflow helped

When these conditions appear satisfied, automatically propose promotion in the
current review or final response. Still require explicit approval before
changing the actual target layer.

### Promote A Routing Candidate When

- the same wording or failure type repeated
- using a specific skill materially improved resolution
- the trigger is narrow enough to avoid noisy over-routing

When these conditions appear satisfied, automatically propose promotion in the
current review or final response. Still require explicit approval before
turning the candidate into an approved routing rule or always-on project
behavior.
