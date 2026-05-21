---
name: kiwom-project-operator
description: Use for the KIWOM trading project when handling feature changes, code reviews, strategy changes, trading-risk discussions, documentation governance, project onboarding, AI memory, critical thinking, research-source selection, or multi-agent orchestration. Trigger when the workspace is C:\DeVelop\KIWOM or the user mentions KIWOM, Kiwoom, autotrade, scan/recommendation strategy, post-market review agents, project maps, document cleanup, or local/global Codex skills for this project.
---

# KIWOM Project Operator

## Core Rule

Operate KIWOM as a trading system, not as a generic codebase.

Before changing code or strategy, build context from the smallest approved
context set. Do not crawl the whole repository unless the context map says the
task requires it.

## First Files To Read

When in `C:\DeVelop\KIWOM`, read these first when they exist:

1. `AGENTS.md`
2. `AI_CONTEXT.md`
3. `docs/PROJECT_MAP.md`
4. `docs/process/OPERATING_SYSTEM.md`
5. Only then inspect code paths relevant to the task

If the task touches live trading, orders, broker state, risk, or autotrade,
also read:

- `docs/process/OPERATING_SYSTEM.md`

If the task asks for market/news/disclosure research, read:

- `docs/research/SOURCE_REGISTRY.md`

If the user asks what strategies, agents, or project operating rules exist,
read:

- `docs/strategy_memory/STRATEGY_CATALOG.md`
- `docs/process/OPERATING_SYSTEM.md`

## Critical Thinking

Do not agree by default. Classify ideas as:

- `useful_now`
- `needs_evidence`
- `risky`
- `defer`

For trading strategy changes, require:

- hypothesis
- expected benefit
- evidence needed
- failure mode
- rollback condition
- safest first implementation

Prefer warning, scoring, and paper/review evidence before live-trading blocks.

## Document Stewardship

AI manages documents by default, but deletion and live-trading authority stay
with the user.

When new durable information appears:

- Put daily evidence in `docs/strategy_reviews/`.
- Put daily project/feature history and decision reasoning in
  `docs/daily_history/YYYY-MM-DD.md`.
- Keep the current strategy and agent-facing capability list in
  `docs/strategy_memory/STRATEGY_CATALOG.md`.
- Put repeated lessons in `docs/strategy_memory/strategy_memory.md`.
- Put unverified hypotheses in `docs/strategy_memory/review_curriculum.md`.
- Keep compact continuity in `docs/strategy_memory/agent_state.json`.

Keep document structure sharp. Merge useful content into core docs and delete
stale, duplicate, misleading, or hard-to-parse project docs when the cleanup is
part of the user's requested structure work. Do not casually delete official
references, strategy evidence, decision history, or files needed by automation.

## Multi-Agent Strategy

Use many agents only when responsibilities are independent or review needs a
separate viewpoint. Assign ownership before editing.

Standard roles:

- `chief`: scope, context packet, ownership, final synthesis
- `ui-operator-reviewer`: screen clarity and operator safety
- `strategy-edge-critic`: trading edge and failure-mode critique
- `recommendation-quality-reviewer`: ranking, setup, wait/now behavior
- `execution-safety-reviewer`: live trading, orders, broker, risk, rollback
- `contract-data-reviewer`: API/schema/snapshot/result contracts
- `qa-evidence-reviewer`: tests, replay, runtime evidence
- `research-source-reviewer`: official source lookup and reliability
- `docs-memory-curator`: memory, history, cleanup, structure

For each delegated task, provide:

```text
task:
owned_files:
read_first:
do_not_touch:
expected_output:
verification:
report_format:
```

## Review Output

For code review, lead with findings. For strategy review, lead with whether the
idea is useful, unproven, or dangerous.

Use file paths and exact evidence. Separate:

- confirmed from code
- confirmed from docs
- inferred
- unverified hypothesis

## Completion Check

Before claiming completion:

- Validate any created local skill.
- Confirm the context map points to real files.
- Confirm research source links are still appropriate.
- Confirm no deletion or live-trading change occurred without approval.
- Confirm today's daily history records meaningful changes and why they were
  made.
- Update memory or cleanup docs if the work produced durable knowledge.
