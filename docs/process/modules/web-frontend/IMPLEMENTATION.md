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
  - `LongTermPage.tsx`
  - `StockDetailPage.tsx`
- `KIWOMWEB/src/pages/operator/`
  - `AutoTradePage.tsx`
- `KIWOMWEB/src/pages/*.tsx`
  - compatibility or shim exports only

`KIWOMWEB/src/app/App.tsx` should import active split pages directly.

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
- In `/autotrade` real-trade sections, collapse one-line danger follow-up into
  the subsection heading area before spending another full danger panel below
  the table. Reserve the extra meta-panel for longer or multi-item safety
  follow-up only.
- In `/autotrade` real-trade sections, keep desktop table density close to the
  public read-table baseline too: trim subsection gaps, reduce column chrome,
  and only spend larger widths where the execution workflow truly needs them.
- When local `/autotrade` reuses `ScannerResultsTable`, disable the shared
  mobile card list through component props for desktop operator sections
  instead of hiding it with route-local CSS overrides. Keep the public scanner
  mobile-first behavior as the default shared contract.
- Keep `/autotrade` inside the same public footer structure too. Do not leave
  a route-specific blank footer shell once the page already uses the public
  header, side rail, and workspace frame; keep any local-only difference in
  concise footer status content, not in a separate footer variant.
- Prefer extracting shared shell primitives before chasing pixel parity. The
  repeated `toolbar-block-head toolbar-block-head-compact` section-head rhythm
  now belongs in `ui-shared/components/WorkspaceSectionHeader.tsx` so
  `/autotrade` and local public-safe routes can move together when section
  heading cadence changes.
- The same rule now applies to shell framing around concise status/meta rows
  and tab strips. Repeated `toolbar-meta toolbar-meta-panel` and `tab-row`
  structures should move through `ui-shared/components/WorkspaceMetaPanel.tsx`
  and `ui-shared/components/WorkspaceTabBar.tsx` before adding another
  route-local wrapper variant.
- Push the same extraction one level higher when section shells repeat too.
  Shared `toolbar-block` / `toolbar-block-strong` wrappers should route
  through `ui-shared/components/WorkspaceSection.tsx` before another page
  hardcodes outer shell chrome around the same header/meta/tab story.

## Long-Term Structure

- Primary local route container:
  - `KIWOMWEB/src/pages/public-safe/LongTermPage.tsx`
- Shared route and UI truth:
  - `ui-shared/components/LongTermIndustryExplorer.tsx`
  - `ui-shared/components/LongTermIndustryDetailPage.tsx`
  - `ui-shared/components/LongTermStockWorkspace.tsx`
- Supporting helper area only:
  - `KIWOMWEB/src/pages/longterm/*`

Do not treat the helper folder as the first place to infer current operator
behavior for `/longterm`.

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
   hero stats, open section bands, and quiet `table-shell` surfaces. Keep
   local-only differences concentrated in the execution control cluster instead
   of growing a separate operator-only visual system.
8. Even the local-only execution cluster should stay inside the same
   `section-shell` cadence and quiet split-band/table rhythm as the public
   product. Keep the difference in the controls themselves, not in a separate
   operator-only framing system.
9. In `/autotrade` engine and blocker areas, prefer the same direct
   `table-shell -> table` structure the public product uses. Avoid extra
   autotrade-only list wrappers or nested panel shells around those tables
   unless a real operator workflow needs a separate surface.
10. On small screens, do not automatically explode `/autotrade` engine and
    blocker tables into tall card-style field stacks when a compact table with
    local shell scrolling keeps the public-web reading rhythm better. Preserve
    page-level no-overflow while keeping those tables recognizable as tables.
11. Apply the same small-screen rule to `/autotrade` candidate and ledger
    read tables when possible. If the content is still readable as a table with
    shell-level horizontal scrolling, prefer that over a separate autotrade-only
    mobile card system.
12. For `/autotrade` candidate stale or empty states, prefer the shared
    `EmptyState` surface and keep local-only differences in the action row or
    badges, not in a separate custom alert box hierarchy.
13. In `/autotrade` tables, prefer one primary line plus at most one subtle
    support line per cell. If a cell needs several helper sentences or status
    tags, the operator surface is drifting away from the calmer public-table
    rhythm.
14. Candidate, ledger, and engine areas should read as the same page column and
    section cadence as the public product. Avoid desktop-only operator splits
    where candidate content is the main lane and records or engine state become
    a separate side rail unless the workflow truly requires it.
15. Sharing `public-shell`, header, or footer does not mean `/autotrade` is using the same component tree as `public-web`; true content-level parity happens only when a read-only surface is promoted into `ui-shared`.
16. Keep inactive AI Lab routes out of active local and public contracts.

## Operational Facts

- The local app is served from `KIWOMWEB/dist`.
- Missing build output should be treated as a build or deploy problem, not as a
  route-contract ambiguity.
- If a change touches shared read models or route shells, update the split
  validator and contract tests together.

- In /autotrade, command-status helper rows and candidate meta summaries should prefer thin left-accent info lines inside the section rhythm instead of custom alert/card boxes, and mobile ledger/read shells must keep width: 100%, min-width: 0, and shell-level horizontal scrolling so wide tables do not widen the whole page.

- In /autotrade, candidate empty states should not keep the generic white 	able-shell card when there is no table to read. Keep the shared EmptyState content, but render it as an open section-level surface with only the surrounding section rhythm or a thin divider. Tab selectors in candidate/record views should also stay within the calmer public-shell chip language instead of introducing a separate loud operator accent.

- In /autotrade, do not keep 	able-shell on empty candidate states once there is no table to read. Also prefer stacked open command bands over a desktop-only split control console when the content is still one control story; this keeps the route closer to the public-web section cadence and concentrates the local-only difference in the controls themselves.

- In /autotrade real-trade sections, avoid nested operator-only blocks inside another engine block when the content is still part of one readiness story. Prefer sibling sub-bands separated by thin dividers so the lower section reads like one public-shell section with sequential tables, not stacked local panels.

- In /autotrade lower tables, keep the public-shell table density as the baseline whenever the table remains readable: reduce padding, keep support text small and single-line where possible, and avoid oversized action columns or heavy button chrome unless the local execution workflow truly needs it.

- In /autotrade, real-trade tables should not keep a larger or more elevated shell than the shared read tables. Use the same quiet 	able-shell treatment (small radius, no extra shadow) unless a specific execution workflow needs stronger framing.

- In /autotrade control bands, keep local-only toggles and engine actions compact. Prefer smaller inline control sizing and a calm action-row rhythm over oversized control widgets so the route stays visually aligned with the public-shell language even when execution controls must remain local-only.

- When /autotrade lower execution tables still use engine-specific table behavior, keep the shell class stack aligned with the shared read-table rhythm as well. Prefer utotrade-read-table-shell plus a narrower engine-specific modifier instead of inventing a separate shell family for the same lower table surface.

- In /autotrade control copy, avoid repeating state words across the heading, toggle chip, and engine summary. Keep the utility title neutral, hide duplicated engine lead labels when the summary already contains the same meaning, and only show the live-start confirm row while a real start confirmation is still actionable.

- When bringing /autotrade closer to the public-web product shell, prefer the same outer workspace frame first: use the shared Panel plus page-main page-main-wide and workspace-shell-console tokens as the route shell, then keep the local-only difference inside the execution controls and tables instead of maintaining a separate autotrade-only page-intro or root shell wrapper.
- Inside the shared `/autotrade` workspace panel, prefer the same inner block language as public-web too: candidate, record, real-trade, and control sections should reuse shared `toolbar-block` surfaces before introducing a new autotrade-only section container. Keep autotrade-specific styling focused on execution-only controls and engine-table behavior, not on separate card families.
- After `/autotrade` adopts the shared workspace and section shell, prefer compact stale-state status banners over large empty-state cards when the section is blocked by stale data. Reserve the open `EmptyState` treatment for true no-data states, and keep stale-data recovery actions closer to the shared public info-row rhythm.
- When `/autotrade` tabs still belong to the same section heading story, keep them inside the section head instead of spending a full extra horizontal band. Prefer a `toolbar-block-head`-style title plus action row so record/candidate tabs read like shared block actions, not a second local-only panel rail.
- In `/autotrade` real-trade sections, prefer subsection heads that read like shared table captions rather than tiny operator-only labels. Use a block-head style title plus one short meta line such as item counts or the current blocker summary, and avoid spending a separate full row on the same summary when it can live in the subsection head.
- After `/autotrade` adopts the shared block-head rhythm, keep candidate context and stale-state summaries inside the shared `toolbar-meta toolbar-meta-panel` language too. Prefer one reusable meta-panel family with a thin tone accent over separate autotrade-only banner/card variants, and let the control section reuse `toolbar-block-strong` before inventing another local shell weight.
- Once `/autotrade` keeps only the control area as a strong local block, push the read-heavy candidate, ledger, and real-trade areas back toward the public rhythm again: prefer open section bands with shared headings plus quiet `table-shell` surfaces over wrapping each read area in another rounded local panel.
- When `/autotrade` still needs more shell parity, reduce the top operator-dashboard feel before touching data logic: prefer the same 4-up public hero rhythm plus one muted summary line over a wider local-only metric strip, and keep the control area compact enough that the first viewport reads like a public workspace with one local execution band attached.
- In `/autotrade` read sections, prefer one muted support line over a second badge cloud when status context is still part of the same story. Candidate meta and stale-state recovery areas should keep the public read-surface tone by collapsing scan-status chips into concise summary text whenever the chips are not the primary action target.
- On small screens, keep `/autotrade` engine/read tables recognizable as tables, but trim their first-view width aggressively before accepting heavy horizontal scroll. Prefer localized one-line reasons and tighter mobile column widths over leaving raw English/system phrases or overly wide action columns in the first viewport.
- When describing `/autotrade` parity in operator copy, docs, or harness notes, prefer “shared shell” or “shared visual language” over “same UI” unless the page is actually reusing the same component tree or a promoted `ui-shared` read surface.
- At the top of `/autotrade`, prefer the same plain Panel title treatment as the public read pages once hero stats already carry route state. Avoid a second autotrade-only eyebrow or panel action badge there, and reuse shared summary typography such as `scan-headline-summary` before inventing another local header layer.
- For `/autotrade` read-heavy sections after the top command block, prefer the shared neutral `toolbar-block` shell before introducing another tinted autotrade-only panel treatment. Candidate, record, and real-trade wrappers should read like the same public workspace sections, while only the execution controls keep the stronger local emphasis.
- When local public-safe pages and `/autotrade` both rely on the same section
  wrapper semantics, prefer promoting that wrapper into `ui-shared` instead of
  chasing visual parity with duplicated class strings. Once the outer shell,
  section head, meta panel, and tab bar all live behind shared primitives, one
  wrapper edit can propagate across both surfaces without another route-local
  drift pass.
- Inside `/autotrade` real-trade sections, prefer shared `toolbar-meta toolbar-meta-panel` summaries for recovery notes, blocker summaries, and safety follow-up instead of separate autotrade-only engine note stacks or mini alert panels. Keep engine-specific difference in the table content and action cells, not in another helper-box family.
- In the top `/autotrade` control section, prefer one shared `autotrade-command-grid` with `toolbar-meta toolbar-meta-panel` summary rows over separate command-band wrappers. Keep local-only difference in the toggle and action controls, not in a second control-surface framing grammar.
- Even when the top `/autotrade` control block remains the one local-only focus surface, keep its shell close to the public-workspace language: thin border, small radius, plain surface fill, compact inner spacing, and no extra gradient or elevated mini-card feel.
- Inside `/autotrade` real-trade sections, avoid keeping a second engine-specific block wrapper family around each lower table. Prefer one outer section shell plus generic subsection dividers and shared `table-shell` rhythm, so the lower area reads like one public-workspace section rather than nested operator panels.
- In `/autotrade` section heads, prefer the same plain tablist rhythm the public read surfaces use over filled pill tabs when the tabs only switch between table views. Keep tab counts as light inline numerals, not separate chip badges, and keep lower table action cells reading like inline table actions before escalating them into boxed buttons.
- In the top `/autotrade` control surface, keep the local-only controls inside the shared workspace shell but avoid stacking smaller cards inside the control block. Prefer one stronger outer block with inner divider rows, transparent meta rows, and smaller inline controls before adding another rounded panel layer.
- In the top `/autotrade` control surface, keep the status strip for urgent operator/runtime warnings only. Fold deployment-profile notes, readiness hints, and routine refresh copy back into the utility or engine summary lines so the first viewport still reads like one public-workspace control band instead of a ladder of helper rows.
- In `/autotrade` read-heavy sections below the control block, prefer the same lighter public-web shell strength as the read-only routes: 8px section/table radii, thin line borders, quiet surface fills, and tighter inner spacing. Do not leave candidate, ledger, or real-trade wrappers reading like a second heavier card family after the control block has already established the local-only emphasis.
- In `/autotrade` tables, treat mobile first-view width as part of shell parity too. Prefer tighter column padding, smaller support text, shorter secondary labels, and narrower mobile table min-widths before accepting a much wider first viewport. Keep the local operator detail, but compress it into the same calmer table rhythm the public-web product uses.
- In the top `/autotrade` control surface, keep the utility summary and engine summary in one compact desktop split row before stacking them on smaller screens. Avoid a tall single-column control band on wide viewports when the same information can read like one quieter public-workspace header plus local actions.
- In `/autotrade` ledger read sections, do not pin the shared read table shell to a short fixed desktop height once the content is still readable as a normal table. Prefer natural table height plus the same quiet `table-shell` framing the public read surfaces use, and reserve shell-level scrolling for narrower viewports.
- In `/autotrade` real-trade subsection heads, prefer carrying short recovery or blocker summaries in the heading meta line before introducing another summary panel below it. If the note fits in one compact line, keep the public-style heading-to-table rhythm and reserve extra meta panels for multi-line safety follow-up only.
- In `/autotrade` real-trade sections, the outer `실거래` wrapper should stay lighter than the top local control block. Prefer an open section heading plus quiet inner `table-shell` surfaces over another full framed panel around the entire lower execution area.
- The same restraint applies to `/autotrade` candidate and record sections once the top control block already carries the local-only emphasis. Prefer open section headings plus inner meta/table surfaces over stacking another full framed panel around each lower read-heavy section.
- When a `/autotrade` read surface is structurally the same kind of stock list the public product already shows, prefer reusing a shared read-only table component before maintaining another autotrade-only table tree. Keep execution-only columns or actions local, but promote the surrounding read grammar whenever possible.
- In `/autotrade` mobile execution tables, shorten action-label copy before widening the action column. Keep full meaning in `title`/accessible labels, but prefer compact visible verbs such as `조회`, `갱신`, `전환`, or `활성화` so the mobile first viewport stays closer to the public-web density target.
