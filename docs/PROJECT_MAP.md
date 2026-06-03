# KIWOM Project Map

Last updated: 2026-06-02

Use this map to avoid blind repository-wide exploration. Start with the task
type, read the listed docs, then inspect only the relevant code paths.

## Root Entry Points

- `AGENTS.md`: required AI operating rules.
- `AI_CONTEXT.md`: compact current context and risk notes.
- `docs/process/OPERATING_SYSTEM.md`: review board, document cleanup, memory,
  critical thinking, and verification structure.
- `docs/process/KIWOM_SESSION_GATEWAY_PLAN.md`: target architecture and
  migration gates for separating the long-lived Kiwoom OpenAPI session from the
  restartable API/strategy runtime.
- `api_server.py`: compatibility entry point for the web API.
- `app.py`: legacy/local desktop entry point.
- `kiwoom_client.py`: broker/OpenAPI integration; high risk.
- `platform/api/kiwoom_session_gateway.py`: external Kiwoom Session Gateway
  scaffold. Owns the long-lived Kiwoom client in external mode; read/display
  account snapshots are cached unless explicitly refreshed, hard order preview
  is available, and live order submit remains gated.
- `scripts/launch_kiwoom_web_app.ps1` and `scripts/ensure_api_server.ps1`:
  operational startup path. They start/reuse the external Gateway before API
  and keep `KIWOM_SESSION_GATEWAY_URL` on the API child process in split mode.
- `start_gateway_login_server.bat`: root split-server BAT for the Gateway
  login/session console.
- `start_trading_server.bat`: root split-server BAT for the Trading Center/API
  app, using the external Gateway URL.
- Desktop operator copies:
  `C:\Users\local-user\OneDrive\Desktop\DEVELOP\Stock_Trading_Gateway_Login.bat`
  and
  `C:\Users\local-user\OneDrive\Desktop\DEVELOP\Stock_Trading_Trading_Server.bat`.

## Core Folders

- `domains/scan/`: scan results, main rows, pattern/risk/context scoring.
- `domains/recommendation/`: ranking, trade plan, preclose entry logic.
- `domains/analysis_gateway/`: autotrade-facing candidate view models.
- `domains/execution/`: order execution and intraday execution decisions.
- `domains/risk/`: exposure/risk decisions.
- `domains/events/`: news/disclosure/event summaries.
- `domains/rs/`: relative strength and group leader calculations.
- `shared/models/`: dataclasses shared across domains and API layers.
- `platform/api/`: FastAPI endpoints and web shell service.
- `KIWOMWEB/`: React web frontend.
- `tests/`: unit and strategy regression tests.
- `scripts/`: operational, readiness, scan, and fixture scripts.
- `cache/`: generated runtime state and snapshots; not durable docs.
- `output/`: generated run outputs; not a knowledge base.
- `docs/`: durable documentation and process memory.
- `docs/archive/superpowers/`: archived implementation plans, prompts, and
  specs from planning workflows. Do not use these as source-of-truth behavior;
  current lessons must live in core docs.
- `.harness/`: thin development support for validators, results, reviews, and
  unpromoted workflow or routing candidates; not durable project memory.
- `.agents/skills/`: promoted project-local skills for repeated workflows after
  explicit approval.
- `docs/daily_history/`: daily project feature/change history and reasons.
- `docs/decision_history/`: durable rationale for project-level decisions.

## Task Routing

### Scan / Sector / Context Weakening

Read first:

- `AI_CONTEXT.md`
- `docs/process/modules/scan-analysis/ROLE.md`
- `docs/process/modules/scan-analysis/IMPLEMENTATION.md`

Likely code:

- `domains/scan/`
- `domains/rs/`
- `shared/models/scan.py`
- `tests/test_contextual_weakening_filter.py`

### Recommendation / Trade Plan / Preclose Entry

Read first:

- `docs/strategy_memory/SHORTTERM_AUTOTRADE_RUNTIME_GUIDE.md`
- `docs/process/modules/decisioning-trading/ROLE.md`
- `docs/process/OPERATING_SYSTEM.md`

Likely code:

- `domains/recommendation/`
- `domains/analysis_gateway/`
- `shared/models/recommendation.py`
- `tests/test_trade_plan_logic.py`
- `tests/test_intraday_execution_strategy.py`

### Autotrade / Execution / Broker / Risk

Read first:

- `docs/strategy_memory/SHORTTERM_AUTOTRADE_RUNTIME_GUIDE.md`
- `docs/process/modules/decisioning-trading/REALITY_CHECK.md`
- `docs/process/modules/broker-integration/ROLE.md`
- `docs/process/OPERATING_SYSTEM.md`
- `docs/process/KIWOM_SESSION_GATEWAY_PLAN.md` when the task involves API
  restart safety, Kiwoom session ownership, broker/account split, or live order
  routing.

Likely code:

- `domains/execution/`
- `domains/risk/`
- `kiwoom_client.py`
- `platform/api/kiwoom_session_gateway.py`
- `domains/execution/kiwoom_gateway_client.py`
- `domains/execution/gateway_order_safety.py`
- `domains/execution/order_intent_journal.py`
- `scripts/launch_kiwoom_web_app.ps1`
- `scripts/ensure_api_server.ps1`
- `scripts/start_kiwoom_session_gateway.ps1`
- `scripts/session_guard.ps1`
- `cache/debug/*.jsonl`

Rules:

- Do not change live order behavior without explicit user approval.
- Prefer tests, dry-run, and block-reason visibility before live changes.

### Web UI

Read first:

- `docs/process/modules/web-frontend/ROLE.md`
- `docs/process/modules/web-frontend/IMPLEMENTATION.md`

Likely code:

- `KIWOMWEB/src/pages/`
- `KIWOMWEB/src/types/`
- `platform/api/`

### Research / News / Disclosures

Read first:

- `docs/research/SOURCE_REGISTRY.md`
- `docs/process/OPERATING_SYSTEM.md`

Likely code:

- `domains/events/`
- `domains/longterm/` for the research-only long-term industry turnaround
  board, evidence policy, taxonomy diagnostics, and paper scenario/outcome
  tracking.
- `docs/strategy_reviews/`
- `docs/strategy_memory/`

For long-term industry turnaround UI/API work, inspect:

- `domains/longterm/research_service_application.py`
- `domains/longterm/taxonomy_audit.py`
- `config/longterm_industry_taxonomy.json`
- `config/longterm_research_evidence.json`
- `scripts/audit_longterm_universe.py`
- `scripts/export_longterm_daily_backfill_batch.py`
- `platform/api/api_server.py` `/api/longterm/*`
- `KIWOMWEB/src/pages/LongTermPage.tsx`
- `KIWOMWEB/src/types/longterm.ts`

### Documentation / Memory / Cleanup

Read first:

- `docs/process/OPERATING_SYSTEM.md`
- `docs/strategy_memory/STRATEGY_CATALOG.md`
- `docs/strategy_memory/agent_state.json`

Likely docs:

- `docs/strategy_memory/`
- `docs/strategy_reviews/`
- `docs/daily_history/`
- `docs/decision_history/`
- `docs/process/`
- `.harness/reviews/`
- `.harness/results/`
- `.harness/skill-candidates/`

Rules:

- Before adding a new document, check whether the content belongs in the
  project map, operating system, strategy catalog, daily history, decision
  history, or strategy review evidence.
- Keep completed planning artifacts out of the main reading path. Archived
  plans/specs live under `docs/archive/superpowers/` and should be opened only
  when reconstructing why an old implementation plan existed.
- Keep `docs/daily_history/INDEX.md` updated so daily history remains navigable
  as the file count grows.

## Search Rules

- Prefer `rg --files` and targeted `rg` queries.
- Do not search `KIWOMWEB/node_modules`, `.venv`, `.git`, `cache`, or `output`
  unless the task specifically needs generated/runtime state.
- Do not search `docs/archive/` unless the task is explicitly about old
  planning history or archive cleanup.
- Treat `cache/latest_scan.json`, debug JSONL, and orders as evidence, not
  permanent documentation.
