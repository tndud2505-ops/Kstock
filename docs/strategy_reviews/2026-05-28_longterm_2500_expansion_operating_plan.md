# Long-Term 2,535 Expansion Operating Plan

Date: `2026-05-28`
Scope: `longterm_research_only`
Mode: `paper_only`

## Goal

- Strategic ceiling: `2,535` common-equity-like names
- Current active universe: `1,142`
- Pending expansion queue: `1,395`
- Operating unit: fixed `200-name` batches
- No score input until both `12-month daily cache` and `taxonomy/theme mapping` are ready

## Core Principle

Expand the long-term universe in two separate loops:

1. `Coverage loop`
   - Pull the next `200-name` pending batch
   - Finish `prepare_daily_cache`
   - Resolve `review_taxonomy_then_prepare_daily_cache`

2. `Discovery loop`
   - Search weekly for new issue/theme evidence
   - Classify each issue as `official_policy`, `official_contract`, `issuer_event`, `sector_news`, or `rumor_watch`
   - Update manual theme/industry/stock mapping before any expansion-name score interpretation

This keeps the project from turning "more names" into "noisier names".

## Weekly Operating Cadence

### Monday

- Run the next `200-name` batch export.
- Separate rows into `prepare_daily_cache` and `review_taxonomy_then_prepare_daily_cache`.
- Freeze the current week's expansion scope so the batch does not drift mid-review.

### Tuesday

- Prepare missing `12-month daily cache` for taxonomy-ready rows.
- Mark unresolved cache failures separately from taxonomy failures.

### Wednesday

- Run weekly issue/theme search.
- Review only themes with enough evidence to matter for long-term research:
  - structural capex
  - policy/regulation
  - export/orderbook
  - supply-chain bottleneck
  - cycle-turnaround demand recovery

### Thursday

- Manually map issue/theme results to:
  - `theme_id`
  - `industry`
  - `sub_industry`
  - `value_chain`
  - `candidate_codes`
  - `reference_codes`

### Friday

- Promote only the names that are both:
  - taxonomy/theme mapped
  - cache ready
- Publish a short weekly operator summary:
  - cleared names
  - blocked taxonomy rows
  - blocked cache rows
  - new watch-only themes
  - promoted theme-linked names

## Search Universe For Weekly Discovery

Search should stay narrow and evidence-first.

### Priority source classes

1. `official_policy`
2. `official_contract`
3. `issuer_event`
4. `sector_news`
5. `rumor_watch`

### Rule

- `official_policy`, `official_contract`, and `issuer_event` can become score-candidate input after mapping and readiness gates.
- `sector_news` starts as `watch-only`.
- `rumor_watch` stays `watch-only` and cannot become score input by itself.

## Theme Classification Framework

Every discovered issue should be put into one primary class.

- `structural_theme`
- `official_policy_theme`
- `contract_order_theme`
- `supply_chain_theme`
- `cycle_turn_theme`
- `rumor_theme`

Recommended examples:

- `ai_power_grid`
- `space_rocket`
- `satellite_network`
- `defense_export`
- `value_up_policy`

## Stock Mapping Tiers

Do not map all names equally.

- `direct_beneficiary`
  - issuer is directly named, or business linkage is explicit
  - eligible for score-input review after cache and taxonomy are ready
- `value_chain_beneficiary`
  - supplier/component/equipment role
  - `watch_only` first
- `reference_only`
  - mentioned with the theme but direct linkage is weak
  - visible, but not score-input-ready

## Expansion Queue Classification

Each pending name should end the weekly cycle in one of these buckets:

- `ready_for_daily_cache`
- `ready_for_score_input_review`
- `theme_watch_only`
- `taxonomy_review_required`
- `data_cache_blocked`
- `excluded_from_expansion`

## Practical Search Keywords

Use keyword families, not one-off topic guesses.

- `방산`, `수출`, `수주`, `탄약`, `유도무기`, `체계`
- `로켓`, `발사체`, `우주항공`, `위성`, `지상국`
- `AI 전력`, `변압기`, `전선`, `냉각`, `데이터센터 전력`
- `밸류업`, `자사주`, `배당`, `지배구조`, `주주환원`
- `증설`, `CAPEX`, `신공장`, `라인 증설`, `양산`
- `회복`, `스프레드`, `가동률`, `업황`, `재고 정상화`

## Promotion Gate Before Universe Growth

Do not add names to the active long-term score lane just because they were found.

Required gate:

1. `common_equity_like = true`
2. `taxonomy_ready = true`
3. `12m_daily_cache_ready = true`
4. `score_blocked = false`
5. if theme-linked:
   - `theme_id` assigned
   - `mapping_tier` assigned
   - `evidence_tier` recorded

## Target Pace

- `200 names` per weekly batch
- expected clean pass:
  - around `170-190` names ready for daily-cache work
  - around `10-30` names held for taxonomy review
- total pending queue:
  - `1,395` names
  - about `7` weekly batches at current batch size

This means the realistic route to `2,535` is:

1. keep the batch conveyor moving
2. keep weekly issue/theme search small and evidence-first
3. let classification improve score quality, not inflate universe size blindly

## Recommended Next Work

- Continue `200-name` batch exports until the pending queue is exhausted
- Keep a weekly issue queue separate from the batch queue
- Add new themes before adding new theme-linked stocks
- Promote only `direct_beneficiary` names into score-input review
- Keep `value_chain_beneficiary` and `reference_only` visible but blocked by default
