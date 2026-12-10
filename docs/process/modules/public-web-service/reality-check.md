# Public Web Service Reality Check

## Launchability Risks

- A static Pages deploy can show UI, but the service is only useful if the
  public API or static fallback data is fresh enough.
- The backend PC and Cloudflare tunnel are operational dependencies until a
  hosted public API exists.
- Public UI copy must avoid sounding like live trading, recommendations, or
  execution advice.
- Search over the dynamically counted active common tradable core is feasible in the browser
  after the backend has produced compact rows. Heavy collection and scoring
  must remain on the backend. The retired 2,000-code list is restoration-only
  and is not a calculation, export, or test input.

## Must Not Regress

- No account, balance, order, buy, sell, cancel, Gateway reconnect, autotrade,
  strategy config, or risk config controls in `public-web`.
- No imports from operator API clients into public API clients.
- No public route for `/autotrade`, `/account`, `/order`, `/gateway`, or
  `/research-lab`.
- No public route for incomplete anomaly or news content.
- No Cloudflare Pages build that depends on local operator-only runtime state.
- No catch-all `200` rewrite that turns unknown URLs into soft 404 pages.
- No production deploy with stale core indexes or internally inconsistent
  accepted artifacts. Calculation inputs keep their sealed common-universe
  membership, while an isolated public detail/chart failure is quarantined and
  the coherent accepted subset may publish above the configured coverage floor.

## Review Checklist

- Public pages render from a clean static build.
- Explicit route shells return `200`; aliases return `301`; unknown routes and
  stock codes return `404` under `wrangler pages dev`.
- Scanner search has a clear next action.
- Long-term page is explicitly research-only.
- Stock detail chart is readable on desktop and mobile.
- Full-chart moving-average gaps retain signed percent units, and an observed
  anomaly fixture renders same-day, 5-session, and 20-session short-sale ratios
  and quantities plus current lending balance on desktop and 390px mobile
  without horizontal overflow.
- Full-chart and `/anomaly` desktop/mobile views label official net short
  position balance as `추후 제공`; they never present short-sale trade volume
  or lending balance as that balance.
- Both `ui-fast` and sealed `full` browser profiles execute those full-chart
  assertions; an HTTP-only route probe is not sufficient.
- Console has no relevant errors.
- Mobile viewport has no horizontal overflow.
- Boundary validator passes.
- The scanner source count, accepted detail/chart count, coverage, and
  quarantined codes are reported; accepted manifest/detail/chart/route-shell
  entries match each other.
- User-facing wording explains the service without defensive/internal notes.
