# Knowledge Layers

## Answers

KIWOM now has a physical wiki and a separate workbench support root.

## Core Understanding

- Project root: current repository checkout (`C:\DeVelop\Kstock`)
- Physical wiki: `<repository-root>\wiki`
- Workbench support: `<repository-root>\.workbench`
- Common Vault: `C:\DeVelop\Common_Knowledge_Vault`
- Raw data: `C:\DeVelop\KIWOM_Data`

## Key Locations

| Location | Role |
| --- | --- |
| `docs/` | Durable source of truth, split into active docs, record layers, and reference support |
| `wiki/` | Project-understanding navigation, maps, and explanations |
| `00_Hubs/` | Internal Vault entry and compatibility routing |
| `.workbench/` | Validators, review/result artifacts, site checks, candidates, promotion counters |
| `C:\DeVelop\Common_Knowledge_Vault` | Reusable external stock/UI knowledge |
| `C:\DeVelop\KIWOM_Data` | Raw logs, screenshots, CSV, JSON, replay exports, large evidence |

## Connections

- Use `wiki/index.md` to route into `wiki/maps/docs-map.md` or
  `wiki/maps/record-layers.md` before opening more docs.
- Confirmed project-understanding knowledge belongs in the smallest useful
  wiki leaf page.
- Raw records stay in `docs/daily_history/`, `docs/decision_history/`, and
  `docs/strategy_reviews/`; the wiki points to them instead of retelling them.
- Action rules belong in `docs/process/`, `AGENTS.md`, or approved skills.
- Repeated workflow ideas flow through `.workbench/*-candidates` and
  `.workbench/memory/promotion-ledger.json` before promotion.

## Related Workbench

- `.workbench/content-map.md`
- `.workbench/README.md`
