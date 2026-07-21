# News Integration Plan

> **For agentic workers:** keep this operator-first and review-first. Do not change live broker, order, or autotrade behavior from this plan without explicit approval and a rollback path.

**Goal:** turn the existing event/disclosure pipeline into a practical news layer that helps real KIWOM usage across scanner, stock detail, and long-term tabs before building a standalone public news surface.

**Architecture:** reuse the current backend event pipeline and split news into two evidence lanes: an official lane (`DART` + `KIND`) for trusted issuer/exchange events and a headline lane (`Google News RSS` now, optional extra scrapers later) for market context. Surface the result first where operators already make decisions instead of launching a separate news product first.

**Tech Stack:** Python, FastAPI, React, TypeScript, existing event services, selective external GitHub references only

---

## Current Confirmed Facts

- `public-web/src/pages/public/NewsPage.tsx` is still a placeholder and is not the current highest-value insertion point.
- `platform/api/api_server.py` already exposes watchlist issue/signal routes backed by `GoogleNewsRssProvider`.
- `domains/events/watchlist_event_service_application.py` already merges stock events, summaries, top risks, and top catalysts.
- `domains/events/event_summary_domain.py` already classifies events into direct, sector, and macro buckets.
- `KIWOMWEB/src/types/scan.ts` already carries watchlist event summary fields in the local web app.
- `platform/api/public_api.py` and `ui-shared/types/publicStocks.ts` do not yet project event/news data into the public stock detail contract.
- `public /longterm` already has the right product meaning for catalyst and industry-flow news, but current taxonomy payloads still leave `news_topics` empty.

## Official Source Constraints

- `OpenDART` is the strongest official lane for this project because the
  official site explicitly says DART disclosure originals can be used through
  the OpenAPI and that major disclosures and financial information are
  available directly in data form.
- `KRX Open API` is useful, but it is not zero-friction. The official KRX
  signup path says the same account is used for both the Data Marketplace and
  the OPEN API service, which means this is a credentialed integration lane,
  not a casual anonymous feed.
- `KIND` remains a canonical listed-company disclosure channel and a valuable
  human-facing verification source, but it is still weaker than `OpenDART` as
  a clean developer contract. Treat it as an official evidence supplement, not
  the first public-web dependency to productize.

## Tab Role Review

### Public Web

- `/scanner`: primary public search and score-comparison surface. News belongs here only as lightweight context, not as a feed-first experience.
- `/simulation`: recommendation validation and replay. It should reference news only when explaining regime/context, not become a news hub.
- `/longterm`: best public destination for catalyst, industry-flow, and theme evidence once the data is trustworthy.
- `/methodology`: explanation only. It can explain how news is used, but it should not host live news itself.
- `/news`: phase-5 product surface. It should stay secondary until the real evidence model is already proven in other tabs.

### Local Operator Web

- `/scanner`: main operator decision surface and the best first place to show actionable event summaries through the watchlist tab.
- `/stocks/:code`: best place for per-stock disclosure and headline evidence because the user is already evaluating one name deeply.
- `/longterm`: best place for industry/theme catalyst evidence and official research context.
- `/autotrade`: should consume blockers or warnings derived from trusted event evidence only; it should not become a scrolling news feed.

## External GitHub Project Review

### 1. `younghwan91/krx-news-rest-api`

```text
verdict: selective_reference_only
why:
- Strong practical scraper inventory: KIND, DART, Naver, Hankyung, TheBell.
- Shows useful fetch/scheduling patterns for Korean-market news collection.
do_not_adopt_whole:
- It brings its own FastAPI service, Redis, and scheduler shape that would duplicate current KIWOM infrastructure.
safe_use:
- Reuse scraper ideas or endpoint parsing selectively if the current headline lane needs better Korean-market coverage.
local_checkout:
- .workbench/external/news-project-research/krx-news-rest-api
```

### 2. `FinanceData/OpenDartReader`

```text
verdict: useful_official_lane_reference
why:
- Good reference for DART corp-code handling and official-disclosure access patterns.
safe_use:
- Use as a helper or implementation reference for the official evidence lane, not as a product-level dependency takeover.
local_checkout:
- .workbench/external/news-project-research/OpenDartReader
```

### 3. `beaten-by-the-market/krx-kind-data-api`

```text
verdict: useful_official_lane_reference
why:
- Helpful KIND endpoint inventory, especially disclosure-oriented paths.
safe_use:
- Use selectively to strengthen exchange-side event ingestion if the current KIND coverage is thin.
local_checkout:
- .workbench/external/news-project-research/krx-kind-data-api
```

### 4. `jjlabsio/korea-stock-mcp`

```text
verdict: strong_official_lane_adapter_reference
why:
- Fresh, actively updated bridge around official DART + KRX APIs.
- Good reference for corp-code lookup, stock-code market resolution, and
  disclosure/document handling.
do_not_adopt_whole:
- It is an MCP/TypeScript delivery package, not a drop-in module for the
  current FastAPI web stack.
safe_use:
- Reuse request/contract ideas for official-lane adapters and operator-side
  evidence fetches.
local_checkout:
- .workbench/external/news-project-research/korea-stock-mcp
```

### 5. `RealYoungk/openkrx-mcp`

```text
verdict: krx_breadth_extension_reference
why:
- Wraps a wider KRX Open API surface than our immediate news need:
  indices, stocks, ETP, bonds, derivatives, commodities, ESG.
- Useful if we later want market-state context around news, not just issuer
  events.
do_not_adopt_whole:
- It is market-data oriented, not news/disclosure oriented, and still depends
  on KRX API-key issuance.
safe_use:
- Selectively absorb KRX endpoint inventory if we want sector/market context
  beside event summaries.
local_checkout:
- .workbench/external/news-project-research/openkrx-mcp
```

### 6. `whdrnr2583-cmd/koreanpulse`

```text
verdict: idea_mine_for_translation_alerting_and_sector_news
why:
- Good design reference for RSS-first discipline, industry keyword
  classification, English translation caching, and alert formatting.
- Shows a viable way to separate raw filings from higher-value classified
  signals such as activist or foreign-holder monitoring.
do_not_adopt_whole:
- Product shape is MCP + hosted translation + SaaS alerting, which is broader
  than the current KIWOM site need.
safe_use:
- Reuse source-governance rules, RSS-first sourcing, sector taxonomy ideas,
  and optional future watchlist-alert formatting.
local_checkout:
- .workbench/external/news-project-research/koreanpulse
```

## Chosen Product Direction

- Do not start with a fake standalone news page.
- Do not replace the current backend with an external news microservice.
- Do not mix unverified scraped headlines directly into live execution rules.
- Start by exposing the evidence that already exists in the operator watchlist flow.
- Promote official disclosure/exchange evidence above generic headlines whenever the two disagree.
- Treat public `/news` as a later packaging layer, not the core implementation.

## Integration Modes Considered

### Mode A: backend-embedded event enrichment

- Shape:
  keep all news/disclosure collection behind the current FastAPI event service
  boundary and enrich existing scanner, stock-detail, and long-term payloads.
- Pros:
  fastest path to real user value, no second runtime, easiest contract control.
- Cons:
  more pressure on the existing app process if headline collection grows.
- Decision:
  **choose first**.

### Mode B: sidecar collector service

- Shape:
  add a separate collector/normalizer service that feeds cached event payloads
  into the main KIWOM app.
- Pros:
  clearer isolation if source count or crawling complexity becomes large.
- Cons:
  duplicates infra too early and risks becoming a second product.
- Decision:
  **defer unless headline lane outgrows the current service boundary**.

### Mode C: static snapshot export for public surfaces

- Shape:
  keep live collection local/internal, then export trusted event summaries into
  public-web snapshot JSON for read-only hosting.
- Pros:
  aligns with the existing public-web deployment pattern and avoids fake
  real-time promises.
- Cons:
  public freshness is bounded by export cadence.
- Decision:
  **use for public surfaces once the internal evidence model is stable**.

### Mode D: hosted translator / watchlist alert layer

- Shape:
  separate translation, notification, and optional cross-device alert delivery
  from the core site.
- Pros:
  useful later for multilingual summaries and proactive watchlist alerts.
- Cons:
  adds operational and billing complexity far beyond the immediate site need.
- Decision:
  **treat as a later optional layer, not phase-1 scope**.

## Phase Plan

### Task 1: Ship local scanner watchlist event context first

**Files:**
- Modify: `KIWOMWEB/src/pages/public-safe/ScanPage.tsx`
- Modify: `KIWOMWEB/src/types/scan.ts`
- Verify: `platform/api/api_server.py`

- [ ] Show `last_event_summary`, direction/severity, and freshness in the local watchlist tab.
- [ ] Add drill-in affordances that open stock detail or issue detail instead of a detached news modal.
- [ ] Keep this read-only and explanation-first.

### Task 2: Extend stock detail contracts and shared UI

**Files:**
- Modify: `platform/api/public_api.py`
- Modify: `ui-shared/types/publicStocks.ts`
- Modify: `ui-shared/adapters/publicReadModels.ts`
- Modify: `ui-shared/components/PublicStockDetailWorkspace.tsx`
- Modify: `KIWOMWEB/src/pages/public-safe/StockDetailPage.tsx`
- Modify: `public-web/src/pages/public/StockDetailPage.tsx`

- [ ] Add stock-level event/disclosure fields to the shared stock detail contract.
- [ ] Render a compact evidence panel with direct, sector, and macro event groups.
- [ ] Show source type, freshness, and official-vs-headline distinction clearly.

### Task 3: Make long-term tabs catalyst-aware

**Files:**
- Modify: `platform/api/public_api.py`
- Modify: long-term summary/taxonomy projection files under `public-web/public/data/`
- Modify: long-term pages in `public-web` and `KIWOMWEB` as needed

- [ ] Fill `news_topics` or a better named catalyst field from trusted event summaries.
- [ ] Map industry/theme evidence into the existing long-term flow view instead of adding a separate news page inside long-term.
- [ ] Keep the evidence tied to industry states, not generic article lists.

### Task 4: Strengthen the headline lane only after core surfaces work

**Files:**
- Modify: `domains/events/watchlist_event_service_application.py`
- Add tests around provider behavior if new scrapers are introduced

- [ ] Evaluate whether Google RSS alone is too weak for Korean-market usefulness.
- [ ] If needed, selectively port scraper logic from `krx-news-rest-api` for Naver/Hankyung/TheBell coverage.
- [ ] Keep the provider behind the existing event service boundary; do not add a second standalone runtime by default.

### Task 5: Productize public `/news` only after the evidence model is proven

**Files:**
- Modify: `public-web/src/pages/public/NewsPage.tsx`
- Modify: `public-web/src/app/AppLayout.tsx`
- Modify: public API/static snapshot support only if needed

- [ ] Reframe `/news` as a curated market memo or event board backed by the proven evidence model.
- [ ] Prioritize issuer events, industry catalysts, and practical watchlist follow-ups over generic article feeds.
- [ ] Keep the page useful even when headline collection is sparse.

## Validation Gates

- Local operator validation:
  the watchlist and stock detail pages must answer "why should I care now?" without opening another tool.
- Public validation:
  the public surface must improve search or interpretation, not drift into advisory or fake-real-time copy.
- Source validation:
  every surfaced item must preserve source type, timestamp/freshness, and whether it came from official or headline lanes.
- Safety validation:
  no live order, broker, or autotrade path should change from this work without a separate approved plan.

## Execution Readiness Ranking

- `Phase 1 local watchlist`: highest readiness
  - backend data already exists
  - frontend type mostly exists
  - immediate operator value
- `Phase 2 shared stock detail`: second readiness
  - strongest medium-term product value
  - blocked mainly by shared contract work, not by missing source logic
- `Phase 3 long-term catalyst mapping`: third readiness
  - strong fit, but the current topic contract is too weak and should be upgraded
- `Phase 5 public /news`: lowest readiness
  - easiest place to fake usefulness and should wait for the prior phases

## Tab Priority Score Summary

| tab | user_value_now | readiness | fake_value_risk | implementation note |
|---|---:|---:|---:|---|
| local `/scanner` | 5 | 5 | 1 | start here |
| local `/stocks/:code` | 5 | 4 | 1 | second major surface |
| local/public `/longterm` | 4 | 3 | 2 | third after contract upgrade |
| public `/scanner` | 3 | 3 | 3 | light context only |
| public `/simulation` | 2 | 2 | 3 | context later only |
| public `/methodology` | 2 | 4 | 1 | explanation only |
| local `/autotrade` | 2 | 2 | 4 | guarded warning consumer only |
| public `/news` | 2 | 1 | 5 | last |

## File Ownership Shortlist

- Local watchlist UI:
  - `KIWOMWEB/src/pages/public-safe/ScanPage.tsx`
  - `KIWOMWEB/src/types/scan.ts`
- Shared stock detail contract/UI:
  - `platform/api/public_api.py`
  - `ui-shared/types/publicStocks.ts`
  - `ui-shared/adapters/publicReadModels.ts`
  - `ui-shared/components/PublicStockDetailWorkspace.tsx`
  - `public-web/src/pages/public/StockDetailPage.tsx`
  - `KIWOMWEB/src/pages/public-safe/StockDetailPage.tsx`
- Long-term catalyst contract:
  - `ui-shared/types/publicLongterm.ts`
  - `ui-shared/adapters/publicReadModels.ts`
  - `platform/api/public_api.py`
  - `public-web/public/data/longterm-*.json`

## External Reuse Shortlist

- `OpenDartReader`
  - borrow corp-code cache and DART helper patterns
  - best for official stock-detail/long-term enrichment
- `korea-stock-mcp`
  - borrow exact-then-partial corp matching UX and split DART/KRX request ideas
  - best for official-lane adapter ergonomics
- `krx-news-rest-api`
  - borrow KIND today-disclosure POST pattern and optional Naver scraper ideas
  - best for headline-lane strengthening if Google RSS proves weak
- `krx-kind-data-api`
  - borrow catalog-style KIND screen wrapper ideas
  - best for exchange-side supplement work
- `koreanpulse`
  - borrow RSS-first source governance and lightweight industry classification
  - best for long-term catalyst/topic shaping
- `openkrx-mcp`
  - borrow KRX endpoint inventory only
  - best for later market-context badges, not first-pass news

## Recommended First Execution Slice

1. Surface the existing watchlist event summary in local `/scanner`.
2. Add the stock-detail evidence panel through shared contracts.
3. Revisit long-term catalyst mapping after the first two surfaces prove useful.

This ordering gives the fastest real-user value because the backend already has most of the needed event payload for the local operator flow.
