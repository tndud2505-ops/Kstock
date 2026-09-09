# Public Web Service Ownership And Boundaries

## Purpose

`public-web-service` owns the public, read-only KIWOM web product that can be
deployed to Cloudflare Pages and reviewed as a standalone service.

This module is separate from the operator console. Its job is to help a public
user understand stock search results, stock detail snapshots, short-term replay
validation, relative strength, and long-term industry research without exposing
account, order, Gateway, risk, autotrade, or AI Lab controls.

## Owned Surface

- `public-web/`
- `ui-shared/` public-safe components and read models used by `public-web`,
  plus generic presentation primitives explicitly reused by local `/autotrade`
- `platform/api/public_api.py` public read-only API contracts
- `scripts/*public_pages*`
- `.workbench/sites/kiwom-public-web/`

## Product Scope

- Stock search and score explorer
- Relative-strength comparison
- Short-term simulation replay and recommendation validation
- Stock detail/chart snapshot pages
- Long-term industry research with industry list and industry detail pages as the primary user flow
- Contextual field help inside the active product pages
- Cloudflare Pages static bundle and public API handoff

The anomaly route is enabled only for a fresh, validated Kiwoom REST snapshot;
current v3 uses `ka90012`, `ka20068`, `ka10014`, and `ka10015`. It shows lending
and executed short-sale activity, neither of which is a remaining net short
position. Reported net short balance and KRX short-sale-overheat designation
remain uncollected and excluded.
The news route remains disabled until it is complete enough for independent
review.

## Explicitly Not Owned

- Kiwoom OpenAPI login/session controls
- Account, balance, positions, order, buy, sell, cancel APIs
- Autotrade start/stop or strategy/risk configuration
- AI Lab or `/research-lab` routes/API clients
- Operator-only pages in `KIWOMWEB/`
- Broker or execution behavior

## Trust Boundary

The public site is a search, scoring, and research product. It must not present
itself as an execution surface. A public user can inspect rows, compare scores,
open details, and read contextual field help, but cannot operate the trading
system from this service.

For the first AdSense re-review, only the core product pages are indexable.
Stock-detail pages remain accessible with `noindex,follow`; error, detail, and
policy pages are advertising-excluded.
