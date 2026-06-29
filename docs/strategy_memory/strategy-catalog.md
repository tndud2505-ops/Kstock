# KIWOM Strategy Catalog

Last updated: 2026-06-24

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

## Strategy: Long-Term Industry Cycle Research

- Status: `watch_only`
- Purpose: Review industries first, then compare stocks inside the chosen
  industry. This is a research board, not a live allocation or autotrade lane.
- Confirmed from code:
  - Implemented under `domains/longterm/` and kept paper-only:
    `research_only=true`, `paper_only=true`, `order_enabled=false`,
    `autotrade_eligible=false`, `live_trading_approved=false`.
  - The operating universe is now manual-only. Long-term audit and projection
    use the same manual universe truth as scan, RS, CTX, recommendation, and
    runtime non-universe handling.
  - `/api/longterm/universe-audit` is now a manual-universe integrity view:
    duplicate codes, invalid or missing `group_key`, missing required fields,
    and daily-cache readiness. Legacy expansion and backlog contracts are not
    part of the active operating story.
  - The default UI is route-split, not tab-first:
    - `/longterm` = industry list
    - `/longterm/:industry` = industry detail plus stock comparison table
  - The current shared long-term UI truth lives in:
    - `ui-shared/components/LongTermIndustryExplorer.tsx`
    - `ui-shared/components/LongTermIndustryDetailPage.tsx`
    - `ui-shared/components/LongTermStockWorkspace.tsx`
  - Local and public containers both reuse that shared read-only surface:
    - `KIWOMWEB/src/pages/public-safe/LongTermPage.tsx`
    - `public-web/src/pages/public/LongTermPage.tsx`
  - The industry detail page is `industry-trend-first`. Visible stock
    interpretation should prioritize market/industry/stock return comparison,
    recent relative flow, MA120 position, and stability metrics such as
    volatility, ATR, volume, and trading value. Composite scores may remain as
    internal sort inputs but should not be the first operator explanation.
  - Current visible industry states:
    - `상승 추세`
    - `회복 진행`
    - `전환 초입`
    - `혼조 구간`
    - `과열 후 둔화`
    - `약세 지속`
  - Current state-specific stock judgments:
    - `상승 추세`: `선도 유지`, `상대 강함`, `최근 약화`, `과열 주의`
    - `회복 진행`: `회복 동참`, `회복 확인`, `아직 약함`
    - `전환 초입`: `전환 선행`, `상대 방어`, `확인 필요`, `전환 미약`
    - `과열 후 둔화`: `둔화 방어`, `추격 주의`, `최근 약화`
    - `약세 지속`: `회복 감시`, `약세 지속`, `제외 우선`
    - `혼조 구간`: `상대 우위`, `단기 반등`, `방향 약함`, `혼조`
  - Supporting research endpoints still exist, but they are not the default
    route story for `/longterm`:
    - `/api/longterm/taxonomy`
    - `/api/longterm/themes`
    - `/api/longterm/theme-map`
    - `/api/longterm/evidence`
    - `/api/longterm/reviews`
    - `/api/longterm/universe-audit`
- Not confirmed:
  - Long-term net edge after tax, slippage, timing delay, and regime change.
  - Any live allocation, rebalance, or autotrade authority.
  - A proven weekly evidence-ingestion loop that should be treated as trading
    input.
- Evidence level: code plus API and UI contract tests. Research-only, no
  execution evidence.
- Related tests:
  - `tests/test_longterm_research_strategy.py`
  - `tests/test_longterm_api_contract.py`
  - `tests/test_longterm_ui_contract.py`
  - `tests/test_shared_public_ui_contract.py`
- Main code paths:
  - `domains/longterm/research_service_application.py`
  - `domains/longterm/taxonomy_audit.py`
  - `platform/api/api_server.py`
  - `ui-shared/components/LongTermIndustryExplorer.tsx`
  - `ui-shared/components/LongTermIndustryDetailPage.tsx`
  - `ui-shared/components/LongTermStockWorkspace.tsx`
- Failure modes:
  - Letting stale or mismatched manual `group_key` classifications distort
    industry comparison.
  - Showing composite score language as if it were a recommendation signal.
  - Letting public and local route shells drift away from the shared long-term
    UI contract.
  - Reintroducing legacy expansion or backlog fields into the active audit,
    API, or UI story.
  - Letting long-term research rows leak into autotrade or order-preview
    behavior.
- Safe next action:
  - Keep long-term paper-only.
  - Keep manual-universe integrity checks ahead of any future universe change.
  - Review industry states and stock-judgment wording through the shared UI
    contract before adding new long-term surfaces.
- Escalation boundary:
  - Do not connect this strategy to order, broker, autotrade, or live
    portfolio behavior without explicit approval, rollback notes, and new
    isolation tests.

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
