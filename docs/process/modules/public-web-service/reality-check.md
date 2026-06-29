# Public Web Service Reality Check

## Launchability Risks

- A static Pages deploy can show UI, but the service is only useful if the
  public API or static fallback data is fresh enough.
- The backend PC and Cloudflare tunnel are operational dependencies until a
  hosted public API exists.
- Public UI copy must avoid sounding like live trading, recommendations, or
  execution advice.
- Search over 2,000+ stocks is feasible in the browser after the backend has
  produced compact rows. Heavy collection and scoring should not move into the
  frontend.

## Must Not Regress

- No account, balance, order, buy, sell, cancel, Gateway reconnect, autotrade,
  strategy config, or risk config controls in `public-web`.
- No imports from operator API clients into public API clients.
- No public route for `/autotrade`, `/account`, `/order`, `/gateway`, or
  `/research-lab`.
- No Cloudflare Pages build that depends on local operator-only runtime state.

## Review Checklist

- Public pages render from a clean static build.
- Main routes work through Pages SPA fallback.
- Scanner search has a clear next action.
- Long-term page is explicitly research-only.
- Stock detail chart is readable on desktop and mobile.
- Console has no relevant errors.
- Mobile viewport has no horizontal overflow.
- Boundary validator passes.
- User-facing wording explains the service without defensive/internal notes.

