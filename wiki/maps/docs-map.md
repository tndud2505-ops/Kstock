# Active Docs Map

Use this page to choose the smallest active document set that should drive
normal work.

Do not start from folder inventory. Start from task type, then read the
smallest doc path that matches the real code or runtime surface.

## Default Path

1. `AGENTS.md`
2. `AI_CONTEXT.md`
3. `docs/project-map.md`
4. `docs/process/operating-system.md`
5. one task-specific core doc below
6. code/tests/runtime evidence for final verification

## Core Entry Docs

| Doc | Why it stays active |
| --- | --- |
| `AGENTS.md` | Required repo rules, reading order, risk boundaries |
| `AI_CONTEXT.md` | Compact current project truth and risk context |
| `docs/project-map.md` | Task-to-doc and task-to-code routing, plus the wiki-seeded Code GraphRAG seed truth |
| `docs/process/operating-system.md` | Review lenses, cleanup rules, and verification expectations |

## Task Routes

| Task type | Read next | Why this is the right truth surface |
| --- | --- | --- |
| Docs, cleanup, memory routing | `docs/project-map.md`, `docs/process/operating-system.md`, `docs/daily_history/daily-history-index.md` | Defines entry flow, cleanup rules, and recent change context |
| Test selection, maintenance, or verification | `docs/process/task-validation-matrix.md`, `scripts/run_test_suite.py`, `shared/testing/suite_catalog.py` | Keeps the fast default, risk-focused lanes, slow boundary, and explicit file ownership in one maintained route |
| Communication or operator HTML | `project-communication/README.md`, `70_Communication/00_Hub.md` | Uses the communication index to separate current operator guides from historical decks and concept boards before opening HTML artifacts |
| Strategy meaning | `docs/strategy_memory/strategy-catalog.md`, `docs/strategy_memory/durable-strategy-memory.md` | Separates current strategy menu from cross-day lessons |
| Daily lead/lag agreements, compute reuse and automatic weights | [Strategy agreement](../../docs/strategy_memory/strategy-catalog.md#agreed-contract-and-evidence-routing), [verification bundle](../../docs/process/task-validation-matrix.md#daily-leadlag-agreement-bundle), [AWS ownership](../../docs/process/aws-operations-strategy.md#automatic-weights-versus-automatic-publication) | Distinguishes fixed factor reuse, candidate-specific replay, canonical adoption, public defaults and source deployment; no research-to-live shortcut |
| Entry evidence / type performance | [Record and calculation contract](../../docs/strategy_memory/entry-evidence-and-performance.md), [approved policy](../../docs/strategy_memory/strategy-catalog.md#approved-entry-quantity-and-long-term-risk-policy) | Original facts and existing intent/fill ledgers; candidate returns versus average-cost episodes; no automatic multiplier changes |
| Trading review | `docs/process/autonomous-review-agent-protocol.md`, `docs/strategy_memory/agent_state.json`, `docs/strategy_reviews/strategy-review-guide.md` | Keeps review workflow and review evidence separate |
| Short-term simulation or replay surface | `docs/strategy_memory/shortterm-autotrade-runtime-guide.md`, `docs/strategy_memory/strategy-catalog.md`, `docs/process/modules/public-web-service/IMPLEMENTATION.md` | This lane is replay/read-only product truth, not a trading-review shortcut |
| Autotrade, broker, risk, execution | `docs/strategy_memory/shortterm-autotrade-runtime-guide.md`, `docs/process/kiwoom-session-gateway-plan.md`, relevant module docs | Maps money-risk behavior to the actual runtime boundaries |
| Automation readiness, pre-live checks, or long-term engine | `docs/strategy_memory/strategy-catalog.md`, `docs/process/autotrade-premarket-readiness-and-autostart.md`, `docs/process/discord-remote-autotrade-runbook.md` | Keeps scheduled automation, verification, and long-term engine behavior out of generic UI or broker buckets |
| UI or frontend | `docs/process/modules/module-docs-index.md`, relevant module folder, and `docs/strategy_memory/strategy-catalog.md` when UI meaning depends on strategy wording | Keeps UI wording, boundary, and strategy meaning aligned |
| Research, news, disclosures, official evidence | `docs/research/source-registry.md`, relevant long-term or event code paths from `docs/project-map.md` | Keeps source trust and current code route together |
| Public web service | `docs/process/modules/public-web-service/ROLE.md`, `IMPLEMENTATION.md`, `reality-check.md`, `TASKS.md` | This surface has its own boundary and launchability checks |
| 5년 차트와 기존 분석·매매 입력 | [조회/분석 계약](../../docs/process/modules/public-web-service/IMPLEMENTATION.md#five-calendar-year-price-history-2026-10-04), [차트 이력 검증](../../docs/process/task-validation-matrix.md#public-chart-history-bundle) | 종목별 조회 확대와 기존 분석 범위를 구분하고 같은 하네스로 재검증 |

## Module Docs

Read module docs only when the code path actually lands there.

- `docs/process/modules/scan-analysis/`
- `docs/process/modules/decisioning-trading/`
- `docs/process/modules/broker-integration/`
- `docs/process/modules/platform-contracts/`
- `docs/process/modules/web-frontend/`
- `docs/process/modules/public-web-service/`

## Not First-Pass Reading

- `docs/daily_history/`, `docs/decision_history/`, and `docs/strategy_reviews/`
  are record layers, not default entry docs.
- `docs/reference/` is reference support, not normal workflow truth.
- `.workbench/` is support-only unless the task is explicitly about validation,
  review artifacts, or promotion candidates.

## RAG Maintenance Note

- When a task route changes materially, update `docs/project-map.md` first.
- Then update `config/wiki_code_rag_scenarios.json` so the repo-local
  GraphRAG keeps proving the route instead of silently drifting.
