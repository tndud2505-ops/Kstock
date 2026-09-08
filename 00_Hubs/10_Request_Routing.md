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

The entry policy is [AGENTS.md — Start Here](../AGENTS.md#start-here).
The single task-to-doc/code map is
[docs/project-map.md — Task Routing](../docs/project-map.md#task-routing).
This compatibility hub does not add another reading checklist.

## Task Lanes

| Request | Project-map section |
| --- | --- |
| Strategy / recommendation | Recommendation / Trade Plan / Preclose Entry |
| Trading results / loss review | Trading / Strategy Review Agent |
| Simulation API or screen | Short-Term Simulation / Replay / Public Summary |
| UI / UX | Web UI |
| Docs / memory / cleanup | Documentation / Memory / Cleanup |
| Research / news / disclosure | Research / News / Disclosures |
| Operations / session / startup | Autotrade / Execution / Broker / Risk |
| Automation / readiness / long-term engine | Automation / Readiness / Long-Term Engine |

A simulation screen request is not automatically a trading-outcome review.
Broker, live order, account, risk, and deployment work still requires the
matching safety runbooks and explicit authority.

## Communication Or Operator HTML

Use [project-communication/README.md](../project-communication/README.md)
to choose the existing guide. Do not load every guide.

## Authority Split

- `docs/`: durable project truth and records.
- `wiki/`: project understanding; hubs are compatibility navigation.
- `.workbench/`: optional validation/review support, not runtime truth.
- Common Vault: reference material until reviewed internally.
- `C:\DeVelop\KIWOM_Data`: raw evidence; open only when needed.

Details: [Knowledge Layers](../docs/process/operating-system.md#knowledge-layers).
