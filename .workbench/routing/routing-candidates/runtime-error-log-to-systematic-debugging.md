# runtime-error-log-to-systematic-debugging

- Status: candidate
- Created: 2026-05-25
- Reason: Runtime issues in this project repeatedly involve logs, blocked
  readiness, stale state, restart safety, or broker-facing uncertainty where a
  structured debugging flow would reduce thrash.
- Target skill:
  - `superpowers:systematic-debugging`
- Trigger keywords:
  - `error`
  - `failed`
  - `log`
  - `blocked`
  - `stale`
  - `restart`
  - `exception`
  - `traceback`
- Trigger contexts:
  - runtime/session/startup failures
  - stale readiness or blocked start conditions
  - log-driven autotrade or gateway investigations
- Non-trigger contexts:
  - normal feature implementation with no failure symptoms
  - docs-only cleanup
  - purely strategic discussion with no runtime fault
- Evidence:
  - repeated runtime/log investigations captured in
    `docs/daily_history/2026-05-25.md`
  - existing project reliance on `cache/debug/*.jsonl` and runtime diagnostics
    documented in `docs/project-map.md`
- Expected behavior:
  - start from symptoms and evidence rather than jumping to code edits
  - narrow the fault boundary before proposing fixes
- Validation method:
  - compare future similar tasks to see whether structured debugging reduces
    repeated blind searches or mis-scoped edits
- Promotion recommendation: watch
- Promotion trigger met: not yet
- Proposed target: project routing rule or promoted local skill guidance
- Approval status:
  - not approved
