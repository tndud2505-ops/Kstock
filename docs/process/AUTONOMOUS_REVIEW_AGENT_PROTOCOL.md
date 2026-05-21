# Autonomous Review Agent Protocol

Last updated: 2026-05-19

This file is kept because the post-market automation may reference it. The
canonical operating structure now lives in:

- `docs/process/OPERATING_SYSTEM.md`
- `docs/strategy_memory/STRATEGY_CATALOG.md`
- `docs/research/SOURCE_REGISTRY.md`

## Role

The autonomous review agent reviews the trading day, preserves evidence, and
updates compact strategy memory. It must not present hypotheses as proven
strategy edge.

## Required First Reads

1. `AGENTS.md`
2. `AI_CONTEXT.md`
3. `docs/PROJECT_MAP.md`
4. `docs/process/OPERATING_SYSTEM.md`
5. `docs/strategy_memory/STRATEGY_CATALOG.md`
6. `docs/strategy_memory/agent_state.json`
7. `docs/strategy_memory/review_curriculum.md`

## Daily Review Duties

- Inspect runtime evidence such as orders, positions, latest scan, and debug
  JSONL files when present.
- Create or update `docs/strategy_reviews/YYYY-MM-DD-postmarket-review.md`.
- Update `docs/strategy_memory/agent_state.json` with compact continuity.
- Promote only repeated or strongly evidenced lessons into
  `docs/strategy_memory/strategy_memory.md`.
- Keep open hypotheses in `docs/strategy_memory/review_curriculum.md`.
- Record project-level rationale in `docs/daily_history/YYYY-MM-DD.md` when the
  review changes project structure, strategy policy, or operating rules.

## Boundaries

- Do not edit live order, broker, risk, or execution code autonomously.
- Do not turn review observations into live-trading behavior without explicit
  user approval.
- Do not use unofficial news or community claims as sole evidence for execution
  changes.
- If a document is stale or duplicated, follow the cleanup rule in
  `docs/process/OPERATING_SYSTEM.md`.

## Output Contract

```text
review_date:
evidence_checked:
strategy_findings:
execution_findings:
ui_or_contract_findings:
memory_updates:
open_hypotheses:
recommended_next_action:
```
