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
  semantics, AI Lab semantics, or durable knowledge routing, update the
  relevant internal docs and operator-facing HTML/deck by default.
- Ask only when there are multiple plausible communication targets or the user
  explicitly wants to defer the operator-facing explanation work.

## Knowledge Architecture

- `C:\DeVelop\Stock_Trading` is the Internal Vault for project truth.
- `C:\DeVelop\Common_Knowledge_Vault` is the reusable external knowledge vault.
- `C:\DeVelop\KIWOM_Data` is the raw data layer for logs, screenshots, CSV,
  JSON, and other large evidence artifacts.
- `00_Hubs/` contains the Internal Vault entry lanes and routing notes.
- `.workbench/` remains support-only and is excluded from default reading unless
  the task explicitly needs validation artifacts or promotion history.

## UI Review Triggering

When the user asks in Korean or English to review the KIWOM UI from the real
operator point of view, treat that as a forced UI-workflow request, not a
generic code review.

Common trigger phrases include:

- `ui 蹂대㈃??`
- `遺덊렪?쒖젏`
- `?ъ슜?섍린 ?명븳吏`
- `踰꾪듉???꾩슂?쒖?`
- `?뺣낫媛 ?덈Т ?⑥뼱?몄엳吏 ?딆?吏`
- `蹂??꾩슂?녿뒗 臾멸뎄`
- `媛?湲곕뒫`
- `?쒕굹由ъ삤`
- `?먯씠?꾪듃 援ъ꽦?댁꽌 寃??`
- `?붾㈃ 寃??`
- `?ъ슜???낆옣?먯꽌`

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

## Trading Review Triggering

When the user asks for `嫄곕옒 由щ럭`, `?꾨왂 由щ럭`, `留ㅻℓ 寃곌낵`, `?먯떎 寃??,
`?곗넀??, `?κ린 異붿쿇`, `?④린 異붿쿇`, `異붿쿇 ?꾨왂`, `?쒕??덉씠??,
`由ы뵆?덉씠`, `postmarket`, or trading result review, treat the request as a
forced trading-review workflow.

For these requests:

1. Load the project-local `kiwom-trading-review-agent` skill when available.
2. Read `docs/process/AUTONOMOUS_REVIEW_AGENT_PROTOCOL.md`,
   `docs/strategy_memory/STRATEGY_CATALOG.md`, and
   `docs/strategy_memory/agent_state.json` before inspecting runtime evidence.
3. Review with at least:
   - `strategy-edge-critic`
   - `recommendation-quality-reviewer`
   - `execution-safety-reviewer`
   - `qa-evidence-reviewer`
4. Add `research-source-reviewer` for long-term, news, disclosure, or official
   evidence claims.
5. Separate confirmed runtime/code facts from inference and do not turn review
   findings into live behavior without explicit approval.

## Required Reading By Task

- Feature change: `AI_CONTEXT.md`, `docs/PROJECT_MAP.md`,
  `docs/process/OPERATING_SYSTEM.md`, relevant code.
- Trading strategy: `docs/process/OPERATING_SYSTEM.md`,
  `docs/strategy_memory/STRATEGY_CATALOG.md`, strategy memory.
- Review or multi-agent work: `docs/process/OPERATING_SYSTEM.md`.
- Research/news/disclosure work: `docs/research/SOURCE_REGISTRY.md`.
- Documentation cleanup: `docs/process/OPERATING_SYSTEM.md`.
- Obsidian / knowledge routing: `00_Hubs/00_Internal_Vault_Home.md`,
  `00_Hubs/10_Request_Routing.md`, `docs/process/OPERATING_SYSTEM.md`.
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
