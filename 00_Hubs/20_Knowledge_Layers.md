---
vault: internal
doc_type: operating_rule
read_when:
  - docs_memory
  - operations
status: active
durability: durable
trust_level: confirmed_project
owner: process
source_paths:
  - docs/process/operating-system.md
related_data_paths:
  - C:\DeVelop\Common_Knowledge_Vault
  - C:\DeVelop\Kstock\.local-data
---

# Knowledge Layers

The KIWOM knowledge system has three layers.

## 1. Internal Vault

Path: repository root (current checkout: `C:\DeVelop\Kstock`)

Use it for:

- project truth
- current strategy meaning
- project-specific UX decisions
- review summaries
- decision history
- operator communication assets

Within the Internal Vault, `wiki/` is the KIWOM project-understanding
navigation layer. Start from `wiki/index.md`, then use the active docs map or
record-layers guide before going deeper. `00_Hubs/` and `10_Project_Truth/`
through `70_Communication/` remain compatibility and vault-entry lanes while
stable understanding is promoted into `wiki/` leaf pages over time.

Do not put repeatable validation commands, scratch review artifacts, or
unpromoted workflow candidates in the wiki. Those belong in `.workbench/`.

Keep raw ongoing records in their own `docs/` folders:

- `docs/daily_history/`
- `docs/decision_history/`
- `docs/strategy_reviews/`

## 2. Common External Knowledge Vault

Path: `C:\DeVelop\Common_Knowledge_Vault`

Use it for:

- reusable stock-market knowledge
- reusable UI and UX knowledge
- paper summaries
- case studies
- review methods that can be reused across projects

This layer is reference-only. It must not directly override KIWOM strategy, execution, or project truth.

## 3. Raw Data Layer

Path: `C:\DeVelop\Kstock\.local-data` (excluded from Git and Docker builds)

`C:\DeVelop\KIWOM_Data` is a hidden compatibility junction to these same files.
Existing evidence links and commands continue to work. The tracked `data/`
directory holds source code and is separate from raw artifacts.

Use it for:

- trade logs
- screenshots
- CSV or JSON evidence
- replay exports
- review outputs

Durable notes should link to this layer, not copy its raw contents into project memory.

## Support Layer

Path: `<repository-root>\.workbench`

Use it for:

- repeatable validators
- saved validation results
- concise review artifacts
- site-specific validation support
- skill and routing candidates
- promotion counters

This support layer is not durable project truth. Promote reusable lessons back
into `docs/`, `wiki/`, daily history, decision history, strategy memory, or
strategy review evidence.

## Metadata Standard

New Internal Vault notes should use:

```yaml
---
vault: internal
doc_type:
read_when: []
status: active
durability: durable
trust_level: confirmed_project
owner:
source_paths: []
related_data_paths: []
---
```

New Common Vault notes should use:

```yaml
---
vault: common
domain:
doc_type:
read_when: []
status: curated
trust_level: external_reference
actionability:
source_links: []
---
```
