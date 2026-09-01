# Web Frontend Implementation Notes

## Runtime Shape

- Local operator app source: `KIWOMWEB/src/*`
- Local operator build output: `KIWOMWEB/dist/*`
- Shared read-only UI and read models: `ui-shared/*`
- Local API route host: `platform/api/api_server.py`
- Local-site validation support: `.workbench/sites/kiwom-local-web/*`
- Split-boundary validator: `.workbench/validators/validate_web_surface_split.ps1`

## Active Page Structure

- `KIWOMWEB/src/pages/public-safe/`
  - `ScanPage.tsx`
  - `AnomalyPage.tsx`
  - `RsLeaderboardPage.tsx`
  - `SimulationPage.tsx`
  - `LongTermPage.tsx`
  - `StockDetailPage.tsx`
- `KIWOMWEB/src/pages/operator/`
  - `AutoTradePage.tsx`

`KIWOMWEB/src/app/App.tsx` should import active split pages directly.

## Current Local Route Truth

- Shared public-safe local routes:
  - `/scanner`
  - `/anomaly`
  - `/rs`
  - `/simulation`
  - `/longterm`
  - `/longterm/:industry`
  - `/stocks/:code`
- Operator-only local route:
  - `/autotrade`

Manual guidance is currently shared UI exposed only by `public-web`; the local
`KIWOMWEB` router does not currently mount a `/manual` route.

## Recent Parity Notes

- `/autotrade` now acts as a dual-engine operator console, not a short-term
  page with a separate long-term destination. Keep short-term execution
  controls local to `/autotrade`, but treat the embedded long-term lane as a
  read-only research adapter over `/api/longterm/board` until a separate
  long-term execution workflow is explicitly approved.
- When dual-engine responsive rules are added for `/autotrade`, declare the
  narrow-screen override after the base grid definition in
  `KIWOMWEB/src/styles/global.css`. The built local bundle follows normal CSS
  cascade order, so an earlier mobile block can be silently overridden by a
  later base two-column rule even when the media query itself matches.
- In the top `/autotrade` summary copy, do not leak raw backend/runtime
  English when the same warning is already part of the operator workflow.
  Localize the headline issue/action line so the shared shell still reads like
  one coherent product surface.
- When local `/autotrade` reuses `ScannerResultsTable`, disable the shared
  mobile card list through component props for desktop operator sections
  instead of hiding it with route-local CSS overrides. Keep the public scanner
  mobile-first behavior as the default shared contract.

## Long-Term Structure

- Primary local route container:
  - `KIWOMWEB/src/pages/public-safe/LongTermPage.tsx`
- Shared route and UI truth:
  - `ui-shared/components/LongTermIndustryExplorer.tsx`
  - `ui-shared/components/LongTermStockWorkspace.tsx`

Do not infer current `/longterm` operator behavior from retired helper trees or
wrapper exports; the live route truth is the `public-safe` page plus shared
workspace components.

## Boundary Rules

1. Split by user-facing responsibility first.
2. Keep shared read-only UI in `ui-shared`.
3. Keep operator-only behavior in `KIWOMWEB`.
4. Reuse local shared presentation primitives in `KIWOMWEB/src/components/common/*`
   when operator-only pages should keep the same visual language as the public product.
5. Keep autotrade, account, order, Gateway, and risk UI out of shared
   public-safe components.
6. Operator-only pages may share local shell and card language, but must not move execution controls into `ui-shared`.
7. `/autotrade` should inherit the public-web page rhythm first: intro band,
   hero stats, open section bands, and quiet `table-shell` surfaces.
8. Keep inactive AI Lab routes out of active local and public contracts.
9. The public-safe scanner presents `선후행주 점수` in the former RS position;
   the legacy `rs_score` key may remain in read models for compatibility but is
   not a visible filter, sort, or explanatory label. Short-sale risk remains a
   separate score and is only accompanied by lead/lag role metadata.
10. `/stocks/:code` is the shared chart-first detail route for public and local
    read surfaces. It includes industry identity/relative flow, lead/lag role
    evidence, official disclosures (up to eight, OpenDART-only links), and
    chart disclosure markers. The former summary/full-chart split is
    compatibility code only.
11. Simulation and methodology code/routes remain for validation and rollback,
    but normal local navigation omits them; direct pages use `noindex` where
    applicable. Never remove these compatibility paths as part of UI cleanup.
12. For public or public-safe read pages whose main job is one ranking table,
   avoid duplicating the route name in a second large panel heading.
13. When a ranking or ledger table is the main interaction surface, prefer
    internal vertical scrolling with sticky headers inside the table shell
    before adding extra helper copy, summary cards, or stacked title bands.

## Operational Facts

- The local app is served from `KIWOMWEB/dist`.
- Missing build output should be treated as a build or deploy problem, not as a
  route-contract ambiguity.
- If a change touches shared read models or route shells, update the split
  validator and contract tests together.

## Autotrade Shell Guardrails

- Keep the strongest local-only emphasis in the top control block. Read-heavy
  candidate, record, and real-trade sections should move back toward the calmer
  public-workspace rhythm.
- Prefer shared outer shell primitives first: `Panel`, shared workspace shell
  tokens, `WorkspaceSection`, `WorkspaceSectionHeader`, `WorkspaceMetaPanel`,
  and `WorkspaceTabBar`.
- Keep real-trade, candidate, and ledger sections as open section bands with
  quiet inner `table-shell` surfaces instead of stacking another full local-only
  panel around each read area.
- Use the same quiet `table-shell` baseline for lower `/autotrade` tables:
  small radius, thin borders, compact padding, and only as much chrome as the
  execution workflow truly needs.
- If a section no longer contains a table, do not keep a `table-shell`-style
  empty card just for consistency. Prefer the shared `EmptyState` or a lighter
  open section surface.
- Keep tabs and short status summaries inside the shared section-head rhythm
  when they are part of the same story.
- Prefer one muted support line or one shared meta-panel over repeated badge
  clouds, local alert boxes, or stacked helper rows.
- Keep control copy compact. Do not repeat the same state words across the
  section title, toggle label, status strip, and engine summary.
- On wide screens, prefer one compact utility/engine summary row before
  stacking those summaries vertically.
- On small screens, keep engine, candidate, ledger, and real-trade surfaces
  recognizable as tables when possible. Tighten columns and visible action copy
  before accepting a much wider first-view horizontal scroll.
- When describing `/autotrade` parity in docs or operator copy, prefer
  `shared shell` or `shared visual language` over `same UI` unless the surface
  truly shares the same component tree.
- When a local public-safe route and `/autotrade` repeat the same wrapper or
  section grammar, promote that wrapper into `ui-shared` instead of carrying two
  parallel class-string dialects.
