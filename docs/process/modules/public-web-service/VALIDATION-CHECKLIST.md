# Public Linux/Docker validation checklist

This is the execution checklist for the existing public-web gates plus the
additional data-quality gates introduced for the Linux deployment path. The
public-web lane is read-only. The optional private execution lane remains
disabled by default and requires its own explicit gates.

## Existing gates

| Gate | Command or evidence | Current run |
| --- | --- | --- |
| Repository/context and public API boundary | `AI_CONTEXT.md`, project map, public-web module docs, public API route contract tests | PASS |
| Backend API contract | `.venv\\Scripts\\python.exe -m pytest -q tests/test_public_anomaly_contract.py tests/test_public_api_contract.py tests/test_public_runtime_launch_contract.py` | PASS (79 tests in selected public suite) |
| Frontend TypeScript | `npm run typecheck` in `public-web` | PASS |
| Production static build | `npm run build` in `public-web` | BLOCKED: checked-in scanner snapshot is stale; the fail-closed route-shell step stops the build |
| Read-only pipeline dry-run | `python3 scripts/run_linux_morning_pipeline.py --dry-run ...` | PASS |
| Freshness and complete 948-stock public bundle | `python3 scripts/verify_public_data_quality.py` | FAIL: scanner age is about 91 hours; maximum is 72 hours |
| Public broker/order safety boundary | public export contains no account/order/position data or execution capability | PASS by code inspection; no live operation performed |

## Additional Linux/Docker gates

| Gate | What it proves | Current run |
| --- | --- | --- |
| Docker availability | The host can build and run the image | BLOCKED: Docker is not installed on this workstation (the smoke verifier returns exit 2) |
| Compose configuration | Service, volume, healthcheck, and optional secret-file shape are valid | PENDING: rerun Docker smoke after the private service change |
| Image build | Linux dependencies compile without Windows OpenAPI/COM/PyQt | PENDING: rerun Docker smoke after the private service change |
| Public API health | `public-api` starts with research-only mode and no host port exposure | PENDING: rerun Docker smoke after the private service change |
| Private trading API health | `trading-api` is internal-only, uses the REST execution provider, and has no host port exposure | PENDING: rerun Docker smoke after the private service change |
| Morning scheduler service | Scheduler stays alive and emits the next KST run time | PENDING: rerun Docker smoke after the scheduler change |
| Container pipeline dry-run | Linux scheduler can load env files and plan collection, export, build, and deploy stages | PENDING: rerun Docker smoke after the scheduler change |
| Daily-cache lifecycle harness | Valid cache reuse, targeted append, corrupt-cache quarantine, and the shared cache/tmp/public-data mounts are enforced without REST or Docker | `python3 scripts/verify_market_data_lifecycle.py --project-root /app/Stock_Trading` |
| Autotrade start gate | Same-day fresh scan/export plus `KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE=1`, live capability, and account refresh are required before start | PASS by unit tests; no live operation performed |
| Autotrade pause boundary | `KIWOM_LINUX_AUTOTRADE_ENABLED=0` by default and the private pause file blocks start | PASS by code inspection and unit tests |
| Execution scope | Linux private API now has a multi-symbol `general` composition for the existing engine and retains the single-symbol/one-share pilot rollback; real-account execution is not certified on this workstation | PASS as an explicit boundary; AWS/Docker/real-account smoke remains pending |
| REST fixed-IP preflight | Kiwoom App Key is used only from the registered outbound IPv4 | PENDING: requires real AWS env and network |
| Fresh 2,000 daily histories | Every expected universe item is collected before scan | PENDING: requires real REST credentials |
| Scanner/detail/chart parity | 948 rows, 948 details, 948 charts, scores, timestamps, OHLC, and 120-candle period agree | Structural checked-in data passed before stricter gates; fresh run required |
| Chart provenance | `foreign_avg_source` is real `scan_snapshot`, not a close-price placeholder | FAIL on checked-in data: 22 synthetic charts reported in the audit |
| Liquidity/actionability | Bullish/actionable rows have positive ATR, volume ratio, and latest volume; no-trade recent candles are surfaced | FAIL on checked-in data: zero-volume/zero-ATR candidates reported |
| Full checked-in snapshot audit | `python3 scripts/verify_public_data_quality.py --audit-all` traverses all 948 details/charts without hiding later findings | PASS structurally; reports 22 synthetic charts, 27 mojibake files, and 43 quality issues |
| Anomaly provenance/reconciliation | REST source IDs, freshness, 2,000 universe, coverage, and numeric bounds agree | PASS on checked-in payload when freshness is ignored |
| Simulation reconciliation | Filters, 411 trade rows, two models, equity curves, date ordering, prices, and fee disclosure agree | PASS on checked-in payload when freshness is ignored |
| Long-term trust boundary | 2,000 candidates, return coverage, `research_only=true`, `autotrade_eligible=false`, and no order flag | PASS on checked-in payload when freshness is ignored |
| Encoding/inventory/manifest | No replacement/mojibake characters; no extra/missing JSON; manifest timestamps/counts match | FAIL on checked-in data because malformed text is present; fresh export must repair it |
| Atomic publication | Export validates a staging directory before swapping `public-web/public/data`; failed validation rolls back | PASS by code path; requires fresh API run to exercise end-to-end |

## AWS acceptance sequence

Run these from the project root after installing Docker Engine and Compose v2:

```bash
python3 scripts/verify_docker_stack.py --project-root /app/Stock_Trading --build-no-cache
bash deployment/install_kstock_service.sh
python3 scripts/verify_docker_stack.py --project-root /app/Stock_Trading --run-pipeline
python3 scripts/verify_public_data_quality.py
docker compose logs --no-color --tail=200 public-api trading-api morning-pipeline
```

Do not promote the Pages bundle until every `FAIL`, `BLOCKED`, and `PENDING`
row above is either `PASS` or has a written operator-approved exception with
the raw evidence path. `--ignore-freshness` and `--allow-quality-issues` are
audit-only switches and must not be used by the scheduled production path.
