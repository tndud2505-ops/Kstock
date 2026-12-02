# KIWOM Project Map

Last updated: 2026-10-30

Use this map to avoid blind repository-wide exploration. Start with the task
type, read the listed docs, then inspect only the relevant code paths.

## Root Entry Points

- `.agents/skills/kstock-feature-evolution/SKILL.md`: daily TradingView/Aside
  research and recommendations. Candidate status lives in
  `docs/research/tradingview-feature-evolution.md`, observations in
  `docs/research/feature-evolution/`, verified site recipes in the skill references.
  `scripts/run_kstock_feature_agent.py` prepares context and screenshot explanations;
  it does not implement features or publish. Folder and separate-commit rules live
  in `docs/process/operating-system.md#git-managed-strategy-and-operational-truth`.

For code / strategy / harness history, start with
`docs/strategy_memory/strategy-memory-guide.md`. The same-repository Git workflow
and intent/implementation/deployment evidence distinction are defined once in
`docs/process/operating-system.md#git-managed-strategy-and-operational-truth`.

- `README.md`: human bootstrap and new-machine setup entrypoint. Use it for
  Windows workstation reproduction, launcher map, env-template handoff, and
  docs/workbench onboarding after clone.
- `AGENTS.md`: required AI operating rules.
- `AI_CONTEXT.md`: compact current context and risk notes.
- `00_Hubs/00_Internal_Vault_Home.md`: Internal Vault entry lane for Obsidian
  and AI reading.
- `00_Hubs/10_Request_Routing.md`: default request-to-doc routing rules.
- `00_Hubs/20_Knowledge_Layers.md`: Internal Vault, physical wiki, workbench
  support layer, Common Vault, and raw-data boundary.
- `wiki/index.md`: project-understanding navigation entry. Use it to choose
  `wiki/maps/docs-map.md` or `wiki/maps/record-layers.md`, then open only the
  1-2 leaf pages needed for the task.
- `project-communication/README.md`: operator-facing communication artifact
  index. Use it to distinguish current guides from historical change decks or
  UX concept boards before trusting an HTML asset as current truth.
- `docs/process/task-validation-matrix.md`: scenario-to-verification matrix.
- `scripts/run_test_suite.py`: categorized test entrypoint. It defaults to the
  fast curated core and exposes `safety`, `strategy`, `contract`, `ui`, `ops`,
  `tooling`, `slow`, and `full` lanes.
- `shared/testing/suite_catalog.py` and `tests/conftest.py`: explicit
  one-primary-lane test catalog plus pytest marker enforcement. New, renamed,
  or deleted tests must keep this catalog aligned.
- `requirements-dev.txt`: reproducible local test dependency entrypoint layered
  over the runtime requirements.
- `scripts/run_wiki_code_rag.py`: wiki-seeded code GraphRAG MVP. It reads the
  current docs route, classifies the task, and returns likely code/tests/scripts
  for the next inspection step. When a static graph index exists, it also uses
  import, call, and symbol neighbors to refine the ranking.
- `scripts/build_wiki_code_graph_index.py`: builds the static code graph index
  JSON used by the wiki-seeded GraphRAG for deeper import/call/symbol-aware
  matching.
- `scripts/run_wiki_code_rag_scenarios.py`: scenario harness for checking
  whether wiki-seeded routing still maps representative project tasks to the
  right docs, code, tests, and scripts.
- `.workbench/content-map.md`: workbench-only routing for validators, review
  artifacts, result artifacts, site checks, candidates, and promotion counters.
- `docs/process/operating-system.md`: review board, document cleanup, memory,
  critical thinking, and verification structure.
- `docs/process/aws-operations-strategy.md`: current production-host ownership,
  token recovery, snapshots, audit, deployment, rollback and fail-closed gates.
  KSTOCK now runs on N95 `NUCBOX_G3S`, in Windows `KstockUbuntu`, at
  `/home/ubuntu/Kstock`; AWS KSTOCK remains fenced for recovery. Follow this
  runbook's host-specific transport, existing Compose chain and single Windows
  keepalive task. Existing AWS-named scripts retain their names. The December 2
  daily history records activation, unattended reboot, publisher access and the
  completed runtime audit.
- `docs/strategy_memory/trading-operations-strategy.md`: canonical trading
  clock and the premarket, short-term, long-term, CTX, and preclose
  current-price rerank contracts.
- `docs/process/kiwoom-session-gateway-plan.md`: target architecture and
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
  `127.0.0.1:5174/`.
- `scripts/run_rest_morning_pipeline.py` and
  `scripts/register_rest_morning_task.ps1`: Windows fixed-IPv4 server path for
  the weekday read-only REST collection, research/anomaly refresh, static
  export/build, and guarded Cloudflare Pages deployment.
- `scripts/run_linux_morning_pipeline.py`,
  `scripts/run_linux_morning_scheduler.py`,
  `scripts/run_linux_autotrade_scheduler.py`,
  `scripts/run_linux_trading_scheduler.py`,
  `scripts/check_linux_pipeline_health.py`, and
  `scripts/prepare_linux_server.sh`: Linux Docker path for collection/build/
  deploy plus the optional private REST autotrade runtime. The trading scheduler
  runs evening candidate and paper evaluations through
  `scripts/_evening_research_worker.py` within the publisher's existing lock.
- `scripts/manage_kiwoom_credentials.py`: production credential install,
  rotation backup, permission validation, fingerprint reporting, and external
  runtime-path ownership. The actual Kiwoom App Key/Secret stays outside the
  Git checkout; Compose and systemd fail closed when the managed path is absent.
- `scripts/run_aws_deploy_harness.sh` and
  `scripts/summarize_linux_kstock_audit.py`: existing Linux full and bounded
  quick deployment modes with compact operator output. Select the
  [current-host transport](process/aws-operations-strategy.md#current-production-host)
  explicitly; legacy script names do not select AWS. Detailed build and audit
  evidence remains in logs; quick private deployment retains the same
  credential, exact-commit, pause, account-reconciliation, and final-audit
  safety gates.
  `scripts/recover_aws_failed_handoff.py` handles scoped fenced failures:
  missing-pre, reconciled monitoring restore, or a stopped date-only rollback
  with identical finances and zero pending orders. It establishes a fresh
  comparison, preserves historical evidence and never releases BUY fences.
  Public collection and deployment stay in the morning/post-close orchestrator.
  The independent trading scheduler owns exact private clocks so a multi-hour
  collection cannot delay the 08:20 runtime-parameter profile, 09:01 long-term,
  13:50 preparation,
  or 14:40 rerank. Private account/order/position state stays out of public
  JSON. Failed or stale runs make the relevant scheduler unhealthy without
  replacing the last good deployment.
- `start_gateway_login_server.bat`: root split-server BAT for the Gateway
  login/session console.
- `start_kiwoom_web_app.bat`: root BAT for the local operator web UI.
- `start_trading_server.bat`: root split-server BAT for the Trading Center/API
  app, using the external Gateway URL.
- `start_public_api_server.bat`: root BAT for the public read-only API app.
- `start_public_web_app.bat`: root BAT for the public read-only source
  development server on `127.0.0.1:5174/`.
- `scripts/run_kstock_site_harness.ps1` and
  `start_kstock_site_harness.bat`: canonical user-facing `사이트` entrypoint.
  They run one sealed release build, apply the selected browser profile, and
  serve the undeployed preview at
  `127.0.0.1:4275/` without publishing to Cloudflare.
- `public-web/src/features/savedResearch/` owns account-free v1 watchlist and
  saved-combination storage, combination display identity and the separate
  watchlist-window link. `pages/public/WatchlistPage.tsx` reuses
  `StockDetailPage` in embedded mode; `/watchlist` stays outside `AppLayout`.
  `ConditionSearchDialog` owns the draft and collapsible selected-filter column;
  `ScannerPage` retains applied criteria and full stock-detail evidence.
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
- `domains/execution/strategy_registry.py`: configured short-term instance identity,
  supported entry filters and fixed implementation families; shared account ownership
  remains in `strategy_instance_ledger.py`.
- `domains/risk/`: exposure/risk decisions.
- `domains/events/`: news/disclosure/event summaries.
- `domains/market_data/`: read-only market-data provider boundary. Kiwoom REST
  is the default for stock lists, daily bars, lending, and short-sale reads;
  provider selection keeps explicit legacy rollback options.
- `domains/market_data/public_company_financials.py` and
  `scripts/refresh_public_company_financials.py`: optional OpenDART report-period
  company financials. The morning `opendart_company_financials` stage alone
  receives `OPENDART_API_KEY`; missing credentials, request failures and collection
  budgets retain prior reports with warning receipts. The existing static export,
  quality, seal and quarantine boundaries project `data/company-financials.json`
  to accepted stock identities. Industry and stock detail views consume that
  optional file without changing scoring or trading behavior.
- `domains/anomaly/`: public short-sale/lending snapshot calculation and strict
  REST-only snapshot validation.
- `domains/rs/`: relative strength and group leader calculations.
- `shared/models/`: dataclasses shared across domains and API layers.
- `platform/api/`: FastAPI endpoints and web shell service.
- `KIWOMWEB/`: local trading-engine React console. Its only active route is
  `/autotrade`, with short-term engine operations and the embedded long-term
  engine lane under `src/pages/operator/`. It does not own duplicate scanner,
  anomaly, RS, simulation, long-term research, or stock-detail routes.
- `public-web/`: public read-only React web frontend for scanner, RS
  leaderboard, simulation, long-term, anomaly/short-selling,
  policy, and stock-detail product surfaces. `/anomaly` is enabled and accepts
  only a validated fresh Kiwoom REST snapshot; `/news` remains hidden and
  returns a real 404. Default dev runtime is
  `127.0.0.1:5174`, and it should talk only to the public API runtime on
  `127.0.0.1:8100`. Cloudflare Pages receives only explicitly valid route
  shells plus a top-level `404.html`; `_redirects` owns permanent aliases but
  must not contain a catch-all `200`. Hosted environments should wire the API
  through `public-web/.env.example` / `VITE_API_BASE`. Long-term public routes
  consume only the reduced research-only projection exposed by
  `platform/api/public_api.py`. Scheduled collection uses
  `domains/universe/tradable_core.py` as the shared active contract for
  short-term scan, RS, simulation, short-sale/lending, trading candidates, and
  long-term research. All lanes start from the same exact membership; smaller
  counts are filter results. Cross-surface membership drift blocks static
  promotion. The retired 2,000-code list is restoration-only under
  `data/reference/` and is not loaded by runtime, export, or tests. The older Gateway refresh
  scripts remain manual rollback paths. Insufficient source history is not
  synthesized. Public API launchers force
  `KIWOM_RESEARCH_ONLY_API=1`; account, order, and autotrade paths remain on the
  separate operator runtime.
- `docs/process/modules/public-web-service/`: Cloudflare Pages public-service
  module docs for product boundary, implementation, reality checks, and tasks.
- Five-year chart viewing versus recent analysis: use the five-calendar-year
  section of that module's `IMPLEMENTATION.md`, `domains/market_data/public_chart_history.py`,
  `scripts/refresh_public_chart_history.py` and `tests/test_public_five_year_history.py`.
  `python scripts/run_test_suite.py chart-history` reuses the existing test runner;
  see `docs/process/task-validation-matrix.md#public-chart-history-bundle`.
- `.workbench/sites/kiwom-public-web/`: site-specific validation and review
  artifacts for the public Pages product.
- `ui-shared/`: public read-only UI components, formatters, and public data
  contracts used by `public-web`, plus generic presentation primitives reused
  by the local `/autotrade` console. It must not import account, order, Gateway,
  broker, risk, or autotrade modules. Public scanner/recommendation display,
  anomaly summary, RS leaderboard, simulation replay, long-term
  research, and stock chart route ownership stays in `public-web`.
- `tests/`: Python unit, regression, contract, UI-source, operations, and
  tooling tests. Use `scripts/run_test_suite.py`; do not use broad
  `unittest discover` as the repository-wide gate because it misses
  pytest-style function tests.
- `scripts/`: operational, readiness, scan, and fixture scripts.
- `cache/`: generated runtime state and snapshots; not durable docs.
- `output/`: generated run outputs; not a knowledge base.
- `docs/`: durable documentation and process memory.
- `wiki/`: physical project-understanding wiki. `wiki/index.md` is the map;
  leaf pages under `modules/`, `flows/`, `concepts/`, and `maps/` explain only
  the needed structure, flows, terms, and relationships.
- `00_Hubs/`: Internal Vault navigation and compatibility routing notes layered
  over the repo without moving existing durable docs.
- `10_Project_Truth/` through `70_Communication/`: compatibility and vault-entry
  lanes retained while stable understanding is promoted into `wiki/` over time.
- `90_Templates/`: frontmatter and note templates for the Internal Vault.
- `.workbench/`: thin development support for validators, results, reviews, and
  unpromoted workflow or routing candidates; not durable project memory.
- `.agents/skills/`: promoted project-local skills for repeated workflows after
  explicit approval.
- `docs/daily_history/`: daily project feature/change history and reasons.
- `docs/decision_history/`: durable rationale for project-level decisions.
- External sibling knowledge vault:
  `C:\DeVelop\Common_Knowledge_Vault`
  for reusable stock-market and UI/UX knowledge that should not become
  project truth by default.
- Local raw data layer, excluded from Git and Docker builds:
  `C:\DeVelop\Kstock\.local-data`
  for trade logs, screenshots, CSV/JSON, and large review artifacts that
  should be linked from notes rather than copied into durable docs.
  The hidden `C:\DeVelop\KIWOM_Data` junction preserves existing paths to the
  same files. Keep the tracked `data/` source directory separate.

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

- `docs/strategy_memory/shortterm-autotrade-runtime-guide.md`
- `docs/strategy_memory/trading-operations-strategy.md`
- `docs/process/aws-operations-strategy.md`
- `docs/process/modules/decisioning-trading/ROLE.md`
- `docs/process/operating-system.md`

Likely code:

- `domains/recommendation/`
- `domains/analysis_gateway/`
- `shared/models/recommendation.py`
- `tests/test_trade_plan_logic.py`
- `tests/test_intraday_execution_strategy.py`

### Internal Short-Term Simulation / Replay

Read first:

- `docs/strategy_memory/shortterm-autotrade-runtime-guide.md`
- `docs/strategy_memory/strategy-catalog.md`
- `docs/process/task-validation-matrix.md` (daily leadlag agreement bundle)
- `docs/process/aws-operations-strategy.md` (cache lifecycle and separate adoption/publication)
- `docs/process/modules/web-frontend/ROLE.md`
- `docs/process/modules/public-web-service/IMPLEMENTATION.md`

Likely code:

- `domains/recommendation/simulation_service.py`
- `domains/rs/daily_lead_lag_score.py`
- `domains/rs/daily_lead_lag_cache.py`
- `scripts/build_partitioned_shortterm_feature_tape.py`
- `scripts/run_partitioned_internal_parameter_shadow.py`
- `scripts/run_test_suite.py` (`leadlag` bundle)
- `platform/api/public_api.py`
- `tests/test_shortterm_simulation_service.py`
- `tests/test_public_api_contract.py`

Useful review tools:

- `scripts/build_public_pages_bundle.ps1`
- `scripts/export_public_pages_static_snapshots.ps1`

Rules:

- Public `/simulation` and its public summary API are retired. Use internal replay tools for research; do not restore removed routes from historical branches.
- Do not let simulation UI work imply live-trading readiness or predictive claims.

### Read-Only Market Data / Public Morning Pipeline

Read first:

- `docs/process/modules/public-web-service/IMPLEMENTATION.md`
- `docs/process/modules/broker-integration/ROLE.md`
- `docs/process/operating-system.md`

Likely code:

- `domains/market_data/kiwoom_rest_client.py`
- `domains/market_data/provider_factory.py`
- `domains/anomaly/rest_snapshot_application.py`
- `scripts/refresh_public_longterm_daily_via_rest.py`
- `scripts/refresh_public_scan_via_rest.py`
- `scripts/refresh_public_longterm_research.py`
- `scripts/refresh_public_anomaly_via_rest.py`
- `scripts/run_rest_morning_pipeline.py`
- `scripts/register_rest_morning_task.ps1`
- `platform/api/public_api.py`

Rules:

- Kiwoom REST remains the default only for read-only stock/list/daily/lending/
  short-sale collection. Account/order use is isolated in the private
  `trading-api`: `kiwoom_rest_live_general` runs the existing multi-symbol
  engine, while `kiwoom_rest_live_pilot` remains the one-symbol/one-share
  rollback provider. Neither path is enabled by the read-only provider or by
  default.
- The unattended server must use a registered fixed outbound IPv4 and must
  fail before collection or publication when the IP preflight does not match.
- The exact flow is policy-filtered canonical reference -> daily
  append/repair -> validated scanner -> atomically sealed active membership ->
  short-sale/lending, RS, recommendation, simulation, long-term research, and
  export over that identical membership -> static quality/build/deploy. Counts
  are derived at runtime and never fixed to 946, 948, or 2,000.
- Pipeline stage order is `rest_daily_core` -> `rest_scan_core` -> seal active
  membership -> `rest_anomaly_core` -> `longterm_research` ->
  `public_static_export` -> source quality/receipt -> build/dist quality ->
  deploy.
- Keep live-order flags off by default. The REST general path requires a
  separate real key configuration, exact account/host/commit identity, a
  durable journal, explicit symbol scope, fresh account reconciliation, and a
  final pre-submit gate. The pilot additionally requires its dated single-use
  arm and one-share policy. The OpenAPI Gateway remains the explicit rollback
  path. Legacy provider clients must stay behind `ReadOnlyMarketDataAdapter`
  when used by scanner paths.
- The long-term research stage seeds from tracked
  `data/tradable_core_reference_kr.json`; ignored `cache/universe_today.json` state is
  not a clean-server prerequisite.

### Autotrade / Execution / Broker / Risk

Read first:

- `docs/strategy_memory/shortterm-autotrade-runtime-guide.md`
- `docs/process/kiwoom-rest-live-general-runbook.md` for the Linux
  multi-symbol REST execution path and its approval/rollback boundary
- `docs/process/kiwoom-rest-live-pilot-runbook.md` for the isolated REST live
  execution pilot, approval boundary, and rollback procedure
- `docs/process/modules/decisioning-trading/reality-check.md`
- `docs/process/modules/broker-integration/ROLE.md`
- `docs/process/operating-system.md`
- `docs/process/kiwoom-session-gateway-plan.md` when the task involves API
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
- `scripts/search_runtime_events.py` for bounded, streaming runtime evidence
- `cache/runtime-events/*.jsonl` only through that search tool

Rules:

- Do not change live order behavior without explicit user approval.
- Prefer tests, dry-run, and block-reason visibility before live changes.

### Automation / Readiness / Long-Term Engine

Runup / waiting-candidate / conditional loss-exit changes use
`domains/longterm/entry_risk_policy.py`, `domains/longterm/rebalance_logic_domain.py`,
`domains/longterm/engine_service_application.py` and
`tests/test_longterm_entry_risk.py`. Read
`docs/strategy_memory/entry-evidence-and-performance.md` and the approved policy
section in `docs/strategy_memory/strategy-catalog.md` before editing those paths.
Gate-relaxation evidence at the KRW50m plan lives in
`docs/strategy_memory/paper-50m-evaluation.md` (code
`domains/execution/paper_50m_evaluation.py`, evening scheduler tick); read it
before proposing a change to the chase, RR1, score or long-term loss-exit rules.

Read first:

- `docs/strategy_memory/strategy-catalog.md`
- `docs/strategy_memory/shortterm-autotrade-runtime-guide.md`
- `docs/process/autotrade-premarket-readiness-and-autostart.md`
- `docs/process/discord-remote-autotrade-runbook.md`
- `docs/process/operating-system.md`

Likely code:

- `domains/longterm/engine_service_application.py`
- `domains/longterm/rebalance_logic_domain.py`
- `domains/longterm/execution_policy_domain.py`
- `scripts/run_pre_live_full_verification.py`
- `scripts/tomorrow_automation_go_no_go.py`
- `scripts/run_longterm_next_session_orders.py`
- `scripts/run_longterm_close_refresh.py`
- `scripts/run_kiwoom_auto_prepare_forever.ps1`
- `tests/test_longterm_engine_contract.py`
- `tests/test_longterm_close_refresh_script.py`
- `tests/test_pre_live_full_verification.py`
- `tests/test_tomorrow_automation_go_no_go.py`

Rules:

- Treat this lane as operational readiness and scheduled automation truth, not as a generic UI route.
- Do not turn readiness summaries into live-order changes without explicit approval.

### Web UI

Read first:

- `docs/process/modules/web-frontend/ROLE.md`
- `docs/process/modules/web-frontend/IMPLEMENTATION.md`
- For Cloudflare Pages/public-service work, also read
  `docs/process/modules/public-web-service/ROLE.md` and
  `docs/process/modules/public-web-service/IMPLEMENTATION.md`.

Likely code:

- `KIWOMWEB/src/pages/operator/` for the local-only short-term and long-term
  trading-engine console
- `ui-shared/components/` for shared scanner, long-term, and
  stock-detail read-only UI truth
- `public-web/src/pages/public/`
- `ui-shared/`
- `KIWOMWEB/src/types/autotrade.ts`
- `platform/api/`
- `platform/api/public_api.py` `/api/scan/snapshot` for the snapshot-first
  public scanner path, `/api/anomaly/summary` for the validated REST-only anomaly
  snapshot, the public-safe long-term projection routes, and the
  `KIWOM_PUBLIC_API_ALLOWED_ORIGINS` CORS allowlist path
- `public-web/wrangler.toml` and `scripts/build_public_pages_bundle.ps1` for
  the Cloudflare Pages static deployment handoff
- `scripts/deploy_public_pages_bundle.ps1` for verifying and uploading the
  already sealed `dist` without rebuilding, including a `-DryRun` path
- `scripts/deploy_static_pages.ps1` for the offline/static-only one-command
  path: rebuild `public-web/dist` from existing validated public JSON and deploy
  Pages without starting the AWS/Linux factory or runtime API
- `scripts/check_public_pages_preflight.ps1` for Wrangler-auth and Pages-project
  visibility checks before a real deploy
- `scripts/ensure_public_pages_project.ps1` for Pages-project ensure/create
  flow after Wrangler auth is ready
- `scripts/deploy_public_pages_bundle.ps1` also checks clean remote-main
  identity, receipt/hash parity, and optional public API health/CORS before
  `wrangler pages deploy`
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

Current frontend boundary:

- public `200` routes: `/`, `/rs`, `/longterm`, `/anomaly`,
  `/longterm/:industry`, `/about`, `/contact`, `/privacy`,
  `/terms`, `/disclaimer`, and the generated `/stocks/:code` set
- public alias: `/scanner -> /` with `301`
- public `404` routes: `/simulation`, `/methodology`, `/manual`, `/news`, unknown paths, and unknown
  stock codes
- local route: `/autotrade`; every unknown local path redirects to it
- current long-term route truth:
  - `/longterm` = industry list
  - `/longterm/:industry` = selected industry graph and stock comparison table;
    a stock selection overlays one absolute-return series, while explanations expand inline
  - public industry workspace = `public-web/src/components/PublicIndustryWorkspace.tsx`
    and its colocated CSS; publication verification uses `verify_industry_workspace`
    in `scripts/verify_kstock_public_site_browser.py`
  - shared classification / interpretation and legacy workspace =
    `ui-shared/components/LongTermIndustryExplorer.tsx`,
    `ui-shared/components/LongTermStockWorkspace.tsx`
- local page folder: `operator/*` = operator-only engine and execution surface
- AI Lab / `/research-lab` is removed from active UI/API contracts; former
  mapping/audit entry points should live inside Long-Term diagnostics such as
  `/longterm?diag=1&diag_section=universe-audit`
- live order, broker, Gateway, risk, and autotrade runtime behavior must not
  be changed during UI boundary refactors

### Research / News / Disclosures

Read first:

- `docs/research/source-registry.md`
- `docs/process/operating-system.md`

Likely code:

- `domains/events/`
- `domains/longterm/` for the research-only long-term industry cycle service,
  manual-universe audit, evidence policy, and supporting diagnostics.
- `docs/strategy_reviews/`
- `docs/strategy_memory/`

For long-term industry turnaround UI/API work, inspect:

- `config/industry_groups.json` and `domains/longterm/industry_groups.py` for
  the parent cohorts shared by the public comparison and long-term trading.
- `domains/longterm/research_service_application.py`
- `domains/longterm/taxonomy_audit.py`
- `config/longterm_industry_taxonomy.json`
- `config/longterm_research_evidence.json`
- `cache/longterm_universe_snapshot.json`
- `scripts/audit_longterm_universe.py`
- `platform/api/api_server.py` `/api/longterm/*`
- `public-web/src/pages/public/LongTermPage.tsx`
- `public-web/src/components/PublicIndustryWorkspace.tsx` for public industry
  navigation, stock selection and period-return comparison
- `KIWOMWEB/src/pages/operator/LongTermEnginePanel.tsx` for the private embedded
  engine lane only
- `ui-shared/components/LongTermIndustryExplorer.tsx`
- `ui-shared/components/LongTermStockWorkspace.tsx`
- `KIWOMWEB/src/types/longterm.ts`

### Documentation / Memory / Cleanup

Read first:

- `00_Hubs/00_Internal_Vault_Home.md`
- `00_Hubs/10_Request_Routing.md`
- `docs/process/operating-system.md`
- `docs/strategy_memory/strategy-catalog.md` only when strategy-memory
  documentation is involved
- `docs/strategy_memory/agent_state.json` only when strategy-memory,
  trading-review, or next-session state is involved

Likely docs:

- `docs/strategy_memory/`
- `docs/strategy_reviews/`
- `docs/daily_history/`
- `docs/decision_history/`
- `docs/process/`
- `project-communication/README.md` for active versus historical communication
  assets before opening individual HTML files
- `wiki/`
- `00_Hubs/`
- `10_Project_Truth/`
- `20_Strategy_Current/`
- `30_Project_UX/`
- `40_Trading_Reviews/`
- `50_Decisions_History/`
- `60_Operations/`
- `70_Communication/`
- `.workbench/content-map.md` only when the task is about validators, review
  artifacts, result artifacts, site checks, candidates, or promotion counters
- `docs/process/task-validation-matrix.md` when choosing minimum verification
  for a docs, wiki, workbench, or governance change

Rules:

- Before adding a new document, check whether the content belongs in the
  project map, operating system, strategy catalog, daily history, decision
  history, or strategy review evidence.
- Do not keep a document just because it is factually correct. If it no longer
  helps an active code path, operator workflow, or repeated review scenario,
  merge the useful part and retire the extra file.
- Treat the repo root as the Internal Vault. New routing or hub notes belong in
  `00_Hubs/` or the relevant `10_*` through `70_*` lane before creating a new
  durable docs subtree.
- Treat `wiki/` as the physical project-understanding navigation layer. Start
  from `wiki/index.md`, then use `wiki/maps/docs-map.md` for active truth or
  `wiki/maps/record-layers.md` for raw history and review evidence.
- Treat `00_Hubs/` and `10_Project_Truth/` through `70_Communication/` as
  compatibility and vault-entry lanes, not the primary wiki.
- Treat `.workbench/` as validation, review, capture, and promotion support. It
  is not durable project truth and should be read through `.workbench/content-map.md`.
- Use `C:\DeVelop\Common_Knowledge_Vault` for reusable cross-project stock or
  UI knowledge. Do not treat it as active KIWOM truth until a project note,
  review, or decision promotes the lesson internally.
- Use `C:\DeVelop\Kstock\.local-data` for raw evidence. Durable notes should link to
  it instead of copying raw logs into repo-tracked memory.
- Keep completed planning artifacts out of the main reading path. Preserve any
  durable lesson in core docs or daily history, then delete the standalone
  plan/spec artifact instead of keeping a second source of truth.
- Keep `docs/daily_history/daily-history-index.md` updated so daily history
  remains navigable as the file count grows.

### Test Maintenance / Verification

Read first:

- `docs/process/task-validation-matrix.md`
- `docs/process/operating-system.md`
- the task-specific section above for the behavior being verified

Likely code:

- `shared/testing/suite_catalog.py`
- `tests/conftest.py`
- `tests/test_suite_catalog.py`

Useful review tools:

- `scripts/run_test_suite.py`

Rules:

- Use quick for the everyday feedback loop, then the changed behavior's primary
  lane. Use `slow` or `full` when the touched path reaches those checks.
- Keep one explicit primary lane per Python test file. `slow` is a measured
  secondary marker, not a substitute for safety, strategy, contract, UI,
  operations, or tooling ownership.
- Do not weaken a failing money-safety, fail-closed publication, or
  data-integrity test merely to make a broad suite green.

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

- `docs/strategy_memory/entry-evidence-and-performance.md` for immutable original facts, actual fills and average-cost episodes

- project-local `kiwom-trading-review-agent` skill when present
- `docs/process/autonomous-review-agent-protocol.md`
- `docs/strategy_memory/strategy-catalog.md`
- `docs/strategy_memory/shortterm-autotrade-runtime-guide.md` for short-term
  autotrade/execution review
- `docs/strategy_memory/agent_state.json`
- `docs/research/source-registry.md` for long-term, news, disclosure, or
  official evidence claims

Likely code:

- `domains/execution/entry_evidence.py`
- `domains/execution/entry_performance.py`
- `domains/execution/holding_evidence.py`: current account/strategy episode's contributing BUY references; not order authority.
- `tests/test_holding_entry_evidence.py`
- `tests/test_longterm_entry_evidence_basis.py`
- `tests/test_entry_evidence_contract.py`
- `tests/test_entry_performance.py`
- `tests/test_entry_evidence_scheduler.py`

Useful review tools:

- `scripts/review_entry_evidence.py`: private reproducible performance report, original-order-only restoration and online SQLite backup.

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
- bounded output from `scripts/search_runtime_events.py`
- `docs/strategy_reviews/`

Operator communication:

- `project-communication/kiwom-trading-review-agent-guide.html`

## Search Rules

- Prefer `rg --files` and targeted `rg` queries.
- Do not search `KIWOMWEB/node_modules`, `.venv`, `.git`, `cache`, or `output`
  unless the task specifically needs generated/runtime state.
- Do not search `docs/archive/` unless the task is explicitly about old
  planning history or archive cleanup.
- Treat `cache/latest_scan.json`, bounded runtime-event search results, and
  orders as evidence, not permanent documentation. Never read an entire
  runtime event or retired debug JSONL file into model context.
