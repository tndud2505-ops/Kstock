---
vault: internal
doc_type: project_truth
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

# Internal Vault Home

This repo root is the KIWOM Internal Vault.

Use this layer for project truth:

- current operating rules
- current strategy meaning
- project-specific UX decisions
- review evidence summaries
- decision history
- communication assets that explain the current system

## Start Here

Follow [AGENTS.md — Start Here](../AGENTS.md#start-here), then only the
matching [project-map route](../docs/project-map.md#task-routing).
Current-state notes, process sections, and wiki pages are opened when the task
needs them; this hub adds no mandatory reading chain.

## Vault Lanes

- [wiki/index.md](../wiki/index.md) - physical project-understanding wiki
- [[../10_Project_Truth/00_Hub|Project Truth Hub]]
- [[../20_Strategy_Current/00_Hub|Strategy Current Hub]]
- [[../30_Project_UX/00_Hub|Project UX Hub]]
- [[../40_Trading_Reviews/00_Hub|Trading Reviews Hub]]
- [[../50_Decisions_History/00_Hub|Decisions History Hub]]
- [[../60_Operations/00_Hub|Operations Hub]]
- [[../70_Communication/00_Hub|Communication Hub]]
- [[../90_Templates/Internal_Vault_Note_Template|Internal Vault Note Template]]

## Boundaries

- `docs/` stays the durable source-of-truth layer.
- `wiki/` explains project structure, flows, concepts, and maps; its index
  routes into active docs or record layers rather than replacing them.
- `00_Hubs/` and `10_*` through `70_*` remain compatibility and vault-entry
  lanes.
- `.workbench/` stays support-only and is excluded from default reading.
- `C:\DeVelop\Common_Knowledge_Vault` is reusable external knowledge, not project truth.
- `C:\DeVelop\KIWOM_Data` stores raw evidence and large artifacts, not durable prose.
