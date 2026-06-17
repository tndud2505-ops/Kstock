# KIWOM Public And Operator UI Split Design

## Goal

Split the current KIWOM web frontend into:

- an `operator-only` UI that keeps autotrade, account, order, gateway, and
  research-workbench controls internal
- a `public read-only` UI that exposes only the safe score/search subset
- a shared UI/data layer reused by the public recommendation screener and the
  long-term analyzer

This design must preserve the current internal trading controls while preparing
the codebase for a separate public product surface.

## Current-State Evidence

The current `KIWOMWEB` app is a single React router that mixes public-looking
views with operator-only views:

- `src/app/App.tsx` serves `/scan`, `/stocks`, `/longterm`, `/research-lab`,
  and `/autotrade` from one app shell.
- `src/app/AppLayout.tsx` changes layout behavior based on `/autotrade`.
- `src/components/layout/SideNav.tsx` and
  `src/components/layout/TopStatusBar.tsx` assume operator runtime state and
  fetch `account` and `autotrade` data by default.
- `src/pages/ScanPage.tsx` still depends on `refreshAutoTradeScan`.
- `src/pages/ResearchLabPage.tsx` is an operator workbench for queue review,
  mapping approval, and promotion.
- `src/pages/StockDetailPage.tsx` mixes read-only stock detail with watchlist
  write actions.
- `src/api/longtermApi.ts` mixes read-only long-term data with operator-only
  mutating endpoints.
- `src/api/scanApi.ts` mixes read-only screener calls with watchlist writes.

Because the current frontend is not only route-mixed but also layout- and
API-mixed, a route-only split inside the same app would keep operator
dependencies attached to the public surface.

## Recommendation

Use a separate `public-web` app instead of trying to keep the public UI inside
`KIWOMWEB`.

### Why not route-only inside `KIWOMWEB`

- The current operator shell assumes internal runtime status.
- Public pages would still be one import away from operator state, routes, and
  actions.
- It would be too easy for future UI work to reintroduce internal actions into
  the public bundle.

### Why separate `public-web`

- The public bundle can depend only on `public_api.py`.
- Internal trading controls stay inside the operator app by default.
- Shared UI can be extracted intentionally instead of leaking accidentally.
- Deployment becomes clearer:
  - `KIWOMWEB` -> operator console
  - `public-web` -> public score/search product

## Target Product Surfaces

### Operator UI

Keep the existing `KIWOMWEB` as the operator console in phase 1.

Responsibilities:

- autotrade monitoring and control
- account/session/gateway state
- order/position visibility
- strategy/risk runtime visibility
- long-term research workbench
- queue review, mapping audit, promotion, batch-export logging
- internal watchlist actions

Must remain internal-only:

- `/autotrade`
- `/research-lab`
- any UI showing account, order, gateway, or runtime control state
- any UI that mutates long-term research state

### Public UI

Create a new `public-web` app focused on read-only analysis.

Responsibilities:

- recommendation screener
- long-term analyzer
- stock detail
- score, filter, chart, and explanation views

Safe public feature set:

- screener rows and filtering
- long-term candidate and theme views
- read-only stock detail and chart
- score explanation / evidence summary
- static product pages later if needed

Must not include:

- autotrade control
- account/session state
- gateway status or controls
- order/position visibility
- research workbench actions
- watchlist writes until a public ownership model exists

## Shared UI Layer

Create a shared layer for read-only analysis surfaces used by both the
recommendation screener and the long-term analyzer.

Recommended root:

- `ui-shared/`

Initial scope:

- presentational components only
- shared read-only types
- shared formatting helpers
- shared query envelope/types

Do not move operator-only state helpers into the shared layer.

### Shared Components To Extract First

General:

- `StatusBadge`
- `Panel`
- `EmptyState`
- `MetricCard`

Read-only analysis widgets:

- score bar / score chip
- freshness hint
- stock summary header
- compact chart card shell
- reusable table scaffold for stock rows
- empty-line / detail list primitives used by long-term and screener panels

### Keep Operator-Only In `KIWOMWEB`

- `SideNav`
- `TopStatusBar`
- autotrade polling helpers
- operator runtime strip variants that show internal workspace/runtime data
- research-lab action panels
- account/auth helpers

## Shared Data Contracts

The public UI should not reuse operator contracts blindly. Create or define
read-only contracts explicitly and map them from the public API.

### Shared Read Models

#### `PublicSignalRow`

Use for recommendation screener and stock list views.

Fields:

- code
- name
- signal_state
- pattern_name
- pattern_score
- bullish_score
- bearish_score
- breakdown_score
- rs_score
- quality_score
- total_score
- group_key
- reason
- signal_reasons
- action_hint
- scanned_at

Optional later:

- trade-plan summary text only if it is still safe and read-only

#### `PublicStockDetail`

Use for stock detail pages.

Fields:

- code
- name
- signal_state
- pattern_name
- score summary fields
- chart summary
- read-only explanation fields
- long-term summary snippet when available

Must exclude:

- watchlist mutation affordances
- operator account/order context

#### `PublicLongTermBoard`

Use for long-term analyzer screens.

Fields:

- candidate summary
- taxonomy summary
- themes
- theme map
- evidence summary
- freshness metadata
- `research_only`
- `autotrade_eligible = false`

Must exclude:

- queue operator state
- issue mutation metadata
- review capture controls
- promotion actions

### API Separation Rule

`public-web` must depend only on:

- `platform/api/public_api.py`
- read-only endpoints
- shared read models

`KIWOMWEB` may continue to depend on:

- `api_server.py`
- operator-only endpoints
- internal runtime contracts

## Target Folder Structure

```text
KIWOMWEB/                  # operator console
public-web/                # public read-only app
ui-shared/                 # shared read-only components/types/helpers
platform/api/api_server.py # operator API + operator shell host
platform/api/public_api.py # public read-only API
```

### `KIWOMWEB` After Split

Keep:

- `src/app/`
- operator layout
- operator pages
- autotrade/account/runtime APIs

Trim over time:

- public-facing scanner/longterm/stock-detail code that migrates into
  `public-web`

### `public-web` Initial Pages

- `/scanner`
- `/longterm`
- `/stocks/:code`

No `/autotrade` or `/research-lab`.

### `ui-shared` Initial Structure

```text
ui-shared/
  components/
    StatusBadge.tsx
    Panel.tsx
    EmptyState.tsx
    MetricCard.tsx
    ScoreBar.tsx
    FreshnessHint.tsx
    StockTable.tsx
  types/
    publicSignals.ts
    publicLongterm.ts
    publicStocks.ts
    apiEnvelope.ts
  utils/
    formatters.ts
```

## Migration Strategy

### Phase A: Lock the public API boundary

- finish `public_api.py`
- keep public endpoints read-only
- do not change operator autotrade behavior

### Phase B: Extract shared read-only contracts

- split read-only TS types from operator-only TS types
- create shared presentational components with no account/autotrade imports

### Phase C: Create `public-web`

- new app shell
- new router
- new query wiring against `public_api.py`
- start with `/scanner`, `/longterm`, `/stocks/:code`

### Phase D: Keep operator-only `KIWOMWEB`

- remove public pages gradually from operator app once equivalent public pages
  exist
- keep internal-only tools in operator app

## Risks And Controls

### Risk: accidental operator leakage into public UI

Control:

- separate app
- separate API
- shared layer limited to read-only components/types

### Risk: public app accidentally calling internal endpoints

Control:

- public app API client points only at `public_api.py`
- no imports from `accountApi`, `autotradeApi`, `researchLabApi`

### Risk: duplicated UI diverges too quickly

Control:

- extract shared primitives early
- share read-only types and formatters
- avoid copying operator layout/status bars into public app

## Verification Expectations

Before implementation is considered complete later, verify:

- public UI bundle has no autotrade/account/gateway controls
- public API contract remains read-only
- operator UI still exposes internal controls
- shared components compile in both apps
- long-term analyzer and recommendation screener both use shared read-only
  contracts where intended

## Immediate Next Plan

The next implementation plan should cover:

1. shared contract extraction
2. `public-web` scaffold
3. first migrated public pages
4. operator/public route ownership rules
