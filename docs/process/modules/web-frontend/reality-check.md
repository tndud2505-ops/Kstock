# Local Trading-Engine Frontend Reality Check

Before claiming the local UI is ready, confirm:

1. `KIWOMWEB/dist/index.html` exists and is the current build.
2. `/autotrade` renders the short-term and long-term engine lanes.
3. Unknown local paths redirect to `/autotrade`.
4. `KIWOMWEB/src/pages/public-safe/` and deleted public read APIs are absent.
5. Candidate, position, and order rows do not navigate to removed local routes.
6. Desktop and mobile renders show no fatal console error or first-view overflow.
7. Validation did not call the broker or operate the live engine.

Build success alone is insufficient: the production bundle and rendered route
must both be checked. Public research route verification belongs to the
`public-web` harness.
