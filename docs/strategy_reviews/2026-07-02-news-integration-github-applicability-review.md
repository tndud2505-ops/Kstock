# 2026-07-02 News Integration GitHub Applicability Review

## Scope

- Goal: review practical GitHub projects that can strengthen KIWOM's news,
  disclosure, and catalyst surfaces without faking usefulness or changing live
  broker/autotrade behavior first.
- Review lens:
  - local operator value
  - public product fit
  - official-source trust alignment
  - reuse-by-piece instead of whole-project adoption
- Source policy:
  - local repo code/docs for current-state facts
  - cloned repository code and GitHub metadata for external-project facts

## Current KIWOM Facts

### Confirmed From Code

- `platform/api/api_server.py` already serves watchlist event data through
  `GET /api/watchlist/{user_id}/signals` and
  `GET /api/watchlist/{user_id}/issues`.
- `domains/events/event_summary_domain.py` already groups event evidence into
  `direct_events`, `sector_events`, and `macro_events`.
- `KIWOMWEB/src/types/scan.ts` already accepts `last_event_summary` on local
  watchlist rows.
- `platform/api/public_api.py` still leaves public long-term `news_topics` as
  empty and does not project grouped event payloads into public/shared stock
  detail.
- `public-web/src/pages/public/NewsPage.tsx` is still a placeholder.

### Confirmed From Docs

- `docs/process/modules/public-web-service/ROLE.md` says the public service
  owns market/news entry points, stock search, stock detail snapshots, and
  long-term research, but remains read-only.
- `docs/process/modules/web-frontend/ROLE.md` says local public-safe truth is
  `/scanner`, `/longterm`, and `/stocks/:code`, while `/autotrade` stays
  operator-only.

### Inference

- The repo already has enough event infrastructure to improve real usage
  without building a generic public news page first.
- The most valuable gap is projection and UI insertion, not raw source count
  alone.

## Runtime Evidence Snapshot

### Confirmed From Current API Responses

- Local watchlist signals at
  `http://127.0.0.1:8000/api/watchlist/default/signals?use_sample_data=true`
  currently return event-facing fields such as:
  - `last_event_summary`
  - `event_direction`
  - `event_severity`
  - `event_updated_at`
  - `top_risks`
  - `top_catalysts`
- Local watchlist issues at
  `http://127.0.0.1:8000/api/watchlist/default/issues?use_sample_data=true&max_age_minutes=30`
  currently return grouped event payloads including:
  - `direct_events`
  - `sector_events`
  - `macro_events`
  - `top_risks`
  - `top_catalysts`
  - mixed `disclosure` and `news` sources inside one issue bundle
- Public stock detail at `http://127.0.0.1:8100/api/stocks/005930` currently
  returns score/chart context but no grouped event/news payload.
- Public long-term taxonomy at
  `http://127.0.0.1:8100/api/longterm/taxonomy` currently returns
  `news_topics_count = 0`.

### What This Proves

- Local/operator watchlist news is not a speculative future idea. The backend
  already emits meaningful event payloads.
- Public stock detail and long-term surfaces are still projection-limited, not
  source-limited.
- The first real product win is therefore UI/contract exposure of existing
  payloads, not a brand-new public news page.

## Rendered UI Evidence

### Confirmed From Live Pages

- local `/scanner` is already a dense prioritization table. That makes it the
  right place for compact watchlist event cues and the wrong place for a feed
  block.
- local `/stocks/:code` already has a natural lower evidence area under the
  chart and metrics, making it the best place for grouped event panels.
- local/public `/longterm` already behaves like an interpretation board rather
  than a feed, which supports catalyst/topic integration instead of article
  lists.
- public `/news` is still effectively empty, confirming that starting there
  would maximize fake-value risk.

## Downloaded GitHub Projects

Local research checkout root:

- `.workbench/external/news-project-research/`

Downloaded projects:

- `younghwan91/krx-news-rest-api`
- `FinanceData/OpenDartReader`
- `beaten-by-the-market/krx-kind-data-api`
- `jjlabsio/korea-stock-mcp`
- `RealYoungk/openkrx-mcp`
- `whdrnr2583-cmd/koreanpulse`

## Reviewed GitHub Projects

### 1. `FinanceData/OpenDartReader`

```text
verdict: highest-value official-lane helper
github_metadata:
- stars: 461
- updated_at: 2026-07-01
- language: Python
- license: MIT
confirmed_from_code:
- Maintains a corp-code cache lifecycle in `opendartreader/dart.py`.
- Wraps DART `corpCode.xml`, `list.json`, `company.json`, and document helpers.
- Supports attachment/sub-document discovery for deeper filing inspection.
confirmed_from_local_fit:
- KIWOM still needs stronger official issuer/disclosure enrichment for shared
  stock detail and long-term catalyst layers.
not_confirmed:
- Exact operational fit for our current event-service boundary without a small
  wrapper layer.
failure_modes:
- Pulling in too much library surface when we only need corp lookup and filing
  helpers.
safe_first_use:
- Reuse corp-code caching and lookup patterns only.
- Keep it behind our existing event/disclosure boundary.
recommended_next_action:
- Use as the primary reference for official issuer evidence enrichment.
```

Why it helps now:

- Best official-lane fit for turning public/shared stock detail into a real
  disclosure-aware surface.
- Strongest path to making `official` evidence more concrete than RSS headlines.

Project:

- [FinanceData/OpenDartReader](https://github.com/FinanceData/OpenDartReader)

### 2. `jjlabsio/korea-stock-mcp`

```text
verdict: best adapter-ux reference
github_metadata:
- stars: 151
- updated_at: 2026-07-02
- language: TypeScript
- license: ISC
confirmed_from_code:
- `src/dart/get-corp-code.ts` uses exact-then-partial corp-name matching and
  gives a good fallback message to retry with stock code.
- `src/dart/corp-code-proxy.ts` shows a compact corp-code distribution shape
  plus timeout handling.
- `src/utils/request.ts` cleanly separates DART and KRX request auth.
confirmed_from_local_fit:
- KIWOM needs better corp-code resolution and cleaner official-lane adapter
  ergonomics, especially if stock detail begins pulling official issuer data.
not_confirmed:
- Whether a public corp-code proxy pattern is needed inside this repo at all.
failure_modes:
- Copying the MCP shell or public proxy dependency instead of the small useful
  parts.
safe_first_use:
- Reuse corp matching UX and request split patterns only.
- Keep our runtime as FastAPI, not MCP.
recommended_next_action:
- Use as the main ergonomics reference for official-lane adapter behavior.
```

Why it helps now:

- It is not the deepest source of filing data, but it gives the best small UX
  ideas for resolving Korean company identity cleanly.

Project:

- [jjlabsio/korea-stock-mcp](https://github.com/jjlabsio/korea-stock-mcp)

### 3. `younghwan91/krx-news-rest-api`

```text
verdict: strongest headline-lane and KIND parser reference
github_metadata:
- stars: 0
- updated_at: 2026-06-14
- language: Python
- license: Apache-2.0
confirmed_from_code:
- `src/krx_news_api/scrapers/kind.py` has a practical KIND
  `todaydisclosure.do` POST pattern and row parsing heuristic.
- `src/krx_news_api/scrapers/dart.py` shows a recent-window DART paging path.
- `src/krx_news_api/scrapers/naver.py` handles Naver Finance category splits
  and EUC-KR decoding.
confirmed_from_local_fit:
- KIWOM may need a stronger Korean-market headline lane than `Google RSS`.
- KIND supplementation is still useful even if DART remains the first official lane.
not_confirmed:
- Whether the extra headline sources are worth the complexity after local
  watchlist and stock-detail surfaces ship.
failure_modes:
- Adopting the whole FastAPI + Redis + scheduler product and duplicating the
  current KIWOM runtime.
- Treating scraped headlines as execution-grade truth.
safe_first_use:
- Selectively port parser logic only if `Google RSS` proves weak.
- Keep headline collection behind the existing event-provider boundary.
recommended_next_action:
- Reserve as the first source of selective parser code for phase-4 headline-lane strengthening.
```

Why it helps now:

- Best practical repo for Korean-market headline breadth and KIND page parsing.
- Not the first thing to integrate, but the most likely repo to mine when the
  headline lane needs strengthening.

Project:

- [younghwan91/krx-news-rest-api](https://github.com/younghwan91/krx-news-rest-api)

### 4. `beaten-by-the-market/krx-kind-data-api`

```text
verdict: useful KIND endpoint wrapper reference
github_metadata:
- stars: 0
- updated_at: 2026-07-02
- language: Python
- license: none_declared
confirmed_from_code:
- `krx_kind_data_api/client.py` wraps catalog-defined KIND screen calls into a
  small fetch client with reusable session support.
confirmed_from_local_fit:
- KIWOM may need KIND as a supplement when official exchange disclosure context
  matters.
not_confirmed:
- Whether we need a general endpoint catalog or just one or two targeted KIND
  call paths.
failure_modes:
- Building too much wrapper infrastructure for a narrow supplement role.
safe_first_use:
- Borrow session/catalog ideas only if KIND usage expands beyond one focused endpoint.
recommended_next_action:
- Keep as a secondary reference behind `krx-news-rest-api` for KIND work.
```

Why it helps now:

- Cleaner wrapper shape than a one-off scraper if KIND grows beyond one screen.
- Still secondary to DART for official issuer evidence.

Project:

- [beaten-by-the-market/krx-kind-data-api](https://github.com/beaten-by-the-market/krx-kind-data-api)

### 5. `whdrnr2583-cmd/koreanpulse`

```text
verdict: best source-governance and sector-news design reference
github_metadata:
- stars: 2
- updated_at: 2026-06-16
- language: Python
- license: none_declared
confirmed_from_code:
- `src/koreanpulse/news.py` explicitly prefers RSS over HTML scraping.
- `src/koreanpulse/sources.py` keeps source attribution, robots checks, and
  rate-limit hints in one registry.
- `src/koreanpulse/server.py` clearly separates filing tools from industry-news
  tools.
confirmed_from_local_fit:
- KIWOM needs better long-term catalyst/topic shaping and source-governance
  discipline if the public/news layer grows.
not_confirmed:
- Whether translation caching or hosted alerts are worth any integration here.
failure_modes:
- Copying hosted translation, paywall, or SaaS alert assumptions that do not
  fit the current repo scope.
safe_first_use:
- Reuse RSS-first sourcing and lightweight industry taxonomy ideas only.
- Keep translation/alerting out of v1.
recommended_next_action:
- Use as the main design reference for long-term catalyst/topic shaping and
  future source governance.
```

Why it helps now:

- Strongest discipline around `how` to source and label Korean industry news.
- Especially valuable for long-term pages, not as the first operator UI change.

Project:

- [whdrnr2583-cmd/koreanpulse](https://github.com/whdrnr2583-cmd/koreanpulse)

### 6. `RealYoungk/openkrx-mcp`

```text
verdict: later market-context extension
github_metadata:
- stars: 1
- updated_at: 2026-02-23
- language: Python
- license: none_declared
confirmed_from_code:
- `src/openkrx_mcp/server.py` and tool families map a broad KRX Open API
  surface: index, stock, ETP, bond, derivatives, commodities, ESG.
confirmed_from_local_fit:
- Could help later if KIWOM wants market-state badges or sector-regime context
  around news.
not_confirmed:
- Immediate need for this broader KRX surface in the current news integration sequence.
failure_modes:
- Expanding into broad market-data integration before issuer/news surfaces are useful.
safe_first_use:
- Use as endpoint inventory only.
recommended_next_action:
- Defer until after operator watchlist and stock-detail evidence are working.
```

Why it helps now:

- Good future context layer, but not the right first-pass news integration move.

Project:

- [RealYoungk/openkrx-mcp](https://github.com/RealYoungk/openkrx-mcp)

## Cross-Project Conclusions

### Best Projects By Job

- Best official issuer evidence helper:
  `FinanceData/OpenDartReader`
- Best corp identity / adapter ergonomics reference:
  `jjlabsio/korea-stock-mcp`
- Best Korean headline and KIND parser mine:
  `younghwan91/krx-news-rest-api`
- Best source governance / long-term catalyst design reference:
  `whdrnr2583-cmd/koreanpulse`
- Best later market-context inventory:
  `RealYoungk/openkrx-mcp`

### What We Should Not Do

- Do not adopt any of these repos wholesale as a second product inside KIWOM.
- Do not start with public `/news`.
- Do not let scraped headlines outrank official evidence.
- Do not add a separate scheduler/Redis/news microservice by default.

### Recommended Real Integration Order

1. Use the existing backend payload to enrich local `/scanner` watchlist UI.
2. Use `OpenDartReader` + `korea-stock-mcp` patterns to design official-lane
   shared stock-detail enrichment.
3. Use `koreanpulse` source-governance and taxonomy ideas to shape long-term
   catalyst topics.
4. If `Google RSS` is too weak, selectively port parser logic from
   `krx-news-rest-api`.
5. Only after the first four steps, package proven summaries into public `/news`.

### Current Field-Gap Checklist

- already available in runtime:
  - local watchlist summary fields
  - local grouped issue payloads
- missing in runtime:
  - public/shared stock-detail grouped event fields
  - public long-term catalyst/topic fields with real content
  - public `/news` productization

## Result

The practical answer is not "find one repo and plug it in." The practical
answer is:

- keep the current KIWOM backend as the system owner
- mine external repos by piece
- prioritize operator-first evidence surfaces
- let public `/news` become a packaging layer only after the evidence model is
  already useful elsewhere
