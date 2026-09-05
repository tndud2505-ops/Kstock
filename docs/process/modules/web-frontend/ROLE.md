# Local Trading-Engine Frontend Ownership

## Purpose

Own the private local trading-engine console in `KIWOMWEB`. Public research and
read-only product screens belong to `public-web` and are not duplicated here.

## Owned Surface

- `KIWOMWEB/src/app/App.tsx`
- `KIWOMWEB/src/pages/operator/*`
- `KIWOMWEB/src/api/autotradeApi.ts`
- `KIWOMWEB/src/api/longtermApi.ts`
- `KIWOMWEB/src/types/*`
- `KIWOMWEB/src/styles/global.css`
- `.workbench/sites/kiwom-local-web/*`
- generic `ui-shared` presentation primitives when `/autotrade` uses them

## Route Boundary

- Active local route: `/autotrade`
- Every unknown local route redirects to `/autotrade`.
- Scanner, anomaly, RS, simulation, long-term research, methodology, and stock
  detail routes live only in `public-web`.
- The long-term execution lane is embedded in `/autotrade` through
  `LongTermEnginePanel.tsx`; it is not the public `/longterm` research page.

## Not Owned

- Public route containers or public product navigation
- Scan, recommendation, or simulation calculation logic
- Broker TR handling and order execution behavior
- Risk, position sizing, BUY/SELL, or engine policy
- Cloudflare Pages deployment behavior

## Core Responsibilities

1. Show live engine, session, account, candidate, position, order, and trace
   status clearly on `/autotrade`.
2. Keep all execution controls private and out of `ui-shared`.
3. Reuse only generic shared display primitives; never recreate the public site
   inside `KIWOMWEB`.
4. Keep launcher, build output, validators, docs, and rendered checks aligned to
   the single-route contract.
