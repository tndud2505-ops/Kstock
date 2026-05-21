# KIWOM AI Context

Last updated: 2026-05-21

## What This Project Is

KIWOM is a local Korean-stock trading assistant with scan, recommendation,
review, web UI, broker integration, risk, execution, and post-market learning
workflows.

The project has grown large enough that AI agents must not start by crawling
every folder. Start with this file and `docs/PROJECT_MAP.md`, then inspect only
the task-relevant module.

## Current Strategic Context

Recent work added a context-weakening defensive filter based on available scan
and recommendation snapshots:

- leader/group weakness
- group breadth weakness
- market risk-off proxy
- own-symbol weakness
- preclose entry score dampening

This is a defensive "avoid chasing / wait / reduce size" filter, not a proven
prediction engine. Real intraday VWAP, live leader monitoring, and minute-level
breadth are still future work unless code proves otherwise.

The current architecture target is to split the long-lived Kiwoom OpenAPI
session from restartable strategy/API code. `docs/process/KIWOM_SESSION_GATEWAY_PLAN.md`
is the durable plan. Phase 1 added an in-process `KiwoomSessionPort`, and the
API now has in-process gateway/strategy contract endpoints for status, cached
snapshot, quote request, and basic order preview. The external long-lived
gateway is still not implemented; next phases promote that read-only gateway,
move reads, add durable order-preview blockers, and only then move live orders behind
idempotency and reconciliation.

## Current AI Operating Model

The user wants Codex to behave like a critical project partner:

- remember durable decisions
- document important strategy discussions
- manage document sprawl
- route work to focused agents when useful
- challenge ideas that may not help
- avoid blind agreement

Use the global local skill `kiwom-project-operator` when available.
Use `docs/process/OPERATING_SYSTEM.md` as the main structure for review board
roles, memory rules, document cleanup, critical thinking, and verification
boundaries.

## Where Memory Lives

- Daily evidence: `docs/strategy_reviews/`
- Durable lessons: `docs/strategy_memory/strategy_memory.md`
- Open hypotheses: `docs/strategy_memory/review_curriculum.md`
- Reusable review procedures: `docs/strategy_memory/strategy_skill_library.md`
- Compact continuity state: `docs/strategy_memory/agent_state.json`
- Daily project/feature history: `docs/daily_history/YYYY-MM-DD.md`
- Current strategy catalog: `docs/strategy_memory/STRATEGY_CATALOG.md`
- Review board and agent roles: `docs/process/OPERATING_SYSTEM.md`
- Durable decision rationale: `docs/decision_history/`

## High-Risk Areas

Treat these as high risk:

- `domains/execution/`
- `domains/risk/`
- `domains/position/`
- `kiwoom_client.py`
- broker/account/order sync
- real autotrade state machines
- API contracts consumed by `KIWOMWEB`

Current live-session rule: do not casually restart the API process while a real
Kiwoom session, primary order/API connection, live positions, working orders, or
active real engine may exist. Use `scripts/session_guard.ps1` and prefer
post-market/premarket maintenance windows.

Use critical review and explicit verification before editing these areas.

## Preferred Workflow

1. Read context and project map.
2. Read `docs/process/OPERATING_SYSTEM.md` and classify the user request.
3. If the user asks what exists, introduce the strategy catalog and relevant
   agent bundle before diving into code.
4. Read only the relevant code and evidence.
5. If the request has trading impact, use the operating-system critical format.
6. If responsibilities split cleanly, use the review board roles.
7. Implement the smallest safe change.
8. Verify with tests or deterministic checks.
9. Update today's daily history when the work added meaningful features,
   strategy rules, review outcomes, docs/governance changes, or user-approved
   operating preferences.
10. Update memory/docs if the work changed durable project knowledge.
