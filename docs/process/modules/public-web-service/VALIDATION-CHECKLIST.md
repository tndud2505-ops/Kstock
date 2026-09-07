# Public Linux/Docker validation checklist

This is the execution checklist for the existing public-web gates plus the
additional data-quality gates introduced for the Linux deployment path. The
recorded PASS/BLOCKED/PENDING values below are a dated evidence snapshot, not
live runtime state; new run outcomes belong in daily history or `.workbench`. The
public-web lane is read-only. The optional private execution lane remains
disabled by default and requires its own explicit gates.

## Historical 2026-08-02 production verification

| Gate | Current result |
| --- | --- |
| Active membership | PASS for the published run: 946 observed codes and fingerprint `8717408914d8d3765c8d689c8d950821bb9d2a422eafc708c8e5c266c820022a`. The contract is dynamic reference → validated scan → sealed active membership; 946 is not configured. |
| Anomaly v2 | PASS: short-flow 903/946, lending 946/946, one full-universe risk row per active code, and exact public hash `d4161e8208dd4f2ea85f63d927626bcb83e7c918ab817538fcdaab6d6db65917`. |
| Static parity | PASS: 946 scanner/detail/chart/manifest rows, shared membership/fingerprint, 987 route shells, and zero public quality issues. |
| Cloudflare | PASS: cache-only production deployment `https://6de1dc7d.kiwom-public-web.pages.dev`; `kstockclock.com` and `/methodology?view=loan` returned HTTP 200 with exact anomaly hash parity. |
| AWS safety | PASS for staged commit `b1bc8c4e`: four containers healthy with exact OCI/embedded source identity, engine inactive, three BUY brakes retained, zero new orders. Next trading-session 08:20 automatic application is still PENDING future evidence. |
| Parameter research | `needs_evidence`: Sunday search used 58,652 short observations, zero mature long observations, five blockers, and promoted no non-fallback profile. |
| Strict cache-only release | PASS on AWS: 1,902-file source/dist receipt and full bundle tree passed through pinned Wrangler; external market-data calls were 0, fixed-IP/public-API export were disabled, and all five collection/export stages were skipped. |
| Public boundary | PASS: private preclose score/context fields are absent from public scanner/detail JSON. Raw replay and account/order state are not published. |
| Verification | PASS: current strict-release tree passed 1,718 tests, 1 skipped test, and 114 subtests in 227.36 seconds; Python/Bash/PowerShell/Compose/static checks also passed. |

## Historical 2026-07-31 runtime-profile gate

| Gate | Current result |
| --- | --- |
| 08:20 authority record | BLOCKED FOR NON-FALLBACK LIVE CLAIM: WebShell, Linux premarket preparation, `scripts/live_deploy_control.py`, and focused tests use `runtime_profile:*`, but the 2026-07-29 decision still describes `operator_approved_auto_3m`. Explicitly ratify or restore one authority. |
| Consumer fail-closed state | PASS WITH CLEANUP OPEN: execution forwards effective short-term/allocation values to risk without authorizing orders. Readiness failure zeroes BUY caps, clears policy and the consumer-current marker, and blocks real start/restart. Candidate profile data remains stored, while preview `live_applied` stays false; either whole-state rollback or this explicit marker contract must remain regression-tested. |
| Runtime-profile semantic safety | PASS: `validate_runtime_profile` checks identity/fingerprints, configured search-domain values, lane semantics, cross-field constraints, current session, and atomic all-lane metadata. The current `fallback_applied` artifact directly validates. This does not waive evidence or authority gates. |

## Existing gates

| Gate | Command or evidence | Recorded evidence (2026-07-28; not live state) |
| --- | --- | --- |
| Repository/context and public API boundary | `AI_CONTEXT.md`, project map, public-web module docs, public API route contract tests | PASS |
| Backend API contract | `.venv\\Scripts\\python.exe -m pytest -q tests/test_public_anomaly_contract.py tests/test_public_api_contract.py tests/test_public_runtime_launch_contract.py` | PASS (79 tests in selected public suite) |
| Frontend TypeScript | `npm run typecheck` in `public-web` | PASS |
| Production static build | `npm run build` in `public-web` | BLOCKED: checked-in scanner snapshot is stale; the fail-closed route-shell step stops the build |
| Read-only pipeline dry-run | `python3 scripts/run_linux_morning_pipeline.py --dry-run ...` | PASS |
| Freshness and safety-bounded dynamic public bundle | `python3 scripts/verify_public_data_quality.py` | FAIL: scanner age is about 91 hours; maximum is 72 hours |
| Public broker/order safety boundary | public export contains no account/order/position data or execution capability | PASS by code inspection; no live operation performed |

## Additional Linux/Docker gates

| Gate | What it proves | Recorded evidence (2026-07-28; not live state) |
| --- | --- | --- |
| Docker availability | The host can build and run the image | BLOCKED: Docker is not installed on this workstation (the smoke verifier returns exit 2) |
| Compose configuration | Service, volume, healthcheck, and optional secret-file shape are valid | PENDING: rerun Docker smoke after the private service change |
| Image build | Linux dependencies compile without Windows OpenAPI/COM/PyQt | PENDING: rerun Docker smoke after the private service change |
| Public API health | `public-api` starts with research-only mode and no host port exposure | PENDING: rerun Docker smoke after the private service change |
| Private trading API health | `trading-api` is internal-only, uses the REST execution provider, and has no host port exposure | PENDING: rerun Docker smoke after the private service change |
| Morning scheduler service | Scheduler stays alive and emits the next KST run time | PENDING: rerun Docker smoke after the scheduler change |
| Container pipeline dry-run | Linux scheduler can load env files and plan collection, export, build, and deploy stages | PENDING: rerun Docker smoke after the scheduler change |
| Daily-cache lifecycle harness | Valid cache reuse, targeted append, corrupt-cache quarantine, and the shared cache/tmp/public-data mounts are enforced without REST or Docker | `python3 scripts/verify_market_data_lifecycle.py --project-root /app` |
| Autotrade start gate | Same-day fresh scan/export plus `KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE=1`, live capability, and account refresh are required before start | PASS by unit tests; no live operation performed |
| Autotrade pause boundary | `KIWOM_LINUX_AUTOTRADE_ENABLED=0` by default and the private pause file blocks start | PASS by code inspection and unit tests |
| Execution scope | Linux private API now has a multi-symbol `general` composition for the existing engine and retains the single-symbol/one-share pilot rollback; real-account execution is not certified on this workstation | PASS as an explicit boundary; AWS/Docker/real-account smoke remains pending |
| REST fixed-IP preflight | Kiwoom App Key is used only from the registered outbound IPv4 | PASS read-only on the registered AWS runtime; no order/account call performed |
| Fresh common-core daily histories | Every code in `public_scan_common_equity_v1` is collected before anomaly/scan/long-term calculation | PASS for all 946 current-core codes through 2026-07-28 |
| Scanner/detail/chart publication | The scanner keeps the source calculation universe; accepted detail/chart pairs are internally coherent, quarantined failures are reported, and at least one stock is accepted. Coverage is a receipt metric unless an explicit special-release floor is supplied. | Historical PASS: 946 scan rows, 946 details, and 946 charts; current policy also permits an explicit partial accepted subset |
| Current stock-detail UX | Plain `/stocks/:code` opens the full daily chart directly and can return to its originating search. Desktop controls stay in one compact row; no standalone candle-only or chart-wide reset control is restored. The approved AdFit 300x250 unit is visible in the information rail, no hidden 160x600 unit is requested, and repeated helper/disclaimer copy stays absent. | PASS: `test_shared_public_ui_contract`, `test_stock_price_chart_interaction_contract`, `test_public_adfit_score_cleanup_contract`, focused TypeScript/build checks, and rendered browser verification |
| Chart provenance | `foreign_avg_source` is real `scan_snapshot`, not a close-price placeholder | PASS: zero synthetic chart sources |
| Liquidity/actionability | Bullish/actionable rows have positive ATR, volume ratio, and latest volume; no-trade recent candles are surfaced | PASS with 31 explicit `no_trade_recent_candles` warnings and zero blocking quality errors |
| Public release quality | One quality pass checks core parseability, private-field exclusion, accepted detail/chart compatibility, explicit quarantine reporting, and non-zero accepted output; it does not rebuild or reject every healthy item because one item failed | Historical PASS across 946 details and 946 charts; current partial-release scenarios cover normal, quarantine, and hard-block cases |
| Anomaly provenance/reconciliation | Current v3 requires source IDs `ka90012`, `ka20068`, `ka10014`, `ka10015`, fresh exact-universe status rows, numeric bounds, and non-zero accepted source evidence. Coverage is reported, not a default gate. v1/v2 remain backward-readable with their version-specific source lists and legacy short-ratio/lending meaning. | Historical PASS on 2026-08-02 for v2: short 903/946, lending 946/946; observed count is not configured. Fresh v3 static evidence is required before v3 publication. |
| Shared anomaly overlay | All v3 consumers use exact current/5-day/20-day quantity-ratio flow at 50/30/20, quantity flow/value ratio/prior-40-day value spike at 70/15/15, and short evidence/lending at 85/15. Missing evidence keeps its fixed denominator share; public research/simulation penalty is capped at 10 and live candidate application stays at zero in shadow mode. The 40-day metric is KSTOCK-internal. Reported net short balance and KRX overheat designation are uncollected/excluded, and flow or lending is not a remaining net short position. Public settings are browser-local research controls only. | Current code/contract target; refresh focused tests and fresh v3 static evidence before publication. |
| Simulation reconciliation | Recent-one-month default reranks each date's full common core, signals at close, executes next open, and discloses current-core survivorship, no fees/slippage, and unavailable historical anomaly scoring | PASS: 946 source/simulated symbols, 21 sessions, shared static/runtime base |
| Weight-promotion safety | Historical contract: `operator_approved_auto_3m` required exact provenance and 50/35/15 fallback | SUPERSEDED AS CURRENT EVIDENCE: see the 2026-07-31 BLOCKED authority gate above; this row is retained only as dated pre-migration evidence |
| Long-term trust boundary | Exact common-core candidates, return coverage, `research_only=true`, `autotrade_eligible=false`, and no order flag | PASS: 946 candidates; 3m/6m 946, 12m 945; execution disabled |
| Encoding/inventory/manifest | No replacement/mojibake characters; core indexes parse; accepted manifest/detail/chart/route-shell entries agree; version and source-count drift are advisory when the reader remains compatible | Historical PASS on the fresh 946-code static bundle |
| Atomic publication | Export validates the staged accepted subset before swapping `public-web/public/data`; core failure, zero accepted output, or an explicitly requested floor violation rolls back, while isolated rejected items remain in the warning receipt | PASS end-to-end with the fast exporter and canonical pre-deploy harness |

## Release acceptance sequence

For a public static release, run one quality pass, one release build, seal the
resulting `dist`, and upload that same directory. Do not rebuild or repeat the
same full validator during upload:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_public_pages_bundle.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\deploy_public_pages_bundle.ps1 <deployment arguments>
```

The build command writes `public-web\dist\.kstock-release-receipt.json`; the
deploy command verifies that receipt and uploads the already sealed directory.

Keep hard blockers for an unreadable core manifest, zero accepted stocks,
an explicitly requested floor violation, private trading-field leakage, seal/hash mismatch,
authentication failure, and build failure. A quarantined optional item,
compatible version drift, or a changed dynamic count is a warning, not a reason
to rebuild every successful artifact.
