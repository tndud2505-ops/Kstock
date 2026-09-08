# Task Validation Matrix

Use this matrix after classifying the request. It keeps normal work from
loading too many docs while preserving stronger checks for risky paths.

## Start Point

Entry reading is owned by `AGENTS.md#start-here`; use the matching project-map
route, not a mandatory full-document chain.

- In this matrix, Entry docs means that task-scoped route.
- Project-understanding questions may then use `wiki/index.md` and only the
  1-2 leaf pages needed.
- Workbench-only work starts from `.workbench/content-map.md`.

## Scenario Matrix

| Scenario | Minimum Read Path | Minimum Verification | Escalate When | Artifact Location |
| --- | --- | --- | --- | --- |
| Docs or memory cleanup | Entry docs, `00_Hubs/10_Request_Routing.md`, `wiki/index.md` if understanding is needed | Path/reference check, JSON parse for edited JSON | Durable rule changed or workbench touched | Daily history; `.workbench/results/` only when reusable |
| Local operator UI review | Entry docs, `docs/process/modules/web-frontend/ROLE.md`, relevant UI code | Frontend build/typecheck and browser check for touched screen | Autotrade/account/order copy or controls touched | `C:\DeVelop\KIWOM_Data\<evidence-type>\YYYY-MM-DD\...` for raw screenshots/logs; `.workbench/sites/kiwom-local-web/` for reusable review |
| Public web deploy or review | Entry docs, public-web-service module docs, relevant public UI/API paths | Public web build and public-site validator | Cloudflare deploy, CORS, public API, AdSense, or sitemap changed | `.workbench/sites/kiwom-public-web/` when reusable |
| API or UI contract change | Entry docs, relevant API route/model/type paths | Backend contract tests and frontend type/build checks | Snapshot compatibility or public/local split changes | Daily history plus targeted workbench result when useful |
| Recommendation or scoring change | Entry docs, strategy catalog, relevant recommendation docs/code | Focused unit/regression tests | Ranking, wait/now behavior, or position sizing meaning changes | Strategy memory or strategy review only when lesson is durable |
| Live order, broker, risk, Gateway, or autotrade change | Entry docs, runtime guide, Gateway plan, execution/risk paths | Dry-run/session/account safety proof; no live behavior without explicit approval | Any real order, cancel, broker state, risk limit, or restart behavior changes | Daily history, decision history, and raw evidence links |
| Operations, session, or startup change | Entry docs, Gateway plan, session guard/startup scripts | Dry-run or status check that does not disturb a live session | Gateway restart, live session, positions, working orders, or unverifiable state | Daily history for durable operations changes; raw evidence links when needed |
| Trading result or loss review | Trading-review protocol, strategy catalog, agent state, relevant evidence | Evidence-backed review with strategy, recommendation, execution safety, and QA lenses | Long-term/news/disclosure/official evidence claims appear | `docs/strategy_reviews/` and linked raw data |
| Research, news, disclosure, or official evidence | Entry docs, `docs/research/source-registry.md`, relevant research paths | Source-date and source-quality check | Claim could affect strategy or live trading | Research notes or strategy memory after review |
| Workbench capture or promotion | Operating-system Workbench Rule; relevant helper | Focused helper tests; JSON integrity; optional/prose gaps warn | Evidence justifies a permanent rule or safety/recovery record | Existing durable docs or one useful workbench artifact; no automatic counters |

## Scratch Rule

Temporary repros, one-off logs, throwaway screenshots, and generated validation
outputs must not be placed in official code, test, docs, or public data paths.
Use `.workbench/results/` only for reusable validation evidence and
`C:\DeVelop\KIWOM_Data` for raw evidence that is too large or runtime-specific
for durable docs.

## Test Suite Lanes

Install development test dependencies with
`.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt`.

The default command is the explicitly curated fast core:

```powershell
.\.venv\Scripts\python.exe scripts\run_test_suite.py
```

Use the same runner for a focused lane:

```powershell
.\.venv\Scripts\python.exe scripts\run_test_suite.py safety
.\.venv\Scripts\python.exe scripts\run_test_suite.py strategy
.\.venv\Scripts\python.exe scripts\run_test_suite.py contract
.\.venv\Scripts\python.exe scripts\run_test_suite.py ui
.\.venv\Scripts\python.exe scripts\run_test_suite.py ops
.\.venv\Scripts\python.exe scripts\run_test_suite.py tooling
.\.venv\Scripts\python.exe scripts\run_test_suite.py slow
```

`full` (alias `all`) runs every Python test and the KIWOMWEB Node strategy
tests. `slow` is an evidence-based secondary marker; it is excluded from each
normal focused lane and included by `full`. The quick suite is the everyday
feedback loop, not completion proof for a changed strategy, broker, deployment,
or UI surface.

`shared/testing/suite_catalog.py` maps Python test files to primary lanes.
`tests/test_suite_catalog.py` checks completeness separately; catalog drift no
longer blocks unrelated focused collection. `tests/conftest.py` applies known
markers and warns about unknown files, which still run when selected directly
or in full discovery. Named lanes need their catalog entries maintained.
`pyproject.toml` confines normal discovery to this repository's `tests/` tree.

The `ui` lane is a source/contract test suite; it does not replace TypeScript
checks. For a changed frontend, also run the affected app's `npm run typecheck`
and the rendered/browser check required by the scenario matrix. Public bundle
and data-freshness validation remain deploy/ops gates rather than quick tests.
