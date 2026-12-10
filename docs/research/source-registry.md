# KIWOM Research Source Registry

Last updated: 2026-05-24

Use this registry when a review agent searches external information. Prefer
official and primary sources. Record source quality in review docs.

## Source Tiers

- Tier 1: official primary source. Use for facts and contracts.
- Tier 2: reputable news or market data summary. Use as supporting evidence.
- Tier 3: blogs, communities, social media. Use only for idea generation.

## Official Sources

### TradingView product comparison

- Product features: https://www.tradingview.com/features/
- Help Center: https://www.tradingview.com/support/
- Official product changes: https://www.tradingview.com/blog/en/
- Use for product capability definitions, not profitability evidence or permission
  to redistribute market data. Check KRX coverage and plan/access limits separately.
- Current comparison and decisions: [feature evolution](tradingview-feature-evolution.md).
- Daily workflow: `.agents/skills/kstock-feature-evolution/SKILL.md`; source collection
  uses verified Aside REPL/MCP or an explicitly reported native-tool fallback.

### Classic chart-pattern education (verified 2026-09-19)

- Fidelity Investments official webinar PDF:
  https://www.fidelity.com/bin-public/060_www_fidelity_com/documents/learning-center/Idenitfying-Chart-Patterns.pdf
- TradingView official Korean inverse head-and-shoulders documentation:
  https://kr.tradingview.com/support/solutions/43000690666/
- Scope: shape definitions, illustrative figures, neckline/close confirmation
  and pivot-recognition delay. These do not establish predictive edge or validate
  KSTOCK-specific thresholds. Implementation and limits live in
  [the classic chart-pattern note](classic-chart-patterns.md).

### Kiwoom

- Kiwoom REST API guide: https://openapi.kiwoom.com/guide/index
- Kiwoom OpenAPI developer manual PDF:
  https://download.kiwoom.com/web/openapi/oapimanual.pdf
- Use for broker/API behavior, request/response contracts, errors, real-time
  data fields, and account/order behavior.

### DART / OpenDART

- OpenDART main: https://opendart.fss.or.kr/
- OpenDART disclosure search API guide:
  https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019001
- DART viewer pattern:
  https://dart.fss.or.kr/dsaf001/main.do?rcpNo=<receipt_no>
- Use for filings, official disclosure metadata, financial filings, and
  corporate events.

### KRX

- KRX Data Marketplace: https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd
- KRX Korean information/data system:
  https://data.krx.co.kr/contents/MMC/MAIN/main/index.cmd
- KIND disclosure channel: https://kind.krx.co.kr/main.do?method=loadInitPage
- KIND listed-company table:
  https://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13
- Use for market data, index/sector information, short selling, breadth-like
  market indicators, listed issues, trading value, and exchange disclosures.

### Bank Of Korea

- ECOS: https://ecos.bok.or.kr/
- Use for macro rates, monetary statistics, and macro context.

### Financial Authorities

- Financial Supervisory Service: https://www.fss.or.kr/
- Financial Services Commission: https://www.fsc.go.kr/
- Use for regulation, market warnings, policy changes, and official press
  releases.

## Secondary Sources

- Google News RSS: use for fast news discovery; verify material claims against
  official filings or company/exchange sources.
- Naver Finance/news pages: use for market context and headlines; do not treat
  as sole evidence for live trading rules.
- Broker reports: use as analyst context only; check dates and conflicts.

## Prohibited Evidence Use

Do not use Tier 3 sources as direct justification for live autotrade behavior.
Do not treat headlines as confirmed corporate events without DART/KIND/company
verification.

## Academic / Methodology Sources

Use these to shape review logic, not as a direct order trigger.

- Moskowitz, T. J. and Grinblatt, M. (1999), "Do Industries Explain Momentum?",
  Journal of Finance. Use as support for tracking industry momentum and sector
  breadth separately from single-stock momentum.
- Jegadeesh, N. and Titman, S. (1993), "Returns to Buying Winners and Selling
  Losers". Use as support for 3- to 12-month trend review windows only.
- Daniel, K. and Moskowitz, T. J., "Momentum Crashes". Use as support for
  drawdown, volatility, and overheated-return review buckets.
- Moskowitz, Ooi, and Pedersen (2012), "Time Series Momentum". Use as support
  for reviewing one- to twelve-month own-price trend persistence, with the same
  methodology-only restriction.
- Business-cycle sector rotation papers can guide dashboard hypotheses and
  drawdown review. Do not make macro regime labels score-eligible unless the
  underlying claim is backed by official data and the project has local outcome
  evidence.
## Review Note Template

```text
source:
tier:
url:
checked_at:
claim:
supports:
limits:
action:
```

## Research Recipes

### Broker / API Contract

Use first:

- Kiwoom REST API guide
- Kiwoom OpenAPI manual PDF
- local code and tests

Required note:

- endpoint or OpenAPI/TR field
- official source URL
- local code path using it
- test or runtime evidence

### Disclosure Validation

Use first:

- OpenDART
- DART viewer
- KIND when exchange disclosure context matters

Required note:

- receipt number or disclosure title
- issuer/code
- publication date
- whether the claim is official or inferred

### Sector / Event Validation

Use first:

- KRX Data Marketplace
- KIND
- OpenDART
- reputable news as secondary context

Required note:

- sector/event claim
- official confirmation status
- affected symbols
- what remains unverified

### Long-Term Industry Turnaround Evidence

Use first:

- KRX Data Marketplace for sector/index, breadth, and trading value facts.
- KIND and OpenDART for issuer disclosures and official corporate events.
- Financial Services Commission, Financial Supervisory Service, and ministry
  releases for policy events.
- Major news only as discovery or `watch_reason`.

Required note:

- `claim`
- `source_url`
- `source_tier`
- `published_at`
- `affected_sector`
- `affected_codes`
- `confidence`
- `score_eligible`

AI/Codex research ingestion rule:

- AI search output may create an evidence candidate only when it is converted
  into structured fields: `claim`, `source_url`, `published_at`,
  `affected_sector` or `affected_codes`, `confidence`, and source tier.
- The manual input file is `config/longterm_research_evidence.json`; API
  refresh reads it before falling back to cached or built-in methodology
  evidence.
- AI-generated summaries are never score input by themselves.
- If the linked source is official but lacks a publication date or affected
  sector/code mapping, keep it visible as official-but-blocked evidence and
  set `score_input_ready=false`.
- Political/news research can become a catalyst watch item, but it must not
  enter the core long-term score unless the underlying official policy,
  disclosure, or exchange data is attached.

Universe and taxonomy rule:

- Do not expand the long-term universe directly from raw all-stock lists.
  Filter out ETFs/ETNs, leveraged/inverse products, bond/futures products,
  SPACs, preferred shares, and REITs unless a separate strategy explicitly
  enables them.
- The current Kiwoom universe can have valid `group_key` values while
  `sub_industry` remains null. Treat the manual taxonomy in
  `config/longterm_industry_taxonomy.json` as a review aid, not as official
  truth.
- Missing or suspicious industry classification is a `data_check` condition,
  not a reason to increase score.

Score rule:

- `score_eligible=true` is allowed only for official or semi-official sources
  whose URL domain is on the project allowlist. Do not trust a user-supplied
  `official` or `government` tier without URL/domain verification.
- `score_eligible=false` from payloads or old caches stays false, including
  legacy string values such as `"false"`.
- News, political themes, and rumors are explanation/watch fields only.
- `rumor_theme` is always order-disconnected.
- Verified policy themes can be displayed in the high-risk watch area, but stay
  watch-only until issuer/code mapping, publication date, and official evidence
  are explicitly attached.

Methodology rule:

- Academic papers are `methodology_only`, never `score_eligible`.
- A high long-term score is a manual monthly review priority, not a buy order,
  position size, or rebalance instruction.
- Large drawdown, high volatility, overheated 3/12 month returns, stale scan
  snapshots, or missing daily cache should push the UI toward `risk_review` or
  `data_check`.
- Strong 12-month performance with a negative recent 3-month rollover should
  be treated as a risk-review condition, not ignored as a strong trend.
- Top-candidate sector concentration is a portfolio review warning, not a
  reason to automatically rebalance.
- Monthly review snapshots should preserve the candidate universe and evidence
  state used at the decision-review time, then evaluate separate 1/3/6 month
  outcomes from daily-cache horizon prices later. Treat this as evidence
  collection, not proof of live-trading edge.
- Forward outcome tracking should show hit rate, winner/loser counts,
  best/worst return, and small-sample warnings beside average return. Do not
  treat a one-stock or otherwise small-sample win as strategy validation.
- When benchmark cache exists, forward outcome tracking should show excess
  return and excess hit rate versus KOSPI or the relevant official KRX index.
  Positive absolute return is not enough if a passive benchmark did better.
- For industry-rotation review, prefer a candidate's official KRX industry or
  sector benchmark when that cache is available. Fall back to KOSPI only when
  the sector benchmark is missing, and show the fallback in the UI.
- Show benchmark-cache readiness separately from outcome performance. A missing
  KRX industry benchmark cache is a data-preparation warning, not evidence that
  the broad KOSPI comparison is good enough for sector rotation validation.
- Scope benchmark-preparation warnings to industries actually present in the
  current board. Keep unused configured benchmarks visible as metadata, but do
  not turn them into monthly action items until candidates from that industry
  appear.
- Benchmark outperformance should clear a minimum excess-return hurdle before
  receiving a positive paper verdict. Small positive excess returns can be
  erased by taxes, slippage, execution delay, and review timing noise.
- Monthly review comparison should flag candidate turnover, score changes, rank
  changes, and risk bucket deterioration before any sizing or rebalance idea is
  discussed.
- Long-term scenario models are paper-only. They may show candidate weights,
  sector caps, cash weight, and estimated turnover cost drag, but these are
  review assumptions, not allocation instructions.
- Scenario models must exclude candidates without daily-cache metrics and all
  hard-risk candidates before displaying weights. Missing classification or
  history, thin liquidity, high ATR, overheat, and chase risk are hard. The
  primary quality-core scenario may retain soft drawdown, trend-rollover, weak
  trend, or volatility review flags only at the existing small-new-buy sizing
  cap; defensive-core keeps excluding every risk-review candidate.
- Scenario cost drag uses candidate membership turnover only. Treat tax,
  slippage, spread, rank/weight changes, and name-specific liquidity costs as
  unmodeled until paper outcomes prove the model is useful.
- Official events can affect the long-term score only when publication time and
  affected sector or issuer/code mapping are present.
- Treat `score_eligible` as source eligibility and `score_input_ready` as the
  stricter score-input gate. Official source directories or policy pages with
  no publication date or no affected-sector/code mapping must show a block
  reason, appear in monthly verification warnings, and remain outside the
  automatic long-term score. Monthly review should preserve reason counts so
  research cleanup can distinguish missing dates from missing affected
  sector/code mapping.
- Dated official events older than 180 days are `official_event_stale`: keep
  them visible as watch/research context, but do not let them contribute to the
  10% official-event score bucket without a fresh official update.
- Scenario recent diagnostics may use trailing 3/6/12 month returns, 3-month
  win rate, 6-month drawdown, and 60-day volatility as sanity checks. Do not
  treat trailing diagnostics as a forward return forecast or live trading
  authorization.
- Cost stress should be harsher than the base cost assumption. If a scenario
  only looks positive before stress costs, or fails any 3/6/12 month stressed
  cost check, keep it as `hold_off` or paper-only review until forward review
  evidence exists.
- UI labels should describe long-term scores as review scores, not buy ranks.
  Confidence from AI/news evidence is collection confidence, not a prediction.

### Macro / Market Context

Use first:

- KRX market/index data
- Bank of Korea ECOS
- Financial Services Commission / Financial Supervisory Service

Required note:

- metric/date
- source tier
- how it affects strategy review
