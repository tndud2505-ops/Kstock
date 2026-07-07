# Web Frontend Ownership And Boundaries

## Purpose

Own the local operator web shell in `KIWOMWEB` while keeping scanner,
simulation, long-term, and stock-detail read-only surfaces aligned with the
shared `ui-shared` contract and the public product.

## Owned Surface

- `KIWOMWEB/src/app/*`
- `KIWOMWEB/src/pages/public-safe/*`
- `KIWOMWEB/src/pages/operator/*`
- `KIWOMWEB/src/api/*`
- `KIWOMWEB/public/*`
- `ui-shared/*` when the change affects local public-safe rendering
- `.workbench/sites/kiwom-local-web/*`

## Read-First Order

1. `KIWOMWEB/src/app/*`
2. `KIWOMWEB/src/pages/public-safe/*`
3. `ui-shared/*`
4. `KIWOMWEB/src/pages/operator/*`
5. `.workbench/sites/kiwom-local-web/validators/*`
6. `platform/api/api_server.py`

## Route Boundary

- Public-safe local routes:
  - `/scanner`
  - `/anomaly`
  - `/rs`
  - `/simulation`
  - `/longterm`
  - `/longterm/:industry`
  - `/stocks/:code`
- Operator-only route:
  - `/autotrade`

AI Lab / `/research-lab` is removed from the active local and public route
contract.

## Long-Term Rule

- Treat `KIWOMWEB/src/pages/public-safe/LongTermPage.tsx` plus shared
  `ui-shared` long-term components as the primary truth.
- Keep old long-term helper trees out of the active route contract once the
  route truth lives in `public-safe` plus `ui-shared`.

## Not Owned

- Scan and recommendation calculation logic
- Broker TR handling
- Order execution behavior
- Public-only Cloudflare Pages deployment behavior

## Core Responsibilities

1. Keep `KIWOMWEB` as the local operator shell.
2. Reuse shared read-only UI for scanner, long-term, and stock detail whenever
   possible.
3. Treat manual guidance as a public-web surface unless the local router
   explicitly reintroduces it.
4. Keep autotrade isolated to `/autotrade`.
5. Keep operator-only pages in the same visual language as the public product
   when local shared presentation primitives are enough.
6. Treat shared shell parity and shared content parity as different claims;
   `/autotrade` can reuse the shell rhythm without becoming a shared `ui-shared`
   screen.
7. Keep docs, validators, and route contracts aligned with the same local and
   public split vocabulary.
