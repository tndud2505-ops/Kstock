# KIWOM Module Docs Index

This folder keeps module-specific notes that are still useful after the main
operating structure moved to `docs/process/OPERATING_SYSTEM.md`.

## Modules

- `broker-integration`: Kiwoom/broker/account/order integration boundaries.
- `decisioning-trading`: recommendation, trade plan, risk-facing decisions.
- `platform-contracts`: API, schemas, persistence, and shared model contracts.
- `public-web-service`: Cloudflare Pages public read-only product boundary,
  public API handoff, and site-specific launch validation.
- `scan-analysis`: scan rows, pattern scores, RS, sector/group analysis.
- `web-frontend`: local operator React UI, public-safe shared UI reuse, and
  local-site validation.

## How To Use

Read `docs/process/OPERATING_SYSTEM.md` first for review roles and workflow.
Then read the smallest relevant module files:

- `ROLE.md`: ownership and boundaries.
- `IMPLEMENTATION.md`: important code paths and behavior.
- `REALITY_CHECK.md`: known risks or verification needs.
- `TASKS.md`: module-specific task notes.

Do not use module docs as a second operating system. If a module doc conflicts
with `OPERATING_SYSTEM.md`, prefer `OPERATING_SYSTEM.md` and update the module
doc when touching that area.
