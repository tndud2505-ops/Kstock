# KIWOM Agent Instructions

This repository is a trading system. Treat every recommendation, risk, broker,
order, and autotrade change as potentially loss-making until verified.

## Start Here

Before broad repository search, read:

1. `AI_CONTEXT.md`
2. `docs/PROJECT_MAP.md`
3. `docs/process/OPERATING_SYSTEM.md`
4. The code paths named by the project map for the current task

Do not scan all folders by default. Use the context map to choose the smallest
useful code and document set.

## Operating Principles

- Be useful, not agreeable. Challenge trading ideas before implementing them.
- Separate code facts, document facts, inference, and unverified hypotheses.
- Prefer warning/scoring/review-first changes before live execution blocks.
- Keep the document structure sharp. Merge/delete stale or duplicate docs when
  their useful content is preserved in core files.
- Never change live order, broker, risk, or position behavior without explicit
  user approval and a rollback path.
- Update durable memory when a conversation or implementation changes project
  direction.
- When a change materially alters strategy meaning, operator workflow, trust
  boundaries, recommendation logic, execution gating, Long-Term research
  semantics, or AI Lab semantics, ask a short follow-up such as:
  `이번 변경을 HTML 온보딩/deck에도 반영할까요?`
- Do not ask that for every tiny refactor or threshold tweak. Ask when the
  change would make an existing operator explanation stale or misleading.

## UI Review Triggering

When the user asks in Korean or English to review the KIWOM UI from the real
operator point of view, treat that as a forced UI-workflow request, not a
generic code review.

Common trigger phrases include:

- `ui 보면서`
- `불편한점`
- `사용하기 편한지`
- `버튼이 필요한지`
- `정보가 너무 떨어져있지 않은지`
- `볼 필요없는 문구`
- `각 기능`
- `시나리오`
- `에이전트 구성해서 검토`
- `화면 검토`
- `사용자 입장에서`

For these requests:

1. Load the project-local `kiwom-project-operator` skill.
2. Route into `ui-workflow-orchestrator`.
3. Prefer Browser-based rendered inspection over code reading alone.
4. If the request asks for multiple scenarios, multiple reviewer roles, or
   broad UX critique, also load `superpowers-aggressive-operator`.
5. Review the UI for:
   - real operator usability
   - button necessity
   - information grouping distance
   - unnecessary helper copy
   - stale or misleading wording
   - scenario coverage across recommendation, autotrade, and long-term pages

## Required Reading By Task

- Feature change: `AI_CONTEXT.md`, `docs/PROJECT_MAP.md`,
  `docs/process/OPERATING_SYSTEM.md`, relevant code.
- Trading strategy: `docs/process/OPERATING_SYSTEM.md`,
  `docs/strategy_memory/STRATEGY_CATALOG.md`, strategy memory.
- Review or multi-agent work: `docs/process/OPERATING_SYSTEM.md`.
- Research/news/disclosure work: `docs/research/SOURCE_REGISTRY.md`.
- Documentation cleanup: `docs/process/OPERATING_SYSTEM.md`.
- AI memory/self-learning: `docs/process/OPERATING_SYSTEM.md`,
  `docs/strategy_memory/agent_state.json`.
- UI verification: `docs/process/OPERATING_SYSTEM.md`.

## Handoff Contract

When handing work to another agent or future session, include:

```text
task:
owned_files:
read_first:
do_not_touch:
expected_output:
verification:
report_format:
```

## Completion Rule

Before saying work is complete, verify:

- changed files are real and in the intended locations
- tests or validation were run when applicable
- docs point to real paths
- strategy changes have evidence and rollback notes
- today's `docs/daily_history/YYYY-MM-DD.md` records meaningful feature,
  strategy, docs, or governance changes and why they were made
- follow-up tasks or alarms are disabled when no longer needed
