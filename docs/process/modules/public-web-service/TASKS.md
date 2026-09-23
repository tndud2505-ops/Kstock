# Public Web Service Task Queue
Status: active direction; dated gates are historical evidence only.
Last reviewed: 2026-08-31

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

## Current Common-Core Gate

- Short-term scanner/recommendation, RS, simulation, long-term research,
  anomaly, site export, and live candidate preparation use one
  `public_scan_common_equity_v1` stock set. Its current count and membership are
  derived from the active snapshot; production bounds are safety checks only.
- The 2,000-code list is restoration-only under `data/reference/`; runtime,
  export, and tests use only the common core. The dated 2026-07-15 gates
  below are retained as historical deployment evidence, not current count or
  route policy.
- A fresh common-core anomaly snapshot feeds
  `short-value-loan-composite-risk-v3`. `ka10014` supplies short trade quantity,
  value, ratio, and average price; `ka10015` supplies the total-value
  denominator.
  Exact current/5-day/20-day ratio flow uses 50/30/20, short evidence uses
  quantity flow/value ratio/prior-40-day value spike at 70/15/15, and the final
  short-evidence/lending mix is 85/15. Missing evidence keeps its fixed
  denominator share. The deduction is capped at 10.
- Public period/evidence/composite/range/maximum settings are browser-local
  research controls only. Reported net short balance and KRX overheat
  designation are uncollected and excluded; short flow and lending balance are
  not remaining net short positions. The prior-40-day comparison is a KSTOCK
  internal metric, not an official KRX ratio.
- Simulation defaults to the recent month and reranks every historical date's
  full common core. Current-core survivorship, no fees/slippage, and unavailable
  historical anomaly scoring prevent a proven automatic promotion claim.
  Current WebShell, Linux premarket preparation, and deploy verification use
  `runtime_profile:*`, and the 2026-08-02 decision supersedes the old manual
  approval record. Keep the fail-closed readiness consumer-marker contract
  regression-tested before a non-fallback private live-ready claim. The
  checked-in runtime-profile fallback remains 50/35/15.
- The current v3 code/export contract requires one `risk_pressure` row per
  active code. v1/v2 remain backward-readable with legacy short-ratio/lending
  semantics.
  The 2026-08-02 collection and production harness is historical v2 evidence;
  future v3 runs must repeat the same dynamic membership, receipt, freshness,
  and quality gates with the new value fields.

## Historical 2026-07-15 Local Gate

- Scanner, stock detail, and chart counts are all 948 with zero export warnings.
- Long-term research contains 2,000 candidates; 3-month and 6-month return
  coverage is 1,992 and 1,991. Insufficient source history is not fabricated.
- Public contract tests pass 99/99, the production build generates 989 explicit
  route shells, and the standalone public validator passes.
- Local Pages checks confirm the required 200, 301, and 404 responses. Desktop
  and 390px mobile checks have no horizontal overflow or console errors.
- Anomaly and news code remains available locally while the public routes stay
  disabled.

## Historical 2026-07-15 Preview Gate

- Preview deployment: `https://37dcd936.kiwom-public-web.pages.dev`.
- Preview root SHA-256:
  `0c61229438db552b43ad17a6035926524c983522babde9159471f8c6ebcceb4c`.
- Core, stock, and industry routes return 200; `/scanner` and `/manual` return
  301; anomaly, news, arbitrary paths, and unknown stock codes return 404.
- Remote manifest remains 948 scanner rows, 948 details, 948 charts, and zero
  warnings. Desktop/mobile browser checks have no overflow or console errors.

## Historical 2026-07-15 Production Gate

- Production deployment: `https://6dd21c1a.kiwom-public-web.pages.dev`, branch
  `main`, source commit `8887cc9`.
- `https://kstockclock.com` now serves the same 948/948/948 manifest with zero
  warnings. Core routes return 200, aliases return 301, and anomaly, news,
  arbitrary paths, and unknown stock codes return 404.
- Live root SHA-256 changed from
  `c1c072bb662012b035c472b125bb8dd96765ed65826e66fb47edd35886b11339`
  to `066ae72f1f3dc3a8b1cc489c2030927336944124b906aaab781dd46f38262340`.
  The custom-domain HTML differs from the Preview only by Cloudflare's injected
  Web Analytics beacon; the AdSense runtime script remains absent.
- Live desktop/mobile browser checks confirm canonical/robots metadata, event
  evidence, no generic placeholder copy, no horizontal overflow, and no console
  errors.

## Next Useful Tasks

### Sequential chart usability work (2026-09-22)

Proceed one step at a time with the user. Volume visibility is a stock-detail
indicator setting; it is unrelated to scanner filters or blue highlighting.

Daily volume selection and pane resizing/readability are already delivered.
The user's subsequent 1–4 sequence is:

1. Delivered: earlier real candles for indicator warmup, with incompatible
   histories left unavailable.
2. Delivered: every applicable search-combination, trend-position and pattern
   structure in contextual help.
3. Delivered: one `차트 특징` with structure > trend/position > setup priority.
4. Detail search evidence: individual/all/only-one overlay visibility, actual
   price and percentage explanations, then a second verified publication.

September 23 agreement supersedes the pending discussion: implement history
warmup, all characteristics and representative priority together, push and deploy,
then implement and publish visual search explanations. Representative priority
is pattern structure > trend/position > search combination, existing picker order
within a category. Detailed search overlays must toggle independently, including
all-on/all-off, without modifying scanner conditions. Defer only explanations
whose evidence/visual meaning remains ambiguous and record them for discussion.

### Chart indicator follow-ups

- History delivered September 23: Samsung and other compatible sources retain
  earlier calculation-only candles. Individually reconcile historical OHLCV for
  038530, 002630, 239340 and 042940 before adding their prefixes; do not fabricate
  or rescale an incompatible source.
- Standalone regression/MA slopes, volume comparison and numeric score/ATR
  evidence delivered September 23. Every selected numeric condition remains
  listed, including explicit missing observations; outside/detail help is shared.
- Discuss the deferred visual language for crossing/holding event timing and
  legacy quick categories. Selected crossing rules remain visible with an explicit
  unavailable drawing. Compound setups expose full numeric criteria and grounded
  price components. Industry/theme selection is not price geometry.

Phase 1 (2026-09-21): Bollinger Bands/BBW, RSI and MACD are display indicators
in the existing stock chart. Future candidates below are unimplemented; listing
them does not authorize ranking, scanner, broker or automatic order changes.

| Stage | Candidate | Intended display / condition |
| --- | --- | --- |
| Phase 2 | ADX / DMI | Lower pane: trend strength with optional +DI/−DI direction lines. Daily high/low/close suffice; Wilder warmup required. |
| Phase 2 | CMF | Lower pane around zero. Uses daily OHLCV; label as estimated price-volume pressure, never foreign/institutional net buying. |
| Phase 2 | Donchian channel | Price overlay for rolling highest-high / lowest-low. Keep distinct from KSTOCK's current 40-bar quantile box; define whether a breakout compares against the prior bar's channel. |
| Later | KAMA / VWMA | Selectable adaptive / volume-weighted moving averages on price. Daily closes (plus volume for VWMA), with explicit warmup. |
| Later | Chandelier Exit | Display-only ATR-based reference line. Requires a price-unit ATR history; the existing latest ATR percentage is not that series. |
| Data-dependent | Volume Delta / CVD / relative volume at time / volume profile | Defer until lower-timeframe or trade data and session rules are available. Do not relabel daily-bar estimates as equivalent TradingView data. |

Extend the existing indicator controls and shared date navigation; avoid separate
menus or duplicated chart workspaces. Review formula definitions, seed/history
needs, gap/zero handling, coexisting overlays, and desktop/mobile interactions
before promoting each stage. Scanner conditions require a separate explicit
product/data change after the display feature is validated.

### Other queued work

- Rehearse the strict `deploy_cached` contract on AWS and prove zero Kiwoom,
  KRX, scanner, long-term refresh, and public-API export calls from receipt
  verification through Cloudflare upload.
- Confirm canonical, robots, and real-404 behavior in Search Console before
  requesting core-page indexing and AdSense re-review.
- Keep `/anomaly` read-only and source/freshness gated. Keep `/news` disabled
  until its content and route contracts pass an independent review.
