# Short-Term Autotrade Runtime Guide

## Immutable BUY evidence

`ExecutionService.evaluate_and_buy` records final sizing, conditions and source
facts, then binds the existing intent key before broker BUY. REST reservations
and Gateway requests carry the same references; fill sync preserves them.
A storage failure blocks only the affected BUY, including a permitted top-up.
SELL monitoring is independent. The
[record/calculation contract](entry-evidence-and-performance.md) owns schema,
private storage, backup and the difference between a candidate return and a fill.

Legacy keeps all three entry types with the
[approved quantity coefficients](strategy-catalog.md#approved-entry-quantity-and-long-term-risk-policy).
Its minimum allocation/one-share uplift cannot undo the reduction. Below-minimum
new orders and top-ups beyond the reduced budget are skipped. Chart quantity,
entry window, gap, net reward/risk and structural exits retain existing behavior.
Chart pattern facts are recorded without treating compatibility four-factor
zeroes as observed scores.

Last updated: 2026-10-30 KST

## Approved four-factor deployment contract

This section supersedes older three-factor and weekly-selection descriptions.

| Component | Responsibility | Initial weight | GPT bounds |
| --- | --- | ---: | ---: |
| `lead_lag` | Existing daily 1–5-session official-industry relationships | 45 | 30–55 |
| `chart_type` | Shared 120-bar pattern structure, actual direction, progress, fit and freshness; neutral50 | 10 | 5–25 |
| `trend_structure` | Confirmed highs/lows and support/resistance reactions; neutral50 | 30 | 20–45 |
| `quality` | ATR and volume stability; no moving-average distance | 15 | 10–25 |

Final score is the four weighted components minus the separate short/loan penalty.
The live maximum penalty remains **0**; short/loan parameter optimization is deferred.
MA slopes/distances remain independent setup/filter inputs; they no longer replace
the shared geometric trend score. Missing chart/trend factors leave totals null
and cannot enter BUY ranking. Pattern names/search combinations add no score.
The legacy compound `pattern_score` remains for setup compatibility, not the new
weighted total. Legacy `rs`/`pattern` weights are readable but cannot become a new seal.

Every source release by default requires successful local GPT selection using only latest completed
session market strength, industry breadth, candidate distribution and data health.
Since October27 an operator may explicitly opt in to reuse the installed seal for a
release whose calculation identity, premarket config and score model version are unchanged
(`--reuse-installed-profile`); it is never automatic. See `docs/process/aws-operations-strategy.md`.
Weights are multiples of5, sum100 and stay in the table's bounds. The seal records
source commit, score model `candidate-four-factor-v2`, decision data fingerprint,
reference date, weights and reasons. Account cash/holdings are not sent to GPT.
Data-only automatic publication does not reselect. Morning scan generation time
and completed-candle reference date are separate: the local proposal rebuild
validates the source scan session, recomputes completed factors and records that
session without rewriting the running scan. AI may independently choose the same
weights again; changing numbers is not mandatory. Input/AI failure aborts the new
source release before runtime mutation, leaving the current source/profile running.
It cannot silently rebind old weights as a successful new decision. Explicit
operator retention still requires a successful fresh AI review and is not default.
The owning harness is `scripts/run_aws_release_handoff.py`; numeric-only selection
is `scripts/generate_candidate_score_deployment_profile.py`, covered by
`tests/test_candidate_score_deployment_profile.py`.

Weekly37-grid automatic selection is suspended. 08:20 derives the dated runtime
profile from the deployed seal; old weekly results cannot overwrite it. Same-day
restart reuse also compares the current seal. A mismatch clears profile consumers
and forces new BUY budgets to zero. Candidate ordering and threshold membership may
change; order permissions, allocation, position limits, sizing, stops and SELL
conditions do not change. Browser settings affect only the browser.

Public `/simulation`, browser workers/loaders/API types and replay/R2 publication
are removed. Internal `simulation_service`, feature-tape generation/materialization
and parameter evaluation remain for future offline validation. This temporary GPT
policy is not a backtested edge. Rollback restores source, matching seal and runtime
images together under the existing BUY fence and broker/local reconciliation.

## Daily lead/lag score

The active replacement changes only the RS recommendation component to
`industry-lead-lag-daily-role-max-v1`. It uses daily official-industry peer
relationships, not realtime price reactions or a separate entry engine. `rs_score`
remains the wire slot; legacy gap/similarity parameters no longer affect it.
Training varies the outer score weight; internal temporal weights are fixed.
Unconfirmed and insufficient relations keep a raw relation score of zero, but
their four-factor contribution is calculated from a neutral score of 50. A
confirmed `caught_up` or `relationship_departed` zero remains zero. The minimum
total score stays 55; this is a missing-evidence calibration, not a threshold
relaxation or positive lead/lag signal. Point-in-time replay and feature tape v3
carry the status used by this rule.
Existing setup, SELL, cash, order-count and broker/readiness checks still decide
execution. Rollback restores source and its matching sealed profile together; an
old profile or replay must not be relabelled as the current model.

## Live-price watch priority

The bounded live-price set always preserves open positions, working orders, and
market proxies first. Remaining slots prioritize candidates that have no static
block reason and are `now`, followed by supported pullback, breakout, and
rebound setups. A higher raw score with no supported setup must not consume the
last quote slot ahead of a currently executable supported setup. The limit
remains 48; this change only prevents false no-trade outcomes caused by missing
live quotes and does not make a candidate actionable by itself.

## Scope

This document explains the current short-term autotrade lane only.

It is an implementation guide, not the policy authority. Trading clocks,
live-order meaning, and safety boundaries are owned by
`docs/strategy_memory/trading-operations-strategy.md`; parameter definitions
and defaults are owned by
`docs/strategy_memory/premarket-parameter-inventory.md` and
`config/premarket_parameter_policy.json`.

- Included:
  - scan -> recommendation -> candidate -> runtime -> buy/sell execution
  - pullback / breakout / rebound / preclose current-price rerank entry
  - CTX brake, live-group overlay, risk preflight, position management
  - real trading readiness, stale-scan refresh, API-only restart safety
- Excluded:
  - `domains/longterm`
  - AI research/news/politics boards
  - long-term paper validation
  - research-only or watch-only boards that do not submit orders

## One-Page Summary

The current short-term engine is a long-only autotrade pipeline.

- The scan layer builds `MainRowData`.
- The recommendation layer ranks names with the four components defined above.
- The trade-plan layer converts a bullish row into one of:
  - `pullback`
  - `breakout`
  - `rebound`
  - `none`
- The runtime layer adds:
  - live price
  - stale-scan freshness
  - buy-window check
  - live account sync check
  - CTX brake
  - live-group overlay
  - risk preflight
- Only a candidate with `actionable=true` can become a normal BUY candidate in the current cycle.
- SELL is driven from existing positions, not from recommendation score.

The concrete close-time lane is
`shortterm_preclose_current_price_rerank`: prepare at 13:50, reprice and rerank
the complete eligible universe at 14:40, and allow selected pullback rows
through the normal execution gates until 15:15. It estimates next-session
follow-through; it does not guarantee a rise. The 16:20 job is data-only.

## End-to-End Flow

```text
scan universe
-> MainRowData
-> RecommendationService.build_recommendations()
-> TradePlan(build_trade_plan)
-> RecommendationSnapshot(cache/latest_scan.json)
-> WebShellService.list_autotrade_candidates()
-> runtime candidate decoration
-> actionable candidates only
-> ExecutionService.evaluate_and_buy()
-> BrokerClient.place_buy()
-> OrderStore / PositionService / live reconciliation

existing positions
-> live price collection
-> ExecutionService.monitor_and_sell()
-> BrokerClient.place_sell()
-> OrderStore / PositionService / live reconciliation
```

## Core Inputs And What They Mean

### Scan/Main Row Inputs

Main short-term candidates are built from `shared/models/scan.py:MainRowData`.
Important fields:

| Field | Meaning in current code |
| --- | --- |
| `signal_state` | Broad lane such as `BULLISH_CANDIDATE`, `BEARISH_WATCH`, `BREAKDOWN` |
| `pattern_name` | Pattern label such as `UP_CHANNEL`, `TIGHT_BASE`, `BREAKOUT_READY`, `EARLY_TURN` |
| `pattern_score` | Legacy compound pattern score used for setup compatibility |
| `rs_score` | Read-compatible daily lead/lag slot; new contracts also expose `lead_lag_score` |
| `bullish_score` / `breakdown_score` | Long strength and damage context |
| `ma20`, `gap20`, `gap60` | Reference price/trend distance inputs |
| `pullback20`, `rebound20` | Pullback and rebound features |
| `atr` | Volatility input used for setup, stop, and size |
| `vol_ratio` | Volume heat / confirmation |
| `box_upper`, `box_lower`, `breakout_proximity_pct` | Breakout box logic |
| `group_leader_weakness_score`, `group_breadth_weakness_score`, `market_risk_off_score`, `context_weakening_score` | Defensive context brake inputs |

### Recommendation Scores

- `lead_lag_score`: daily leader/follower relationship score.
- `chart_type_score`: category-only chart type score.
- `trend_structure_score`: trend/price-location component.
- `quality_score`: ATR/volume component without MA distance.
- `total_score`: four weighted factors minus separate short/loan deduction.
- `pattern_score`: legacy compound setup input, never a factor in the new total.

The short-term profile owns four outer weights, chart-type/trend/quality parameters
and the separate anomaly cap. Only outer candidate weights are GPT-selected in this
release. Entry, budget, allocation and SELL parameters keep their existing authority.

### 08:20 Premarket Parameter Snapshot

`prepare_premarket_parameters` validates the deployed four-factor seal against
source commit/model/config/data identity and derives one deterministic dated runtime
profile. It applies it while the engine is stopped or at the existing cycle boundary.
Same-day restart reuse compares the currently deployed seal, not just the old marker
or numerical weights. Weekly auto-selection is disabled and cannot replace this file.

Prepared, active and applied-consumer fingerprints must match. Missing or mismatched
identity clears readiness/consumers and sets new BUY budgets to zero; existing-position
monitoring and ordinary SELL continue through their unchanged checks. A public export
or browser setting cannot create an active private profile or grant order authority.
The premarket timeout remains bounded so it cannot occupy the scheduler through BUY open.

### Candidate Ranking

`domains/recommendation/recommendation_service_application.py`

For every `MainRowData` row:

1. Build a `TradePlan`
2. Compute `quality_score`
3. Compute `total_score`
4. Compute `preclose_entry_score`
5. Build a `RecommendationRowData`
6. Sort descending by `total_score`

### `preclose_entry_score`

Current formula:

- start from `total_score`
- if setup is not `pullback`, subtract `6`
- if `context_weakening_score > 35`, subtract `(score - 35) * 0.35`
- if `market_risk_off_score > 45`, subtract `(score - 45) * 0.15`
- clamp to `0..100`

This means `preclose_entry_score` is not an independent strategy.
It is a penalty-adjusted score layered on top of the normal recommendation row.

## Strategy Details

ATR in this guide means `wilder_true_range_14_v1`: Wilder-smoothed 14-session
True Range divided by the latest completed daily close. It requires daily high,
low, and previous close; a current-price quote alone is not substituted into
the last bar. October22 corrects only setup-recognition ceilings inherited from
the former close-to-close proxy: pullback6.0%, breakout5.6%. Paired OHLC
calibration supports this conservative2x rescale, not a profitability claim.
The separate rebound ATR>=4% risk brake, conservative size reductions and
ATR-based stop widths remain unchanged. Raising every ATR threshold was rejected.
See `docs/strategy_reviews/2026-10-22-shortterm-entry-funnel-review.md`.
Existing positions keep their stored ATR rather than receiving a retrospective
rewrite.

## 1. Pullback

Code:

- `domains/recommendation/trade_plan_logic_domain.py`
- `domains/execution/execution_service_application.py`

Detected when all of these are true:

- `signal_state == BULLISH_CANDIDATE`
- `pattern_name in {"TIGHT_BASE", "UP_CHANNEL"}`
- `-2.5 <= gap20 <= 4.5`
- `2.0 <= pullback20 <= 12.0`
- `atr <= 6.0` when ATR exists

Trade-plan output:

- `trade_setup = "pullback"`
- entry zone:
  - around `ma20 +/- 0.45 * ATR price width`
  - fallback to derived `close` if `ma20` is missing
- stop:
  - `min(box_lower or ma20, close - 1.1 * ATR price width)`
- targets:
  - first use the nearest valid resistance above entry from box upper and
    20/60/120-session highs
  - block the entry when that first structural target is below `1.5R`
  - use `1.5R / 2.5R` only when no valid structural target exists
  - keep `target_2` at least one additional risk unit above `target_1`
- size base:
  - `_position_pct(base=10)` and then clamped to `5..15%`

Execution state:

- `chase_forbidden` if derived `close > entry_ref * 1.01`
- `wait` if derived `close < entry_min * 0.995`
- otherwise `now`

Extra brakes:

- if `gap20 >= 9.0` -> `chase_forbidden`
- if `context_weakening_score >= 70` -> `wait`, size cap `<= 6%`
- if `context_weakening_score >= 50` -> warning, size cap `<= 8%`
- if `market_risk_off_score >= 70` -> size cap `<= 8%`

Order connection:

- Yes, this is fully BUY-connected.
- This is also the only setup eligible for the special preclose entry exception.

## 2. Breakout

Detected when either branch is true:

- box breakout branch:
  - `box_upper` exists
  - `breakout_proximity_pct <= 1.4`
  - `vol_ratio >= 1.05` when present
  - `bullish_score >= 60`
  - `gap20 <= 6.0` when present
  - `atr <= 5.6` when present
- explicit pattern branch:
  - `pattern_name == "BREAKOUT_READY"`
  - `bullish_score >= 63`
  - `vol_ratio >= 1.1` when present
  - `gap20 <= 5.5`
  - `atr <= 5.6`

Trade-plan output:

- `trade_setup = "breakout"`
- entry zone:
  - `box_upper * 0.998` to `box_upper * 1.003`
  - fallback to derived `close`
- stop:
  - `min(ma20 or box_lower, close - 1.0 * ATR price width)`
- targets:
  - use the next 20/60/120-session resistance and box measured move
  - block when the nearest structural target is below `1.5R`
  - use `1.5R / 2.5R` only when no valid structural target exists
- size:
  - same `_position_pct(base=10)` base as bullish long setups

Runtime brakes:

- if `context_weakening_score >= 50`, breakout is forced to `wait`
- live-group breakdown can block new breakout entries completely
- order sizing uses the approved legacy breakout multiplier in the catalog

Order connection:

- Yes, BUY-connected.
- Runtime sorting prefers `pullback` first, then `breakout`, then `rebound`.

## 3. Rebound

Detected when either is true:

- `pattern_name == "EARLY_TURN"` and:
  - `pattern_score >= 50`
  - `bullish_score >= 60`
- or:
  - `rebound20 >= 6.5`
  - `pattern_score >= 52`
  - `bullish_score >= 60`
  - `vol_ratio >= 1.0` when present

Trade-plan output:

- `trade_setup = "rebound"`
- base price:
  - derived `close`, fallback `ma20`
- entry zone:
  - `base +/- 0.5 * ATR price width`
- stop:
  - `base - max(1.2 * width, 1.0 * ATR price width)`
- targets:
  - use MA20, box upper and 20/60/120-session highs in price order
  - block when the nearest structural target is below `1.5R`
  - use `1.5R / 2.5R` only when no valid structural target exists
- size:
  - `_position_pct(base=10)`
  - then capped to `<= 8%` before the harder runtime brakes

Hard brakes:

- if `atr >= 4.0` or `gap20 >= 7.0`
  - `execution_status = chase_forbidden`
  - size cap `<= 6%`
- if `context_weakening_score >= 52`
  - `wait`
- if `context_weakening_score >= 52`
  - size cap `<= 7%`
- live-group breakdown can block new rebound entries completely
- order sizing also reduces rebound with strategy multiplier `0.45`

Order connection:

- Yes, BUY-connected.
- The weakest and most defensive of the three long setups, and the first one to be scaled down when context quality fades.

## Runtime posture: market regime

The runtime uses a small market-regime gate before sizing and cycle buy count.

For the default `current_safe` capital-deployment profile, the following are
base regime fields. A readiness-passing runtime allocation can override the
effective exposure target and KRW budget, so inspect the active policy rather
than assuming these are the current cash limits:

- `good`
  - requires strong breadth and top-candidate quality
  - target investment ratio `0.78`
  - target position count `9`
  - cycle new-buy cap `4`
- `neutral`
  - stays deliberately more conservative than `good`
  - target investment ratio `0.36`
  - target position count `5`
  - cycle new-buy cap `1`
- `defensive`
  - target investment ratio `0.18`
  - target position count `3`
  - cycle new-buy cap `1`
- `risk_off`
  - new buys disabled

For `seed_15m_fast`, the target investment ratio is interpreted as combined
account exposure, not short-term-only exposure:

- It applies to `small_seed_10m`, `seed_15m`, `seed_30m`, and the fixed-planning
  `seed_50m` capital profile.
- REST `general` execution preserves it; REST `pilot` deliberately forces
  `current_safe`.
- `defensive`: `0.30`, target `6` positions, `1` new BUY per cycle
- `neutral`: `0.50`, target `9` positions, `2` new BUYs per cycle
- `good`: `1.00`, target `12` positions, `3` new BUYs per cycle
- The active hard ceilings remain `12` open positions and `4` new BUYs per
  cycle. The daily BUY limit, orders-ready state, quote/freshness checks,
  drawdown and stop-loss brakes, group exposure, broker quantity/notional caps,
  and buy window continue to block or reduce orders independently.
- A working BUY for a symbol without an existing position reserves one position
  slot until it fills or leaves working state. Duplicate working BUY records for
  the same symbol reserve one slot; a top-up for an existing position reserves
  no additional slot.

Order planning caps the next BUY by the remaining value under that combined
exposure target. If long-term holdings or existing short-term holdings already
fill the target, the next short-term BUY quantity is `0`.

This means the engine adds aggression mainly in `good`, while `neutral` and
`defensive` preserve capital and wait for better breadth. Even in `good`,
available cash, cash reserve, per-trade risk, position count, and Gateway hard
caps can keep actual exposure below the target.

The fast overlay does not add a time-based exit. Existing positions still exit
only through the active stop, break-even/trailing, and target rules. Any maximum
holding rule is a separate strategy change requiring replay evidence.

## 4. Preclose Current-Price Rerank Entry

This is the concrete late-day implementation of “현재가로 다시 등급을 매겨
다음 세션 상승 가능성이 있는 종목을 산다.” It is still a hypothesis, not a
guaranteed tomorrow-riser engine.

Clock and universe contract:

- `13:50 ~ 14:40 KST`: broad read-only preparation scan
- `14:40 ~ 15:15 KST`: current-price rerank and submit window
- the broad preparation scan and current-price rerank retain the complete
  structured bullish setup universe
- `48` is the maximum size of one live-quote request batch, not a global
  candidate cap; a larger legacy environment value is clamped to `48`, and
  larger universes are processed in consecutive batches
- no candidate is silently truncated; a missing batch, missing quote, or
  deadline crossing blocks the decision
- requested and resolved universe membership must match exactly by count and
  fingerprint before the snapshot can become ready
- snapshot age `<= 15 minutes`
- live quote age `<= 120 seconds`
- live price coverage `100%` across the complete rerank universe
- rank by preclose score, total score, RS, then code
- select at most two rows per session and one row per group
- live order eligibility is pullback-only; breakout/rebound remain quoted
  shadow outcomes and cannot become live orders
- the later order-cycle price warmup reuses the same bounded batching path;
  each code keeps its actual batch quote timestamp for the 120-second freshness
  gate
- rerunning or failing the rerank preserves the same-session order-attempt
  trace; each attempt is persisted before evaluation and cannot reset or exceed
  the two-attempt session cap
- attempted group identities are preserved with the codes, so a rerank cannot
  substitute another code from a group already attempted that session
- the preparation phase shares the same trace-preservation contract on every
  success, blocked, running, and failure result
- `16:20 KST`: public data refresh/deploy only, no BUY

Required conditions at runtime:

- `preflight_ready == true`
- `trade_setup == "pullback"`
- no live-group block
- `preclose_entry_score >= 60`
- `context_weakening_score < 58` when CTX brake is enabled
- `market_risk_off_score < 65`
- live/effective current price exists
- still before the `15:15` preclose submit deadline
- `entry_min` exists
- `stop_loss` exists
- `effective_current_price <= entry_min * 1.01`
- `effective_current_price > stop_loss * 1.02`

What changes versus normal buy:

- only a row selected by the persisted daily decision can be promoted from
  runtime `wait` to runtime `now`
- execution still uses live/effective current price, not a stale prior close
- order quantity is scaled by `preclose_entry_position_scale = 0.5`
- order and decision rows share a stable preclose decision ID

What it is not:

- not a news/AI tomorrow-riser lane
- not a guaranteed next-session rise
- not a live breakout/rebound close-entry lane until shadow evidence is reviewed

## 5. Breakdown Follow

Detected from bearish lanes:

- `signal_state in {"BEARISH_WATCH", "BREAKDOWN"}`
- `signal_state == "BREAKDOWN"` or `breakdown_score >= 45`

Trade-plan output exists:

- `trade_setup = "breakdown_follow"`
- short-like entry/stop/targets are computed

But current execution meaning is:

- long-only engine keeps this defensive
- `execution_status = wait`
- this is not connected to long BUY orders

Practical meaning:

- visible as caution/watch context
- not a current live short-selling engine

## 6. CTX Brake And Live-Group Overlay

These are defensive layers, not standalone alpha strategies.

### CTX Brake

Primary inputs:

- `group_leader_weakness_score`
- `group_breadth_weakness_score`
- `market_risk_off_score`
- merged `context_weakening_score`

Effects:

- `>= 70`
  - force `wait`
  - `WATCH_EXIT`
  - size cap tighter
- `>= 50`
  - breakout/rebound forced to `wait`
  - `WATCH_TIGHT`
  - size cap tighter

### Live-Group Overlay

The runtime builds a live watch set, pulls live prices, then computes per-group live signals:

- `GROUP_SURGE`
- `GROUP_BUILDING`
- `GROUP_WEAKENING`
- `GROUP_BREAKDOWN`

Positive alignment:

- can add `+2 .. +4` to runtime score

Negative alignment:

- can subtract `-8 .. -12`
- can cap `suggested_position_pct <= 4`
- can block:
  - breakout/rebound entries immediately
  - severe pullback entries when breakdown is strong enough

### Watch Levels

Current watch levels are runtime operator hints:

| Watch level | Meaning |
| --- | --- |
| `FAST` | preflight-ready and entry live now |
| `MEDIUM` | structurally eligible but not in live entry window yet |
| `SLOW` | watch-only or preflight blocked |
| `WATCH_TIGHT` | risk is elevated, tighten monitoring |
| `WATCH_EXIT` | group/context damage is severe, defensive attention |
| `NONE` | blocked or no active watch meaning |

`watch_level` itself does not place orders.
It is an operator/runtime monitoring signal.

## 7. Sell Logic

SELL is position-driven.
The recommendation rank does not directly trigger SELL.

Main function:

- `ExecutionService.monitor_and_sell()`

Required inputs:

- current price per held symbol
- in real mode, live quote is required when `require_live_prices=True`
- since October28 a ka10001 quote counts as live only when it is today's traded
  price: explicit zero same-day volume/open or a price outside the reported
  same-day high/low returns no price, so the symbol is skipped this cycle and
  retried next cycle; unknown fields keep the previous behavior
  (`domains/execution/kiwoom_rest_execution_adapter.py::_quote_freshness`)

Per-position flow:

1. Skip if no current price
2. Skip if real mode requires live quote and source is not live
3. Update mark price on the stored position
4. Skip if qty `<= 0`
5. Skip if a SELL order is already pending
6. Compute `dynamic_stop`
7. Evaluate stop first
8. Evaluate `target_2`
9. Evaluate `target_1` partial sell

### Dynamic Stop

Dynamic stop is the maximum of available stop candidates:

- original `stop_loss`
- if `partial_taken = true`
  - break-even at `avg_price`
  - trailing stop from `highest_price`

Trailing stop width:

- base from `ATR * 0.8`
- clamped between `1.2%` and `2.2%`
- widened in the opening phase before `10:00`
- tightened after `14:30`

### Sell Priority

Current priority is:

1. stop / break-even / trailing stop
2. `target_2` full exit
3. `target_1` partial exit

This is the current practical priority order when multiple sell concepts overlap.

### Partial Exit

When `target_1` is reached and `partial_taken` is false:

- sell `max(1, qty // 2)`
- later remaining shares are managed by break-even/trailing stop and `target_2`
- immediate fills and later holdings reconciliation use the same canonical
  `target_1` reason, so the partial exit cannot submit twice

Protective stop, break-even and trailing orders use a 60-second stale-order
threshold. Before 15:15, a stale working order may be cancelled only after exact
account/session/code/side/quantity and original-order identity reconcile. Market
reissue waits for terminal cancellation evidence. At or after 15:15, the engine
keeps the existing order and does not begin a cancel/reissue sequence that cannot
finish before the 15:20 SELL boundary. A reprice-owned BUY pause is released only
after a fresh live sync proves that no working SELL or pending reprice remains.

Each SELL journal keeps the position's explicit strategy scope, observed holding
sessions, MFE, MAE and target status. Unscoped/manual positions are still protected,
but their SELL proceeds do not receive short-term lane recycling credit.

## 8. Candidate Runtime Contract

Runtime candidate decoration adds the fields that actually matter for autotrade.

Important fields:

| Field | Meaning |
| --- | --- |
| `execution_status` | setup-time status from `TradePlan` |
| `runtime_execution_status` | live-price-aware status after runtime overlay |
| `preflight_ready` | risk preflight passed and no extra blockers |
| `preclose_entry_ready` | special late-day pullback exception is allowed |
| `actionable` | `preflight_ready && runtime_execution_status == "now"` |
| `block_reason` | early candidate rejection such as unsupported setup |
| `preflight_blockers` | explicit list of why BUY is blocked now |
| `effective_current_price` | runtime price used for decisioning |
| `price_source` | `live`, `snapshot`, or position/cache-derived fallback |
| `runtime_total_score` | score after live-group overlay adjustment |

Important detail:

- `runtime_execution_status == "now"` alone does not mean the engine can buy
- the engine should treat `actionable=true` as the final normal BUY gate

## 9. Why A Recommendation May Not Trade

There are several layers where a row can stop.

### Candidate-level block reasons

Current hard candidate block reasons include:

- `signal_state != BULLISH_CANDIDATE`
- unsupported `trade_setup`
- `execution_status` already blocked
- `total_score < 55`
- `risk_reward_1 < 1.5`
- `pattern_name == "EXTENDED"`

### Runtime extra blockers

Real mode runtime can add:

- stale scan blocker
- live quote required blocker
- group live block
- CTX brake wait
- buy window closed

### Risk preflight blockers

Risk preflight can block new buys for:

- daily realized loss limit reached
- daily total trade limit reached
- daily new-buy limit reached
- per-symbol daily buy limit reached
- max open positions reached
- group exposure limit reached
- consecutive stop-loss limit reached
- open-position drawdown too large
- buy window closed
- stale snapshot
- existing position
- pending buy already exists
- current price unavailable
- not enough cash for one share
- missing position size
- `risk_reward_1 < 1.5`
- stop width too tight or too wide
- stop loss above current price
- target below current price
- shared short-term + long-term daily BUY budget exhausted
- one-share price above the remaining daily BUY budget

## 10. BUY Execution Path

Normal BUY loop:

1. Engine must be active
2. No existing position in the symbol
3. No pending BUY in the symbol
4. Symbol day-buy limit not exceeded
5. Current price must be inside `entry_min ~ entry_max`
   - unless preclose pullback exception is active
6. Price must not already be too close to `target_1`
7. Risk preflight must pass
8. Order size is computed
9. `BrokerClient.place_buy()` is called

### Order Size Calculation

Order size is the min of:

- cash/allocation budget
- risk budget
- remaining daily, rolling-5 and rolling-20 BUY budget
- broker quantity/value limits
- the general-path `1,000,000 KRW` per-order ceiling

Inputs that can reduce size:

- `suggested_position_pct`
- ATR high
- `risk_reward_1 < 2.0`
- same-group penalty
- strategy multiplier
  - legacy types use the [approved catalog coefficients](strategy-catalog.md#approved-entry-quantity-and-long-term-risk-policy)
- volume heat penalty
- drawdown penalty
- capital profile
- regime daily cash cap and remaining shared BUY budget
- regime target exposure / target position count, which can cap but never raise
  a risk-reduced amount

The regime minimum is an economic filter, not an uplift target. If the calculated
order is below 100,000/200,000/300,000 KRW for defensive/neutral/good, the BUY is
skipped; quantity is never increased to reach the minimum. One share is allowed
only when that share itself is at or above the minimum and every cash, risk,
rolling-budget and gateway cap permits it. Preclose 0.5 scaling follows the same
rule and cannot restore the original quantity.

### Fixed Strategy Planning Capital

Real mode uses a fixed `50,000,000 KRW` strategy-planning base. This is a
planning and risk denominator, not a claim that the broker account contains
that cash and not permission to borrow or overdraw.

- strategy deployed capital = holding quantity times average cost plus exact
  working-BUY remaining quantity times submitted price
- strategy remaining capital = `max(0, 50,000,000 - deployed capital)`
- new BUYs stop when strategy remaining capital is at or below `500,000 KRW`
- executable cash is the smaller of broker orderable cash and strategy
  remaining capital
- accepted BUYs reserve their notional immediately inside the same cycle
- broker holdings/open orders and local state are merged by exact identity, so
  one position or padded/unpadded broker order number is counted once
- missing or invalid holding/order identity fails closed instead of assuming
  unused capital
- paper mode keeps its existing cash semantics

The fixed planning base does not bypass score, risk/reward, stop, time,
position, group, daily/rolling BUY, drawdown, broker quantity/notional, or
order-authority gates. A BUY may therefore stop before the `500,000 KRW`
capital floor for one of those independent reasons.

### Shared Daily BUY Budget

The engine evaluates both count limits and KRW notional limits. The table below
is the code fallback only while runtime allocation is inactive. A readiness-
passing checked-in runtime profile activates continuous net-equity allocation
and overrides these target/cap amounts.

| Inactive-runtime regime fallback | Target | Hard cap | Effective minimum order |
|---|---:|---:|---:|
| `risk_off` | 0 | 0 | 0 |
| `defensive` | 200,000 | 300,000 | 100,000 |
| `neutral` | 400,000 | 500,000 | 200,000 |
| `good` | 700,000 | 900,000 | 300,000 |

- These amounts are account-wide daily new-BUY limits across short-term and
  long-term strategy scopes.
- Working BUY orders reserve notional. Final rejection or cancellation releases
  only the unfilled portion.
- Same-day SELL does not replenish consumed BUY budget.
- A filled SELL recycles total and matching strategy-lane rolling capacity from
  the next actual KRX session. The fill session, not submission session, is used.
- Missing fill time, unfilled/rejected/cancelled SELL, and unscoped historical
  SELL receive no lane recycling credit. Partial fills recycle only the confirmed
  filled quantity.
- `700,000` is only the fixed-fallback good-regime soft target, not the active
  continuous profile's minimum. Do not weaken score, RR, CTX, price, loss, or
  broker gates to fill it.
- The 09:01 long-term phase uses only its share of the current account-
  proportional daily and rolling shared caps. There is no fixed 300,000 KRW
  long-term quota; remaining short-term room is recalculated after reservations.
- The economic minimum is never lowered because a daily or per-cycle budget is
  smaller. The order is skipped instead of forcing or shrinking the policy floor.

### Short-Sale / Lending Composite Risk

- Runtime consumes the server-computed `short-value-loan-composite-risk-v3`
  score. `ka10014` supplies short trade quantity, value, ratio, and average
  price; `ka10015` supplies the same-day total trade value denominator.
- Quantity-ratio flow uses current/exact 5-day/exact 20-day observed averages at
  50/30/20. Short evidence uses quantity flow/current value ratio/prior-40-day
  value spike at 70/15/15, then combines short evidence/lending at 85/15. The
  40-day comparison is KSTOCK-internal, not an official KRX ratio.
- Missing evidence retains its fixed denominator share and is not reallocated.
  Public recommendation research, long-term research, and simulation apply
  `risk_score / 100 * max_penalty`, capped by `max_penalty: 0..10`.
- Live candidate refresh currently runs `anomaly_execution_mode=shadow` with
  `anomaly_live_max_penalty=0`. It records the requested v3 evidence but applies
  zero deduction to live rank and eligibility. A non-zero live cap requires a
  separate reviewed profile/config change; rollback is `shadow` plus zero.
- Public settings for periods, evidence, short/loan mix, ranges, and maximum
  deduction are browser-local research controls. Browser recomputation changes
  public scanner/anomaly/simulation comparison only, never the runtime profile.
- Lending requires observed short-evidence confirmation. Reported net short
  balance and KRX short-sale-overheat designation are uncollected and excluded;
  executed short flow and lending balance are not remaining net short positions.
- v1/v2 artifacts remain backward-readable with legacy short-ratio/lending
  meaning and do not gain synthetic v3 value evidence.
- The public anomaly view is one searchable/sortable full-common-universe
  table. Private scoring retains additional history and coverage evidence.
- The deduction can change rank or eligibility but cannot directly create a
  SELL or increase size. Reconstructed history remains
  `derived_unverified_scored` and cannot prove promotion readiness.

### Regime Score And Exposure Calibration

The continuous 0-100 market-strength/net-equity profile is built into the dated
runtime profile. Candidate scoring and candidate-level thresholds consume it,
and WebShell forwards allocation/execution/risk values through the runtime
consumer without authorizing orders. The current artifact is the checked-in
fallback, but readiness-passing fallback still activates continuous allocation;
fixed `current_safe` KRW bands apply only when runtime allocation is inactive.
Readiness failure does not yet prove rollback of an already activated candidate
profile. Targets never force a BUY or SELL. Full anchors, drift, and evidence
gates live in `docs/strategy_memory/premarket-parameter-inventory.md`.

If computed `qty <= 0`, the engine does not buy.

### Broker Result Handling For BUY

The engine distinguishes:

- rejected before submit
- submitted / reconciliation pending
- fully filled

Important safety behavior:

- If BUY is not filled and only `fill_pending=true`, the order is recorded but a local position is not created yet.
- A local position is created only on actual fill.
- An empty broker open-order list does not clear a same-session local pending
  order by itself. Same-session terminal reconciliation requires exact broker
  evidence with matching account, session date, symbol, side, quantity, and
  order number. A legacy local row without an order number may adopt one only
  when that complete sealed identity matches exactly one row.
- Missing, conflicting, ambiguous, or unmatched broker evidence is ignored
  without creating a synthetic order row. Once a local row is terminal, later
  working or terminal evidence cannot reopen or downgrade it.

This avoids fake local holdings after a timeout or broker-ack delay.

## 11. SELL Execution Path

Broker result handling for SELL is symmetrical:

- rejected before fill
- submitted / reconciliation pending
- fully filled

Important safety behavior:

- If SELL is only `fill_pending=true`, the engine records the order but does not close the local position yet.
- A local position is reduced or closed only on actual fill.

This avoids false local flat-state after a timeout or reconciliation delay.

## 12. Real Trading Readiness

Real autotrade start requires more than "server open and login done".

Current readiness checks include:

- backend is real
- Kiwoom connected
- primary order/API session connected
- server mode is not simulation
- resolved account number exists
- 4-digit account password configured
- `auth_status == ready`
- `financial_snapshot_ready == true`
- external Gateway connected when split mode is active
- Gateway `order_submit == true`
- `tmp/auto_prepare.paused` is not active
- candidate scan is buy-fresh, or a previous-close reference snapshot is
  available for premarket engine start
- successful fresh live holdings/open-orders sync exists

Automation ownership:

- On this workstation, Windows Task Scheduler registration can still fail with
  `Access is denied.`
- As of 2026-07-01, Kiwoom auto-prepare autostart is disabled by default on
  this workstation. The Startup-folder launcher is a no-op, the
  `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\KIWOMAutoPrepareForever`
  fallback is removed, and `tmp/auto_prepare.paused` is present.
- Re-enabling unattended auto-prepare requires an explicit operator action:
  run `scripts/register_kiwoom_auto_prepare_task.ps1 -EnableAutoPrepare`, and
  add `-EnableLoginFallbacks` only if Startup/HKCU fallback launchers are
  intentionally wanted.
- When intentionally enabled, the forever loop owns the weekday
  `08:40 -> 09:05 -> 09:08 -> 09:12 -> 09:15` morning chain. Treat that as an
  opt-in live automation path, not the default workstation state.

Current freshness windows:

- normal real scan freshness: `30` minutes
- preclose decision snapshot freshness: `15` minutes
- preclose live quote freshness: `120` seconds
- live sync freshness requirement: roughly `4` minutes max age
- October14 main correction (tested, private deployment pending): the scheduler
  validates the complete same-session daily prerequisite independently of
  intraday row freshness, preserving required stages, exact tradable membership,
  anomaly receipt/schema/hash and provider-session checks after240 minutes
- prior-session/future evidence still fails; the independent per-row30-minute
  BUY gate, live quotes and public publication freshness remain unchanged
- if a live-sync call returns `sync_in_progress` while a cached live-sync
  timestamp is still inside that freshness window, the engine should preserve
  the fresh sync state instead of downgrading runtime readiness to a hard
  failure

Buy window:

- opens: `09:15 KST`
- closes: `15:15 KST`
- protective SELL monitoring remains separate through `15:20 KST`

Start rule:

- `08:30 ~ 09:14 KST` premarket start is allowed when either:
  - today's candidate scan is already fresh
  - or the latest successful snapshot came from the previous trading session
    after the close
- this premarket exception allows engine start and monitoring only
- new buys still stay blocked until today's first buy-fresh refresh succeeds
- outside that premarket window, start is still blocked unless there is already
  active work such as positions or pending orders

## 13. Scan Refresh, Partial Refresh, And Snapshot Safety

Normal snapshot path:

- full candidate snapshot is saved to `cache/latest_scan.json`
- saved snapshots include `scoring_version`
  `rs_gap70_similarity30_quality_no_similarity_v1`

Runtime refresh behavior:

- before real start, stale scan can still trigger a refresh when no valid
  premarket reference snapshot exists
- during a real cycle, stale scan can trigger a refresh
- the existing targeted refresh writes its own partial snapshot; it does not
  refresh the canonical full snapshot's age
- the October14 scheduler correction preserves daily readiness separately from
  those candidate rows. Its existing pause reconciliation is limited to
  `public_trading_data_not_ready`; operator/deployment pauses are untouched.
  This correction has not been deployed or used to release the current pause
- the 13:50 preparation scan and 14:40 live-price rerank own a stricter
  15-minute decision snapshot contract

Important safety rule:

- explicit full refresh still rebuilds the canonical snapshot
- explicit autotrade candidate refresh applies the selected recommendation
  score basis before the candidate list is cached
- autotrade candidate score-basis changes are rejected while the engine is in
  an active state
- default start-time partial refresh saves targeted symbols to
  `cache/latest_scan_partial.json`; reading overlays only rows newer than the
  corresponding canonical rows and preserves each row's actual collection time
- preclose refresh still writes to the dedicated preclose snapshot path
- the atomic daily decision is written under
  `cache/preclose_rerank/YYYY-MM-DD.decision.json`

The score-basis refresh changes candidate ranking only. It does not change
broker submission, live-order enablement, risk preflight, position sizing,
pending-order reconciliation, stop/target logic, or CTX/live-group safety
gates.

Current hardening:

- full runtime refresh saves to `cache/latest_scan.json`
- targeted partial runtime refresh saves only its rows to
  `cache/latest_scan_partial.json`; it cannot replace the canonical full snapshot
- default start-time refresh should prefer targeted append mode over a broad full-universe rebuild
- explicit full refresh should keep a slower request interval than append refresh
- successful canonical snapshot refresh can trigger public static web-data
  export through `scripts/refresh_public_web_static_data.ps1`
- partial refresh does not trigger public-site export; the existing full-data
  publisher owns that separate path

This reuses the existing intraday owner without another full-universe scan,
timer or service. A newly refreshed subset does not make untouched rows fresh.

## 14. Holdings Sync And Missing Strategy Context

After real-account sync, the system tries to restore strategy context for live holdings from:

1. existing local position context
2. latest engine BUY order
3. candidate snapshot seed

Fields restored when available:

- `group_key`
- `stop_loss`
- `target_1`
- `target_2`
- `partial_taken`

This matters because:

- synced live holdings without stop/target should not automatically become strategy-managed by mistake
- the API state now separates:
  - `auto_managed_positions_missing_risk_levels`
  - `manual_watch_positions_missing_risk_levels`
- keepalive or manual refresh callers must inspect the returned
  `live_sync_result`; a transport-level `200 OK` alone is not enough to claim
  the runtime live-sync contract was refreshed

## 15. What Is Not Connected To Live Orders

These are visible or computed, but not current direct live BUY strategies:

- `breakdown_follow`
- `BEARISH_WATCH`
- `BREAKDOWN`
- `watch_level` itself
- broad "tomorrow riser" idea
- breakout/rebound preclose live entry; these remain shadow outcomes
- the public long-term research board as a short-term BUY source; long-term
  execution uses its own engine, state, double opt-in, and 09:01-09:10 window
- AI/news/politics research board
- paper validation boards

Also note:

- free-form display text such as `reason` or UI labels does not place orders
- structured fields like `trade_setup`, `entry_min/max`, `stop_loss`, `target_1`, `risk_reward_1`, live price, and preflight state are what the engine actually uses

## 16. Operator Checklist

When asking "why did it not trade?" inspect in this order:

1. `mode`
2. `engine_state`
3. `readiness.live_ready`
4. `start_available`
5. `snapshot_scanned_at` and `real_scan_fresh`
6. `last_live_sync_status` and `last_live_sync_at`
7. candidate `block_reason`
8. candidate `runtime_execution_status`
9. candidate `preflight_ready`
10. candidate `actionable`
11. candidate `preflight_blockers`
12. pending order existence
13. existing position existence
14. price source being `live` in real mode

## 17. File Map

Main code paths:

- `shared/models/scan.py`
- `shared/models/recommendation.py`
- `domains/recommendation/scoring_logic_domain.py`
- `domains/recommendation/trade_plan_logic_domain.py`
- `domains/recommendation/recommendation_service_application.py`
- `domains/execution/order_logic_domain.py`
- `domains/execution/execution_service_application.py`
- `domains/risk/risk_logic_domain.py`
- `domains/risk/risk_service_application.py`
- `platform/api/web_shell_service.py`
- `storage/snapshot_store.py`
- `platform/persistence/snapshot_store.py`
- `KIWOMWEB/src/pages/operator/AutoTradePage.tsx`
- `KIWOMWEB/src/api/autotradeApi.ts`
- `domains/strategy_parameters/deployment_profile.py` for the source-bound seal
- `scripts/materialize_internal_feature_tape.py` for internal-only replay inputs

Relevant tests:

- `tests/test_trade_plan_logic.py`
- `tests/test_intraday_execution_strategy.py`
- `tests/test_autotrade_context_contract.py`
- `tests/test_autotrade_start_scan_refresh.py`
- `tests/test_today_real_trade_check.py`
- `tests/test_real_sell_safety.py`
- `tests/test_live_group_runtime_overlay.py`
- `tests/test_live_holdings_sync.py`
- `tests/test_gateway_execution_reconciliation.py`
- `tests/test_real_order_cancel_workflow.py`
- `tests/test_gateway_order_result_mapping.py`
- `tests/test_rs_recommendation_alignment.py`
- `tests/test_autotrade_recommendation_weights.py`

## 18. Current Bottom Line

What the engine currently buys:

- pullback
- breakout
- rebound
- preclose pullback exception

What the engine currently sells:

- stop-loss / break-even / trailing-stop
- target 1 partial
- target 2 full

What still does not exist:

- broad close-time "tomorrow riser" engine
- live short-selling breakdown engine
- broker-native bracket/OCO protective order engine
