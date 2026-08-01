# Web Frontend Task Queue
Status: active direction; dated gates are historical evidence only.
Last reviewed: 2026-07-31

## Current Direction

1. Keep `KIWOMWEB` as the local operator shell.
2. Keep `/scanner`, `/longterm`, `/longterm/:industry`, and `/stocks/:code`
   aligned with the shared public-safe UI contract in `ui-shared`.
3. Keep `/autotrade` operator-only.
4. Keep docs, tests, and validators using the same route-split vocabulary.

## Next Useful Tasks

### WF-001 Keep Active Route Truth Narrow

Goal:

- Make `public-safe/*` and `operator/*` the only active local route sources.

Done when:

- `KIWOMWEB/src/app/App.tsx` imports those active paths directly.
- Docs and validators no longer treat helper folders as primary route truth.

### WF-002 Keep Long-Term Shared Contract Stable

Goal:

- Keep long-term route and UI truth centered on `ui-shared` plus the two app
  containers.

Done when:

- `/longterm` and `/longterm/:industry` behave the same way in local and public
  shells within their allowed copy and policy differences.
- Shared long-term labels and table structure stay contract-tested.

### WF-003 Keep Split Docs Honest

Goal:

- Prevent future sessions from reading stale long-term tabs or stale route docs
  before the real containers.

Done when:

- `AI_CONTEXT.md`, `docs/project-map.md`, module docs, and workbench validators
  all point first to the same current route truth.
