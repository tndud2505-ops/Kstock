# KIWOM Module Docs Index

This folder keeps module-specific notes that are still useful after the main
operating structure moved to `docs/process/operating-system.md`.

## Modules

- `broker-integration`: Kiwoom/broker/account/order integration boundaries.
- `decisioning-trading`: recommendation, trade plan, risk-facing decisions.
- `platform-contracts`: API, schemas, persistence, and shared model contracts.
- `public-web-service`: Cloudflare Pages public read-only product boundary,
  public API handoff, and site-specific launch validation.
- `scan-analysis`: scan rows, pattern scores, RS, sector/group analysis.
- `web-frontend`: local `/autotrade` engine console, generic shared presentation
  reuse, and local-site validation.

## How To Use

Read `docs/process/operating-system.md` first for review roles and workflow.
Then read the smallest relevant module files only when the code path actually
lands in that module:

- `role.md`: ownership and boundaries.
- `implementation.md`: important code paths and behavior.
- `reality-check.md`: known risks or verification needs.
- `tasks.md`: module-specific task notes.

Do not use module docs as a second operating system. If a module doc conflicts
with `docs/process/operating-system.md`, prefer
`docs/process/operating-system.md` and update the module doc when touching that
area.
