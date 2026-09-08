# Workbench Content Map

This is the routing index for `.workbench/`.

Use the smallest workbench file that answers the current validation, review,
capture, or promotion question. Do not treat `.workbench/` as durable KIWOM
project truth.

## Fast Path

1. Read this file when workbench support is needed.
2. Read `README.md` for the workbench boundary and capture decisions.
3. Read the smallest validator, site workbench, review, result, or candidate file
   needed for the task.
4. Return durable lessons to `docs/`, `wiki/`, `00_Hubs/`, daily history, decision
   history, strategy memory, or strategy review evidence instead of expanding
   `.workbench/` into a second knowledge base.

## Authority Boundary

- `wiki/` is the KIWOM project-understanding layer.
- `00_Hubs/` and `10_Project_Truth/` through `70_Communication/` are
  compatibility and vault-entry lanes.
- `.workbench/` owns validation support, concise review artifacts, candidate
  workflows, and historical promotion evidence.
- `docs/` remains the durable source-of-truth layer.
- `C:\DeVelop\KIWOM_Data` remains the raw evidence layer for logs,
  screenshots, CSV, JSON, replay exports, and large artifacts.

## Routing Table

| Need | Read |
| --- | --- |
| Workbench boundary or capture decisions | `README.md` |
| Repeatable validation commands | `validators/README.md` |
| Build, test, smoke, triage, or doc-review checks | `validators/*.md` |
| Public/local web surface validation | `sites/<site>/README.md` and `sites/<site>/validators/` |
| Cross-surface local/public boundary check | `validators/validate_web_surface_split.ps1` |
| Saved validation evidence | `results/README.md` and matching result files |
| Concise review artifacts | `reviews/README.md` and matching review files |
| Third-party research snapshots kept for comparison only | `external/` |
| Unpromoted project-local workflow ideas | `skill-candidates/README.md` |
| Unpromoted forbidden-pattern guard candidates (legacy compatibility folder name) | `ban-harness-candidates/README.md` |
| Unpromoted routing ideas | `routing/routing-candidates/README.md` |
| Repeated historical promotion evidence | `memory/README.md` and `memory/promotion-ledger.json` |
| High-risk chronology or incident trace | `events/README.md` |

## What Not To Store Here

- Current strategy meaning.
- Durable operator workflow rules.
- Broker, order, risk, or execution truth.
- Project decisions that should live in `docs/decision_history/`.
- Daily project history that should live in `docs/daily_history/`.
- Raw runtime data that belongs under `C:\DeVelop\KIWOM_Data`.

`external/` is allowed only for third-party research snapshots or repo mirrors
kept for comparison. It is not KIWOM truth, not a reviewed dependency lane, and
not part of the default reading path.

## Promotion Rule

When a workbench result or review exposes a reusable lesson, promote the lesson to
the smallest durable layer:

- `docs/project-map.md` for routing and ownership.
- `docs/process/operating-system.md` for process rules.
- `docs/strategy_memory/` for current strategy or operator contracts.
- `docs/decision_history/` for durable rationale.
- `docs/daily_history/YYYY-MM-DD.md` for daily change history.
- `wiki/` for project-understanding pages.
- `00_Hubs/` or a `10_*` through `70_*` lane only for compatibility or
  vault-entry routing.
