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

## Next Useful Tasks

- Add a public-web-specific smoke test for `/scanner`, `/longterm`, and stock
  detail route rendering.
- Add a copy guard for public UI terms that must not imply order execution.
- Add screenshot-based desktop/mobile review results under the site workbench
  when a meaningful UI pass is complete.
- Decide whether the public home page should be a community placeholder, a news
  feed, or a search-first service dashboard.
- Keep the public-site validator aligned with split page locations instead of
  relying only on root-level shim files.
