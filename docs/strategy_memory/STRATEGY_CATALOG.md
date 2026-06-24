# KIWOM Strategy Catalog

Last updated: 2026-06-04

This catalog is the first place a conversation agent should read when the user
asks, "What strategies exist?" or mentions a trading feature from memory.

Every strategy entry must separate confirmed code facts from hypotheses.

Detailed short-term runtime and execution flow lives in
`docs/strategy_memory/SHORTTERM_AUTOTRADE_RUNTIME_GUIDE.md`.

## Status Legend

- `active`: implemented in code and covered by at least basic tests.
- `active_defensive`: implemented as a risk brake, not as an alpha predictor.
- `hypothesis`: documented idea needing review evidence.
- `watch_only`: visible/reviewed but should not drive execution yet.
- `not_found`: user-described behavior was not found in code.

## Agent Intro Summary

When introducing the current strategy system, say:

```text
The system currently has scan/recommendation ranking, pullback/breakout/rebound
setup strategies, a stale-snapshot CTX brake for scan-time caution, a runtime
live-group breakdown/surge overlay for dynamic buy braking, opening/intraday
timing gates, constrained preclose pullback entry, pending-order continuity
handling, and price/risk-based sizing. CTX and the live-group overlay are not
stand-alone alpha predictors; they are defensive execution controls that still
need post-market review evidence.
```

## Strategy: Long-Term Industry Cycle Turnaround / AI Research Board

- Status: `watch_only`
- Purpose: Help long-term review by separating early industry-cycle
  turnaround, stock recovery quality, liquidity/risk, official research
  evidence, and classification quality from the short-term scan/autotrade
  lane. This is intentionally not a "buy the already strongest chart" list.
- Confirmed from code:
  - Implemented as a separate `domains/longterm` research-only domain.
  - API surface keeps `/api/longterm/summary` and `/api/longterm/refresh`,
    and now also exposes `/api/longterm/taxonomy`, `/api/longterm/themes`,
    `/api/longterm/theme-map`, `/api/longterm/evidence`, and
    `/api/longterm/refresh-themes`.
    `refresh-themes` now follows the same evidence fallback order as refresh:
    request payload, then `config/longterm_research_evidence.json`, then
    cached board evidence, then defaults.
  - The API now rebuilds a separate `cache/longterm_universe_snapshot.json`
    from `cache/universe_today.json`, `cache/all_stocks.json`, taxonomy/KIND
    bridge metadata, and daily-cache readiness, then reads that long-term
    universe snapshot instead of the short-term `latest_scan` snapshot.
    Long-term refresh paths still do not call `WebShellService`, Kiwoom
    Gateway, broker preview, live order, or autotrade candidate APIs.
    When the API is launched with `KIWOM_RESEARCH_ONLY_API=1`, startup also
    skips `WebShellService`/Kiwoom warmup entirely and blocks web-shell,
    gateway, account, and autotrade endpoints so a research-only deployment can
    serve `/api/longterm/*` without broker-session initialization.
  - Cache path is separate: `cache/longterm_research.json`.
    Theme-map cache/output are also separate: `cache/longterm_theme_map.json`
    and `output/longterm_theme_audit.json`.
    Cached boards now rebuild derived `theme_map` and `evidence_board` from
    normalized evidence/theme rows before serving so stale derived contracts do
    not drift from the canonical board payload.
  - Phase-1 official evidence collection now has a separate read-only script:
    `scripts/collect_longterm_official_evidence.py`. It derives current
    candidate context from the cached board, collects optional OpenDART
    disclosure candidates, normalizes them into the same evidence schema, and
    writes review candidates to
    `output/longterm_official_evidence_candidates.json`.
    This script does not overwrite
    `config/longterm_research_evidence.json`, does not touch Gateway/broker/
    orders/autotrade paths, and keeps the manual evidence config as the
    canonical score-input source until a human review explicitly promotes items.
  - Every candidate carries `strategy_scope=longterm_research_only`,
    `research_only=true`, `paper_only=true`, `order_enabled=false`,
    `autotrade_eligible=false`, and `live_trading_approved=false`; no
    `trade_plan` is emitted.
  - Score policy is industry turnaround 40%, stock recovery 25%,
    liquidity/risk 15%, official event 10%, and classification quality 10%.
    Existing 12-month extended momentum is treated as chase-risk context, not
    the primary alpha target.
  - Candidate and sector rows expose `cycle_phase` values such as
    `early_turn`, `confirmed_recovery`, `extended_momentum`, `rollover`,
    `laggard`, and `data_insufficient`.
  - The public/local industry tab should be interpreted as an
    `industry-trend-first` strategy, not a generic score table. The industry
    state decides what the operator should inspect inside the selected
    industry's stocks:
    - `상승 추세`: check whether each stock is still leading the industry,
      holding above long-term trend, and not showing recent 1M/5D weakness or
      volatility expansion.
    - `회복 진행`: check whether the stock is joining the recovery with 3M
      improvement, 1M/5D follow-through, MA120 recovery or proximity, and
      smaller drawdown.
    - `전환 초입`: check whether the stock is leading before the industry is
      fully confirmed, especially 5D/1M/3M recovery versus the industry and
      MA120 approach or reclaim.
    - `혼조 구간`: keep only stocks that are clearly stronger than their
      industry on recent windows; otherwise treat the group as observation
      only.
    - `과열 후 둔화`: do not chase high historical returns; check which stocks
      are defending recent weakness, avoiding larger 1M/5D breakdowns,
      volatility expansion, drawdown expansion, or MA120 deterioration.
    - `약세 지속`: default to exclude; keep only recovery-watch stocks with
      early 5D/1M improvement, slowing 3M decline, stable volatility, or
      smaller loss versus the industry.
    Visible UI should prefer these state-specific judgment labels and raw
    evidence (`industry-relative returns`, `5D/1M/3M flow`, `MA120 position`,
    `volatility/drawdown`) over exposing composite scores as the primary
    operator-facing explanation. Scores may remain internal sorting inputs.
  - `config/longterm_industry_taxonomy.json` now uses schema-version 2 and
    supports `industry -> sub_industry -> value_chain -> theme` structure.
    `config/longterm_theme_taxonomy.json` adds manual-first structured theme
    definitions for issue-driven research.
  - `config/longterm_industry_taxonomy.json` provides a research-only manual
    taxonomy layer because the current Kiwoom universe has `sub_industry=null`
    for all 1,142 current items. Missing or untrusted classification pushes
    candidates toward `data_check` instead of boosting scores.
    The taxonomy also includes guarded Korean industry-keyword corrections so
    obvious coarse-group conflicts, such as auto makers appearing under
    shipbuilding or insurers appearing under auto, can be corrected before
    sector scoring.
  - `scripts/audit_longterm_universe.py` audits the current universe and the
    broader `cache/all_stocks.json` list before expansion. The latest audit
    found 4,243 raw listings, but after excluding exchange-traded products,
    preferred stocks, SPACs, and REITs the common-equity-like pool is about
    2,535 names, so the project should not blindly expand to 3,000 rows.
    The same audit now checks 12-month daily-cache readiness: the current
    1,142-name universe has 1,135 names ready and 7 unready, while the 1,395
    additional common-equity candidates have no 12-month daily cache yet. Those
    expansion names must remain out of long-term scoring until cache and
    taxonomy preparation are complete. The audit also emits a read-only
    `daily_cache_backfill_plan` that leaves all 1,395 expansion names in a
    score-blocked preparation queue, currently split into seven 200-name
    batches. `scripts/export_longterm_daily_backfill_batch.py` exports a
    selected 200-name JSON/CSV batch for data preparation without touching
    broker, Gateway, order, account, risk, or autotrade behavior; operators can
    keep moving through batch 1, 2, 3... with `--batch-number`. With
    `--include-kind`, the export enriches the batch from the public KIND
    listed-company table. The current first 200-name batch has 180 names whose
    KIND/manual industry maps to a known taxonomy key and 20 names still blocked
    for taxonomy review, all still blocked by missing 12-month daily cache.
    The export also reports `blocker_counts`, `readiness_status_counts`, and
    `next_action_counts`, so operators can separate the 180 rows that only need
    daily-cache preparation from the 20 rows that need taxonomy review first.
    The export/audit contract is schema-versioned and the export refuses to
    write outside `output/` unless an explicit override flag is supplied.
    Data-check rows are hard-capped below investable display thresholds
    (`score_blocked=true`, `rank_eligible=false`) so daily-cache or taxonomy
    gaps cannot float to the top of the long-term board.
  - Weekly theme/issue discovery for growth toward the filtered 2,535-name
    ceiling is now explicitly separated from the 200-name batch conveyor. The
    operator policy lives in
    `docs/strategy_reviews/2026-05-28_longterm_2500_expansion_operating_plan.md`
    , `docs/strategy_reviews/2026-05-28_longterm_ai_issue_queue_plan.md`, and
    `config/longterm_issue_classification_policy.json`. The rule is:
    classify incoming evidence as `official_policy`, `official_contract`,
    `issuer_event`, `sector_news`, or `rumor_watch`; map stocks as
    `direct_beneficiary`, `value_chain_beneficiary`, or `reference_only`; and
    only let `direct_beneficiary` names approach score-input review after both
    taxonomy and 12-month daily-cache readiness are true.
  - `/api/longterm/universe-audit` exposes the same read-only audit to the UI
    without touching `WebShellService`, Gateway, account, order, risk, or
    autotrade state.
  - Daily-cache metrics add 60-day volatility, 6-month max drawdown, trend
    consistency, and review buckets (`core_review`, `watch_review`,
    `risk_review`, `data_check`, `low_priority`). These are review labels, not
    buy/sell actions.
  - Candidate display/rank order now prioritizes review-bucket safety before
    raw long-term score: `core_review`, then `watch_review`, then
    `risk_review`, then `low_priority`, with `data_check` rows kept blocked at
    the bottom. Within the same review bucket, the board now prefers
    `score_input_ready` over `official_but_not_ready`, then `watch_only`,
    before raw `longterm_score`, so official-evidence-ready names do not stay
    purely informational. Cached boards are normalized to the same ordering
    policy.
  - A 12-month uptrend with a recent 3-month rollover is flagged as
    `trend_rollover_3m` and pushed to `risk_review`.
  - Research freshness and scan snapshot freshness are separate fields:
    `research_stale`, `research_age_days`, `snapshot_stale`,
    `snapshot_age_minutes`, and `snapshot_age_days`. The board and the derived
    `/api/longterm/taxonomy`, `/api/longterm/themes`,
    `/api/longterm/theme-map`, and `/api/longterm/evidence` payloads now also
    expose `freshness_status` plus
    `requires_refresh_before_interpretation`.
  - `portfolio_review` summarizes monthly manual-review quality: top-sector
    concentration, review bucket counts, risk flag counts, data quality counts,
    source quality, warnings, and next action items. It is also
    `order_enabled=false` and `autotrade_eligible=false`.
    It now also surfaces `top_theme`, `top_value_chain`,
    `theme_concentration_warning`, and `value_chain_concentration_warning` so
    same-theme or same-value-chain crowding cannot hide behind sector-only
    diversification.
  - Monthly review snapshots can be captured to
    `cache/longterm_review_log.json`; each entry remains research-only and can
    later be evaluated for separate 1/3/6 month follow-up returns from daily
    cache horizon prices, not only the latest current price. Capture now keeps
    outcome baselines limited to `outcome_ready_candidates_only`; data-check,
    score-blocked, or rank-ineligible rows are counted as excluded and do not
    enter forward paper outcome samples.
    Each saved entry also preserves the benchmark readiness snapshot from the
    capture time, so later outcome review can distinguish current benchmark
    cache availability from what was ready when the candidate set was saved.
    Saved entries now also preserve the board `capture_readiness` snapshot,
    including the operator-facing verdict label/tone, so later audit can tell
    whether a baseline was captured as ready, refresh-first, caution-only, or
    hold-off at the time of storage.
    Outcome summaries include average return, hit rate, winner/loser counts,
    best/worst return, KOSPI-cache benchmark excess return when available,
    1/3/6 month excess-return hurdles, small-sample warnings, and a paper
    verdict so the user can see whether saved review candidates actually
    helped after time passed.
    If a candidate's industry benchmark cache is available, outcomes compare
    against that industry benchmark first and fall back to KOSPI only when the
    industry cache is missing.
  - `/api/longterm/reviews` now also returns a paper-only
    `validation_gate`. The gate requires at least 3 monthly baselines, at
    least 3 outcome-ready baselines with 5+ eligible candidates, and at least
    3 available 3-month outcomes. It can reach `paper_review_candidate`, but
    still keeps `paper_only=true`, `order_enabled=false`,
    `autotrade_eligible=false`, and `live_trading_approved=false`; this is a
    human review checkpoint, not a live-trading approval. The gate also
    exposes a maturity stage: 3-month success is only a
    `three_month_checkpoint`, while 6-month outcomes are required before the
    strategy can be discussed as a full long-term live-review candidate.
    The gate now deduplicates repeated captures inside the same
    `review_month`, warns `duplicate_review_month_entries` when repeated saves
    would otherwise inflate maturity, and requires the
    `score_input_ready` slice itself to show 3-month benchmark-positive edge
    before promotion can move past `needs_more_paper_edge`.
    Monthly validation cohorts now also include `by_evidence_tier`
    (`code`, `sub_industry`, `theme`, `industry`, `sector`, `none`) so
    reviewers can separate issuer-linked evidence from broader theme-only
    context. If score-input-ready names exist but none have issuer-tier
    (`code`/`sub_industry`) evidence, the gate stays paper-only and emits the
    warning `no_issuer_tier_evidence`.
  - The board now includes `benchmark_readiness`, a paper-only readiness
    summary that lists default KOSPI cache availability and configured KRX
    industry benchmark cache availability before the user interprets monthly
    outcome comparisons.
  - The board `capture_readiness` contract now includes display-ready
    `label`/`tone` fields in addition to `status`, `recommended_action`, and
    supporting counts/warnings, so the UI can show one operator verdict first
    and still keep the detailed warning chips visible.
  - `scripts/review_longterm_strategy_status.py` provides a read-only
    operator/AI audit path over the saved board cache, review log, evidence
    config, and paper validation gate so the current long-term bottlenecks can
    be checked without touching Gateway, broker, orders, or autotrade state.
  Missing default or industry benchmark caches are also surfaced through
  monthly verification warnings/action items so the operator sees them before
  reading paper outcome performance.
    Sector warning counts are scoped to industries currently present on the
    board; irrelevant configured benchmark gaps remain visible in readiness
    metadata but do not create monthly action noise.
  - The latest board is compared with the latest monthly review snapshot for
    new/removed candidates, score changes, rank changes, bucket deterioration,
    and candidate turnover. High turnover is a review warning, not an action.
  - `scenario_review` builds three paper-only long-term model scenarios:
    quality core monthly, defensive core quarterly, and broad rotation watch.
    They filter out candidates without daily cache data, candidates with risk
    flags, low-score candidates, and disallowed review buckets before applying
    per-sector and per-stock caps.
  - Scenario rows estimate turnover cost drag from the latest monthly review
    delta and explicit round-trip basis-point assumptions. They are
    `paper_only=true`, `order_enabled=false`, and `autotrade_eligible=false`.
    The cost model labels its turnover basis as candidate membership delta and
    explicitly excludes tax, slippage, spread, rank/weight drift, and
    name-specific liquidity costs.
  - Scenario rows include `recent_diagnostic`: 3/6/12 month average returns,
    3/6/12 month returns after the scenario cost assumption, 3-month win rate,
    average 6-month max drawdown, 60-day volatility, data coverage, and a
    paper-only status (`positive_watch`, `weak_watch`, `risk_review`,
    `needs_data`, or `no_candidates`).
    Diagnostics also include 3x cost-stress results across 3/6/12 month
    horizons and a conservative paper-review quality score so fragile
    low-margin setups are downgraded before the operator sees the allocation
    table.
  - Scenario rows also include `operator_action`, a paper-only user decision
    label (`paper_watch`, `save_review_baseline`, `collect_data`,
    `refresh_first`, or `hold_off`) so the UI can tell the operator whether to
    observe, save a monthly baseline, gather data, refresh inputs, or stand
    aside.
  - Official event score impact now requires official allowlisted evidence to
    have publication time and an affected sector or issuer/code mapping.
    Manual AI/Codex research evidence can be placed in
    `config/longterm_research_evidence.json`; refresh reads that file before
    cached/default evidence, but the same source-domain/date/affected-mapping
    gates still decide whether an item reaches the 10% official-event bucket.
    The board separates `score_eligible` source eligibility from
    `score_input_ready`; official source-directory rows can be visible as
    eligible sources while still blocked from score input until date and
    affected-sector/code mapping are present. Blocked official evidence is
    surfaced in candidate watch reasons and monthly verification warnings
    instead of silently disappearing from the score. Monthly verification also
    shows block-reason counts, such as missing publication time or missing
    affected-sector/code mapping.
    When score-input-ready official evidence is zero, monthly verification now
    warns explicitly that the official-event bucket is inactive instead of
    letting the board look silently complete.
    Official events older than 180 days remain visible as watch context but are
    blocked from the official-event score bucket as `official_event_stale`.
  - Cached legacy boards are normalized so missing review/risk fields default
    safely and `trade_plan` is removed if present. Legacy review logs are also
    normalized before API response so old `order_enabled` flags cannot leak into
    the UI contract.
  - Score eligibility derives from an official URL allowlist, not from a user
    supplied `source_tier` string alone. Explicit `score_eligible=false` stays
    false even if represented as a legacy string.
  - News, political-watch, and rumor themes are display/watch context only and
    cannot become `score_input_ready`. `rumor_theme` remains
    order-disconnected.
  - The React UI lives at `/longterm` with primary tabs for industry cycle map,
    sub-industry/value chain, recent issue/theme, theme-industry-stock network,
    official evidence board, candidate board, and monthly validation.
    The page now actively consumes the dedicated V2 endpoints
    `/api/longterm/taxonomy`, `/api/longterm/themes`,
    `/api/longterm/theme-map`, and `/api/longterm/evidence`, and exposes a
    research-only `테마 구조 갱신` action backed by
    `/api/longterm/refresh-themes`.
    `scenario_review` and `universe_audit` remain supporting diagnostics rather
    than first-line decision tabs.
    Candidate rows include search/filter controls, data-quality status, risk
    metrics, review-score wording, and the order/autotrade disconnected state.
    They now also expose a unified `score_state` axis
    (`score_input_ready`, `official_but_not_ready`, `watch_only`,
    `data_check`) so evidence readiness is explained separately from the
    review bucket. The taxonomy/theme/evidence surfaces now show tab-local
    freshness hints, and the issue/theme surfaces show `last_updated_at` so
    stale theme-to-industry links are visible without reading only the global
    header. Candidate rows now also receive readable theme labels from the
    theme payload in the industry/context block so reviewers can see theme
    names without relying only on raw theme ids embedded in evidence copy.
    The scenario tab shows selected paper allocations, sector weights, cash
    weight, cost drag, recent diagnostic metrics, excluded-count reasons, and
    warnings. It now shows the user-facing scenario verdict before the
    allocation table.
    The monthly verification tab shows sector concentration, risk distribution,
    data-quality distribution, evidence-quality distribution, score-block
    reasons, benchmark-cache readiness, warnings, and manual next checks.
    The outcome tracking tab stores monthly review snapshots and shows
    Legacy cached verified-policy rows are normalized back into the structured
    `value_up_policy` taxonomy lane so old sentence-shaped theme names do not
    leak into the operator UI.
    pending/available 1/3/6 month average return, hit rate, best/worst return,
    benchmark excess return, hurdle-adjusted excess return, and sample-size
    verdicts. It marks whether the benchmark comparison used industry caches or
    default KOSPI. Before saving a new review snapshot, it also surfaces stale
    scan/research and benchmark-readiness warnings beside the save action.
    Candidate rows now surface explicit `score_entry_blockers`, and the monthly
    validation surface now shows capture `recommended_action` plus horizon
    sample-size warnings instead of leaving those backend guidance fields
    hidden.
    Candidate evidence rows now prefer readable theme names over raw theme ids,
    and the paper validation header now shows raw review count versus unique
    review-month count when duplicate-month capture inflation would otherwise
    be easy to miss.
    The same tab now shows the paper validation gate so the operator can see
    whether the strategy is still collecting baselines, waiting for 3-month
    outcomes, failing benchmark-edge checks, or only eligible for a separate
    paper-review discussion.
    The AI/news evidence tab now shows separate counts for actual score-input
    evidence, official-but-not-ready evidence, and watch-only evidence.
    Supporting diagnostics are now collapsed behind an explicit toggle so the
    first-line V2 tabs stay focused on cycle/taxonomy/theme/evidence/candidate
    review instead of rendering scenario/audit blocks all the time.
    The industry/candidate UI now labels early-turn versus already-strong
    phases and shows classification coverage/quality so the operator can see
    when a candidate is data work rather than an investment idea.
    `/api/longterm/taxonomy` now overlays live candidate metrics onto the
    manual taxonomy tree, including candidate counts, average scores,
    official/watch evidence counts, score-state counts, sample codes, and
    linked theme ids for each `industry -> sub_industry -> value_chain` node.
    The taxonomy tab now also includes an industry-first bridge table with
    representative themes and representative stock labels so a reviewer can
    move from `industry -> sub_industry -> value_chain` directly into
    theme-stock context without mentally joining the network tab first.
    `/api/longterm/theme-map` now distinguishes `candidate_codes` from
    `reference_codes` and exposes evidence counts, blocked-reason counts,
    `reason`, and `last_updated_at` so the network tab can explain why a theme
    is still watch-only.
    Candidate evidence readiness now uses the same candidate-to-evidence scope
    rules as `official_event_score`, so issuer-mapped official evidence no
    longer marks unrelated same-theme candidates as score-input-ready.
    A separate classification/universe tab shows raw listings, filtered
    common-equity-like candidates, excluded product types, taxonomy coverage,
    missing group keys, and expansion prerequisites before the operator tries
    to enlarge the long-term universe.
- Not confirmed:
  - A live AI search connector that automatically pulls weekly evidence.
  - Net long-term alpha after taxes, slippage, rebalancing delays, and regime
    changes.
  - Portfolio sizing or monthly rebalance execution.
- Failure modes to watch:
  - Official evidence mapped too broadly and leaking score to unrelated codes.
  - Repeated manual captures from the same `review_month` inflating paper
    validation maturity.
  - Letting a watch-only cohort carry paper validation while the
    `score_input_ready` slice remains unproven.
  - V2 taxonomy requirements accidentally downgrading legacy candidates into
    `data_check` without a real data-quality reason.
  - UI claiming theme/evidence readiness that the backend gate did not
    actually approve.
- Evidence level: code + contract tests + literature/source review. Research
  board only; no execution evidence yet.
- Related tests:
  - `tests/test_longterm_research_strategy.py`
  - `tests/test_longterm_api_contract.py`
- Main code paths:
  - `domains/longterm/research_service_application.py`
  - `domains/longterm/research_policy_domain.py`
  - `domains/longterm/research_store_infra.py`
  - `platform/api/api_server.py`
  - `KIWOMWEB/src/pages/public-safe/LongTermPage.tsx`
  - `KIWOMWEB/src/pages/longterm/*`
- UI surface:
  - `/longterm`
- External evidence notes:
  - Moskowitz and Grinblatt (1999) support industry momentum as a meaningful
    component of stock momentum, but this project uses it as methodology
    context rather than direct buy authorization.
  - Jegadeesh and Titman (1993) support 3- to 12-month trend windows as a
    review horizon, but this is methodology support only.
  - Daniel and Moskowitz's momentum-crash evidence supports treating high
    volatility, large drawdown, and overheated returns as `risk_review`
    conditions.
  - Sector rotation literature supports regime/sector review, but also implies
    timing risk, macro nowcasting uncertainty, and drawdown-control use cases.
  - Recent Korean-market research found that Korean industry momentum can be
    weaker or regime-dependent, so the board must prove itself through local
    forward paper outcomes before any live allocation discussion.
  - KRX/KIND/OpenDART/FSC are the official evidence lane for score eligibility.
- Failure modes:
  - Treating news headlines or political rumors as score inputs.
  - Misreading scan snapshot proxies as true 3/6/12 month returns when daily
    cache is missing.
  - Treating a fresh AI/research cache as fresh market data when the scan
    snapshot is stale.
  - Treating high score as a buy instruction instead of a monthly manual review
    priority.
  - Letting user-supplied `official` source tiers or legacy string booleans
    contaminate official event scores.
  - Letting old official policy or disclosure events keep adding score long
    after the event should have become background context.
  - Ignoring portfolio-level concentration when many high-ranked candidates are
    from one industry.
  - Ignoring high monthly candidate turnover, which can turn a long-term review
    board into an over-trading watchlist.
  - Treating the scenario allocation table as a real allocation instruction
    before paper outcomes, tax/slippage assumptions, and manual review rules are
    validated.
  - Underestimating realized turnover because the v1 cost model sees candidate
    additions/removals, not partial weight changes inside an existing paper
    portfolio.
  - Treating trailing recent diagnostics as a forward return forecast. They are
    sanity checks against obvious weak/volatile setups, not proof of future
    profit.
  - Treating positive absolute returns as strategy validation when the KOSPI or
    relevant sector benchmark did better over the same horizon.
  - Comparing an industry-turnaround candidate only with broad KOSPI when an
    industry benchmark is available; sector-relative underperformance can hide
    inside broad-market outperformance.
  - Treating tiny benchmark outperformance as useful when it does not clear a
    minimum excess-return hurdle for review noise, taxes, slippage, and timing
    error.
  - Passing the base cost check while failing any 3/6/12 month stress-cost
    check. Such scenarios should stay paper-only and can be marked `hold_off`.
  - Using too many narrow industry or political themes, which can make sector
    caps look diversified while the true risk factor is still concentrated.
  - Ignoring a recent 3-month rollover because the 12-month number still looks
    strong.
  - Blindly expanding from the current 1,142-name universe to 3,000 raw symbols
    and contaminating sector analysis with ETFs, ETNs, leveraged/inverse
    products, SPACs, preferred shares, or REITs.
  - Treating a coarse or wrong `group_key` as a reliable sub-industry label
    when the Kiwoom metadata has `sub_industry=null`.
  - Letting long-term candidates leak into autotrade candidates or order
    preview.
- Safe next action:
  - Keep as research-only.
  - Use `scripts/audit_longterm_universe.py` before universe expansion and add
    `code_overrides` for obvious misclassifications before increasing
    candidate count.
  - Add a weekly evidence ingestion job only after official-source parsing,
    receipt/date mapping, and stale-cache tests are in place.
  - Add a monthly paper-review log that tracks candidate rank changes,
    forward 1/3/6 month outcomes, turnover, and cost assumptions before any
    sizing or rebalance automation is discussed.
  - Use the scenario tab to compare paper portfolios under turnover/cost and
    sector-cap constraints for several monthly review cycles before changing
    any live portfolio behavior.
  - Review monthly candidate changes manually before any sizing or rebalance
    automation is discussed.
  - Use `by_score_state` and `by_evidence_tier` monthly cohorts together when
    reviewing whether official evidence is actually leading useful paper
    outcomes or only describing broad theme momentum after the fact.
- Escalation boundary:
  - Do not connect this strategy to order, broker, autotrade, or portfolio
    rebalance execution without explicit user approval, rollback notes, and
    new tests proving isolation and risk controls.

## Strategy: Context Weakening / Sector Weakness Brake

- Status: `active_defensive`
- Purpose: Prevent late chase entries when leader, group breadth, market, and
  own-symbol weakness suggest follow-through risk.
- Confirmed from code:
  - Scores are computed from built scan/recommendation rows, not live ticks.
  - Full score uses leader, breadth, own weakness, and market risk-off proxies.
  - `CTX >= 50` raises chase caution; `CTX >= 70` can force long plans to wait
    and reduce suggested position size.
  - Autotrade candidates expose `context_weakening_score`, `watch_level`,
    `watch_reason`, `preclose_entry_score`, and `preclose_entry_ready`.
  - A `context_brake_enabled` runtime toggle keeps raw CTX calculation visible
    while allowing the execution layer to ignore CTX wait/preclose brakes when
    explicitly disabled. Hard price, risk, scan freshness, live quote, account,
    order, and live-group breakdown checks remain active.
- Not confirmed:
  - True minute-level VWAP sector engine.
  - Live Samsung/SK Hynix leader-tick recomputation.
  - A direct "this stock will fall" prediction signal.
- Evidence level: code + unit tests, outcome review still needed.
- Related tests:
  - `tests/test_contextual_weakening_filter.py`
  - `tests/test_trade_plan_logic.py`
  - `tests/test_autotrade_context_contract.py`
  - `tests/test_context_field_contracts.py`
- UI surface:
  - `KIWOMWEB/src/pages/operator/AutoTradePage.tsx`
- Owner agents:
  - `strategy-edge-critic`
  - `recommendation-quality-reviewer`
  - `contract-data-reviewer`
  - `ui-operator-reviewer`
- Failure modes:
  - Stale snapshots can make CTX look current when it is not.
  - Defensive filter can block continuation setups if thresholds are too strict.
  - Calling it "real-time" can mislead operators until live VWAP/breadth exists.
  - Disabling the CTX brake can raise false-positive entries in weak markets;
    keep raw CTX visible for review when the brake is off.
- Safe next action:
  - Keep as warning/wait/position-size brake.
  - Review post-market outcomes before escalating to autotrade block.
- Escalation boundary:
  - Do not turn CTX into sell-now or autotrade-block behavior without explicit
    evidence, tests, and user approval.

## Strategy: Runtime Live Group Breakdown / Surge Overlay

- Status: `active_defensive`
- Purpose: Re-check relevant groups during runtime using live quotes, so new
  buys can be slowed or blocked when group leadership cracks in real trade.
- Confirmed from code:
  - Runtime watches a bounded, dynamic universe built from open positions,
    pending orders, current candidates, per-group samples, and market proxies.
  - Live quote history is stored in memory and recent 3-minute returns are
    compared across leader, followers, and market proxies.
  - The overlay classifies groups as `GROUP_BREAKDOWN`, `GROUP_SURGE`,
    `GROUP_WEAKENING`, `GROUP_BUILDING`, or `NONE`.
  - Negative alignment is intentionally stronger than positive alignment:
    aligned breakdown can reduce runtime score by roughly 8-12 points, cap
    suggested size near 4%, and block new breakout/rebound entries.
  - Positive alignment is intentionally weaker: aligned surge only gives a
    small runtime score lift and does not increase position size or force a
    buy.
  - When live quotes are absent or stale, the overlay stays neutral instead of
    fabricating a signal from old snapshot prices.
- Not confirmed:
  - Net profitability of the overlay after slippage and missed-opportunity
    costs.
  - Whether pullback entries should eventually be blocked more aggressively on
    severe group breakdown.
- Evidence level: code + targeted unit tests; market-outcome review still
  needed.
- Related tests:
  - `tests/test_live_group_runtime_overlay.py`
  - `tests/test_context_live_watch_set.py`
  - `tests/test_autotrade_context_contract.py`
- UI surface:
  - `platform/api/web_shell_service.py` runtime candidate/watch fields and
    autotrade summary/state payloads.
- Owner agents:
  - `strategy-edge-critic`
  - `recommendation-quality-reviewer`
  - `execution-safety-reviewer`
  - `qa-evidence-reviewer`
- Failure modes:
  - A live-quote outage makes the overlay neutral, which preserves safety but
    removes the intended runtime brake.
  - Overly broad watch universes can create noisy group signals and false
    negative buy blocks.
  - Positive group surges can still tempt late chasing if the chart/setup layer
    is weak; this overlay is not allowed to create buys by itself.
- Safe next action:
  - Keep the overlay on the buy side only.
  - Treat `GROUP_BREAKDOWN` as the main decision input and `GROUP_SURGE` as a
    secondary rank hint.
  - Review skipped-buy and follow-through outcomes before changing thresholds
    or promoting it into sell behavior.

## Strategy: Trade Setup Plans

- Status: `active`
- Purpose: Convert recommendation rows into trade plans for pullback, breakout,
  rebound, and breakdown-follow contexts.
- Confirmed from code:
  - Setup branches exist in recommendation trade-plan logic.
  - `execution_status` can be `now`, `wait`, or `chase_forbidden`.
  - Entry range, targets, stop loss, ATR/gap context, and risk/reward affect
    plan behavior.
  - Bullish candidates without a complete pullback, breakout, or rebound setup
    stay watch-only instead of being labeled executable.
  - Rebound setups with high ATR or excessive MA20 extension are forced to
    chase-forbidden/watch-only.
  - Runtime sorting now prefers `pullback`, then `breakout`, then `rebound`,
    and rebound setup sizing is capped earlier when context weakens.
- Not confirmed:
  - Separate nominal price-tier strategies such as low-price vs high-price
    stock playbooks.
- Evidence level: code + tests, outcome review needed by setup type.
- Related tests:
  - `tests/test_trade_plan_logic.py`
  - `tests/test_intraday_execution_strategy.py`
- UI surface:
  - Autotrade candidate table and trade-plan badges.
- Owner agents:
  - `recommendation-quality-reviewer`
  - `strategy-edge-critic`
  - `qa-evidence-reviewer`
- Failure modes:
  - Setup labels can sound predictive even when execution should wait.
  - Strategy changes can affect autotrade candidate count sharply.
  - Rebound setups are the weakest live candidate for next-session use until
    more outcome evidence is collected.
  - Market-regime aggression now expands mostly in `good`; weaker breadth falls
    back to smaller deployed capital and fewer new buys.
- Safe next action:
  - Review outcomes separately for pullback, breakout, rebound, and breakdown.

## Strategy: Opening / Intraday Timing Rules

- Status: `active`
- Purpose: Keep real buys inside a controlled intraday window and avoid treating
  the market open as an unrestricted chase signal.
- Confirmed from code:
  - New buys are time-gated through risk preflight.
  - Default buy window is 09:15-15:20 KST.
  - Real autotrade start can use a previous-close reference snapshot during the
    08:30-09:14 KST premarket window instead of forcing a fresh scan first.
  - If no valid previous-close reference snapshot exists, real autotrade start
    still tries to refresh the candidate scan before real start; if refresh
    fails, real start is blocked.
  - During a real runtime cycle, sell monitoring runs first; then, if the buy
    window is open and the candidate scan is stale for real buys, the runtime
    can refresh the scan before buy-candidate evaluation.
  - The runtime no longer forces a pre-open intraday scan refresh just because
    the 08:30 KST data window opened; the first same-day buy refresh matters
    after the 09:15 KST buy gate, not before it.
  - Runtime cycles still require live price, preflight, entry range, CTX/live
    group checks, and risk gates after the window opens.
  - The opening phase exists in execution as a trailing-stop phase until 10:00
    KST; it widens trailing stop width for existing positions rather than
    creating an opening buy signal.
- Not confirmed:
  - A separate "opening buy alpha" strategy.
  - A rule that buys at the open only because a symbol is strong at the open.
- Evidence level: code + tests for buy window and intraday execution behavior.
- Related tests:
  - `tests/test_intraday_execution_strategy.py`
  - `tests/test_adaptive_risk_and_execution.py`
- Main code paths:
  - `domains/risk/risk_service_application.py`
  - `domains/risk/risk_logic_domain.py`
  - `domains/execution/execution_service_application.py`
  - `platform/api/web_shell_service.py`
- Failure modes:
  - Calling this an opening strategy can mislead operators; it is an execution
    timing rule, not a proven open-drive edge.
  - A previous-close reference snapshot is good enough for premarket engine
    start, but it is still too stale for same-day new buys after the open.
  - A fresh scan at the first buy-capable cycle can still be poor if live
    quotes, entry ranges, or CTX/live group checks fail after the open.
- Safe next action:
  - For next-session use, allow opening-period buys only after the 09:15 gate
    and only when the normal setup, live quote, preflight, and context checks
    pass.
  - If the user wants a true opening strategy, define it as a new hypothesis and
    collect separate opening-follow-through evidence before live use.

## Strategy: Preclose Pullback Entry

- Status: `active` plus `hypothesis`
- Purpose: Allow constrained late-day pullback entries when a candidate may be
  acceptable for next-session follow-through.
- Confirmed from code:
  - Time window is 14:40-15:20 KST.
  - Candidate must be pullback-like and `preclose_entry_ready`.
  - Price must not be too far above entry and not too close to stop.
  - Position size is scaled down.
  - Context weakening and market risk-off dampen readiness.
  - Runtime also requires preflight readiness, live/effective current price,
    entry/stop fields, and the active preclose window.
  - If the engine is already running and the scan has become stale, or the
    14:40-15:20 KST preclose window sees a candidate scan older than the
    preclose freshness limit, the runtime refresh path can rebuild candidates
    before late-day buy evaluation.
- Not confirmed:
  - A broad, validated "buy likely tomorrow risers at close" engine.
  - A safe preclose decision from an old morning snapshot without a near-close
    scan refresh or live quote check.
- Evidence level: code + tests; next-session gap/follow-through review needed.
- Related tests:
  - `tests/test_intraday_execution_strategy.py`
  - `tests/test_contextual_weakening_filter.py`
- UI surface:
  - Autotrade CTX card and candidate preclose line.
- Owner agents:
  - `strategy-edge-critic`
  - `qa-evidence-reviewer`
  - `execution-safety-reviewer`
- Failure modes:
  - Late-day entries can become overnight gap risk.
  - Strong context weakening may correctly disable entries but reduce
    opportunity count.
  - Treating the regular recommendation list as a "tomorrow riser" list can
    overstate the strategy; only pullback candidates that pass the preclose
    gate are eligible.
- Safe next action:
  - Confirm the runtime `cycle_scan_refresh` result near the 14:40-15:20 KST
    preclose window before trusting any late-day entry list.
  - Track next-session gap and follow-through before promoting as durable edge.

## Strategy: Pending Order And Execution Continuity

- Status: `active`
- Purpose: Keep the runtime aware of submitted but unfilled real orders and open
  positions instead of treating slow orders as completed.
- Confirmed from code:
  - Real broker submissions can return `fill_pending=True`.
  - Pending buys/sells are recorded as submitted.
  - Duplicate same-side orders are blocked while pending.
  - Runtime can continue monitoring when pending orders or positions exist.
  - Stale scans block buy readiness more than sell readiness.
  - Engine stop warns that submitted live orders are not canceled
    automatically.
  - Operators can explicitly submit live cancel requests for working real
    orders through `/api/autotrade/cancel-live-orders` with
    `confirm_live=true`.
  - Cancel requests mark the original local order as `cancel_requested`; the
    order is still treated as working until live sync confirms cancellation or
    fill.
  - Premarket readiness now blocks while live working orders remain.
  - Sell monitoring is loop-based: it needs a current price for the symbol, and
    real-mode sell decisions can be skipped when a live quote is required but
    unavailable.
  - Missing current prices now create an explicit `SELL_SKIPPED` action instead
    of silently skipping the position.
  - Same-group pending buy orders are counted into projected group exposure
    before a new buy is evaluated.
- Not confirmed:
  - Automatic cancellation of submitted live orders on engine stop.
  - Broker-native protective stop/target orders that remain active outside the
    Python loop.
- Evidence level: code + tests.
- Related tests:
  - `tests/test_real_sell_safety.py`
  - `tests/test_real_order_cancel_workflow.py`
  - `tests/test_adaptive_risk_and_execution.py`
  - `tests/test_live_holdings_sync.py`
  - `tests/test_today_real_trade_check.py`
- Owner agents:
  - `execution-safety-reviewer`
  - `qa-evidence-reviewer`
- Failure modes:
  - Live account sync gaps can still skip sells.
  - Stopping the engine does not cancel pending live orders unless the operator
    separately runs the explicit cancel workflow.
  - Missing current prices still mean no protective broker order fires from
    this Python loop; the system now exposes the skip, but it does not replace
    broker-native protection.
  - Pending buy group exposure depends on pending orders carrying `group_key`;
    older/manual orders without group metadata may not count.
- Safe next action:
  - Keep sell safety and account-sync readiness visible in UI/reviews.
  - Use explicit cancel during premarket/shutdown review, then wait for live
    sync confirmation before treating the order as gone.
  - Research broker-native conditional/OCO protection separately before scaling
    size; ordinary sell-limit orders are not a safe stop-loss substitute.

## Strategy: Price And Risk Based Entry, Exit, And Sizing

- Status: `active`
- Purpose: Adjust entry permission, exit behavior, and order quantity based on
  where the current price sits relative to entry range, target, stop, cash, and
  account risk.
- Confirmed from code:
  - Trade-plan logic creates setup-specific `entry_min`, `entry_max`,
    `stop_loss`, `target_1`, and `target_2`.
  - Pullback entries are built around MA/support; breakout entries are built
    around the box upper band; rebound entries are built around the current
    rebound base.
  - If the current price is more than about 1% above the preferred entry zone,
    long plans can become `chase_forbidden`.
  - If the current price is still below the preferred entry pocket, execution
    stays `wait`.
  - Gap versus MA20 at roughly 9% or more blocks disciplined long chasing.
  - Runtime buy execution blocks prices outside the entry range unless the
    constrained preclose pullback exception applies.
  - Runtime buy execution blocks new buys when price is already within roughly
    1% of the first target.
  - Preclose pullback entry is allowed only when price is no more than about
    1% above `entry_min` and not too close to `stop_loss`.
  - Order quantity is capped by both cash budget and risk budget.
  - Stop width converts current price versus stop loss into per-share risk; a
    wider stop reduces risk-based quantity.
  - Risk/reward below preferred thresholds reduces allocation and can block
    preflight.
  - High ATR, overheated volume, same-group exposure, and daily drawdown reduce
    allocation.
  - Daily drawdown checks include a conservative open-position unrealized
    drawdown blocker for new buys.
  - A 15m KRW seed capital profile now exists as `seed_15m`. When
    `capital_deployment_profile=seed_15m_fast`, the market-regime targets are
    an aggressive trial overlay: defensive 28% / 6 positions / 1 new buy per
    cycle, neutral 50% / 9 positions / 2 new buys, and good 75% / 12 positions /
    3 new buys. The rollback profile is `current_safe`, which preserves the
    existing defensive 18% / 3-position behavior.
  - New buy sizing now treats `minimum_order_notional_krw=300000` as a minimum
    position target, not a blind entry blocker. If the first computed order is
    below 300k KRW, the order plan uplifts quantity to the minimum notional when
    spendable cash and per-trade stop-risk budget allow it. If the uplift would
    exceed cash or risk, the buy is blocked before the broker call. A one-share
    high-price order above the minimum still passes normally. Existing positions
    below 300k KRW can be topped up by the minimum needed quantity so the total
    position value reaches 300k KRW, but positions flagged as under-minimum
    partial-fill cleanup remain cleanup-only and cannot be topped up.
  - Capital profiles explicitly handle <=12m, <=20m, <=40m, and <=70m KRW; the
    <=20m profile is named `seed_15m` and the <=70m profile is named
    `seed_50m`.
  - Sell monitoring uses price against dynamic stop, target 1, and target 2:
    first target can trigger partial profit, second target can trigger full
    exit, and post-partial positions use break-even/trailing-stop protection.
  - Stale safety-exit sell limits have an automatic cancel-then-reprice rule:
    for `stop_loss`, `trailing_stop`, `break_even_stop`, and
    `under_minimum_partial_fill_cleanup`, if a live SELL remains working for
    180+ seconds and the live price is below the submitted sell limit, the old
    sell is canceled first, and only after the working order disappears does the
    next cycle submit a market-like Kiwoom `hoga="03"` SELL. Stop-loss style
    exits pause all new buys while recovery is pending; under-minimum partial
    cleanup stays symbol-scoped and does not freeze unrelated new buys. The
    automatic reprice cap is 2 attempts per position; profit-target sells are
    excluded.
- Not confirmed:
  - Separate strategy branches by nominal stock price level.
  - A low-price/high-price playbook such as "cheap stocks use strategy A,
    expensive stocks use strategy B."
  - Slippage/liquidity-specific maximum order value rules.
- Evidence level: code + tests.
- Main code paths:
  - `domains/recommendation/trade_plan_logic_domain.py`
  - `domains/execution/execution_service_application.py`
  - `domains/execution/order_logic_domain.py`
  - `domains/risk/risk_service_application.py`
- Related tests:
  - `tests/test_adaptive_risk_and_execution.py`
  - `tests/test_intraday_execution_strategy.py`
- Owner agents:
  - `recommendation-quality-reviewer`
  - `execution-safety-reviewer`
- Failure modes:
  - Bad current price source can distort sizing.
  - Missing live prices can block otherwise valid actions.
  - The `seed_15m_fast` deployment profile is an active defensive/aggressive
    trial control, not proven edge. It increases deployment only after the
    same live quote, stale scan, live sync, daily loss, stop-loss streak, and
    group exposure gates pass.
  - If targets/stops are poorly generated, the price gate can look precise but
    still enforce a weak plan.
  - Near-target buy blocking may skip valid momentum continuation trades.
  - The `seed_50m` profile is a safety sizing profile, not a proven edge.
  - Open-position drawdown now blocks new buys when it is large, but it does
    not automatically liquidate positions.
- Safe next action:
  - Keep price source and freshness visible in reviews and UI.
  - If the user wants a true price-tier strategy, define it as a new hypothesis
    and test separately instead of mixing it into the existing risk-sizing
    rules.
  - Before scaling toward 50m KRW, review outcomes under the new `seed_50m`
    profile and decide whether slippage/liquidity caps are needed.

## Strategy: Autonomous Review / Learning Loop

- Status: `active` documentation system, `hypothesis` for true learning value.
- Purpose: Preserve daily evidence, project history, strategy hypotheses, and
  compact operating context so future agents can start with better context.
- Confirmed:
  - Daily project history and strategy memory files exist.
  - Agent state has compact continuity.
  - Document cleanup is governed by `docs/process/OPERATING_SYSTEM.md`; stale
    or duplicate docs can be merged and deleted when useful content is
    preserved.
- Not confirmed:
  - Automatic strategy improvement from outcomes without human review.
- Owner agents:
  - `strategy-edge-critic`
  - `docs-memory-curator`
  - `qa-evidence-reviewer`
- Safe next action:
  - Update `docs/daily_history/YYYY-MM-DD.md` after every meaningful task.
  - Promote only repeated/evidence-backed lessons to durable strategy memory.
