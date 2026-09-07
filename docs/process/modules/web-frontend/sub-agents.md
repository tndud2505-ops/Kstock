# Local Trading-Engine Frontend Review Roles

Use these bounded roles only when the UI workload needs delegation.

## `frontend-operator-shell`

- Owns `KIWOMWEB/src/app/App.tsx`, the `/autotrade` shell, launcher route, and
  local validator.
- Does not change engine, broker, order, or risk behavior.

## `frontend-engine-status`

- Owns read-only presentation in `AutoTradePage.tsx`, including engine state,
  monitored counts, weights, limits, reasons, positions, orders, and CTX trace.
- API contract questions are escalated; missing values are not invented.

## `frontend-longterm-engine-panel`

- Owns the embedded `LongTermEnginePanel.tsx` presentation and its narrow API
  adapter.
- Does not own the public `/longterm` research product.

## `frontend-render-qa`

- Verifies the built `/autotrade` route at desktop and mobile sizes with mocked
  read data.
- Never operates start, stop, order, cancel, or live-account controls.

Public scanner, anomaly, RS, simulation, long-term research, and stock-detail
work belongs to the `public-web-service` module.
