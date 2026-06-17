# KIWOM Project Map

Last updated: 2026-06-16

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
- `public_api.py`: compatibility entry point for the public read-only API.
- `kiwoom_client.py`: broker/OpenAPI integration; high risk.
- `platform/api/kiwoom_session_gateway.py`: external Kiwoom Session Gateway
  scaffold. Owns the long-lived Kiwoom client in external mode; read/display
  account snapshots are cached unless explicitly refreshed, hard order preview
  is available, and live order submit remains gated.
- `scripts/launch_kiwoom_web_app.ps1` and `scripts/ensure_api_server.ps1`:
  operational startup path. They start/reuse the external Gateway before API
  and keep `KIWOM_SESSION_GATEWAY_URL` on the API child process in split mode.
- `scripts/ensure_public_api_server.ps1`, `scripts/launch_public_api_app.ps1`,
  `scripts/ensure_public_web_dependencies.ps1`, and
  `scripts/launch_public_web_app.ps1`: public-service startup path. They ensure
  the read-only public API on `127.0.0.1:8100`, reuse `KIWOMWEB/node_modules`
  for `public-web` when needed, and open the public web app on
  `127.0.0.1:5174/scanner`.
- `start_gateway_login_server.bat`: root split-server BAT for the Gateway
  login/session console.
- `start_kiwoom_web_app.bat`: root BAT for the local operator web UI.
- `start_trading_server.bat`: root split-server BAT for the Trading Center/API
  app, using the external Gateway URL.
- `start_public_api_server.bat`: root BAT for the public read-only API app.
- `start_public_web_app.bat`: root BAT for the public read-only web app.
- `start_public_pages_login.bat`: root BAT for the Cloudflare Wrangler login
  flow used by the public Pages deploy path.
- `start_public_pages_deploy.bat`: root BAT for the env-driven public Pages
  deploy path.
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
- `KIWOMWEB/`: local operator React web frontend. It owns local-only
  autotrade under `/autotrade`, while scanner and long-term should reuse the
  public-safe `ui-shared` experience.
- `public-web/`: public read-only React web frontend for scanner, long-term,
  and stock-detail product surfaces. Default dev runtime is
  `127.0.0.1:5174`, and it should talk only to the public API runtime on
  `127.0.0.1:8100`. It is now prepared for static Pages deployment through
  `public/_redirects`, and hosted environments should wire the API through
  `public-web/.env.example` / `VITE_API_BASE`. Long-term public routes should
  consume only the reduced research-only projection exposed by
  `platform/api/public_api.py`.
- `docs/process/modules/public-web-service/`: Cloudflare Pages public-service
  module docs for product boundary, implementation, reality checks, and tasks.
- `.harness/sites/kiwom-public-web/`: site-specific validation and review
  artifacts for the public Pages product.
- `ui-shared/`: shared read-only UI components, formatters, and public data
  contracts used by `public-web` and the local `KIWOMWEB` scanner/long-term
  views. It must not import account, order, Gateway, broker, risk, or
  autotrade modules. The shared UI core owns scanner/recommendation display,
  long-term industry exploration, and the public-safe stock chart; app
  containers own route policy and chart-window limits.
- `tests/`: unit and strategy regression tests.
- `scripts/`: operational, readiness, scan, and fixture scripts.
- `cache/`: generated runtime state and snapshots; not durable docs.
- `output/`: generated run outputs; not a knowledge base.
- `docs/`: durable documentation and process memory.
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
- For Cloudflare Pages/public-service work, also read
  `docs/process/modules/public-web-service/ROLE.md` and
  `docs/process/modules/public-web-service/IMPLEMENTATION.md`.

Likely code:

- `KIWOMWEB/src/pages/` for local scanner, long-term, stock detail, and
  autotrade screens
- `public-web/src/pages/`
- `ui-shared/`
- `KIWOMWEB/src/types/`
- `platform/api/`
- `platform/api/public_api.py` `/api/scan/snapshot` for the snapshot-first
  public scanner path, the public-safe long-term projection routes, and the
  `KIWOM_PUBLIC_API_ALLOWED_ORIGINS` CORS allowlist path
- `public-web/wrangler.toml` and `scripts/build_public_pages_bundle.ps1` for
  the Cloudflare Pages static deployment handoff
- `scripts/deploy_public_pages_bundle.ps1` for the build-plus-deploy wrapper
  around `wrangler pages deploy`, including a `-DryRun` verification path
- `scripts/check_public_pages_preflight.ps1` for Wrangler-auth and Pages-project
  visibility checks before a real deploy
- `scripts/ensure_public_pages_project.ps1` for Pages-project ensure/create
  flow after Wrangler auth is ready
- `scripts/deploy_public_pages_bundle.ps1` also derives current git metadata
  and can precheck public API health/CORS before `wrangler pages deploy`
- `public_pages.deploy.env.example`,
  `scripts/deploy_public_pages_from_env.ps1`, and
  `scripts/start_public_pages_login.ps1` for the final login + env-driven Pages
  deploy handoff
- `scripts/ensure_cloudflared.ps1`,
  `scripts/start_public_api_quick_tunnel.ps1`, and
  `scripts/deploy_public_pages_quick_tunnel.ps1` for a review-only external
  public API handoff through Cloudflare Quick Tunnel when the backend is still
  running on this PC
- `scripts/launch_public_pages_login_app.ps1` and
  `scripts/launch_public_pages_deploy_app.ps1` for Windows-friendly dialog/BAT
  wrappers around the final Pages login/deploy steps
- `public_api.env.example`, `scripts/run_public_api_server.ps1`, and
  `scripts/test_public_api_cors.ps1` for the backend-machine public API
  runtime/CORS handoff
- `scripts/verify_public_stack_deploy_path.ps1` for a local end-to-end
  rehearsal of the public API, Pages bundle path, and built SPA route serving

The public long-term page now spans:

- candidate preview
- industry taxonomy
- review-evidence counts
- theme-map sampling

Current frontend boundary:

- public routes: `/`, `/scanner`, `/longterm`, `/methodology`, `/news`,
  `/stocks/:code`
- local routes: `/scanner`, `/longterm`, `/stocks/:code`, `/autotrade`
- AI Lab / `/research-lab` is removed from active UI/API contracts; former
  mapping/audit entry points should live inside Long-Term diagnostics such as
  `/longterm?diag=1&diag_section=universe-audit`
- live order, broker, Gateway, risk, and autotrade runtime behavior must not
  be changed during UI boundary refactors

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
- `cache/longterm_universe_snapshot.json`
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
- Keep completed planning artifacts out of the main reading path. Preserve any
  durable lesson in core docs or daily history, then delete the standalone
  plan/spec artifact instead of keeping a second source of truth.
- Keep `docs/daily_history/INDEX.md` updated so daily history remains navigable
  as the file count grows.

### Trading / Strategy Review Agent

Trigger phrases:

- `거래 리뷰`
- `전략 리뷰`
- `매매 결과`
- `손실 검토`
- `큰손해`
- `장기 추천`
- `단기 추천`
- `추천 전략`
- `시뮬레이션`
- `리플레이`
- `postmarket`

Read first:

- `.codex/skills/kiwom-trading-review-agent/SKILL.md`
- `docs/process/AUTONOMOUS_REVIEW_AGENT_PROTOCOL.md`
- `docs/strategy_memory/STRATEGY_CATALOG.md`
- `docs/strategy_memory/SHORTTERM_AUTOTRADE_RUNTIME_GUIDE.md` for short-term
  autotrade/execution review
- `docs/strategy_memory/agent_state.json`
- `docs/research/SOURCE_REGISTRY.md` for long-term, news, disclosure, or
  official evidence claims

Useful review tools:

- `scripts/run_strategy_replay_report.py`: fixture replay report.
- `scripts/review_market_context_alignment.py`: snapshot versus market context
  alignment review.
- `scripts/today_real_trade_check.py`: current live readiness check; this calls
  API/account preparation paths, so do not run it for ordinary loss review
  unless current readiness is the user's goal.

Likely evidence:

- `cache/orders.json`
- `cache/positions.json`
- `cache/latest_scan.json`
- `cache/debug/*.jsonl`
- `docs/strategy_reviews/`

Operator communication:

- `project-communication/kiwom-trading-review-agent-guide.html`

## Search Rules

- Prefer `rg --files` and targeted `rg` queries.
- Do not search `KIWOMWEB/node_modules`, `.venv`, `.git`, `cache`, or `output`
  unless the task specifically needs generated/runtime state.
- Do not search `docs/archive/` unless the task is explicitly about old
  planning history or archive cleanup.
- Treat `cache/latest_scan.json`, debug JSONL, and orders as evidence, not
  permanent documentation.
