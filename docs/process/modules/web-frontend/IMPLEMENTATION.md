# Local Trading-Engine Frontend Implementation

## Runtime Shape

- Source: `KIWOMWEB/src/*`
- Build output served by the local API: `KIWOMWEB/dist/*`
- Route host: `platform/api/api_server.py`
- Launcher: `scripts/launch_kiwoom_web_app.ps1`
- Local validator: `.workbench/sites/kiwom-local-web/validators/validate_local_web_service.ps1`

## Active UI

- `KIWOMWEB/src/pages/operator/AutoTradePage.tsx`
  - short-term engine controls and state
  - monitoring counts, candidates, positions, orders, trade records, and CTX
    trace state
- `KIWOMWEB/src/pages/operator/LongTermEnginePanel.tsx`
  - embedded long-term engine state and approved controls

`KIWOMWEB/src/app/App.tsx` mounts only `/autotrade` and redirects every unknown
path there. There is no local public-safe page tree.

## API Boundary

- `autotradeApi.ts` owns private short-term operator reads and approved control
  calls.
- `longtermApi.ts` owns only the six long-term engine-console calls used by the
  embedded panel.
- Public scanner, anomaly, RS, simulation, long-term research, and stock-detail
  APIs are consumed by `public-web`, not `KIWOMWEB`.

## UI Boundary Rules

1. Account, order, Gateway, broker, risk, and engine controls stay in
   `KIWOMWEB`.
2. Shared components may format or display data, but cannot acquire execution
   authority or import private APIs.
3. Candidate, position, and order rows do not link to removed local public
   routes.
4. CSS should cover the operator console only; public page styles belong to
   `public-web` or their shared public component.
5. UI refactors must not change strategy scores, limits, sizing, stops, SELL
   rules, broker calls, or order authority.

## Verification

- TypeScript typecheck and production build
- local autotrade-only validator and focused source contracts
- rendered desktop and mobile `/autotrade` checks with mocked read data
- no click on start, stop, order, cancel, or other live control during UI QA
- confirm the launcher opens `http://127.0.0.1:8000/autotrade`
