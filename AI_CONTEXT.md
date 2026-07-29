# KIWOM AI Context

Last updated: 2026-07-28

## What This Project Is

KIWOM is a local Korean-stock trading assistant with scan, recommendation,
review, web UI, broker integration, risk, execution, and post-market learning
workflows.

The project has grown large enough that AI agents must not start by crawling
every folder. Start with this file and `docs/project-map.md`, then inspect only
the task-relevant module.

## Current Strategic Context

Recent work added a context-weakening defensive filter based on available scan
and recommendation snapshots:

- leader/group weakness
- group breadth weakness
- market risk-off proxy
- own-symbol weakness
- preclose entry score dampening

This is a defensive "avoid chasing / wait / reduce size" filter, not a proven
prediction engine. Real intraday VWAP, live leader monitoring, and minute-level
breadth are still future work unless code proves otherwise.

The current architecture target is to split the long-lived Kiwoom OpenAPI
session from restartable strategy/API code. `docs/process/kiwoom-session-gateway-plan.md`
is the durable plan. Phase 1 added an in-process `KiwoomSessionPort`. The
read-only external gateway scaffold now exists in
`platform/api/kiwoom_session_gateway.py`, and API startup can use
`KIWOM_SESSION_GATEWAY_URL` with `KiwoomGatewayClient` so FastAPI does not
construct `KiwoomClient()` in external mode. Account snapshot, quote, gateway
status, hard order-preview, strategy health, and mock API-restart preservation
tests exist. Multi-review hardening now keeps Gateway account snapshot reads
cached unless an explicit refresh is requested, blocks external read-only real
autotrade start before any legacy prepare/login fallback, disables external
live-cancel controls until Gateway cancel exists, and makes `session_guard.ps1`
block restarts when live positions or unverifiable state are present. The web
launcher and API ensure scripts now start or reuse the external Gateway before
API and pass `KIWOM_SESSION_GATEWAY_URL` to the API child process, so normal
site startup follows the two-process split. Live order submit remains blocked
by default and must stay behind
idempotency/reconciliation gates before any real `SendOrder` migration.

Read-only market-data collection now has a separate default path through
`domains/market_data/kiwoom_rest_client.py` and
`domains/market_data/provider_factory.py`. The Kiwoom REST adapter is limited
to an explicit stock-list, daily-bar, lending, and short-sale API allowlist and
is the default provider for scheduled public-data refreshes. The external
OpenAPI Gateway remains available as the Windows operator/session rollback. A
private Linux `trading-api` and `scripts/run_linux_autotrade_scheduler.py` now
provide the migration seam for REST account/order reads and the existing
engine. The default Linux execution mode is the new multi-symbol `general`
composition, while the live-order flag remains off by default; the isolated
single-symbol/one-share REST pilot remains available as the rollback lane.
When explicitly enabled, the post-close scheduler refreshes private
account/order/position state without placing orders in that refresh step. The
public API and Pages export never receive account, order, position, or
execution payloads.

## Current AI Operating Model

The user wants Codex to behave like a critical project partner:

- remember durable decisions
- document important strategy discussions
- manage document sprawl
- route work to focused agents when useful
- challenge ideas that may not help
- avoid blind agreement

Use the project-local `kiwom-project-operator` skill when available.
If it is absent, follow `docs/process/operating-system.md` directly.
Use `docs/process/operating-system.md` as the main structure for review board
roles, memory rules, document cleanup, critical thinking, and verification
boundaries.

Trading-result and strategy-review requests should route through the
project-local `kiwom-trading-review-agent` skill when it exists.
If the skill is absent, follow
`docs/process/autonomous-review-agent-protocol.md` directly.

Trading-review workflow trigger phrases:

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

Workbench support now lives under `.workbench/` for validators, saved
validation results, concise reviews, and unpromoted skill or routing
candidates. It is a development support layer, not the durable knowledge source.
Read `.workbench/content-map.md` only when workbench validation, review artifacts,
site checks, candidates, or promotion counters are relevant.
Routine post-review capture is intentionally conservative: `scripts/capture_post_review_artifacts.ps1`
does not write daily history unless `-UpdateDailyHistory` is supplied, and
review/result artifacts are reserved for auto-create recommendations or
explicit `-SaveReview` / `-SaveResult` use.

Completed Superpowers planning artifacts are not kept as active project docs.
Do not treat old plans/specs as current system behavior; their durable lessons
should be absorbed into `docs/project-map.md`,
`docs/process/operating-system.md`, `docs/strategy_memory/strategy-catalog.md`,
daily history, decision history, or strategy review evidence, then the plan
artifact should be deleted.

## Knowledge Architecture

The project now uses a three-layer Obsidian-friendly knowledge architecture:

- Internal Vault: `C:\DeVelop\Stock_Trading`
  - repo-root project truth
  - `wiki/` physical project-understanding wiki
  - `00_Hubs/` routing notes
  - `10_Project_Truth/` through `70_Communication/` compatibility and
    vault-entry lanes
  - `90_Templates/` note templates
- Common external knowledge vault: `C:\DeVelop\Common_Knowledge_Vault`
  - reusable stock-market knowledge
  - reusable UI and UX knowledge
  - review methods, paper summaries, and case studies inside each domain
- Raw data layer: `C:\DeVelop\KIWOM_Data`
  - trade logs
  - screenshots
  - market CSV and JSON
  - replay or review outputs

Trust boundary:

- `C:\DeVelop\Stock_Trading` is the Internal Vault boundary for project truth.
- Within that boundary, `docs/` holds durable project truth and raw record
  layers.
- `wiki/` explains system meaning and routes into active docs or record layers;
  `.workbench/` explains validation, review, capture, and promotion support.
- Common Vault is reference-only until internal review promotes a lesson.
- Raw data stays outside durable prose and should be linked, not copied.

## Where Memory Lives

- Daily evidence: `docs/strategy_reviews/`
- Durable lessons: `docs/strategy_memory/durable-strategy-memory.md`
- Open hypotheses: `docs/strategy_memory/review-curriculum.md`
- Reusable review procedures: `docs/strategy_memory/strategy-skill-library.md`
- Compact continuity state: `docs/strategy_memory/agent_state.json`
- Daily project/feature history: `docs/daily_history/YYYY-MM-DD.md`
- Daily history entrypoint: `docs/daily_history/daily-history-index.md`
- Current strategy catalog: `docs/strategy_memory/strategy-catalog.md`
- Review board and agent roles: `docs/process/operating-system.md`
- Durable decision rationale: `docs/decision_history/`
- Project-understanding wiki entry: `wiki/index.md`
- Active docs navigation page: `wiki/maps/docs-map.md`
- Record-layer navigation page: `wiki/maps/record-layers.md`
- Operator-facing communication entry: `project-communication/README.md`
- Internal Vault routing entry: `00_Hubs/00_Internal_Vault_Home.md`
- Internal Vault reading rules: `00_Hubs/10_Request_Routing.md`

## High-Risk Areas

Treat these as high risk:

- `domains/execution/`
- `domains/risk/`
- `domains/position/`
- `kiwoom_client.py`
- broker/account/order sync
- real autotrade state machines
- API contracts consumed by `KIWOMWEB`

Current live-session rule: do not casually restart the API process while it owns
the Kiwoom session. When external gateway mode is active and verified, API-only
strategy restarts are separated from Gateway restarts; use
`scripts/session_guard.ps1 -Mode ApiRestart` or `-Mode GatewayRestart` and
prefer post-market/premarket maintenance windows. Never restart the Gateway
while a real Kiwoom session, active real engine, live positions, or working
orders may exist.

The frontend split direction is now also locked:

- `KIWOMWEB` remains the local operator console
- `public-web` is the public read-only product surface
- `ui-shared` holds shared read-only UI primitives and public-facing data
  contracts for scanner, anomaly, RS leaderboard, simulation, long-term,
  manual, and stock detail surfaces; shared code presence does not imply a
  public route is enabled
- local public-safe read screens should reuse the public-safe `ui-shared`
  experience as much as possible
- search/recommendation tables, short-term simulation replay, long-term
  industry exploration, and the public-safe stock chart are shared UI cores;
  anomaly summary, RS leaderboard, and manual guidance are now part of that
  shared read-only surface family too; app containers decide route, copy, and
  data-window policy
- public methodology is canonical at `/methodology`; `/manual` is only a
  permanent redirect and is excluded from the sitemap
- public anomaly is enabled at `/anomaly` as the read-only `공매도` surface;
  `/news` remains disabled and returns a real 404
- `/anomaly` accepts only a fresh Kiwoom REST snapshot. The committed static
  payload is now a live verified snapshot; stale, non-REST, or malformed data
  still fails closed instead of showing fabricated rows
- local stock detail fetches enough chart history for context but displays a
  120-day operator window, while the public site may expose a 240-day window
- local autotrade stays in `KIWOMWEB` only under the operator route
  `/autotrade`
- legacy desktop screener UI is removed; operator usage should go through the
  local web UI and the public web UI only
- runtime entrypoints now follow the same split:
  - local operator web launcher path -> `scripts/launch_kiwoom_web_app.ps1`, `start_kiwoom_web_app.bat`, `127.0.0.1:8000`
  - operator API/UI launcher path -> `api_server.py`, `scripts/ensure_api_server.ps1`, `start_trading_server.bat`, `127.0.0.1:8000`
  - public API launcher path -> `public_api.py`, `scripts/ensure_public_api_server.ps1`, `start_public_api_server.bat`, `127.0.0.1:8100`
  - public web source-development launcher path -> `scripts/ensure_public_web_dependencies.ps1`, `scripts/launch_public_web_app.ps1`, `start_public_web_app.bat`, `127.0.0.1:5174`
  - canonical user term `사이트` -> current undeployed `public-web` bundle via
    `scripts/run_kstock_site_harness.ps1` or
    `start_kstock_site_harness.bat`, `127.0.0.1:4175`

Public UI work must not import or expose autotrade, account, order, gateway,
or AI Lab / research-lab controls. AI Lab is no longer an active local UI/API
surface; former mapping/audit work belongs under Long-Term diagnostics.

The public web runtime now also has a clearer delivery path:

- `public-web` is Pages-ready with generated HTML shells for explicitly valid
  routes, permanent alias redirects, and a real top-level `404.html`; it must
  not restore a catch-all `200` SPA rewrite
- `public-web/.env.example` documents `VITE_API_BASE` for hosted public API wiring
- `public-web/wrangler.toml` now pins the Pages static output directory for
  direct `wrangler pages deploy` usage
- AdSense review scope is intentionally narrow: core product pages are
  indexable, stock details remain accessible with `noindex,follow`, and
  error/policy/detail surfaces do not receive ads
- Pages production exports must be all-or-nothing across the current scanner
  universe. Scan rows, stock-detail exports, chart exports, and manifest counts
  must match; scanner data older than 72 hours or long-term data older than
  seven days blocks deployment. The anomaly export additionally requires a
  fresh `kiwoom_rest` snapshot from `ka90012`, `ka20068`, and `ka10014`
- scheduled read-only refreshes use Kiwoom REST by default. Short-term scan,
  RS, simulation, long-term research, and short-sale/lending analysis share
  `public_scan_common_equity_v1`, a fail-closed 900..948-code tradable core
  derived from the checked-in public scan contract. The current snapshot has
  946 codes. The tracked 2,000-code manual universe is reference metadata only
  and is not a runtime calculation input
- the morning data flow refreshes daily histories for that common core,
  collects short-sale/lending data before scoring, rebuilds scan and long-term
  output from the same codes, and exports only after count/provenance checks
  pass
- the older `refresh_*_via_gateway.py` scripts remain explicit legacy rollback
  paths; they are not the unattended public-data default. Their provider
  objects are narrowed to an explicit market-data-only adapter and do not
  expose account, submit, or cancel methods
- `scripts/run_rest_morning_pipeline.py` and
  `scripts/register_rest_morning_task.ps1` provide the Windows fixed-IPv4
  weekday automation path for collection, engines, public API/static export,
  bundle validation, and Cloudflare Pages deployment. It verifies the outbound
  IPv4 before collection, rejects live-order flags, uses a single-run lock, and
  stops before publishing when a required stage fails
- the stage contract is `rest_daily_core` -> `rest_anomaly_core` ->
  `rest_scan_core` -> `longterm_research` -> `public_api_ready` ->
  `public_bundle` -> `public_deploy`
- the REST App Key's registered fixed outbound IPv4 must match the server.
  Error code `8050` means designated-device/IP authentication failed, not a
  network port. The current registered IP passed live OAuth and read-only
  collection on 2026-07-16; any later IP change must pass the same preflight
  before unattended collection or deployment
- the research board is rebuilt from local market-data caches by
  `scripts/refresh_public_longterm_research.py` with execution eligibility
  forced off. Membership comes from the checked-in public scan common core;
  `data/manual_universe_kr.json` supplies taxonomy/reference metadata only.
  A run-scoped temporary universe file remains a compatibility boundary, and
  insufficient source history remains missing instead of being fabricated
- both public API launch paths force `KIWOM_RESEARCH_ONLY_API=1`, so the public
  runtime cannot fall back to direct broker cache collection or operator web
  shell services
- the public scanner now prefers `/api/scan/snapshot`
- `/api/scan/snapshot` is public-service optimized to serialize the cached
  recommendation snapshot directly instead of rebuilding the heavier
  operator-facing scan rows on each request
- the public long-term routes now project a reduced research-only payload from
  the operator long-term board instead of exposing the full operator-facing
  long-term structure
- long-term route truth is now industry-first and split:
  - `/longterm` = industry list
  - `/longterm/:industry` = industry detail plus stock comparison table
- the current shared long-term route and UI truth lives in:
  - `ui-shared/components/LongTermIndustryExplorer.tsx`
  - `ui-shared/components/LongTermStockWorkspace.tsx`
- the operating universe truth is `public_scan_common_equity_v1`. Long-term
  audit/research, scan, RS, CTX, recommendation, anomaly, simulation, site
  export, and live candidate preparation use that exact common core. The
  2,000-row manual universe is reference metadata, not an operating membership
  source
- the public API CORS allowlist can now be narrowed with
  `KIWOM_PUBLIC_API_ALLOWED_ORIGINS` for the Cloudflare Pages domain
- `public_api.env.example`, `scripts/run_public_api_server.ps1`, and
  `scripts/test_public_api_cors.ps1` now define the backend-machine handoff for
  running and validating the self-hosted public API
- `scripts/verify_public_stack_deploy_path.ps1` now acts as a local end-to-end
  rehearsal for `public_api.py`, the Pages static bundle build, and built SPA
  route serving from the preview server
- `scripts/deploy_public_pages_bundle.ps1` now wraps the Pages-ready build and
  the `wrangler pages deploy` command, with a `-DryRun` path for deploy-command
  verification before real Cloudflare auth is used
- `scripts/check_public_pages_preflight.ps1` can now verify Wrangler auth and
  Pages-project visibility before a real deploy is attempted
- `scripts/ensure_public_pages_project.ps1` can create the Pages project after
  auth is ready, and the deploy wrapper can call that path automatically
- `scripts/deploy_public_pages_bundle.ps1` now also derives current git
  branch/commit metadata and can precheck public API health/CORS against the
  target Pages origin before a real deploy
- `Dockerfile`, `compose.yaml`, and `scripts/run_linux_morning_pipeline.py`
  define the Linux/Docker collection and static Pages build path. The separate
  `trading-api` service and `scripts/run_linux_trading_scheduler.py` own the
  optional private REST execution clocks. The public
  `scripts/run_linux_autotrade_scheduler.py` owns morning/post-close collection
  and deployment with embedded trading events disabled;
  `scripts/verify_docker_stack.py` fails closed when Docker is unavailable and
  verifies compose configuration, image build, and public API health when run
  on an AWS Linux host. `scripts/manage_kiwoom_credentials.py` atomically
  installs the Kiwoom REST env outside the checkout, preserves owner-only
  rotation backups, and writes the non-secret runtime path used by Compose.
  systemd and the real harness verify that external store before touching the
  private services. `scripts/run_aws_deploy_harness.sh` separates full
  all-service deployments from bounded quick public/private deployments while
  preserving pause, reconciliation, and audit gates. Runtime audit output is
  compact by default; full JSON stays in the reported log/artifact paths.
  `scripts/prepare_linux_server.sh` creates only the non-broker runtime env
  files from examples; the Linux pipeline validates permissions, strips broker
  secrets before export/build, and verifies `public-web/dist/data` after the
  React build.
- `scripts/verify_public_data_quality.py` is the cross-platform publication
  gate for scanner/detail/chart parity, candle arithmetic, REST anomaly
  provenance, simulation reconciliation, long-term research-only flags,
  manifest inventory, encoding, freshness, and no-trade/actionability risks;
  `--audit-all` reports all checked-in snapshot findings instead of stopping at
  the first stale/synthetic/malformed record
- `.github/workflows/docker-smoke.yml` runs the same Compose configuration on an
  Ubuntu runner and proves Linux image build, public API health, and pipeline
  dry-run without broker secrets
- `scripts/check_linux_pipeline_health.py` backs the scheduler healthcheck;
  a failed or stale collection is visible as an unhealthy container while the
  last successful Cloudflare Pages deployment remains in place. Linux live
  autotrade needs `KIWOM_LINUX_AUTOTRADE_ENABLED=1` and
  `KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE=1`, plus the REST execution adapter's
  own clean-commit, arm, account, hard-cap, idempotency, and reconciliation
  gates.
- The canonical private trading clock is 08:20 premarket weights, 08:40
  short-term start/recovery, 09:01 long-term next-session orders, 13:50
  preclose preparation, 14:40 current-price rerank, 15:15 preclose submit
  deadline, 18:05 long-term close plan, and 20:30 preclose outcome collection.
- The 08:20 event uses the full current common core and a rolling three-month
  grid. `operator_approved_auto_3m` records the user's recurring approval of
  the known current-membership/no-cost/no-historical-anomaly limitation.
  Exact count/fingerprint, date-local selection, next-open basis, and logic
  versions are mandatory; failure restores fixed 50/35/15 weights.
- Live general entry symbols are frozen by the deploy harness into a private,
  commit-bound exact allowlist with the same common-core count and fingerprint.
  Generated public snapshots cannot change live authority after startup;
  allow-all remains off and every existing execution/risk gate still applies.
  The 16:20 event is public data refresh/deploy only and never submits a BUY.
- `shortterm_preclose_current_price_rerank` requires the complete eligible
  universe within a 48-code cap, 100% live-price coverage, quotes no older than
  120 seconds, a snapshot no older than 15 minutes, CTX/risk/setup gates, at
  most two daily selections, and one selection per group. Pullback is the only
  live preclose setup; breakout/rebound remain shadow evidence.
- Kiwoom REST error `8005` invalidates the cached token. Read-only calls may
  obtain a fresh OAuth token and retry exactly once; order submit/cancel calls
  are never automatically replayed.
- AWS and trading policy entrypoints are
  `docs/process/aws-operations-strategy.md` and
  `docs/strategy_memory/trading-operations-strategy.md`.
- `public_pages.deploy.env.example`,
  `scripts/deploy_public_pages_from_env.ps1`, and
  `scripts/start_public_pages_login.ps1` now reduce the last manual steps for
  Cloudflare login and env-driven public deploys
- `start_public_pages_login.bat`, `start_public_pages_deploy.bat`,
  `scripts/launch_public_pages_login_app.ps1`, and
  `scripts/launch_public_pages_deploy_app.ps1` now provide clickable Windows
  entrypoints for that final login/deploy handoff
- `scripts/ensure_cloudflared.ps1`,
  `scripts/start_public_api_quick_tunnel.ps1`, and
  `scripts/deploy_public_pages_quick_tunnel.ps1` now provide a review-only
  Cloudflare Quick Tunnel path so the public Pages branch can temporarily point
  at this PC's read-only public API without a separate hosted API first
- stock detail now includes a public-safe chart range surface, and long-term
  public UI stays explicitly research-only / execution-disconnected with the
  default operator story centered on industry list and industry detail routes,
  not the older tab-heavy candidate and theme board

Use critical review and explicit verification before editing these areas.

## Preferred Workflow

1. Read context and project map.
2. Read `docs/process/operating-system.md` and classify the user request.
3. If the user asks what exists, introduce the strategy catalog and relevant
   agent bundle before diving into code.
4. Read only the relevant code and evidence.
5. If the request has trading impact, use the operating-system critical format.
6. If responsibilities split cleanly, use the review board roles.
7. Implement the smallest safe change.
8. Verify with tests or deterministic checks.
9. Update today's daily history when the work added meaningful features,
   strategy rules, review outcomes, docs/governance changes, or user-approved
   operating preferences.
10. Update memory/docs if the work changed durable project knowledge.
