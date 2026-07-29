# KIWOM Strategy Catalog

Last updated: 2026-07-28

This catalog is the first place a conversation agent should read when the user
asks, "What strategies exist?" or mentions a trading feature from memory.

Every strategy entry must separate confirmed code facts from hypotheses.

Detailed short-term runtime and execution flow lives in
`docs/strategy_memory/shortterm-autotrade-runtime-guide.md`.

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

## Strategy: Shared Tradable Core And Point-In-Time Simulation

- Status: `active_defensive`
- Purpose: Keep long-term, short-term, RS, short-sale collection, public-site
  results, and live recommendation inputs on one bounded stock universe while
  applying the operator-approved rolling three-month weight policy only when
  exact common-core and provenance gates pass.
- Confirmed from code:
  - The shared calculation universe is
    `public_scan_common_equity_v1`, sourced from the canonical public scan
    snapshot and joined to the tracked reference master for metadata.
  - The production contract accepts `900..948` unique six-digit stock codes.
    The current checked-in snapshot contains `946` codes.
  - The tracked 2,000-symbol manual universe remains a reference master only;
    it is no longer the default calculation universe.
  - Scan/recommendation, RS, long-term refresh/research, and short-sale
    collection now derive their expected symbols or counts from the same
    tradable core.
  - Short-term simulation replays every available core symbol and selects the
    daily TOP N from that date's rows. It no longer filters history through
    today's bullish candidates.
  - Historical RS is recalculated at each historical close using the
    production group/laggard follow score. Missing point-in-time RS becomes
    zero and never falls back to the latest snapshot score.
  - A close signal enters or exits at the next available session open.
    Signal date, entry date, and exit date are separate evidence fields.
  - The public display summary remains the latest 21 trading bars (`1m`). Live
    candidate-weight selection is a separate rolling 63-trading-bar (`3m`)
    grid. The server builds the requested replay horizon and reuses that base
    across the 26 candidate weight combinations.
  - The current replay still uses today's core membership for past dates and
    excludes fees and slippage. Therefore it is descriptive evidence, not an
    unbiased promotion backtest.
  - The operator explicitly approved a recurring override for the current
    survivorship/cost limitation. At 08:20 each trading day, the optimizer may
    apply the best three-month grid row as `operator_approved_auto_3m` only
    when the exact common-core count and fingerprint, next-open basis,
    date-local selection, logic versions, and disclosed missing-cost/anomaly
    history contract all match.
  - A calculation failure, stale or mismatched core, malformed weights, or
    provenance mismatch fails closed to the safety default
    `RS 50 / chart 35 / quality 15`. The policy does not bypass execution
    safety gates.
  - Short-sale/lending data shares the collection universe. A fresh exact-core
    snapshot with at least 90% coverage applies the same capped 10-point risk
    penalty to short-term recommendation/live-candidate scores and long-term
    research scores. Stale, malformed, or legacy 2,000-row evidence is neutral.
    Point-in-time anomaly history is still absent from simulation.
- Not confirmed:
  - Unbiased performance after historical constituent changes, delistings,
    fees, tax, slippage, and opening gaps.
  - Predictive value from adding short-sale metrics to recommendation scores.
  - Runtime duration on the production host. The local compatible 64-bit
    runtime completed the cold 946-symbol one-month replay in 237.376 seconds;
    a new process reused the cache in 1.295 seconds.
- Evidence level: local code, contract/unit tests, TypeScript checks, public
  production build, and rendered browser review. No deployment or live process
  restart was performed for this change.
- Main code paths:
  - `domains/universe/tradable_core.py`
  - `universe_kr_template.py`
  - `domains/recommendation/simulation_service.py`
  - `platform/api/public_api.py`
  - `platform/api/web_shell_service.py`
  - `scripts/run_rest_morning_pipeline.py`
  - `scripts/run_linux_morning_pipeline.py`
- Safe next action:
  - Build point-in-time membership history and explicit fee/slippage inputs,
    rerun the one-month grid, and review the result before allowing automatic
    live weight promotion.
  - Refresh the full common-core static dataset before deploying the public
    site; do not mix the old one-year static summary with the new one-month
    contract.
- Escalation boundary:
  - Do not expand back to the 2,000-symbol master or promote simulation weights
    into live trading without measured runtime, unbiased membership evidence,
    trading-cost assumptions, regression tests, explicit approval, and a
    rollback path.
  - Do not promote the short-sale/lending overlay beyond the capped warning
    penalty, or add it to replay/execution, until point-in-time semantics and
    outcome evidence are reviewed.

## Strategy: Long-Term Industry Cycle Engine

- Status: `active`
- Purpose: Rank industries first, then build stock-level rebalance actions
  from the selected long-term scenario at the daily close and submit approved
  orders only in the next session.
- Confirmed from code:
  - The active long-term decision chain is now split into three layers so UI
    and backend use the same language:
    - `industry_state`
    - `stock_state`
    - `trade_decision`
  - The current industry-state cycle is:
    - `uptrend` -> hold or fresh buy only when the stock is also strong
    - `turnaround` -> small new buy only after stock-level recovery confirmation
    - `recovery` -> buy or add only when the stock is moving with the group
    - `mixed` -> watch only
    - `cooling` -> no fresh buy; trim only when weakness is visible
    - `weak` -> exit / no new buy
  - The long-term ranking no longer uses official-event or classification-quality
    score weight in the active cycle score. Those remain context or gating
    fields, not primary ranking drivers.
  - Classification confidence is now a harder gate at `0.70`; low-confidence
    names are blocked from active candidate scoring instead of being treated as
    soft quality hints.
  - The live long-term engine now exists under `domains/longterm/`:
    - `execution_policy_domain.py`
    - `rebalance_logic_domain.py`
    - `engine_service_application.py`
  - Shared data and account plumbing are reused, but execution ownership is
    isolated:
    - long-term rows use `strategy_scope=longterm`
    - short-term execution filters to `strategy_scope=shortterm`
    - shared rows preserve `strategy_scope`, `engine_id`, `scenario_id`, and
      `target_weight_pct`
  - The engine keeps separate runtime state in
    `cache/longterm_engine_state.json`.
  - Operator control endpoints now exist:
    - `GET /api/longterm/state`
    - `POST /api/longterm/start`
    - `POST /api/longterm/stop`
    - `POST /api/longterm/run-close-cycle`
    - `POST /api/longterm/run-next-session-orders`
  - The close cycle now creates a next-session rebalance plan instead of
    stopping at research refresh.
  - Scenario review now allocates only `buy_or_hold`, `small_new_buy`, and
    `buy_or_add` decisions. `small_new_buy` receives a smaller paper weight than
    the full-size buy states.
  - The next-session order path submits market orders through the shared
    Gateway submitter and writes shared order rows tagged
    `strategy_scope=longterm`.
  - Long-term rebalance planning now skips BUY actions when the same symbol is
    already held by another strategy scope in the shared account, so engine
    ownership stays separate instead of double-stacking the same name.
  - Long-term rebalance planning defaults to an engine budget of `35%` of
    account equity when the selected scenario does not set
    `engine_budget_pct`.
  - Existing long-term holdings that fall out of target allocations now branch
    by state instead of forcing one blanket sell:
    - `watch_only` -> hold
    - `trim_hold` -> partial reduce
    - `exit` -> full sell
  - The unattended owner loop now covers both long-term windows:
    - `18:05` close-cycle refresh
    - `09:01` next-session rebalance submit
  - The unattended runtime now also self-heals long-term activation:
    - `scripts/ensure_longterm_engine.py`
    - `scripts/ensure_longterm_engine.ps1`
    - owner loop now runs a `08:55` long-term engine ensure step before the
      `09:01` next-session order window
    - close refresh can auto-start an inactive long-term engine with
      `force_refresh=true` instead of silently failing when the engine was
      stopped overnight
    - bootstrap now performs a late next-session order catch-up until `09:30`
      when the `09:01` marker is still missing and today's long-term submit has
      not already been recorded
  - The operator UI now exposes a dedicated long-term engine lane through:
    - `KIWOMWEB/src/pages/operator/AutoTradePage.tsx`
    - `KIWOMWEB/src/pages/operator/LongTermEnginePanel.tsx`
  - The read-only research routes remain route-split:
    - `/longterm`
    - `/longterm/:industry`
  - The active public-safe long-term page lives at:
    - `KIWOMWEB/src/pages/public-safe/LongTermPage.tsx`
    - `ui-shared/components/LongTermStockWorkspace.tsx`
  - The long-term board now uses the shared tradable core for active
    calculation and retains the 2,000-symbol manual universe only as metadata
    reference truth. Legacy expansion and backlog fields remain outside the
    active operating story.
- Not confirmed:
  - Net live edge after tax, slippage, next-session gap risk, and regime
    change.
  - Whether scenario weights are robust enough for unattended scale-up without
    more post-trade review.
  - Whether market-order submit at next session open needs extra price-band
    protection for volatile names.
- Evidence level: code plus engine/API/UI/harness contract tests. Execution
  authority now exists, but real-money outcome evidence is still limited.
- Related tests:
  - `tests/test_longterm_engine_contract.py`
  - `tests/test_longterm_api_contract.py`
  - `tests/test_longterm_close_refresh_script.py`
  - `tests/test_tomorrow_automation_go_no_go.py`
  - `tests/test_today_real_trade_check.py`
  - `tests/test_gateway_launch_scripts.py`
  - `tests/test_operator_ui_copy_contract.py`
- Main code paths:
  - `domains/longterm/engine_service_application.py`
  - `domains/longterm/rebalance_logic_domain.py`
  - `domains/longterm/execution_policy_domain.py`
  - `domains/position/position_service_application.py`
  - `domains/execution/execution_service_application.py`
  - `platform/api/api_server.py`
  - `platform/api/web_shell_service.py`
  - `scripts/run_longterm_close_refresh.py`
  - `scripts/ensure_longterm_engine.py`
  - `scripts/run_longterm_next_session_orders.py`
  - `scripts/run_kiwoom_auto_prepare_forever.ps1`
  - `KIWOMWEB/src/pages/operator/AutoTradePage.tsx`
  - `KIWOMWEB/src/pages/operator/LongTermEnginePanel.tsx`
- Failure modes:
  - Letting short-term counts or execution paths accidentally include
    long-term rows.
  - Submitting rebalance orders from stale long-term board data.
  - Opening-session retry storms if markers do not suppress duplicate runs.
  - Letting another engine already own the same symbol in the shared account
    while long-term still tries to open a fresh BUY.
- Safe next action:
  - Keep shared data plus shared account, but separate engine state and
    separate `strategy_scope`.
  - Review actual open-session fills and slippage before increasing allocation
    or broadening scenario count.
  - Add price-band or opening-volatility brakes if live evidence shows market
    orders are too blunt.
- Escalation boundary:
  - Do not merge long-term and short-term execution ownership.
  - Do not remove `strategy_scope` filtering or next-session-only execution
    gating without explicit approval, rollback notes, and new regression tests.

## Strategy: Short-Term Seed Fast Exposure Overlay

- Status: `active`
- Purpose: Let the short-term engine scale with market quality while treating
  long-term plus short-term holdings as one combined account exposure budget.
- Confirmed from code:
  - `capital_deployment_profile=seed_15m_fast` applies to both
    `small_seed_10m` and `seed_15m` capital profiles.
  - Combined exposure targets are:
    - `defensive`: `30%`
    - `neutral`: `50%`
    - `good`: `100%`
  - `build_order_plan(...)` caps the next BUY by the remaining value under the
    active combined exposure target. When the current investment ratio already
    fills the target, the next BUY quantity is `0` with
    `capped_by=target_investment_ratio`.
  - Gateway hard caps are now available to the order plan through
    `max_order_qty` and `max_order_value`, so live order sizing is reduced
    before Gateway preview/submit instead of repeatedly producing oversized
    preview-blocked orders.
- Not confirmed:
  - Whether the `100%` good-market target improves realized returns after tax,
    slippage, failed fills, and intraday reversal risk.
  - Whether the current market-regime thresholds are robust enough for larger
    capital without post-trade review.
- Evidence level: unit and contract tests for regime targets, combined
  exposure cap, order-value cap, and Gateway cap status exposure.
- Main code paths:
  - `domains/risk/risk_service_application.py`
  - `domains/execution/order_logic_domain.py`
  - `domains/execution/execution_service_application.py`
  - `platform/api/web_shell_service.py`
  - `platform/api/kiwoom_session_gateway.py`
- Safe next action:
  - Review actual fills and skipped-buy reasons after the next live session
    before increasing regime thresholds or removing the cash reserve.
- Escalation boundary:
  - Do not treat the target ratio as guaranteed invested capital. It is an
    upper target that can still be reduced by account cash, risk, order limits,
    stale data, and Gateway safety checks.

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
  - Default buy window is 09:15 KST through just before the 15:20 KST boundary;
    exactly 15:20 is closed.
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

## Strategy: Preclose Current-Price Rerank Buy

- Status: `active` plus `hypothesis`
- Strategy ID: `shortterm_preclose_current_price_rerank`
- Purpose: Reprice and rerank the complete eligible late-day universe, then
  allow only constrained pullback entries that may be acceptable for
  next-session follow-through.
- Confirmed from code:
  - `13:50-14:40` is a read-only broad preparation scan.
  - `14:40-15:15` is the live-price rerank and submit window.
  - `16:20` is public data refresh/deploy only and never submits a close BUY.
  - The complete structured bullish setup universe is required. A universe
    larger than the live-quote cap of 48 blocks the decision instead of being
    silently truncated.
  - The decision requires a snapshot no older than 15 minutes, quotes no older
    than 120 seconds, and 100% live-price coverage.
  - Ranking uses preclose score, total score, RS, then code.
  - At most two rows per session and at most one row per group are selected.
  - Only pullback rows are live-eligible. Breakout and rebound rows remain
    shadow outcomes.
  - Candidate must be pullback-like and `preclose_entry_ready`.
  - Price must not be too far above entry and not too close to stop.
  - Position size is scaled down.
  - `CTX >= 58`, market risk-off, and live-group breakdown can block readiness.
  - Runtime also requires preflight readiness, live/effective current price,
    entry/stop fields, and the active preclose window.
  - A stable decision ID, price timestamp/source, rank, attempts, accepted order
    IDs, and blockers are persisted atomically.
  - Selected and blocked/shadow rows are joined to next-session gap,
    return, MFE, MAE, fill, slippage, and fee evidence.
- Not confirmed:
  - Guaranteed next-session appreciation.
  - A validated edge for breakout or rebound close entries.
- Evidence level: code + tests; next-session gap/follow-through review needed.
- Related tests:
  - `tests/test_intraday_execution_strategy.py`
  - `tests/test_contextual_weakening_filter.py`
  - `tests/test_preclose_current_price_rerank_contract.py`
  - `tests/test_preclose_intraday_scan.py`
  - `tests/test_preclose_outcome_service.py`
- UI surface:
  - Autotrade CTX card, candidate preclose line, and operator communication
    guides.
- Owner agents:
  - `strategy-edge-critic`
  - `qa-evidence-reviewer`
  - `execution-safety-reviewer`
- Failure modes:
  - Late-day entries can become overnight gap risk.
  - Incomplete or stale quote coverage blocks the whole decision and can reduce
    opportunity count.
  - Treating the regular recommendation list as a "tomorrow riser" list can
    overstate the strategy; only decision-selected pullback rows that pass every
    runtime gate are eligible.
- Safe next action:
  - Confirm the 13:50 preparation result and 14:40 decision artifact before
    trusting any late-day entry list.
  - Review next-session outcomes before promoting shadow setups or loosening
    coverage, CTX, or deadline gates.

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
  - The static symbol allowlist is an entry fence, not an exit fence. A SELL
    outside that list still requires a fresh intended-account holding with
    enough sellable quantity; a cancel still requires an observed working
    order.
  - Real protective SELL submission is limited to 09:00-15:20 KST. The engine
    may reconcile and monitor after hours, but it does not create an after-close
    market-order attempt.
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
    an aggressive trial overlay: defensive 30% / 6 positions / 1 new buy per
    cycle, neutral 50% / 9 positions / 2 new buys, and good 100% / 12 positions /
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
  - Document cleanup is governed by `docs/process/operating-system.md`; stale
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
