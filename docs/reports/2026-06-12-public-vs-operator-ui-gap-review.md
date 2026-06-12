# Public vs Operator UI Gap Review

Date: 2026-06-12
Branch: `web-service`

## Compared Surfaces

- Operator UI:
  - `KIWOMWEB/src/pages/ScanPage.tsx`
  - `KIWOMWEB/src/pages/StockDetailPage.tsx`
  - `KIWOMWEB/src/pages/AutoTradePage.tsx`
- Public UI:
  - `public-web/src/pages/ScannerPage.tsx`
  - `public-web/src/pages/StockDetailPage.tsx`
  - `public-web/src/pages/LongTermPage.tsx`

## Keep Out Of Public

- Account connection
- Watchlist mutation
- Broker-session control
- Order/execution state controls
- Private automation start/stop/mode controls

## Gaps Found

- Scanner had weaker operator-style review flow:
  - no signal tabs with counts
  - no active filter chips
  - group and pattern filters were visible but disabled
  - no compact current-view leader/review queue summary
- Stock detail had weaker operator-style quick read:
  - no top symbol brief before metrics/chart
  - no immediate reason-depth preview count
  - read-only boundary was present in copy but not visible in the working area

## Implemented This Pass

- Public scanner:
  - added signal-state tabs with counts
  - enabled group and pattern filters within the free preview cap
  - added removable active filter chips and `Clear all`
  - added a `Review queue` strip showing current leader, preview depth, and
    read-only boundary
- Public stock detail:
  - added `Symbol review` strip
  - added `Reason depth` count
  - added read-only boundary inside the working area

## Remaining Safe Improvements

- Add saved views only after account/login design is explicit.
- Add richer static stock-detail fallback if production needs detail pages to
  render without live API.
- Improve long-term page with bucket tabs and active chips, similar to scanner.

## Verification

- `python -m pytest tests/test_public_api_contract.py tests/test_public_runtime_launch_contract.py tests/test_public_web_scaffold_contract.py -q`
- `npm run build`
- Browser local render:
  - `/scanner`: review queue visible, no console errors, no horizontal overflow
  - `/stocks/073110`: symbol review visible after data load, no console errors,
    no horizontal overflow
