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
