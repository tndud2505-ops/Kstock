# Public Web Service Task Queue

## Current Direction

Move `public-web` from a technical scaffold into a usable public product:

1. Standalone site structure and validation checks.
2. Scanner/search UX that is useful without operator knowledge.
3. Long-term industry research that reads as public research, not internal
   strategy state.
4. Methodology/help page that explains scores and fields in plain Korean.
5. Cloudflare Pages review path with clear backend/fallback expectations.
6. Public page files stay under `public-web/src/pages/public/*`, with route
   imports and validators following that split.

## 2026-07-15 Local Gate

- Scanner, stock detail, and chart counts are all 948 with zero export warnings.
- Long-term research contains 2,000 candidates; 3-month and 6-month return
  coverage is 1,992 and 1,991. Insufficient source history is not fabricated.
- Public contract tests pass 99/99, the production build generates 989 explicit
  route shells, and the standalone public validator passes.
- Local Pages checks confirm the required 200, 301, and 404 responses. Desktop
  and 390px mobile checks have no horizontal overflow or console errors.
- Anomaly and news code remains available locally while the public routes stay
  disabled.

## Next Useful Tasks

- Deploy the clean commit to a non-main Preview and repeat route/hash checks on
  its remote URL.
- Promote the same verified commit to the Cloudflare Pages `main` production
  branch and confirm the live hash, aliases, real 404s, canonical, and robots.
- Confirm canonical, robots, and real-404 behavior in Search Console before
  requesting core-page indexing and AdSense re-review.
- Keep anomaly and news code available locally while their public routes remain
  disabled; re-enable each only after its content and route contracts pass an
  independent review.
