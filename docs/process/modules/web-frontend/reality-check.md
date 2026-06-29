# Web Frontend Reality Check

## Confirm Before Claiming UI Truth

1. `KIWOMWEB/dist` is the build being served.
2. `/scanner`, `/longterm`, `/longterm/:industry`, `/stocks/:code`, and
   `/autotrade` really load.
3. `KIWOMWEB/src/app/App.tsx` imports the active split routes directly.
4. The shared long-term contract still matches the API payload and rendered UI.
5. The local-site validator and split-surface validator still pass.

## Current Risk Pattern

- Shim pages under `KIWOMWEB/src/pages/*.tsx` can make old paths look active
  when they are not.
- The legacy long-term helper folder can be mistaken for the current route
  truth if a reviewer skips the public-safe container and shared components.
- Build success alone is not enough. Long-term needs route render checks on both
  `/longterm` and `/longterm/:industry`.
