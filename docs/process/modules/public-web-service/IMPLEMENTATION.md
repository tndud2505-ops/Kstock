# Public Web Service Implementation Notes

## Runtime Shape

The public service has three separable layers:

1. `public-web/`: static React application for Cloudflare Pages, with generated
   HTML shells for explicitly valid routes and a real `404.html` fallback.
2. `platform/api/public_api.py`: canonical read-only public API implementation
   (`public_api.py` remains the root compatibility entrypoint).
3. Static snapshot files under `public-web/public/data/`: validated read-only
   fallback data for Pages when the backend server is unavailable. The anomaly
   placeholder is an explicit unavailable marker, not sample market data, and
   production export rejects it until a real fresh REST snapshot exists.

Cloudflare Pages should serve only the static bundle. The backend remains a
read-only public API on the user's machine or a later hosted API. Operator API
and Gateway processes stay outside this site.

## Site Structure

Core public pages should be treated as product surfaces, not operator tools:

- Home or main page: scanner-first service entry point.
- Scanner: stock/code/category search, score rows, and stock detail entry.
- RS: relative-strength comparison at `/rs`.
- Simulation: short-term replay and weight/range validation at `/simulation`.
- Long-term: industry list at `/longterm` and industry detail at `/longterm/:industry`.
- Short-selling/anomaly: REST-backed lending and short-sale summary at `/anomaly`.
- Stock detail: chart snapshot, score breakdown, same-group comparison.
- Stock detail is chart-first at the canonical `/stocks/:code` route. The old
  `?view=chart` query remains a compatibility alias and is replaced with the
  canonical URL. Public and local read-only surfaces use the shared chart
  workspace; it must not imply realtime, intraday-bar, order, broker, or
  execution capability.
- The full-chart `gap20` and `gap60` values are signed percentages calculated
  as `(current price / moving average - 1) * 100`. Render them as
  `20일선 대비 +2.67%` and `60일선 대비 -1.25%`; never omit the sign meaning
  or percent unit.
- Full-chart short-sale and lending observations come from the same validated
  `/api/anomaly/summary` snapshot already used by `/anomaly`. Render executed
  short-sale quantity, value, current value ratio, average price, prior-40-day
  value comparison, and current lending balance with explicit units. Missing
  observations remain unavailable rather than zero. Executed flow and lending
  balance are not remaining net short positions, and this display does not
  change KSTOCK scoring or execution authority.
- Methodology/help: plain-language explanation of scores and fields.

### Scanner filter vocabulary and input contract

- Scanner labels describe the observed calculation, not a confirmed breakout or
  future return. Keep the public names `최근 20일 고점 근처`, `단기 흐름 회복
  후보`, `눌림목 후보`, `20·60일선 상승 흐름`, `방향성 혼조`, `이평선에서
  멀어짐`, `최근 거래량 증가`, `최근 가격 변동폭 큼`, and `40일 박스 상단
  근처` unless the underlying calculation changes.
- Keep numeric entry available. The selected field owns its default comparison,
  starting value, step, and visible unit: scores use `점`, distances/correlation/
  adjustment/rebound/ATR use `%`, volume ratio uses `배`, and the 120-session
  moving average uses `원`.
- Correlation remains a `0..1` data and URL value but is entered and displayed as
  a percentage. For example, user input `60%` is stored in the route as `0.6` and
  shown in an applied condition as `60% 이상`.
- `ma120` is the 120-session average closing price itself. Label it `120일
  평균가격`; do not present it as distance from the moving average or as an
  above/below signal without changing the data contract.
- Render comparison operators as `이상`, `초과`, `이하`, and `미만` while
  preserving the existing symbolic URL contract. Multiple applied numeric rules
  are combined with AND semantics.
- Hover/focus help on desktop explains meaning, calculation, starting value, and
  interpretation limits in one or two sentences. It must not intercept the
  field control on coarse-pointer/touch layouts.

Canonical route rules:

- `/` is the scanner canonical; `/scanner` permanently redirects to `/`.
- `/methodology` is the guide canonical; `/manual` permanently redirects to it.
- `/anomaly` is a valid public route; `/news` returns a real 404 while it is
  incomplete.
- Arbitrary paths and unknown stock codes do not receive generated route shells.

## Shared UI Boundary

`ui-shared/` contains read-only components and public API factories used by
both `public-web` and the public-safe local `KIWOMWEB`
scanner/anomaly/simulation/long-term screens. Shared components must not import
operator API clients, account types, autotrade controls, broker state, Gateway
controls, or AI Lab clients.

Keep app responsibility separate:

- `public-web`: scanner, RS, simulation, long-term, anomaly, methodology, stock detail.
- `KIWOMWEB`: scanner, anomaly, simulation, long-term, stock detail, local-only autotrade.
- `ui-shared`: reusable read-only UI/read-model/API factory code only.

Shared scanner/recommendation display, short-term simulation replay,
long-term industry exploration, and the public-safe stock chart should live in
`ui-shared`. App pages should pass policy through props, such as local stock
detail showing 120 days while public stock detail may offer 240 days.

The current long-term shared UI truth is:

- `ui-shared/components/LongTermIndustryExplorer.tsx`
- `ui-shared/components/LongTermStockWorkspace.tsx`

Supporting long-term endpoints such as taxonomy, theme-map, evidence, reviews,
and universe-audit still exist, but they are not the default route story for
the public long-term product.

## Data Rules

- Prefer precomputed rows and snapshots for common-core market work.
- `parameter-defaults.json` is the effective runtime-profile contract shared by
  the public scanner, initial simulation controls, and the private 08:20
  trading consumer. Public scan totals and the daily simulation summary use
  this profile; a browser user may change only their local comparison inputs.
- `candidate-weight-policy.json` is separate research evidence. The default
  26-combination three-month grid is prepared by
  `public-research-scheduler`, normally once per week, and retained for at most
  192 hours. Its evidence date, base ID, and membership may differ from the
  current daily bundle. It is research-only and has no live authority. Each
  combination records its index, weights, and elapsed seconds; the artifact and
  site harness also retain total, average, minimum, maximum, and projected grid
  duration.
- Research preparation requests one simulation combination at a time and writes
  `tmp/public_shortterm_weight_grid_3m.progress.json` after every completed
  combination. A timeout or process restart resumes only the remaining rows
  when the session date, scanner timestamp, and universe fingerprint still
  match. A changed identity invalidates the checkpoint and starts a new grid.
- Daily collection/export/deploy must load the sealed research artifact
  read-only. It must never call the weight-grid endpoint, require the research
  base ID to equal the daily replay base ID, or apply research-candidate weights
  to scanner totals or simulation defaults. A manual research refresh uses
  `python -m scripts.run_public_research_scheduler --prepare-now` outside the
  deploy transaction.
- Public web may filter, sort, and render already-prepared data in the browser.
- Backend owns collection, scan calculation, score generation, long-term
  research projection, cache generation, and public read-only API responses.
- `domains/universe/tradable_core.py` owns
  `public_scan_common_equity_v1`, the shared active calculation universe.
  Its current membership and count are derived from the active snapshot; the
  production size range is only a fail-closed data-quality bound, not a target.
  Short-term scan/recommendation, RS, simulation, short-sale/lending, trading
  candidates, and long-term research all start from the same active code set
  within one run. Filtering may produce fewer eligible candidates, but it must
  not change the calculation universe. Scanner, long-term, anomaly, detail,
  chart, and simulation membership drift is a static-readiness failure. The
  retired 2,000-code list is restoration-only under `data/reference/` and must
  never be loaded by runtime, public export, or test fixtures.
- Read-only collection defaults to the provider returned by
  `domains/market_data/provider_factory.py`, which defaults to Kiwoom REST.
  `domains/market_data/kiwoom_rest_client.py` allows only the stock-list,
  daily-bar, daily trade-detail, lending, and short-sale TR/path pairs used by
  this pipeline. It does not expose account or order methods. Credentials can
  be sent only to
  the official `api.kiwoom.com` or `mockapi.kiwoom.com` HTTPS origins;
  transient OAuth/data network failures use bounded retries.
- Maintain the exact current common-core daily-cache universe with
  `scripts/refresh_public_longterm_daily_via_rest.py`. Each usable history must
  contain at least 20 current rows; incomplete source histories remain explicit
  failures or insufficient-history cases instead of synthetic data.
- After the common-core cache refresh, collect short-sale/lending inputs and
  then project the exact same public scanner set
  with `scripts/refresh_public_scan_via_rest.py`. It validates code/cache counts
  and requires a 1.0 scan success ratio in the unattended Linux path. It
  atomically replaces `cache/latest_scan.json` only after the contract passes.
- Rebuild `cache/longterm_research.json` with
  `scripts/refresh_public_longterm_research.py`. It consumes local market-data
  caches under forced research-only mode and rejects execution-eligible output.
  A clean server seeds the engine from the common-core rows, while
  `data/tradable_core_reference_kr.json` supplies metadata for exactly those codes. The
  ignored `cache/universe_today.json` is not a deployment prerequisite. It does
  not invent return values for insufficient histories.
- Build `cache/public_anomaly_summary.json` with
  `scripts/refresh_public_anomaly_via_rest.py`. The public contract accepts only
  `source=kiwoom_rest`, `freshness_status=fresh`, and a source list that matches
  its calculation version. New v3 snapshots use `ka90012`, `ka20068`,
  `ka10014`, and `ka10015`; v1/v2 readers retain their three-source
  compatibility path and legacy scoring meaning. Production requires exact
  common-core membership, at least 90% accepted short-sale coverage, and source
  rows within the bounded as-of window. A fresh valid snapshot supplies one shared
  warning/scoring overlay: recommendation and long-term scores may lose at most
  10 points; it is not a direct BUY block. Stale, malformed, or legacy
  2,000-row summaries are neutral and cannot affect scoring. Limited smoke runs
  must use an explicit non-production output path.
- The anomaly calculation contract is deliberately narrow:
  - `ka90012` resolves the latest complete KOSPI/KOSDAQ lending snapshot and
    selects up to 200 symbols by lending balance as the detail-query candidate
    set.
  - `ka20068` supplies each candidate's daily lending trend. `loan_change_5d_pct`
    compares the latest row with the sixth most recent row, and
    `loan_repayment_qty` uses the latest repayment quantity.
  - `ka10014` supplies each universe symbol's daily short-sale trade quantity,
    trade value, trade ratio, and average price. `short_trade_qty_5d` and
    `short_trade_qty_20d` are strict sums of five and twenty complete rows. The
    matching ratio fields are averages of exactly five and twenty observed
    trading days; partial windows remain unavailable.
  - `ka10015` supplies same-symbol total trade value as the denominator for the
    current `short_trade_value_ratio`. `short_trade_value_40d_multiple` divides
    the current `ka10014` short trade value by the mean of the prior 40 observed
    days, excluding the current day. This is a KSTOCK internal comparison, not
    an official KRX 40-day ratio or overheat designation.
  - `ka10014` trade value is converted from thousand KRW to KRW, while
    `ka10015` total trade value is converted from million KRW to KRW before the
    ratio is calculated. `short_avg_price_krw` is the `ka10014` average-price
    observation, not the average cost of an outstanding short position.
  - For general market context, `volume_ratio` is the latest total trading
    volume divided by the mean of the previous five rows, and
    `price_change_5d_pct` compares the latest close with the sixth most recent
    close.
  - The public anomaly workspace is one searchable, sortable full-common-
    universe table. `risk_pressure` contains one row per common-universe code;
    missing short-sale observations remain null and sort after observed values
    instead of being converted to zero.
  - `loan_pressure` and `short_pressure` remain top-20 compatibility
    projections. The table uses the full risk projection first and merges the
    compatibility rows only for legacy v1 fallback.
  - Current lending balance comes from the `ka90012` market snapshot when
    available across the common universe. Five-day lending change remains
    limited to the `ka20068` detail-query set of up to 200 lending-balance
    leaders, and the UI marks the remaining component as uncollected.
    These fields are descriptive observations, not forecasts or trade signals.
  - Lending balance can support uses other than short selling. Neither executed
    short flow nor lending balance is a remaining net short position. Reported
    net short balance and KRX short-sale-overheat designation are uncollected
    and excluded from scoring and controls.
  - The current scoring contract is `short-value-loan-composite-risk-v3`.
    Quantity-ratio flow first combines current, exact 5-day, and exact 20-day
    ratios at 50/30/20. Short evidence then combines that flow at 70, current
    short-value ratio at 15, and the prior-40-day value multiple at 15. The
    final mix is short evidence 85 and observed five-day lending-balance change
    15. Lending is multiplied by observed short-evidence confirmation.
  - Every stage uses its fixed 100-point denominator. A missing window, value
    ratio, value spike, or lending observation contributes no points and its
    weight is not reassigned to observed evidence. Missing evidence remains
    unknown/neutral rather than proof of low risk. The final deduction is
    `risk_score / 100 * max_penalty`, capped at 10 points.
  - Public research screens may vary the three period weights, three short-
    evidence weights, short/loan mix, conversion-range scale, and
    `max_penalty: 0..10` in the browser. The deployed profile supplies reset
    values, but these settings are browser-local and research-only: they never
    write the runtime profile, change broker/execution settings, or grant BUY or
    SELL authority.
  - v1/v2 anomaly artifacts remain readable for backward compatibility. They
    keep legacy short-ratio/lending scoring and never infer missing v3 trade-
    value evidence. New collection and publication use v3.
  - A static-only Pages build publishes schema-v6 full-universe replay data.
    Public replay readers accept schema v5/v6 for compatibility and fail closed
    on unknown future schema versions.
    The browser Web Worker recalculates the replay when RS, score, anomaly,
    date-range, or TOP-N controls change; it must not call a same-origin
    simulation API. The replay descriptor, byte length, and SHA-256 are sealed
    in `manifest.json`, and Python/Worker parity is a release contract.
  - Older checked-in v1/v2 artifacts are compatibility or historical evidence,
    not proof of current v3 publication. A fresh full-universe export must pass
    the v3 source, field, membership, and freshness contract before being
    described as current.
- The older `refresh_public_scan_via_gateway.py` and
  `refresh_public_longterm_daily_via_gateway.py` scripts remain explicit
  legacy rollback paths. Provider construction narrows both the Gateway and
  in-process OpenAPI clients to an explicit market-data-only adapter, so the
  scanner cannot call account, submit, or cancel methods through this boundary.
  They are not the scheduled default.
- Public stock detail does not render the news/disclosure evidence panel. The
  shared workspace defaults event evidence off, while the local operator page
  opts in explicitly. The underlying read-model contract remains intact for
  operator use, and static validation rejects generic placeholder copy.
- `scripts/ensure_public_api_server.ps1` and
  `scripts/run_public_api_server.ps1` force `KIWOM_RESEARCH_ONLY_API=1`. The
  public API therefore cannot use the direct broker fallback or operator web
  shell services.
- If a Pages build includes static data, it is a fallback snapshot, not a live
  trading runtime.
- Static export is atomic. It completes in a staging directory and replaces the
  current fallback only after the core indexes parse and the accepted stock
  detail/chart coverage remains at or above the configured floor, normally
  90%.
- The scanner remains the source calculation universe. An isolated malformed
  stock detail or chart is quarantined with its code and reason; the coherent
  accepted detail/chart subset is published without rebuilding successful
  artifacts. The accepted manifest, descriptors, detail files, chart files,
  and generated route shells must agree with each other.
- Cross-surface membership and fingerprint equality remain a calculation-time
  rule for the source scan, anomaly, simulation, research, and private runtime
  inputs. They are not an exact-count publication rule for optional stock
  detail routes. A partial public detail release grants no broker, order, or
  runtime-profile authority.
- Scanner data older than 72 hours and long-term data older than seven days
  still block a build or deploy. A partial detail manifest is allowed when it
  is internally coherent and above the coverage floor; an unreadable core
  manifest, zero accepted stocks, below-floor coverage, or seal/hash mismatch
  blocks publication.
- Anomaly collection older than 96 hours, a market as-of date older than ten
  days, a non-REST source, or the committed unavailable marker blocks static
  promotion. Isolated missing rows stay explicit and may publish only when the
  accepted coverage remains above the configured floor; they are never
  relabeled as observed zero values.
- The production Pages branch is `main`; other branches are preview-only.
- Scheduled deploys may mark only generated `public-web/public/data/**` files
  dirty. `-CommitDirty` rejects source changes, renames, and every other path.
- Use `scripts/export_public_pages_static_snapshots.ps1` to refresh the Pages
  fallback JSON from the read-only public API. The script exports scanner,
  long-term, evidence/theme-map, and the complete current active-membership
  detail/chart set into `public-web/public/data/`; no stock count is fixed.
- Use `scripts/build_public_pages_bundle.ps1 -RefreshStaticSnapshots` or
  `scripts/deploy_public_pages_bundle.ps1 -RefreshStaticSnapshots` when the
  Pages bundle should include freshly exported fallback data in the same
  build/deploy action.
- Use `scripts/register_daily_public_pages_deploy_task.ps1` to register the
  legacy build/deploy-only task when collection is managed elsewhere.

### Market-data lifecycle policy (canonical)

This section is the single behavior contract for Docker/Windows daily caches.
Shorter runtime documents link here instead of restating it.

- The normal mode is `append`, not a full refresh. A cache is reused only when
  its complete OHLCV schema, ordered unique dates, positive OHLC bounds,
  non-negative volume, minimum row count, and exact latest completed KRX
  session date are valid. Missing or stale symbols alone receive a REST
  append/repair. `--force-full-refresh` is the explicit bootstrap/recovery
  escape hatch.
- KST session ownership is fixed: from 15:30 until 23:59, the just-closed
  session is the requested target; from midnight until the next close, the
  previous completed KRX session is requested. Weekend handling is built in.
  `KIWOM_KRX_MARKET_CLOSED_DATES` remains an operator override, but an implicit
  run also probes up to three liquid anchor symbols when no current cache can
  confirm the requested date. It moves to a prior session only when at least
  two provider results agree and the clock is at least 16:20 KST, so an omitted
  temporary holiday does not trigger a full common-core set of futile requests,
  close-settlement delay is not mistaken for a holiday, and one provider error
  cannot invent a closure.
- `cache/`, `tmp/`, and `public-web/public/data/` are shared host bind mounts
  for all Docker services. They are runtime state, not image layers: recreating
  containers or running `docker compose down` must retain them. Do not delete
  those paths as routine Docker cleanup. A missing persistent cache is a
  bootstrap case and may legitimately require the one-time full collection.
- Unreadable pickle files, invalid/missing columns, duplicate or unordered
  dates, malformed OHLCV, and impossible OHLC bounds are moved to
  `cache/daily/quarantine/` before a targeted repair. They are retained for
  diagnosis and are never served to the scanner. A core provider/index failure
  keeps the last known-good deployment. An isolated symbol failure is reported
  and quarantined; the accepted subset may publish above the coverage floor
  instead of forcing every successful artifact to be rebuilt.
- Quarantine evidence is retained for 30 days by default and bounded to 500
  files or 512 MiB, newest first. Pruning is reported in the daily refresh
  status. These limits are explicit CLI settings and never apply to healthy
  `cache/daily/*.pkl` files.
- Successful scan promotion removes its temporary snapshot and recovery-backup
  files. A leftover `cache/.latest_scan.json.*.bak.tmp` is diagnostic residue,
  not a reusable cache or publication input. Residue is retained for seven
  days and capped at 20 files; unrelated backup files are never matched.
- Keep statuses distinct: `reused`, `append_required`, `quarantined_corrupt`,
  `insufficient_history`, `excluded_policy`, `provider_failed`, and
  `blocked_no_publish`. A configured policy exclusion is durable; a missing or
  quarantined cache is a runtime exclusion from the public scan; weak
  liquidity/actionability is a neutral/no-trade downgrade, not a deletion.
- A provider-confirmed `insufficient_history` code is excluded from the current
  scanner and entry-candidate snapshot even if an older chart cache exists.
  This runtime exclusion applies equally to `012510`, `057050`, or any future
  code. `config/symbol_exclusions.json` remains a separate durable/manual block;
  a transient provider result is not automatically promoted into that file.
- Anomaly failures are scoped to anomaly ranking, not the whole stock universe.
  The public payload exposes aggregate coverage only. The private
  `tmp/public_anomaly_collection.last.json` records each excluded code, API ID,
  sanitized reason, observed retry count, and aggregate retry metrics. Coverage
  below the production threshold still blocks publication.
- The daily refresh script may recalculate a same-day scan from its own reused
  market-data cache during Stage 1 collection. In contrast, the Linux pipeline
  flag `--reuse-current-cache` is a strict deploy-only contract: it runs no
  Kiwoom/KRX collection, fixed-IP probe, scanner, long-term refresh, simulation
  API, or stock-detail API export. It validates the already exported static
  data, builds it, validates `dist`, and optionally uploads that exact bundle.
  Stage 1 seals every file below `public-web/public/data` in
  `cache/public_static_release_receipt.json`, including SHA-256, byte length,
  scanner membership, anomaly snapshot, and manifest parity. Cache-only release
  verifies that receipt against both source data and built `dist/data`; one
  added, removed, or changed file blocks upload. The whole `dist` bundle tree
  is also hashed after validation and rechecked immediately before the pinned
  Wrangler upload. Reusing data never bypasses freshness, membership, receipt,
  or quality gates and never falls back to a collection path.
- Do not prune healthy daily rows merely from file mtime. Retention applies
  only to quarantined forensic copies and known temporary scan residue.

Run the deterministic policy harness without REST, Docker, or broker access:

```bash
python3 scripts/verify_market_data_lifecycle.py --project-root /app
```

## Unattended Windows Morning Pipeline

Use `scripts/run_rest_morning_pipeline.py` as the fail-closed orchestration
entrypoint and `scripts/register_rest_morning_task.ps1` to register its weekday
Windows Task Scheduler trigger. The intended sequence is:

1. `rest_daily_core`: refresh the policy-filtered canonical reference histories
   through Kiwoom REST.
2. `rest_scan_core`: validate the scanner and atomically seal that run's active
   membership after bounded insufficient-history exclusions.
3. `rest_anomaly_core` then `longterm_research`: consume that exact active file;
   RS, recommendation, simulation, export, and quality gates use the same count
   and fingerprint.
4. `public_api_ready`, `public_bundle`, then `public_deploy`: ensure the
   read-only public API, export validated static snapshots, build the public
   bundle, and deploy Cloudflare Pages.

The server must have a stable outbound IPv4 registered for the Kiwoom REST App
Key. `KIWOOM_REST_EXPECTED_OUTBOUND_IP` is checked before collection; mismatch
or missing registration stops the run. Kiwoom error `8050` is a
designated-device/IP authentication failure, not a port number.

Copy `kiwoom.rest.env.example` and `public_pipeline.env.example` to ignored,
machine-local env files. Protect them with Windows ACLs and make Python, Node,
Wrangler, and PowerShell available to the scheduled-task runtime account.
Install the server Python environment from `requirements-server.txt`. The
PowerShell chain below remains Windows-specific; the approved Linux equivalent
is the Docker path described in the next section.

Task registration fails unless the server timezone is `Korea Standard Time`,
Node/npm/npx/Git/PowerShell are on the machine-wide PATH, and both env files
deny broad access while granting `NT AUTHORITY\SYSTEM` access. Missed triggers
are not replayed later in the trading day. The loopback public API starts with
the pipeline Python, clears broker/deploy secrets from its child environment,
and refuses to terminate a non-workspace process that already owns its port.

The pipeline rejects `KIWOOM_REST_LIVE_ORDERS=1` and
`KIWOOM_GATEWAY_ENABLE_LIVE_ORDERS=1`, forces research-only public API mode,
uses a single-run lock, and stops before publication when any required stage
fails. The public pipeline never reads or writes live account/order state. The
optional private `trading-api` lane owns that state and still requires
separate explicit live confirmation plus the REST execution mode's account,
hard-cap, idempotency, freshness, and reconciliation gates. The default Linux
mode is the existing engine's multi-symbol `general` composition; the isolated
pilot remains a rollback option.

## Linux Docker Runtime

The Linux public path remains limited to the read-only REST collector, the
research-only public API, static JSON export, and the Pages build. The optional
private Linux execution path is a separate `trading-api` service using the
dedicated REST execution adapter; it has no published host port and is not
reachable from the public API. `Dockerfile` contains no PyQt/COM/Windows
broker gateway dependencies. `compose.yaml` runs
`scripts/run_linux_autotrade_scheduler.py` for the morning and post-close KST
windows. The scheduler starts private autotrade only after a same-day fresh
pipeline and explicit live confirmation. When autotrade is explicitly enabled,
the post-close event also requests a private account/holdings/open-orders/order-
history refresh; the response payload is not copied into public status or
Cloudflare data.

The image still contains the backend, collection scripts, research code, and
`public-web` React source because the server is the build factory. Cloudflare
receives only the generated `public-web/dist` directory, which contains the
static UI and the validated public JSON. The public API container has no REST
App Key/Secret, execution credentials, or Cloudflare token. The collector gets
only the read-only REST/pipeline env files; `trading-api` gets only the
dedicated execution env; the build stage receives no broker secret; and the
Cloudflare token is passed only to the final Pages deploy command. Account,
order, position, journal, and arm SQLite files stay in the private host
`cache/` mount and are never exported.

The current production delivery is Cloudflare Pages with a sealed R2 shard
descriptor as the primary replay lane and the prior sealed Pages gzip as the
complete fallback. Production deployment
`e24fc90c-b79c-4cf5-bdb6-bf7815863d9c` activated release
`60dc72a2e8db9d747dc4a8831ce42c4cd3e459b70b323378dfc9f2bb52c088c6`
on 2026-08-10. The deployed browser loaded all ten R2 shards and made no Pages
replay or public simulation API request.
`scripts/public_r2_release.py` prepares deterministic code-boundary shards with
gzip `mtime=0`, compressed/uncompressed hashes, immutable release paths, and a
canonical receipt. The separate one-shot `scripts/upload_public_r2_release.py`
publisher enforces `If-None-Match: *`, verifies every object through HEAD and
bounded GET, and uploads the receipt last; it has no delete, copy, overwrite,
or Pages-pointer operation. The first sealed 946-symbol release was verified
through `data.kstockclock.com`, and the browser Worker can consume its shards
sequentially with the Pages gzip as full fallback. R2 activation keeps the
Pages manifest as the only release pointer and keeps R2 credentials out of the
build, broker, Pages, and trading stages. The morning pipeline does not yet
publish R2 automatically.

Run the deployable path on an AWS Linux host with:

```bash
bash scripts/prepare_linux_server.sh
# Fill the public files. Keep execution disabled until the REST general path is verified.
python3 scripts/verify_docker_stack.py --project-root /app
bash deployment/install_kstock_service.sh
```

The smoke command must pass `compose config`, image build, and the public API
health check before the scheduler is left running. Add `--run-pipeline` only
after the REST App Key/Secret and registered fixed outbound IPv4 are present.
`scripts/verify_public_data_quality.py` is the production gate: stale data,
synthetic chart values, malformed text, incomplete inventories, mismatched
detail/chart rows, non-reconciled anomaly/simulation data, and actionable
no-trade rows fail publication. `scripts/run_linux_morning_pipeline.py` never
enables live orders and can be run with `--skip-deploy` for a collection-only
rehearsal. It also checks the post-build `dist/data` copy, so a successful
source export cannot be deployed if the screen and JSON are not bundled
together. `KIWOM_PIPELINE_SKIP_DEPLOY=1` is a safe collection/build-only mode;
the default scheduled mode requires `CLOUDFLARE_API_TOKEN` and keeps the
production branch on `main`. `scripts/check_linux_pipeline_health.py` marks
the scheduler unhealthy after a failed or stale run while leaving the last
successful Cloudflare deployment untouched. The Linux REST execution path now
has a multi-symbol `general` composition for the existing engine and keeps the
single-symbol/one-share pilot as rollback. Neither path is evidence of a real
account go-live until the AWS/Docker/real-account smoke is completed.

## Indicator Provenance Contract

- Public ATR is shown only when `atr_definition` equals
  `wilder_true_range_14_v1`. It is Wilder True Range ATR14 divided by the latest
  completed daily close. Unversioned snapshots are hidden, not relabeled.
- Public foreign average lines are shown only when `foreign_avg_method` equals
  `gross_foreign_buy_vwap_v1`. The value is period gross foreign buy amount
  divided by gross foreign buy quantity and must be described as a period buy
  VWAP, never as the cost basis of current foreign holdings.
- Static fallback sanitizes older scan, chart, and long-term JSON that lacks
  those method identifiers. Missing or legacy values remain unavailable until
  the next verified export.
- Public lead/lag wording describes the point-in-time `industry_lead_lag_v1`
  evidence: industry-adjusted 20/60-session returns, lagged correlation,
  cumulative abnormal return (CAR), relative volume, and relationship state.
  The visible scanner component is named `선후행주 점수`; stored `rs_score`
  remains a compatibility field and is not shown as the public model. The
  short-sale/lending score remains a separate observation risk score and is
  never blended with lead/lag. Simulation and methodology routes stay
  addressable for validation/legacy links but are removed from normal
  navigation and marked `noindex`.

## Lead/lag-centered read surfaces

- The scanner replaces the visible legacy RS filter, sort, and column with the
  browser-calculated lead/lag component while retaining `mainWeights.rs` as a
  storage alias. `kiwom.rsLeadLagSettings.v1` is the only user-facing source
  for lead/lag detail weights and role-bonus caps; it changes display ranking
  only, never saved recommendation values or execution candidates.
- Stock detail shows the official `rs_industry_key`/industry label, stock
  industry-relative flow, aggregate industry flow (20/60-session return and
  positive breadth), selected lead/follower role, chart state, and the
  unchanged anomaly risk observations in one chart-first view.
- Up to eight recent official OpenDART disclosures are shown in the same
  detail page. Only `https://dart.fss.or.kr` links are accepted; disclosures
  are factual context and not recommendation or order signals. Disclosure
  dates remain chart markers.
- `/simulation` and `/methodology` source, API, replay, and direct routes are
  retained for internal verification and rollback, but normal header/sidebar,
  mobile, footer, quick-link, sitemap, and ad eligibility surfaces do not link
  to them.

## Validation Entry

The combined existing and Linux-specific acceptance list is maintained in
`docs/process/modules/public-web-service/VALIDATION-CHECKLIST.md`.

Run the site-specific workbench validator before treating the public site as
launchable:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .workbench\sites\kiwom-public-web\validators\validate_public_web_service.ps1
```

This complements the broader repo tests. It checks the public site boundary,
required files, public routes, Pages config, and forbidden operator API wiring.
