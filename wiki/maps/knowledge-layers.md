# Knowledge Layers

## Answers

KIWOM now has a physical wiki and a separate workbench support root.

## Core Understanding

- Project root: `C:\DeVelop\Stock_Trading`
- Physical wiki: `C:\DeVelop\Stock_Trading\wiki`
- Harness support: `C:\DeVelop\Stock_Trading\.workbench`
- Common Vault: `C:\DeVelop\Common_Knowledge_Vault`
- Raw data: `C:\DeVelop\KIWOM_Data`

## Key Locations

| Location | Role |
| --- | --- |
| `docs/` | Durable source of truth, process, strategy memory, decisions, daily history |
| `wiki/` | Project-understanding explanations and maps |
| `00_Hubs/` | Internal Vault entry and compatibility routing |
| `.workbench/` | Validators, review/result artifacts, site checks, candidates, promotion counters |
| `C:\DeVelop\Common_Knowledge_Vault` | Reusable external stock/UI knowledge |
| `C:\DeVelop\KIWOM_Data` | Raw logs, screenshots, CSV, JSON, replay exports, large evidence |

## Connections

- Confirmed project-understanding knowledge belongs in the smallest useful
  wiki leaf page.
- Action rules belong in `docs/process/`, `AGENTS.md`, or approved skills.
- Repeated workflow ideas flow through `.workbench/*-candidates` and
  `.workbench/memory/promotion-ledger.json` before promotion.

## Related Workbench

- `.workbench/content-map.md`
- `.workbench/README.md`
