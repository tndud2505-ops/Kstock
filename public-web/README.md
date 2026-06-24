# KIWOM Public Web

Static public website for the read-only scanner, stock detail, and long-term
research surface.

## What this is

- frontend only
- safe for public hosting
- no account, order, gateway, or autotrade controls
- expects a separate hosted public API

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

Environment variable for live API mode:

```text
VITE_API_BASE=https://your-public-api.example.com
```

If `VITE_API_BASE` is empty in a production Pages bundle, the app reads the
static JSON files in `public/data/` first. That mode is only launch-safe after
`scripts/export_public_pages_static_snapshots.ps1` has written a full scanner
snapshot.

Notes:

- SPA fallback is already included through `public/_redirects`
- cache headers are included through `public/_headers`
- the public API must stay read-only and separate from operator endpoints
- on the backend machine, set `KIWOM_PUBLIC_API_ALLOWED_ORIGINS` to your
  Pages domain such as `https://kiwom-public-web.pages.dev`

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
  -Origin https://kiwom-public-web.pages.dev
```

Static Pages fallback export:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/export_public_pages_static_snapshots.ps1 `
  -ApiBase http://127.0.0.1:8100 `
  -StockDetailLimit 24 `
  -ChartPeriod 120 `
  -MinScanRows 2000
```

That writes the read-only scanner, long-term research, and representative stock
detail/chart JSON files into `public-web/public/data/`. Cloudflare Pages can
then render useful search and research screens even when the backend machine or
tunnel is unavailable.

The exporter fails when the scanner snapshot has fewer than `-MinScanRows`
rows. This keeps a static Pages deploy from accidentally shipping a tiny review
fixture while the page claims a 2000+ stock universe.

End-to-end local rehearsal:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify_public_stack_deploy_path.ps1 `
  -PagesOrigin https://kiwom-public-web.pages.dev
```

That spins up a temporary public API on an alternate port, checks CORS and
core public endpoints, builds the Pages bundle against that API base, then
previews the built bundle and verifies the SPA routes respond from the built
static server.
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
  -StaticOnly `
  -RefreshStaticSnapshots `
  -StockDetailLimit 24 `
  -ChartPeriod 120 `
  -MinScanRows 2000
```

Use `-StaticOnly` when `-PublicApiBase` points at a local machine or temporary
tunnel that should not be embedded into the public Pages bundle. In that mode
`PublicApiBase` is only the snapshot export source; the deployed app reads
`public/data/*.json` first.

## One-command deploy wrapper

From the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/deploy_public_pages_bundle.ps1 `
  -PublicApiBase http://127.0.0.1:8100 `
  -ProjectName kiwom-public-web `
  -PagesOrigin https://kiwom-public-web.pages.dev `
  -StaticOnly `
  -RefreshStaticSnapshots `
  -MinScanRows 2000 `
  -DryRun
```

That first rebuilds `public-web/dist/`, then prints the exact Wrangler deploy
command. When `-RefreshStaticSnapshots` is present, it refreshes
`public-web/public/data/` from the read-only public API before building. It also
derives the current git branch/commit metadata and runs public API health plus
CORS checks unless `-SkipApiChecks` is used. It now also runs the workbench
validator `.workbench\sites\kiwom-public-web\validators\validate_public_web_service.ps1`
as a hard gate before deploy, including the AdSense ownership contract for:

- `index.html` meta tag
- `index.html` AdSense script
- `public/ads.txt`

Remove
`-DryRun` when Wrangler auth is already configured locally or
`CLOUDFLARE_API_TOKEN` is supplied through `-CloudflareApiToken`.
Deploys refuse static scanner snapshots smaller than `-MinScanRows` unless
`-AllowSmallStaticSnapshots` is explicitly supplied for preview-only testing.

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
  -PagesOrigin https://kiwom-public-web.pages.dev `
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

- apply the Google-issued AdSense snippet to `public-web/index.html`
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

The quick-tunnel deploy wrapper currently targets the branch alias origin:

```text
https://web-service.kiwom-public-web.pages.dev
```

Switch that to the production Pages origin after moving the branch to `main` or
after replacing the Quick Tunnel with a stable hosted public API.

## Example deploy command

```bash
npx wrangler pages deploy dist --project-name kiwom-public-web
```

Use that only after the Cloudflare Pages project already exists and
`VITE_API_BASE` points at the hosted public API. The backend machine should
allow the Pages domain through `KIWOM_PUBLIC_API_ALLOWED_ORIGINS`.
