# KIWOM Public Web

Static public website for the read-only scanner, stock detail, and long-term
research surface.

## Four-factor release (2026-09-09, pending deployment)

Candidate settings use lead/lag, chart type, trend/location and trading quality.
They remain browser-only. The relationship table separates stock, industry, leader,
lag, current phase and relationship score; all columns sort with URL persistence.
Short/loan volume periods, amount, value share,40-session comparison and loan change
are separate sortable columns. Desktop stock/score columns stay pinned within the
table scroller; mobile keeps a sort selector and per-metric rows.

`/simulation` is removed and must return a real404. No browser Worker, simulation
API, replay loader or public simulation manifest is delivered. Python research
generation remains internal. The public R2 simulation publishers are retired;
existing objects are disconnected now and retained until rollback references expire.

## What this is

- frontend only
- safe for public hosting
- no account, order, gateway, or autotrade controls
- expects a separate hosted public API

## Current stock-detail UX contract

- `/stocks/:code` opens the full daily chart directly; there is no intermediate
  public detail page and no `?view=chart` requirement.
- Returning from the chart restores the originating stock-search location when
  available.
- Desktop chart controls stay in one compact row. Do not restore a standalone
  candle-only toggle or chart-wide reset control.
- Keep drawing undo/clear as drawing tools, not as chart-mode controls.
- Desktop stock details use the approved Adsterra 300x250 placement `31644189`
  below the information rail. Mobile/tablet retains the approved Kakao AdFit
  320x50 unit below the chart. Do not reuse the retired Adcash zone or deleted
  AdFit rectangle, and do not request a hidden 160x600 unit behind the chart.
- Do not restore repeated browser-setting, order, score/recommendation,
  return-methodology, raw ISO timestamp, or daily-session helper sentences.
- These display rules do not change the objective short-sale v3 calculation or
  grant broker, order, autotrade, or execution authority.

## Canonical pre-deploy site harness

In this workspace, the user term `사이트` means the current undeployed KSTOCK
public site. Use the harness instead of choosing an arbitrary dev or preview
port:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_kstock_site_harness.ps1
```

It runs one release build, serves the sealed bundle on `4275`, opens
`/anomaly`, records its source/commit/dirty state in
tmp/kstock_site_harness.json`, and does not deploy.

Use `-BrowserProfile ui-fast|full|none` to choose the browser gate and
`-NoOpenBrowser` when the preview should start without opening a window.

## Local build

```bash
npm run build
```

Build output:

```text
dist/
```

## Cloudflare Pages

Recommended settings:

- Framework preset: `Vite`
- Build command: `npm run build`
- Build output directory: `dist`
- `wrangler.toml` is already included for the static Pages output directory

`npm run build` is the release alias: one fast type/Vite build followed by one
route-shell and AdSense pass. The PowerShell build wrapper runs the public-data
quality gate once before this command and seals the resulting `dist`.

Environment variable for live API mode:

```text
VITE_API_BASE=https://your-public-api.example.com
```

If `VITE_API_BASE` is empty in a production Pages bundle, the app reads the
static JSON files in `public/data/` first. That mode is launch-safe after the
exporter has written parseable core indexes and a coherent accepted
non-zero detail/chart set. A positive coverage floor applies only when a
special release explicitly requests one.

Notes:

- `public/_redirects` contains permanent aliases only; build-generated route
  shells and `public/404.html` provide valid-page and real-404 behavior
- cache headers are included through `public/_headers`
- the public API must stay read-only and separate from operator endpoints
- on the backend machine, set `KIWOM_PUBLIC_API_ALLOWED_ORIGINS` to your
  public domain such as `https://kstockclock.com`

### Linux/Docker backend

For an AWS Linux server, build and smoke-test the read-only API and scheduler
with `Dockerfile`, `compose.yaml`, and `scripts/verify_docker_stack.py`:

```bash
python3 scripts/verify_docker_stack.py --project-root /app/Stock_Trading
docker compose up -d
```

Keep `kiwoom.rest.env` and `public_pipeline.env` on the host as ignored files.
The API container is research-only and has no public host port; Cloudflare
Pages serves the generated static bundle. The public release wrapper performs
the quality pass once before building; do not rerun the same full validator
during upload.

## Backend machine

The repo now includes:

- `public_api.env.example`
- `public_pages.deploy.env.example`
- `scripts/export_public_pages_static_snapshots.ps1`
- `scripts/ensure_cloudflared.ps1`
- `scripts/run_public_api_server.ps1`
- `scripts/test_public_api_cors.ps1`
- `scripts/preview_public_pages_bundle.ps1`
- `scripts/check_public_pages_preflight.ps1`
- `scripts/ensure_public_pages_project.ps1`
- `scripts/deploy_public_pages_from_env.ps1`
- `scripts/start_public_api_quick_tunnel.ps1`
- `scripts/deploy_public_pages_quick_tunnel.ps1`
- `scripts/start_public_pages_login.ps1`

Example foreground run on the backend machine:

```powershell
Copy-Item public_api.env.example public_api.env
powershell -ExecutionPolicy Bypass -File scripts/run_public_api_server.ps1 `
  -EnvFile public_api.env
```

Example CORS verification after startup:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/test_public_api_cors.ps1 `
  -ApiBase http://127.0.0.1:8100 `
  -Origin https://kstockclock.com
```

Static Pages fallback export:

```powershell
.venv\Scripts\python.exe scripts\refresh_public_scan_via_gateway.py `
  --gateway-url http://127.0.0.1:18765

.venv\Scripts\python.exe scripts\refresh_public_longterm_daily_via_gateway.py `
  --gateway-url http://127.0.0.1:18765 `
  --max-insufficient-history 10

.venv\Scripts\python.exe scripts\refresh_public_longterm_research.py

powershell -ExecutionPolicy Bypass -File scripts/export_public_pages_static_snapshots.ps1 `
  -ApiBase http://127.0.0.1:8100 `
  -DeploymentMode production `
  -ChartPeriod 120
```

The refresh command uses the running external Gateway for market data only.
It derives the current common-core count and membership from the checked-in scan
contract and requires matching daily caches before it atomically replaces
`cache/latest_scan.json`; account and order methods are not part of this
adapter. The long-term refresh follows the same boundary: its
Gateway facade exposes only status and daily-bar reads, then the research board
is rebuilt from local caches with execution eligibility disabled. Source
histories that are too short remain missing rather than receiving generated
values. Public API launch scripts also force research-only mode.

That writes the read-only scanner, long-term research, and healthy stock
detail/chart JSON pairs into a staging directory. Isolated invalid pairs are
quarantined with a reason; the accepted subset replaces
`public-web/public/data/` when it is coherent and contains at least one accepted
stock. A special release may explicitly request a higher coverage floor.

The exporter still fails on an unreadable core index, zero accepted stocks,
an explicitly requested floor violation, stale core data, private-field leakage,
or integrity failure. A changed count, compatible version label, or one rejected detail is
reported rather than forcing every successful artifact to be rebuilt.
`StockDetailLimit`, `ExpectedStockCount`, and `MinScanRows` may be supplied for
an explicit rehearsal, but their production defaults are resolved from the
active scanner snapshot rather than a checked-in numeric target.

End-to-end local rehearsal:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify_public_stack_deploy_path.ps1 `
  -PagesOrigin https://kstockclock.com
```

That spins up a temporary public API on an alternate port, checks CORS and
core public endpoints, builds the Pages bundle against that API base, then
serves the built bundle and verifies the explicit public routes respond from
the built static server.
If `8111` is already occupied, the script automatically walks upward to the
next free local port.

## One-command production build

From the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build_public_pages_bundle.ps1 `
  -PublicApiBase https://your-public-api.example.com
```

That writes the Pages-ready static output to:

```text
public-web/dist/
```

To refresh the static fallback data during the same build:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build_public_pages_bundle.ps1 `
  -PublicApiBase http://127.0.0.1:8100 `
  -DeploymentMode production `
  -StaticOnly `
  -RefreshStaticSnapshots `
  -ChartPeriod 120
```

Use `-StaticOnly` when `-PublicApiBase` points at a local machine or temporary
tunnel that should not be embedded into the public Pages bundle. In that mode
`PublicApiBase` is only the snapshot export source; the deployed app reads
`public/data/*.json` first.

## Sealed deploy wrapper

From the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build_public_pages_bundle.ps1 `
  -PublicApiBase http://127.0.0.1:8100 `
  -DeploymentMode production `
  -StaticOnly

powershell -ExecutionPolicy Bypass -File scripts/deploy_public_pages_bundle.ps1 `
  -PublicApiBase http://127.0.0.1:8100 `
  -ProjectName kiwom-public-web `
  -PagesOrigin https://kstockclock.com `
  -StaticOnly `
  -DryRun
```

The scanner row requirement is derived from the current validated membership;
do not set a historical fixed count. First run
`scripts/build_public_pages_bundle.ps1`; it performs the single quality/build
pass and writes `dist/.kstock-release-receipt.json`. The deploy command verifies
that receipt, the Git commit, and the dist SHA-256, then uploads that same dist
without rebuilding. It also runs Cloudflare/public-API preflight unless the
corresponding checks are explicitly skipped. The release build verifies the
AdSense ownership contract for:

- `index.html` meta tag
- absence of the global AdSense script during review
- `public/ads.txt`

Remove
`-DryRun` when Wrangler auth is already configured locally or
`CLOUDFLARE_API_TOKEN` is supplied through `-CloudflareApiToken`.
Deploys refuse stale or unreadable core data, below-floor accepted coverage,
private-field leakage, and seal/hash mismatch. Compatible count/version drift
and explicitly quarantined optional items remain warnings.

Optional Cloudflare preflight on its own:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/check_public_pages_preflight.ps1 `
  -ProjectName kiwom-public-web
```

That verifies Wrangler authentication and confirms the named Pages project is
visible before a real deploy is attempted.

If Wrangler login is not ready yet, open the interactive login flow through:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start_public_pages_login.ps1
```

Root BAT launcher:

```text
start_public_pages_login.bat
```

If the Pages project does not exist yet, create or confirm it through:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/ensure_public_pages_project.ps1 `
  -ProjectName kiwom-public-web `
  -ProductionBranch main `
  -CreateIfMissing
```

The deploy wrapper can also do that automatically when real Wrangler auth is
already available:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/deploy_public_pages_bundle.ps1 `
  -PublicApiBase https://your-public-api.example.com `
  -ProjectName kiwom-public-web `
  -ProductionBranch main `
  -PagesOrigin https://kstockclock.com `
  -CreateProjectIfMissing
```

## Env-driven deploy

From the repository root:

```powershell
Copy-Item public_pages.deploy.env.example public_pages.deploy.env
powershell -ExecutionPolicy Bypass -File scripts/deploy_public_pages_from_env.ps1 `
  -EnvFile public_pages.deploy.env
```

That lets the final deploy path live in a single env file instead of repeating
the same project/API/origin values on every command.

Root BAT launcher:

```text
start_public_pages_deploy.bat
```

## AdSense apply and deploy

From the repository root:

```powershell
Copy-Item public_pages.adsense.env.example public_pages.adsense.env
powershell -ExecutionPolicy Bypass -File scripts/apply_public_pages_adsense_from_env.ps1 `
  -AdSenseEnvFile public_pages.adsense.env `
  -DeployEnvFile public_pages.deploy.env
```

Fill `public_pages.adsense.env` with either:

- `KIWOM_PUBLIC_ADSENSE_CLIENT=ca-pub-...`
- or `KIWOM_PUBLIC_ADSENSE_SCRIPT_FILE=C:\path\from\google\adsense-script.html`

If you use the script-file path, also set
`KIWOM_PUBLIC_ADSENSE_PUBLISHER=pub-...`.

The wrapper will:

- use the Google-issued client id to update the verification meta tag
- remove any global `adsbygoogle.js` script while the site is under review
- write `public-web/public/ads.txt`
- run `npm run verify:adsense:google`
- redeploy through `scripts/deploy_public_pages_from_env.ps1`

If you only want to update files and verify without redeploying yet, add:

```powershell
-SkipDeploy
```

Root BAT launcher:

```text
start_public_pages_adsense_deploy.bat
```

## Quick tunnel review path

If you do not have a stable hosted public API yet and just need an external
review URL from this PC, you can use a Cloudflare Quick Tunnel.

Important limitation:

- this is for testing and review, not stable production hosting
- the tunnel URL changes when the tunnel process restarts
- the PC and the local public API process must stay on

Cloudflare documents Quick Tunnels as a testing/development feature and
recommends a named tunnel for production use.

Start or reuse the local public API plus a Quick Tunnel:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start_public_api_quick_tunnel.ps1 `
  -InstallCloudflared
```

That writes tunnel state to:

```text
tmp/public_api_quick_tunnel.json
```

Then redeploy the Pages site against the current tunnel URL:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/deploy_public_pages_quick_tunnel.ps1 `
  -InstallCloudflared
```

The quick-tunnel deploy wrapper uses Preview mode and targets the branch alias
origin:

```text
https://web-service.kiwom-public-web.pages.dev
```

This branch alias is preview-only and may contain old test data. It is not the
production freshness check. Production verification must use
`https://kstockclock.com` (or `https://kiwom-public-web.pages.dev`) and compare
`/data/scan-snapshot.json` with the sealed AWS release receipt.

Switch that to the production Pages origin after moving the branch to `main` or
after replacing the Quick Tunnel with a stable hosted public API.

## Deploy command

```powershell
powershell -ExecutionPolicy Bypass -File scripts/deploy_public_pages_bundle.ps1 `
  -PublicApiBase http://127.0.0.1:8100 `
  -DeploymentMode preview `
  -StaticOnly
```

Use the wrapper rather than calling Wrangler directly. Production requires a
clean commit that exactly matches `origin/main`; the wrapper verifies the
sealed static bundle before upload.
