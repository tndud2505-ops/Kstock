# Public Web Service Implementation Notes

## Runtime Shape

The public service has three separable layers:

1. `public-web/`: static React application for Cloudflare Pages, with generated
   HTML shells for explicitly valid routes and a real `404.html` fallback.
2. `platform/api/public_api.py`: canonical read-only public API implementation
   (`public_api.py` remains the root compatibility entrypoint).
3. Static snapshot files under `public-web/public/data/`: review fallback data
   for Pages when the backend PC or tunnel is unavailable.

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
- Stock detail: chart snapshot, score breakdown, same-group comparison.
- Methodology/help: plain-language explanation of scores and fields.

Canonical route rules:

- `/` is the scanner canonical; `/scanner` permanently redirects to `/`.
- `/methodology` is the guide canonical; `/manual` permanently redirects to it.
- `/anomaly` and `/news` return a real 404 while those products are incomplete.
- Arbitrary paths and unknown stock codes do not receive generated route shells.

## Shared UI Boundary

`ui-shared/` contains read-only components and public API factories used by
both `public-web` and the public-safe local `KIWOMWEB`
scanner/simulation/long-term screens. Shared components must not import
operator API clients, account types, autotrade controls, broker state, Gateway
controls, or AI Lab clients.

Keep app responsibility separate:

- `public-web`: scanner, RS, simulation, long-term, methodology, stock detail.
- `KIWOMWEB`: scanner, simulation, long-term, stock detail, local-only autotrade.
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

- Prefer precomputed rows and snapshots for expensive 2,000+ stock work.
- Public web may filter, sort, and render already-prepared data in the browser.
- Backend owns collection, scan calculation, score generation, long-term
  research projection, cache generation, and public read-only API responses.
- Refresh missing scanner inputs with
  `scripts/refresh_public_scan_via_gateway.py`. Its Gateway adapter exposes
  market-data methods only, requires the exact 948-code set and matching daily
  caches, then atomically replaces `cache/latest_scan.json`; it does not expose
  account or order methods.
- Refresh missing long-term daily inputs with
  `scripts/refresh_public_longterm_daily_via_gateway.py`. Its adapter is limited
  to Gateway status and daily-bar reads, verifies at least 20 current rows for
  usable histories, and reports source-history exceptions separately from hard
  failures.
- Rebuild `cache/longterm_research.json` with
  `scripts/refresh_public_longterm_research.py`. It consumes local market-data
  caches under forced research-only mode and rejects execution-eligible output;
  it does not invent return values for insufficient histories.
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
  current fallback only after all validation succeeds.
- Scanner rows, exported stock details, exported stock charts, and manifest
  counts must be equal for the full public universe. Each published stock needs
  required identity/score fields and at least 20 valid candles.
- Scanner data older than 72 hours and long-term data older than seven days
  block a build or deploy. A partial or mismatched manifest also blocks it.
- The production Pages branch is `main`; other branches are preview-only.
- Use `scripts/export_public_pages_static_snapshots.ps1` to refresh the Pages
  fallback JSON from the read-only public API. The script exports scanner,
  long-term, evidence/theme-map, and the complete 948-stock detail/chart set
  into `public-web/public/data/`.
- Use `scripts/build_public_pages_bundle.ps1 -RefreshStaticSnapshots` or
  `scripts/deploy_public_pages_bundle.ps1 -RefreshStaticSnapshots` when the
  Pages bundle should include freshly exported fallback data in the same
  build/deploy action.
- Use `scripts/register_daily_public_pages_deploy_task.ps1` to register the
  daily local refresh and Cloudflare Pages deploy task. The scheduled action
  calls `scripts/daily_public_pages_deploy.ps1`, which starts or verifies the
  read-only local public API, exports fresh static snapshots, builds the static
  bundle, and deploys it to Pages with the logged-in Wrangler account.

## Validation Entry

Run the site-specific workbench validator before treating the public site as
launchable:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .workbench\sites\kiwom-public-web\validators\validate_public_web_service.ps1
```

This complements the broader repo tests. It checks the public site boundary,
required files, public routes, Pages config, and forbidden operator API wiring.
