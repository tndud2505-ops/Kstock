---
vault: internal
doc_type: operating_rule
read_when:
  - docs_memory
  - strategy
  - ui
  - trading_review
  - operations
status: active
durability: durable
trust_level: confirmed_project
owner: process
source_paths:
  - AGENTS.md
  - AI_CONTEXT.md
  - docs/project-map.md
  - docs/process/operating-system.md
related_data_paths:
  - C:\DeVelop\KIWOM_Data
---

# Request Routing

Use the smallest reading path that can answer the request.

Entry docs are [AGENTS.md](../AGENTS.md), [AI_CONTEXT.md](../AI_CONTEXT.md),
[docs/project-map.md](../docs/project-map.md), and
[docs/process/operating-system.md](../docs/process/operating-system.md).

## Strategy

Read:

1. [AGENTS.md](../AGENTS.md)
2. [AI_CONTEXT.md](../AI_CONTEXT.md)
3. [docs/project-map.md](../docs/project-map.md)
4. [docs/process/operating-system.md](../docs/process/operating-system.md)
5. [docs/strategy_memory/strategy-catalog.md](../docs/strategy_memory/strategy-catalog.md)
6. only the relevant current-strategy notes from [20_Strategy_Current/00_Hub.md](../20_Strategy_Current/00_Hub.md)

## Trading Review

Read:

1. the four entry docs above
2. [docs/process/autonomous-review-agent-protocol.md](../docs/process/autonomous-review-agent-protocol.md)
3. [docs/strategy_memory/agent_state.json](../docs/strategy_memory/agent_state.json)
4. the relevant notes from [40_Trading_Reviews/00_Hub.md](../40_Trading_Reviews/00_Hub.md)
5. linked raw data under `C:\DeVelop\KIWOM_Data`

## UI Or UX Review

Read:

1. the four entry docs above
2. [30_Project_UX/00_Hub.md](../30_Project_UX/00_Hub.md)
3. the relevant frontend module docs from [60_Operations/00_Hub.md](../60_Operations/00_Hub.md)
4. only then optional support from `C:\DeVelop\Common_Knowledge_Vault\20_UI_UX_Knowledge`

## Docs Memory Or Cleanup

Read:

1. the four entry docs above
2. [00_Hubs/20_Knowledge_Layers.md](./20_Knowledge_Layers.md)
3. [wiki/index.md](../wiki/index.md) only when project understanding is needed
4. [wiki/maps/docs-map.md](../wiki/maps/docs-map.md) for active working truth
   or [wiki/maps/record-layers.md](../wiki/maps/record-layers.md) for raw
   history and review evidence
5. the relevant compatibility lane only when an older vault entry is needed:
   [10_Project_Truth](../10_Project_Truth/00_Hub.md),
   [20_Strategy_Current](../20_Strategy_Current/00_Hub.md),
   [30_Project_UX](../30_Project_UX/00_Hub.md),
   [40_Trading_Reviews](../40_Trading_Reviews/00_Hub.md),
   [50_Decisions_History](../50_Decisions_History/00_Hub.md),
   [60_Operations](../60_Operations/00_Hub.md), or
   [70_Communication](../70_Communication/00_Hub.md)
6. [docs/daily_history/daily-history-index.md](../docs/daily_history/daily-history-index.md)
7. [docs/process/task-validation-matrix.md](../docs/process/task-validation-matrix.md)
   when choosing minimum checks by scenario
8. `.workbench/content-map.md` only when validation artifacts, review artifacts,
   promotion candidates, or harness routing are the task

## Research Or Strategy Ideation

Read:

1. internal truth first
2. current strategy state second
3. only the needed common notes from `C:\DeVelop\Common_Knowledge_Vault\10_Stock_Market_Knowledge`

## Operations / Session / Startup

Read:

1. the entry docs
2. [docs/process/kiwoom-session-gateway-plan.md](../docs/process/kiwoom-session-gateway-plan.md)
3. relevant startup or guard scripts from [docs/project-map.md](../docs/project-map.md)
4. [docs/process/task-validation-matrix.md](../docs/process/task-validation-matrix.md)
   before choosing checks

Escalate when Gateway restart, live session state, positions, working orders,
or unverifiable broker/account state is involved.

## Exclusions By Default

- `.workbench/`
- `cache/`
- `output/`
- raw screenshots or logs copied into durable notes

Read those only when the request explicitly needs validation artifacts or raw runtime evidence.

## Authority Split

- `wiki/` explains what KIWOM means and where project understanding lives.
- `00_Hubs/` and `10_*` through `70_*` remain compatibility and vault-entry
  routing lanes.
- `.workbench/` explains how to validate, review, capture, or promote support
  artifacts.
- `docs/` remains the durable source-of-truth layer.
- `C:\DeVelop\KIWOM_Data` remains the raw evidence layer.
