# 2026-07-02 News MVP Implementation Plan

## Goal

- Ship a practical news/disclosure MVP that improves real operator use now.
- Keep scope to read-only evidence surfaces:
  - local `/scanner` watchlist event board
  - shared `/stocks/:code` event evidence panel
- Do not change broker, order, autotrade, or recommendation scoring behavior.

## Confirmed Starting Point

- Operator backend already exposes:
  - `/api/watchlist/{user_id}/signals`
  - `/api/watchlist/{user_id}/issues`
- Existing event pipeline already builds:
  - `last_event_summary`
  - `event_direction`
  - `event_severity`
  - `top_risks`
  - `top_catalysts`
  - grouped `direct_events`, `sector_events`, `macro_events`
- Shared stock-detail UI exists, but current stock-detail contract does not yet
  carry grouped event evidence.

## MVP Scope

### 1. Stock detail contract enrichment

- Backend:
  - modify `platform/api/api_server.py`
- Shared types/UI:
  - modify `ui-shared/types/publicStocks.ts`
  - modify `ui-shared/adapters/publicReadModels.ts`
  - modify `ui-shared/components/PublicStockDetailWorkspace.tsx`
  - modify `public-web/src/styles/global.css`
  - modify `KIWOMWEB/src/styles/global.css`

Implementation:

- Enrich `get_stock(code)` with cached event payload from the existing event
  provider pipeline.
- Flatten headline fields onto the stock payload for quick badges:
  - `last_event_summary`
  - `event_direction`
  - `event_severity`
  - `event_updated_at`
  - `top_risks`
  - `top_catalysts`
- Add nested `event_payload` for grouped evidence rendering.
- In shared stock detail UI, render:
  - top summary line
  - catalyst/risk chips
  - grouped evidence blocks for `direct`, `sector`, `macro`
  - explicit source label per row

### 2. Local scanner watchlist event board

- Frontend:
  - modify `KIWOMWEB/src/api/scanApi.ts`
  - modify `KIWOMWEB/src/types/scan.ts`
  - modify `KIWOMWEB/src/pages/public-safe/ScanPage.tsx`
  - modify `KIWOMWEB/src/styles/global.css`

Implementation:

- Add client fetch for `/api/watchlist/{user_id}/issues`.
- On the local scanner page, show a compact watchlist event board above the
  table when the watchlist tab is active.
- Each card should show:
  - stock name/code
  - latest event summary
  - direction/severity badge
  - top catalysts / top risks
  - shortcuts into stock detail

### 3. Documentation and history

- modify `docs/daily_history/2026-07-02.md`

Implementation:

- Record that the MVP moved from planning into concrete UI/API delivery.

## Verification

### Tests

- Run:
  - `python -m pytest tests/test_public_api_contract.py tests/test_shared_public_ui_contract.py`

### Runtime API checks

- Verify operator API:
  - `http://127.0.0.1:8000/api/stocks/005930`
  - `http://127.0.0.1:8000/api/watchlist/default/issues?max_age_minutes=30`
- Verify public preview API:
  - `http://127.0.0.1:8100/api/stocks/005930`

Expected evidence:

- stock detail payload contains flattened event summary fields
- stock detail payload contains nested grouped event payload
- watchlist issues payload still resolves grouped evidence

### Rendered UI checks

- Local operator UI:
  - `/scanner` watchlist tab shows event board
  - `/stocks/005930` shows grouped event panel
- Public preview UI:
  - `/stocks/005930` shows grouped event panel when live API is available

## Rollback

- If event enrichment adds unacceptable latency or unstable failures:
  - remove stock-detail enrichment from `get_stock`
  - keep scanner watchlist board using the already existing watchlist issues
    endpoint
- Do not roll back unrelated user changes in the current worktree.
