---
vault: internal
doc_type: project_ux
read_when:
  - ui
  - ux_review
status: active
durability: durable
trust_level: confirmed_project
owner: ui
source_paths:
  - AI_CONTEXT.md
  - docs/project-map.md
  - docs/process/modules/web-frontend/role.md
related_data_paths:
  - C:\DeVelop\KIWOM_Data\screenshots
---

# Project UX Boundaries

These are project-specific UX decisions that should be read before generic UI knowledge.

## Current Boundary

- `KIWOMWEB` is the local operator console.
- `public-web` is the public read-only product surface.
- `ui-shared` owns shared read-only scanner, long-term, and stock-detail experience.
- `/autotrade` stays local-only.

## Operator Meaning

- public scanner and public stock detail should read as search and comparison, not recommendation or trading signal
- long-term public screens are research-only and execution-disconnected
- local operator screens can show runtime blockers, readiness, and autotrade state that must never appear in public surfaces

## Reading Rule

- For KIWOM-specific UI decisions, trust this lane and the frontend module docs first.
- Use Common Vault UI knowledge only as support for review, not as a replacement for project boundaries already documented here.
