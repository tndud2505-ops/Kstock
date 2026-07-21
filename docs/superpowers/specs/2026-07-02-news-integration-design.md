# News Integration Design

**Date:** 2026-07-02

**Status:** draft for user review

## Goal

Turn the current event/disclosure capabilities into a practical KIWOM news
layer that improves real site usage across local operator tabs and public
read-only tabs without pretending to be a standalone real-time news terminal.

## Why This Change Exists

The repository already has:

- a real local watchlist issue/signal pipeline
- event summarization into `direct`, `sector`, and `macro` buckets
- a public `/news` route that is still placeholder-only
- long-term surfaces that already want catalyst-style evidence

What it does **not** have yet is a productized news experience that helps a
user answer:

- `지금 이 종목을 왜 더 봐야 하지?`
- `이 산업 흐름이 뉴스/공시와 맞물려서 좋아지는 중인가?`
- `공식 공시인지 그냥 기사 헤드라인인지 믿을 수 있게 구분되나?`

The safest path is to improve these answers inside the tabs users already use,
instead of launching a generic news page first.

## Current Evidence From The Codebase

### Confirmed Backend Facts

- `domains/events/watchlist_event_service_application.py` already builds stock
  event payloads from a provider boundary and attaches event summaries to
  watchlist items.
- `domains/events/event_summary_domain.py` already normalizes events into:
  - `last_event_summary`
  - `direct_events`
  - `sector_events`
  - `macro_events`
  - `top_risks`
  - `top_catalysts`
- `platform/api/api_server.py` already exposes:
  - `GET /api/watchlist/{user_id}/signals`
  - `GET /api/watchlist/{user_id}/issues`
- The current event provider is `GoogleNewsRssProvider`.

### Confirmed Frontend Facts

- `KIWOMWEB/src/pages/public-safe/ScanPage.tsx` already loads watchlist signal
  rows but does not visually center event context yet.
- `KIWOMWEB/src/types/scan.ts` already includes fields such as
  `last_event_summary`, `event_direction`, `event_severity`, and
  `event_updated_at`.
- `ui-shared/components/PublicStockDetailWorkspace.tsx` has room for an
  additional evidence section but currently only focuses on score, chart, and
  reasons.
- `public-web/src/pages/public/NewsPage.tsx` is still placeholder text.
- `platform/api/public_api.py` does not yet expose stock-detail event groups to
  shared public contracts.
- Long-term public taxonomy still serializes `news_topics: []` in current
  snapshots.

## Product Decision

Use **operator-first embedded news enrichment**.

This means:

- news/disclosure stays behind the current backend event service boundary
- the first user-facing surfaces are local `/scanner` and stock detail
- public `/longterm` comes before public `/news`
- official evidence is always ranked above generic headlines
- no live order, broker, or autotrade rule changes happen in v1

This is the safest path because the current repo already contains useful event
payloads, and the operator tabs already have the right decision-making
placement.

## Source Hierarchy

### Official Lane

The official lane exists to answer `can I trust this enough to influence
review, caution, or explanation?`

Priority order:

1. `OpenDART`
2. `KIND`
3. KRX official market-context APIs when needed for market state

Why:

- `OpenDART` explicitly provides disclosure originals, major disclosures, and
  financial data in a developer-friendly API contract.
- `KIND` is a canonical listed-company disclosure channel and useful for
  exchange-side confirmation.
- `KRX Open API` is more useful for market-state context than for issuer-news
  productization and requires credentialed signup.

### Headline Lane

The headline lane exists to answer `what changed around this stock or industry
that is not yet a formal filing?`

Priority order for v1:

1. existing `Google News RSS`
2. selective Korean-market RSS or scraper additions only if usefulness is weak

Rules:

- headlines do not outrank official filings
- headlines must preserve source and freshness
- do not silently upgrade scraped headlines into execution behavior

## Tab Role Design

### Local Operator Web

#### `/scanner`

This is the first insertion point.

Why:

- the operator is already screening and prioritizing names here
- watchlist signal payloads already contain event summaries
- this tab can answer `which watchlist names need my attention first?`

Required v1 behavior:

- show a compact event summary beside watchlist rows
- show severity/direction/freshness
- give a clear drill-in path to stock detail or issue detail

#### `/stocks/:code`

This is the primary per-name evidence view.

Required v1 behavior:

- show grouped event evidence:
  - direct
  - sector
  - macro
- distinguish `official` vs `headline`
- show timestamps and a small source label

#### `/longterm`

This is the right place for catalyst and industry-flow evidence, but only after
the first two surfaces prove valuable.

Required v1 behavior:

- connect industry/theme states to catalyst topics
- avoid generic article list UI
- keep evidence tied to long-term state interpretation

#### `/autotrade`

This should not become a feed.

Required v1 behavior:

- at most consume trusted caution or blocker summaries later
- never surface noisy generic headlines as trading blockers by default

### Public Web

#### `/scanner`

Public scanner should gain only lightweight context later.

It remains a search/comparison surface, not a public news dashboard.

#### `/simulation`

Simulation may reference regime/context later, but it should not own the news
story.

#### `/longterm`

This is the best public destination for catalyst-aware evidence once internal
evidence grouping is stable.

#### `/methodology`

Methodology can explain how evidence is used, but should not host live news.

#### `/news`

This is a later packaging surface, not the first implementation target.

It should exist only after the system can already produce trustworthy issuer
and sector summaries elsewhere.

## Tab Applicability Scorecard

Scoring rule:

- `user_value_now`
  - 1 = weak
  - 5 = very strong
- `implementation_readiness`
  - 1 = heavy missing pieces
  - 5 = nearly ready now
- `fake_value_risk`
  - 1 = low risk of empty/fake usefulness
  - 5 = high risk of becoming cosmetic noise

### Local Operator Tabs

| tab | role | user_value_now | implementation_readiness | fake_value_risk | recommended_news_strength | why |
|---|---|---:|---:|---:|---|---|
| `/scanner` | first triage / prioritization | 5 | 5 | 1 | strong | watchlist event payload already exists and this is where attention ordering happens |
| `/stocks/:code` | per-name evidence drill-in | 5 | 4 | 1 | strong | best place for grouped direct/sector/macro evidence |
| `/longterm` | industry/theme catalyst interpretation | 4 | 3 | 2 | medium-strong | good product fit, but current topic contract is still weak |
| `/autotrade` | execution control and runtime state | 2 | 2 | 4 | weak/guarded | should consume trusted warnings only, not become a feed |

### Public Tabs

| tab | role | user_value_now | implementation_readiness | fake_value_risk | recommended_news_strength | why |
|---|---|---:|---:|---:|---|---|
| `/scanner` | search/comparison entry | 3 | 3 | 3 | light | useful only as context, not as the main story |
| `/simulation` | replay / validation | 2 | 2 | 3 | light | context can help later, but it does not own the news question |
| `/longterm` | industry catalyst and theme research | 4 | 3 | 2 | medium-strong | strongest public research fit once catalyst topics are real |
| `/methodology` | explanation / onboarding | 2 | 4 | 1 | explanatory only | can explain evidence usage but should not show live feeds |
| `/news` | packaging layer / memo board | 2 | 1 | 5 | defer | easiest surface to fake usefulness before the core evidence model is ready |

### Priority Order Derived From The Scorecard

1. local `/scanner`
2. local `/stocks/:code`
3. public/local `/longterm`
4. public `/scanner` light context
5. public `/news`

This ranking is why the project should not start with the placeholder public
news page.

## Rendered UI Observations

Verified against the local running pages on 2026-07-02:

- local scanner:
  `http://127.0.0.1:5173/scanner`
- local stock detail:
  `http://127.0.0.1:5173/stocks/005930`
- local long-term:
  `http://127.0.0.1:5173/longterm`
- public long-term:
  `http://127.0.0.1:5174/longterm`
- public news:
  `http://127.0.0.1:5174/news`

### Local `/scanner`

- The screen is already a dense triage table with score, pattern, strategy,
  detail, and watchlist actions.
- This confirms news belongs as a compact secondary cue, not a new large card
  block above the table.
- Best insertion shape:
  watchlist-only secondary summary line or a dedicated compact evidence column.

### Local `/stocks/:code`

- The page already has a strong lower evidence area under metrics and chart:
  current strip + `필터 근거`.
- This confirms grouped event evidence can live below the chart without
  disrupting the top metrics block.
- Best insertion shape:
  one compact evidence panel after the existing reason list region.

### Local `/longterm`

- The page is already a table-and-comparison interpretation surface, not a
  feed surface.
- This confirms catalyst topics should be attached to industry interpretation
  blocks, not rendered as article streams.

### Public `/longterm`

- The public page mirrors the same interpretation-first structure as local
  long-term.
- This confirms a future public catalyst layer should stay explanatory and tied
  to industry states.

### Public `/news`

- The page is still effectively empty (`준비중입니다.`).
- This confirms it has the highest fake-value risk and should stay last in the
  rollout order.

## Alternatives Considered

### Option A: Embed news into the current backend and tabs

Recommended.

Pros:

- fastest path to real value
- reuses existing event pipeline
- no second runtime
- easiest trust-boundary control

Cons:

- backend event service grows in responsibility

### Option B: Build a separate news collector sidecar first

Rejected for now.

Pros:

- stronger isolation if source complexity grows

Cons:

- duplicates infrastructure too early
- delays user value
- risks creating a second product before the first one is useful

### Option C: Build public `/news` first and backfill the rest later

Rejected.

Pros:

- visible public artifact quickly

Cons:

- highest risk of fake usefulness
- weakest alignment with actual operator needs
- likely to ship generic article lists instead of decision-helping evidence

## External GitHub Reference Decision

These repos were reviewed as source material, not default dependencies.

### `FinanceData/OpenDartReader`

Use for:

- corp-code resolution patterns
- DART helper ergonomics
- official-lane utility ideas

Do not use it as:

- a whole-project takeover

Exact reusable ideas:

- `opendartreader/dart.py`
  - same-day corp-code cache lifecycle
  - multi-entry corp lookup by name / stock code / corp code
- `opendartreader/dart_list.py`
  - `corpCode.xml` and `list.json` access patterns
- `opendartreader/dart_utils.py`
  - attachment/sub-document lookup ideas for later deep-dive disclosure UX

### `younghwan91/krx-news-rest-api`

Use for:

- selective scraper/source ideas
- source-specific parsing patterns

Do not use it as:

- a second FastAPI/Redis scheduler product inside this repo

Exact reusable ideas:

- `src/krx_news_api/scrapers/kind.py`
  - practical KIND today-disclosure POST pattern
  - table-row parsing and ticker extraction heuristics
- `src/krx_news_api/scrapers/dart.py`
  - recent disclosure window paging around `list.json`
- `src/krx_news_api/scrapers/naver.py`
  - Naver Finance news category splits and EUC-KR parsing

Do not import:

- Redis-first cache architecture
- standalone scheduler ownership
- whole REST product shell

### `beaten-by-the-market/krx-kind-data-api`

Use for:

- KIND endpoint and parsing reference

Do not use it as:

- a blind official replacement layer

Exact reusable ideas:

- `krx_kind_data_api/client.py`
  - catalog-driven KIND endpoint fetch wrapper
  - session-friendly transport abstraction for `.do` screens

### `jjlabsio/korea-stock-mcp`

Use for:

- DART/KRX request-contract reference
- market-type and code-resolution ideas
- disclosure document handling patterns

Do not use it as:

- a direct stack transplant, because it is an MCP/TypeScript delivery package

Exact reusable ideas:

- `src/dart/get-corp-code.ts`
  - exact-then-partial corp-name matching UX
  - retry guidance from corp-name search to stock-code search
- `src/dart/corp-code-proxy.ts`
  - compact corp-code distribution shape and timeout handling
- `src/utils/request.ts`
  - simple split between DART request auth and KRX request auth

Do not import:

- MCP transport/product shell
- public proxy dependency as a hard production requirement

### `RealYoungk/openkrx-mcp`

Use for:

- KRX market-context expansion later
- index/sector context around news if needed

Do not use it as:

- the core issuer-news product path

Exact reusable ideas:

- `src/openkrx_mcp/server.py`
  - inventory map for KRX market-context endpoints
  - clean separation of tool families by market domain

### `whdrnr2583-cmd/koreanpulse`

Use for:

- RSS-first discipline
- industry keyword taxonomy ideas
- translation caching and alert formatting concepts

Do not use it as:

- a direct product import, because its hosted translation and alerting shape is
  larger than the current scope

Exact reusable ideas:

- `src/koreanpulse/news.py`
  - RSS-first over HTML-scrape discipline
  - small keyword-based industry classifier as a practical v1 bridge
- `src/koreanpulse/sources.py`
  - source registry with attribution, robots-check date, and rate-limit hints
- `src/koreanpulse/server.py`
  - explicit distinction between industry-news search and filing-monitor tools

Do not import:

- hosted translation dependency
- license/paywall workflow
- SaaS alerting product assumptions

## System Design

### Boundary

Keep one central news/event boundary:

- collection/provider layer:
  `domains/events/watchlist_event_service_application.py`
- summarization layer:
  `domains/events/event_summary_domain.py`
- API projection layers:
  `platform/api/api_server.py`
  `platform/api/public_api.py`

Do not add a second parallel news stack for v1.

### Data Model Direction

Every surfaced event item should be able to carry:

- `scope`
  - direct
  - sector
  - macro
- `source_type`
  - official
  - headline
- `source_name`
- `published_at` or equivalent freshness timestamp
- `severity`
- `direction`
- `summary`
- optional external link if safely available

### API Projection Direction

#### Local watchlist payload

Already close to usable.

Need UI-first projection, not major backend redesign.

#### Stock detail payload

Add shared stock-detail event group fields so both `KIWOMWEB` and
`public-web` can render the same evidence model.

Suggested top-level additions:

```json
{
  "event_summary": {
    "last_event_summary": "실적 가이던스 상향",
    "event_direction": "positive",
    "event_severity": "high",
    "event_updated_at": "2026-07-02T09:12:00+09:00"
  },
  "event_groups": {
    "direct_events": [],
    "sector_events": [],
    "macro_events": []
  },
  "event_meta": {
    "official_count": 2,
    "headline_count": 3
  }
}
```

#### Long-term taxonomy payload

Replace empty `news_topics` with a catalyst-aware structure once event mapping
is stable.

Suggested direction:

```json
{
  "catalyst_topics": [
    {
      "topic_key": "semiconductor_hbm",
      "label": "HBM 투자 확대",
      "source_type": "headline",
      "industry_keys": ["semiconductor", "semicon_equipment"],
      "freshness": "recent"
    }
  ]
}
```

This is better than a naked string list because the UI can connect topic,
industry, and source trust level.

## Implementation Readiness Matrix

### Highest-readiness surface: local `/scanner` watchlist

- Why ready:
  - API already returns `last_event_summary`
  - local type already accepts summary fields
  - user workflow value is immediate
- Needed source lane:
  - official optional
  - headline already usable
- Main files:
  - `KIWOMWEB/src/pages/public-safe/ScanPage.tsx`
  - `KIWOMWEB/src/types/scan.ts`
  - verify only:
    `platform/api/api_server.py`
- Main risk:
  UI clutter if the event block becomes article-like instead of priority-like

### Second-readiness surface: shared stock detail

- Why ready:
  - shared stock-detail workspace already exists
  - backend event payload model already exists in another lane
- Missing piece:
  shared/public stock-detail contract does not yet carry event groups
- Needed source lane:
  official + headline split required
- Main files:
  - `platform/api/public_api.py`
  - `ui-shared/types/publicStocks.ts`
  - `ui-shared/adapters/publicReadModels.ts`
  - `ui-shared/components/PublicStockDetailWorkspace.tsx`
  - `public-web/src/pages/public/StockDetailPage.tsx`
  - `KIWOMWEB/src/pages/public-safe/StockDetailPage.tsx`
- Main risk:
  mixing operator-grade event payload into a public contract without a clear
  source-trust model

### Third-readiness surface: public/local long-term catalyst layer

- Why not first:
  - conceptually strong product fit
  - contract shape still too empty today
- Missing piece:
  `news_topics` is currently an empty placeholder and too weak as a final model
- Needed source lane:
  official catalyst + selective sector headline bridge
- Main files:
  - `platform/api/public_api.py`
  - `ui-shared/types/publicLongterm.ts`
  - `ui-shared/adapters/publicReadModels.ts`
  - long-term page components in `public-web` and `KIWOMWEB`
  - static snapshot JSON under `public-web/public/data/`
- Main risk:
  inventing vague topic strings that are not grounded enough to help decisions

### Lowest-readiness surface: public `/news`

- Why last:
  - current route is placeholder-only
  - easiest place to fake usefulness
  - weakest immediate operator value
- Needed source lane:
  both official and headline, already proven elsewhere first
- Main files:
  - `public-web/src/pages/public/NewsPage.tsx`
  - `public-web/src/app/AppLayout.tsx`
  - optional public snapshot/API support
- Main risk:
  becoming a generic article page disconnected from the actual KIWOM product

## File Ownership Map

### Backend truth

- `domains/events/watchlist_event_service_application.py`
  - source/provider boundary
  - event enrichment entry point
- `domains/events/event_summary_domain.py`
  - normalized event grouping and summary shape
- `platform/api/api_server.py`
  - local/operator routes already exposing watchlist event payloads
- `platform/api/public_api.py`
  - public/shared projection bottleneck for stock detail and long-term

### Shared contract layer

- `ui-shared/types/publicStocks.ts`
  - stock-detail event contract must be introduced here
- `ui-shared/types/publicLongterm.ts`
  - long-term catalyst/topic contract should evolve here
- `ui-shared/adapters/publicReadModels.ts`
  - normalization boundary for both public-web and local shared rendering
- `ui-shared/components/PublicStockDetailWorkspace.tsx`
  - single best shared UI insertion point for grouped event evidence

### Local app layer

- `KIWOMWEB/src/pages/public-safe/ScanPage.tsx`
  - phase-1 operator watchlist presentation
- `KIWOMWEB/src/pages/public-safe/StockDetailPage.tsx`
  - local shared stock-detail consumer
- `KIWOMWEB/src/types/scan.ts`
  - local watchlist signal typing already close to sufficient

### Public app layer

- `public-web/src/pages/public/StockDetailPage.tsx`
  - public shared stock-detail consumer
- `public-web/src/pages/public/NewsPage.tsx`
  - final packaging layer only
- `public-web/public/data/*.json`
  - static export path for public read-only freshness

## Practical Integration Modes Ranked

### Rank 1: shared evidence in existing tabs

Best fit for this repo now.

- Outcome:
  users get better decisions inside scanner, stock detail, and long-term
- Infra cost:
  low
- Trust quality:
  high if official-vs-headline split is kept

### Rank 2: static public memo layer fed from internal summaries

Good second move after tabs work.

- Outcome:
  public users get curated summaries without fake real-time claims
- Infra cost:
  moderate
- Trust quality:
  good if snapshot timing stays explicit

### Rank 3: sidecar collector or hosted alerting product

Later only.

- Outcome:
  cross-device alerts and richer ingestion
- Infra cost:
  high
- Trust quality:
  depends on source governance and ops maturity

## Tab-Specific Anti-Goals

### Do not do this in `/scanner`

- no article-card wall
- no long summaries that hide ranking usefulness
- no mixed official/headline styling without labels

### Do not do this in `/stocks/:code`

- no generic `관련 뉴스` dump without scope grouping
- no hiding direct issuer events inside the same style as macro chatter

### Do not do this in `/longterm`

- no loose topic strings without industry linkage
- no headline list that ignores the long-term state model

### Do not do this in `/autotrade`

- no raw media feed
- no scraped headline directly mutating execution decisions

### Do not do this in public `/news`

- no fake live newsroom framing
- no page that exists only because `/news` sounds expected

## External Reuse Matrix

### For official issuer evidence

- primary candidate:
  `OpenDartReader`
- secondary candidate:
  `korea-stock-mcp`
- apply to:
  stock detail, long-term catalyst layer
- not first needed for:
  local watchlist summary UI, because headline-based summaries already exist

### For exchange disclosure supplementation

- primary candidate:
  `krx-kind-data-api`
- secondary candidate:
  `krx-news-rest-api` KIND scraper
- apply to:
  official-lane strengthening when DART alone misses exchange-facing context
- caution:
  keep KIND as supplement, not primary public contract

### For Korean headline breadth

- primary candidate:
  `krx-news-rest-api` Naver/Korean media scrapers
- secondary candidate:
  `koreanpulse` RSS-first source registry
- apply to:
  watchlist and long-term context after core surfaces work
- caution:
  no new standalone runtime by default

### For market-state context around news

- primary candidate:
  `openkrx-mcp`
- apply to:
  later regime/context badges for sectors or market mood
- caution:
  not a substitute for issuer-news evidence

## UI Design

### Local `/scanner` watchlist

Add a small secondary evidence block per watchlist row or in a dedicated
column.

Display rules:

- first line: `last_event_summary`
- second line: severity/direction/freshness
- optional tag: `공식` or `헤드라인`

The UI should feel like prioritization context, not a mini article card.

### Stock detail evidence panel

Add one compact panel below metrics/chart or inside the lower secondary area.

Sections:

1. `지금 보는 이유`
   - latest summary
   - risk/catalyst highlights
2. `직접 이벤트`
3. `산업 이벤트`
4. `시장/매크로`

The panel must stay concise and grouped. Avoid long prose blocks.

### Public long-term catalyst layer

Show catalyst chips or grouped notes near industry state views.

Do not render an infinite news list. The point is interpretation support.

## Error Handling

### Missing headline data

- show `최근 헤드라인 없음`
- do not imply a system failure if official lane still exists

### Missing official data

- show explicit `공식 공시 근거 없음`
- do not silently backfill the same trust role with generic news

### Stale data

- surface freshness state instead of pretending it is current
- public static exports must clearly reflect snapshot timing

### Provider/source failure

- degrade to the last valid summary if available
- preserve source/freshness metadata
- avoid blocking scanner or stock detail rendering completely

## Validation

### Product validation

The result is successful only if:

- local watchlist can explain why a name deserves attention now
- stock detail can separate direct vs sector vs macro evidence
- public surfaces do not overclaim live/news certainty

### Safety validation

The result is successful only if:

- broker, order, and autotrade behavior remain unchanged
- official-vs-headline distinction is preserved end-to-end

### Source validation

The result is successful only if:

- each surfaced event can be traced to a source class
- freshness is visible
- official evidence is never visually collapsed into generic headline text

### Engineering validation

Minimum verification scope for implementation:

- focused API contract tests for new event fields
- frontend type/build verification for shared stock-detail contract changes
- rendered local watchlist verification if runtime is available
- rendered stock detail verification if runtime is available

## Rollout Plan

### Phase 1

Expose existing watchlist event context in local `/scanner`.

### Phase 2

Extend shared stock-detail contracts and render grouped evidence panels.

### Phase 3

Map event summaries into long-term catalyst/topic structures.

### Phase 4

Strengthen the headline lane only if Google RSS proves insufficient.

### Phase 5

Productize public `/news` as a curated event board after the first four phases
are already useful.

## Non-Goals For V1

- building a separate news microservice
- live push alerts
- hosted translation infrastructure
- generic public article feed
- direct trading-rule changes based on scraped headlines
- full autonomous recommendation changes from this work alone

## Recommended Next Step

Proceed with implementation planning for **Phase 1 + Phase 2 together**, but
execute them in order:

1. local watchlist event visibility
2. shared stock-detail event contract

This keeps the first deliverable small while avoiding a dead-end local-only UI
that cannot graduate into the shared/public model later.
