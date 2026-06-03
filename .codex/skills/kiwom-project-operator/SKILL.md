---
name: kiwom-project-operator
description: Use for the KIWOM trading project when handling feature changes, code reviews, strategy changes, trading-risk discussions, UI review, operator usability review, documentation governance, project onboarding, AI memory, critical thinking, research-source selection, or multi-agent orchestration. Trigger when the workspace is C:\DeVelop\Stock_Trading or the user mentions KIWOM, Kiwoom, autotrade, scan/recommendation strategy, UI, screen, dashboard, page, button, copy, scenario review, long-term page, recommendation page, 화면, 버튼, 문구, 불편한점, 사용하기편한지, 정보가 떨어져, 볼 필요없는 문구, 에이전트 구성해서 검토, or local/global Codex skills for this project.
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

## UI Review Routing

When the user asks for screen review, operator usability review, scenario-based
UI inspection, or typo-heavy Korean requests such as:

- `ui 보면서`
- `불편한점`
- `사용자가 사용하기 편한지`
- `이 버튼이 필요한지`
- `정보가 너무 떨어져있지 않은지`
- `볼 필요없는 문구`
- `각 기능 시나리오`
- `에이전트 구성해서 검토`

treat the request as `ui` first, then load the supporting UI workflow instead
of handling it as a generic code review.

Default routing for these requests:

1. Load `ui-workflow-orchestrator`.
2. Use rendered-page inspection with Browser or an equivalent real browser
   path, not code reading alone.
3. Add `superpowers-aggressive-operator` when the user asks for multiple
   agents, multiple scenarios, or broad review coverage.
4. Review with at least:
   - `ui-operator-reviewer`
   - `contract-data-reviewer`
5. Also add:
   - `recommendation-quality-reviewer` for scan/recommendation/autotrade pages
   - `strategy-edge-critic` when wording may overstate trading meaning
   - `docs-memory-curator` when operator copy, onboarding, or deck language may
     become stale

UI review output should explicitly check:

- whether a real operator can tell what to do next
- whether stale/fresh state is obvious
- whether buttons are necessary or redundant
- whether related information is too far apart
- whether helper copy is unnecessary, internal, or noisy
- whether the same screen still works across the main user scenarios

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
