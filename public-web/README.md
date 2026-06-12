# KIWOM Public Web

Static public website for the read-only scanner, stock detail, and long-term
research surface.

## What this is

- frontend only
- safe for public hosting
- no account, order, broker-session, or private automation controls
- expects a separate hosted public API

## Monetization review readiness

The public site includes non-trading content and trust pages so it can be
reviewed as a real public research product instead of a thin app shell:

- `/scanner`: free preview of recommendation-search rows
- `/longterm`: long-term analyzer preview
- `/stocks/:code`: stock detail and public chart surface
- `/insights`: operator-published research board
- `/insights/:slug`: individual research notes with checklist and related
  public routes
- `/methodology`: score and data-boundary explanation
- `/pricing`: free preview and Pro access positioning
- `/about`, `/contact`, `/privacy`, `/terms`, `/disclaimer`: public trust and
  policy pages

Do not add account login, order buttons, broker-session controls, or private
automation actions to these public routes.

The static bundle also ships:

- `/robots.txt`
- `/sitemap.xml`

Do not add an `ads.txt` file until an actual publisher account/seller line is
available from the monetization provider. A placeholder `ads.txt` can be worse
than no file because it advertises invalid seller data.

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

Required environment variable:

```text
VITE_API_BASE=https://your-public-api.example.com
VITE_STATIC_FALLBACK_ENABLED=1
VITE_API_TIMEOUT_MS=4500
```

Notes:

- SPA fallback is already included through `public/_redirects`
- cache headers are included through `public/_headers`
- the public API must stay read-only and separate from operator endpoints
- on the backend machine, set `KIWOM_PUBLIC_API_ALLOWED_ORIGINS` to your
  Pages domain such as `https://kiwom-public-web.pages.dev`
- the Pages bundle can include static scanner and long-term JSON snapshots in
  `public/data/` so the public site still renders when the live API is down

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

If the current worktree does not have its own `.venv`, the public API launch
path can now reuse a shared worktree install automatically through
`scripts/resolve_workspace_python.ps1`. If auto-discovery is not enough, set
`KIWOM_SHARED_VENV_ROOT` to another repo copy's `.venv` path before launching.
The same applies to read-only public data: `scripts/resolve_workspace_cache.ps1`
can link this worktree to a shared repo `cache/` when the worktree itself does
not carry `latest_scan.json` or long-term cache files. You can override that
path with `KIWOM_SHARED_CACHE_ROOT`.

Example CORS verification after startup:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/test_public_api_cors.ps1 `
  -ApiBase http://127.0.0.1:8100 `
  -Origin https://kiwom-public-web.pages.dev
```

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

## One-command deploy wrapper

From the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/deploy_public_pages_bundle.ps1 `
  -PublicApiBase https://your-public-api.example.com `
  -ProjectName kiwom-public-web `
  -PagesOrigin https://kiwom-public-web.pages.dev `
  -DryRun
```

That first rebuilds `public-web/dist/`, then prints the exact Wrangler deploy
command. It also derives the current git branch/commit metadata and runs
public API health plus CORS checks unless `-SkipApiChecks` is used. Remove
`-DryRun` when Wrangler auth is already configured locally or
`CLOUDFLARE_API_TOKEN` is supplied through `-CloudflareApiToken`.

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

## Static fallback snapshots

For a deployable public site, do not rely only on a live backend. Export static
read-only snapshots before building:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/export_public_pages_static_snapshots.ps1 `
  -ApiBase http://127.0.0.1:8100
```

That writes:

```text
public-web/public/data/scan-snapshot.json
public-web/public/data/longterm-summary.json
public-web/public/data/longterm-taxonomy.json
public-web/public/data/longterm-theme-map.json
public-web/public/data/longterm-evidence.json
```

`scripts/build_public_pages_bundle.ps1` runs this export automatically unless
`-SkipStaticSnapshots` is passed. The frontend first tries `VITE_API_BASE`, then
falls back to these static files for scanner and long-term views.
