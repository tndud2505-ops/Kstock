# Task Validation Matrix

Use this matrix after classifying the request. It keeps normal work from
loading too many docs while preserving stronger checks for risky paths.

## Start Point

Entry docs are `AGENTS.md`, `AI_CONTEXT.md`, `docs/project-map.md`, and
`docs/process/operating-system.md`.

- Normal work starts from the entry docs.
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
| Workbench capture or promotion | `.workbench/content-map.md`, `.workbench/README.md`, candidate/readme for target area | `scripts/recommend_workbench_capture.ps1` or `scripts/capture_post_review_artifacts.ps1` dry/relevant run | Concrete safety, recovery, or reusable verification evidence | Existing durable docs or explicitly saved `.workbench/reviews` / `.workbench/results`; no count-based promotion |

## Scratch Rule

Temporary repros, one-off logs, throwaway screenshots, and generated validation
outputs must not be placed in official code, test, docs, or public data paths.
Use `.workbench/results/` only for reusable validation evidence and
`C:\DeVelop\KIWOM_Data` for raw evidence that is too large or runtime-specific
for durable docs.

## Test Suite Lanes

### Entry evidence and long-term risk bundle

Run `python scripts/run_test_suite.py entry-evidence`. It reuses
`FOCUSED_TEST_BUNDLES` and the existing runner; no new service, timer or approval
gate exists. The contract is
[EntryEvidenceV1 / average-cost outcomes](../strategy_memory/entry-evidence-and-performance.md).

| Boundary | Verified with synthetic/frozen inputs | Still needs runtime evidence |
| --- | --- | --- |
| All three strategy BUY / top-up | Durable fact before transport; failure sends no BUY; independent SELL; REST reservation and Gateway intent references | First normal accepted/partial/filled/cancelled order after release |
| Long-term risk | Exact21/63-session thresholds, OR hold/AND release, unknown/stale basis, non-rebalance release, fresh holdings/budget/pending, exit/loss recovery, identity v4 | Current-source close plan and ordinary next-session result |
| Actual performance | Average cost, partial/cancel/add/mixed/reentry, cumulative dedup, missing BUY/type/ledger/cost distinctions | Reconciliation of incomplete historical original records |
| Candidate outcomes | Pending/null, session/basis checks, matching benchmark only, deduplicated samples/groups | Mature future horizons and benchmark coverage |
| Retention/privacy | Immutable rows, restart/sync references, log-cleanup survival, online WAL backup, public boundary rejection | Deployment backup receipt, live DB health and source rollback evidence |
| Existing evening owner | Configured root, completion marker, persistence-failure retry without order API | First ordinary scheduled outcome receipt |

The October30 repair extends this same bundle with actual BUY/holding lag and
legacy reconciliation-flag migration, ordinary research producer → soft-risk
waitlist → next-session quantity, original unselected LT price provenance,
incomplete/ambiguously ordered fills and all contributing holding BUY refs.
`test_longterm_entry_evidence_basis.py` and `test_holding_entry_evidence.py`
belong to the existing safety lane, not another service or release gate.

October30 Windows run:742passed,5skipped,128subtests. Skips require Bash/Linux
permissions or symlink support; they are not claimed as passed. See daily history
for target-host syntax/deployment evidence. FastAPI deprecation warnings are
unrelated. The wider unchanged `test_linux_trading_scheduler.py` has45failures
and39passes on the clean original2a92513c24 checkout too, primarily obsolete
weekly-selection/profile fixtures. These were reproduced, not weakened or
silently marked skipped. The focused bundle selects the changed evening-owner
contract; full-repository green status is not claimed.

Actual October30 full source handoff e7cf464896 exited0 and passed target Linux
Bash syntax. Independent source/profile/v4-plan/three-owner DB/online-backup and
before/after account-holdings-pending receipts are in
[October30 history](../daily_history/2026-10-30.md).
The existing review CLI completed against real private data. The first ordinary
evening outcome job was observed on October30; mature LT outcomes exposed the
missing-original-basis defect. Follow-up repairs passed798tests/146subtests
(5environment skips), final holding76tests/14subtests and final performance44tests.
The merged memory-budget/deploy contracts passed107tests/72subtests (4environment
skips). These runs overlap and must not be added as independent total coverage.
New normal BUY/fill linkage and mature post-repair candidate horizons still need
operational evidence; see the dated repair/release receipt.


### Isolated chart research

Use `tests/test_run_chart_validation.py` (safety),
`tests/test_simulate_chart_regime.py` (strategy), and
`node --test tests/chart_regime_policy.test.mjs` for the separate replay lane.
The [runbook](../../deploy/chart-validation/README.md) owns evidence seals,
actual Docker isolation, existing parent-memory checks and before/after runtime
receipts. Unit tests alone do not prove deployment or authorize a live account.

### Public chart history bundle

For five-year chart changes, first read the
[public history contract](modules/public-web-service/IMPLEMENTATION.md#five-calendar-year-price-history-2026-10-04)
and [AWS archive operation](aws-operations-strategy.md#optional-public-chart-archive-2026-10-04).
Run from the intended checkout using its configured project Python:

```powershell
python scripts/run_test_suite.py chart-history
```

This reuses `FOCUSED_TEST_BUNDLES` in `shared/testing/suite_catalog.py`; there is
no new scheduler, production gate or fixed expected pass/stock count.

| Boundary | Evidence included | What remains separate |
| --- | --- | --- |
| Five calendar years + 300 warmup; atomic archive and per-stock quarantine | `test_public_five_year_history.py` | Real provider coverage varies by symbol |
| New-session merge without changing recent/daily/scan input or derived price features | `test_public_five_year_history.py` | Not proof of every live trade outcome |
| REST pagination and public artifact hashes | `test_kiwoom_rest_client.py`, `test_public_static_release_receipt.py` | Current AWS connectivity and actual release receipts |
| Optional work after successful publish; resource deferral and existing pipeline behavior | `test_linux_autotrade_scheduler.py`, `test_linux_morning_pipeline.py` | First real scheduled history receipt, restart/OOM health |
| Saved analysis uses canonical recent data; unchanged lead/lag rules | `test_chart_analysis_precompute.py`, `test_rs_lead_lag.py` | Full scoring changes require their own strategy checks |

For a changed frontend, also use the existing `run_kstock_site_harness.ps1` and
targeted browser checks: recent first; lazy one-stock history request; recent ↔
five-year switch; failure fallback; saved overlays on actual analysis dates.
Do not infer five-year analysis from five-year viewing or substitute historical
files for `cache/daily`. A passing bundle is not a publication or an automatic
AWS run. For requested source/data deployment use the existing public-source
handoff and full data release lane, not UI-only publication. Check actual www/apex
markers, publisher image identity and scheduler receipts afterwards.

Documentation/test-only maintenance does not require a production rebuild.
Keep its commit for the next normal source handoff if pushing it alone would
make remote main diverge from the deployed publisher and block regular posting.

### Daily leadlag agreement bundle

Meaning is owned by the [strategy agreement](../strategy_memory/strategy-catalog.md#agreed-contract-and-evidence-routing);
AWS adoption/publication is owned by the [operations guide](aws-operations-strategy.md#automatic-weights-versus-automatic-publication).
Run from the intended checkout with its configured project Python:

```powershell
python scripts/run_test_suite.py leadlag
```

This named bundle selects existing tests from `FOCUSED_TEST_BUNDLES` in
`shared/testing/suite_catalog.py`. It adds no new primary marker, production
gate, scheduler or fixed expected pass count. It includes slower tape/export
checks intentionally; the default quick suite is unchanged. It never contacts
AWS/brokers, trains on live data, promotes weights or deploys the site.

| Agreement / failure | Existing evidence | Meaning of a pass / remaining proof |
| --- | --- | --- |
| Daily role score; no old RS reinterpretation | `test_daily_lead_lag_score.py`, `test_shortterm_simulation_service.py` | Dated model/scalar propagation; not realtime prediction or profitable edge |
| Equal-input reuse; new date, correction, corruption | `test_daily_lead_lag_cache.py`, `test_public_api_contract.py` | Exact reusable calculation and public base/summary invalidation; not every export-grid cache path |
| Official peers and one global portfolio | `test_build_partitioned_shortterm_feature_tape.py`, `test_partitioned_shortterm_evaluator.py` | Storage partitions do not split peers or average separate portfolio returns; research cannot promote itself |
| Public output and private boundary | `test_public_static_export_contract.py`, `test_public_api_contract.py` | Public-safe compatible data; a real built/deployed site still requires its own release receipt |
| Planning capital, minimum-position top-up, SELL, reservations | `test_account_ledger_replay.py`, `test_daily_buy_budget_policy.py` | Money/count accounting, not full broker/intraday parity, general additions, actual 50m balance or guaranteed holdings target |
| Candidate/profile acceptance versus order authority | `test_runtime_parameter_profile.py` | Validated profile/fallback boundary, not a direct bridge from the isolated report or proof of a running live engine |

For the 50m holdings goal, use the existing **offline** command documented in
[the parameter inventory](../strategy_memory/premarket-parameter-inventory.md#operator-holdings-goal-2026-09-07).
For changed frontend consumption, additionally select the existing Python/TS
parity checks and `scripts/run_kstock_site_harness.ps1`; this bundle alone does
not inspect rendered desktop/mobile UI. A change to temporal relation mathematics
also needs `tests/test_rs_lead_lag.py`; a change to candidate selection/promotion
needs `tests/test_strategy_parameter_evaluation_harness.py` and the relevant
existing promotion tests. This bundle is not exhaustive proof of those unmodified
subsystems. For a requested real deployment, use
`scripts/run_aws_release_handoff.py` and its existing preflight/transaction,
not this regression command as deployment permission.

Failure handling remains scoped:

- Missing/altered input or incompatible model: recompute/reject the affected
  reuse; never relabel old results or bypass live readiness.
- Optional public detail failure: quarantine it and publish a coherent accepted
  subset under the existing public-release policy; do not shrink calculation
  membership silently or pin today's observed stock count.
- Public trading-data failure: new BUY stays blocked; preserve existing-position
  monitoring subject to valid quotes/reconciliation and normal SELL gates.
  A site-only simulation/export failure is not automatically a trading-data failure.
- OOM/timeout: the job is incomplete even if a last-stage JSON says running.
  Check process exit/OOM and final artifact. Finished factor-cache entries may
  be reused; unfinished tape is not a release or a resume checkpoint.
- Rejected candidate: retain the valid canonical profile/fallback policy. Public
  grid output and isolated research do not overwrite the active profile.

Open evidence from September 7 stays open: public-grid progress reuse still
needs source/base identity review; current-session data repair and the isolated
study's canonical evidence handoff/new-model deployment are not complete.
Do not add a false assertion to this bundle that those runtime outcomes passed.

### General lanes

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

Every Python test file has one explicit primary lane in
`shared/testing/suite_catalog.py`. Adding, deleting, or renaming a test without
updating that catalog produces a collection warning; directly selected tests
still run. The dedicated catalog test checks completeness, so named-suite
coverage remains reviewable without blocking unrelated focused tests.
`tests/conftest.py` applies the markers, while `pyproject.toml` confines normal
pytest discovery to this repository's `tests/` tree.

The `ui` lane is a source/contract test suite; it does not replace TypeScript
checks. For a changed frontend, also run the affected app's `npm run typecheck`
and the rendered/browser check required by the scenario matrix. Public bundle
and data-freshness validation remain deploy/ops gates rather than quick tests.

# Chart comparison agreement bundle

October7 follow-up authorizes common server/live factors after operational review.
Use the full AWS handoff, never the UI-only publication lane. Verify completed-bar
cutoff, scan→recommendation→snapshot→BUY/replay parity, null/stale exclusion, first
v1→v2 deployment proposal rebuild, source-bound weight seal and existing rollback.
Public authority remains restricted; this supersedes the initial server-preservation
scope below. Day20 level validity, pre-break flag extreme failure and contributing
evidence outside search recent10 are covered by the existing comparison tests.

2026-10-06 approved scope: public comparison artifacts and canonical local preview.
Contract: [classic chart patterns](../research/classic-chart-patterns.md#approved-public-comparison-contract).
The implementation uses a registered pure TypeScript comparison engine and saved
120-bar artifacts. This is a data/formula change, so do not
use `-PublishCompletedUi` or automatically publish it.

- Extend the existing chart detector/precompute tests for registered families,
  distinct return/failure/target states, fit-gated contributions, missing volume,
  prefix-safe known-at dates, level reaction/role change and max-only aggregation.
- Replay the same expired event through a late breakout, target and failure using
  full re-detection. It must remain ended. Validate each registered pattern's
  saved anchors and family-specific target; neutral/no-evidence is distinct from missing.
- The existing `verify_chart_analysis.py` also checks comparison coordinates
  against source candles, contribution/aggregation arithmetic and emits dynamic
  kind/phase counts with representative event IDs. Missing real-world phases are
  coverage gaps, not a fixed-count publication gate or proof of profitability.
- In comparison mode, inspect the same event across scanner phase/volume filters,
  chart overlay and score disclosure. Dates, direction and volume must agree.
  October7 makes this the only public UI basis, including reset and a browser's
  retired saved selection. An old detail without comparison
  coordinates must explicitly report missing geometry instead of joining by kind.
- Check saved comparison scores and generation/as-of/hash coherence. Admit only
  `none` (legacy) or `public_comparison_only`; never private/live authority.
  Keep item quarantine and explicit unavailable results; no fixed universe count.
- Compare old/new ranks and neutral/unavailable coverage on real public data;
  this is descriptive evidence, not a profitability gate.
- Use `scripts/run_kstock_site_harness.ps1 -SkipDeployedBundleSync` for fresh local
  staged data, with desktop/mobile browser checks for choice, sorting, numeric
  filtering, detail explanations and missing values. Never replace new local
  comparison artifacts with the deployed older bundle during this check.
- For an explicitly historical comparison, build with
  `scripts/build_public_pages_bundle.ps1 -DeploymentMode preview -StaticOnly -ValidationProfile full -AllowStaleScanSnapshot`,
  then run the same harness with `-UseSealedDist -BrowserProfile full -NoOpenBrowser`.
  This permits the recorded historical date; integrity and public-authority checks
  remain active. If the default port serves another build, use the harness's
  `-Port` option and verify its sealed asset identity rather than stopping that server.
- Preserve server score fields and private/live paths. Verify settings/table/filter/
  detail share the new public basis and component labels, with old fixed-type sliders
  absent. Check source-candle score help and explicitly separate saved auxiliary signals.
  Record actual test/artifact/preview results separately from design approval.
