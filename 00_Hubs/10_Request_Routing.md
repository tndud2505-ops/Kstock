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
  - C:\DeVelop\Kstock\.local-data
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
5. linked raw data under `C:\DeVelop\Kstock\.local-data` (legacy links still resolve)

## Simulation / Replay Surface

Read:

1. the four entry docs above
2. [docs/strategy_memory/shortterm-autotrade-runtime-guide.md](../docs/strategy_memory/shortterm-autotrade-runtime-guide.md)
3. [docs/strategy_memory/strategy-catalog.md](../docs/strategy_memory/strategy-catalog.md)
4. the simulation lane in [docs/project-map.md](../docs/project-map.md)
5. relevant public/local web module docs only after the route is clear

Use this lane for replay summaries, simulation API, and `/simulation` UI work.
For the agreed daily lead/lag replacement and cache/training/publication split,
follow [the agreement](../docs/strategy_memory/strategy-catalog.md#agreed-contract-and-evidence-routing)
and [its existing-test bundle](../docs/process/task-validation-matrix.md#daily-leadlag-agreement-bundle).
Do not route these questions through trading review unless the request is
explicitly about outcome critique or post-market evidence.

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
   promotion candidates, or support-layer routing are the task

## Communication Or Operator HTML

Read:

1. the four entry docs above
2. [project-communication/README.md](../project-communication/README.md)
3. [70_Communication/00_Hub.md](../70_Communication/00_Hub.md)
4. only then the specific HTML guide that matches the operator question

Use this lane when the task is about operator-facing explanation HTML, active
guide versus historical deck classification, or communication artifact cleanup.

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

## Automation / Pre-Live / Long-Term Engine

Read:

1. the four entry docs above
2. [docs/strategy_memory/strategy-catalog.md](../docs/strategy_memory/strategy-catalog.md)
3. [docs/process/autotrade-premarket-readiness-and-autostart.md](../docs/process/autotrade-premarket-readiness-and-autostart.md)
4. [docs/process/discord-remote-autotrade-runbook.md](../docs/process/discord-remote-autotrade-runbook.md)
5. the automation or long-term-engine lane in [docs/project-map.md](../docs/project-map.md)
6. only then the relevant scripts, tests, and runtime outputs

Use this lane for `pre_live_full_verification`, `tomorrow_automation_go_no_go`,
`run_longterm_next_session_orders`, `run_longterm_close_refresh`, and
long-term engine readiness or rebalance questions.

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
- `C:\DeVelop\Kstock\.local-data` is the raw evidence layer outside Git;
  `C:\DeVelop\KIWOM_Data` remains its hidden compatibility junction.
