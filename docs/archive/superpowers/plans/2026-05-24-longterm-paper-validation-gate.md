# Long-Term Paper Validation Gate

## Goal

Make the long-term industry cycle strategy useful without pretending it is ready
for live buying. The board must separate three stages:

1. Data preparation: taxonomy and 12-month daily cache are ready enough to score.
2. Paper validation: monthly candidate snapshots are saved and measured after
   1/3/6 months.
3. Paper review candidate: the strategy has enough paper evidence to deserve a
   separate human live-trading review.

This plan does not connect the long-term strategy to orders, broker state,
Gateway state, account data, risk, or autotrade.

## Implementation Steps

1. Add a backend `paper_validation_gate` summary from the review log.
   - Count monthly baselines.
   - Count outcome-ready baselines with at least 5 eligible candidates.
   - Count available 1/3/6 month outcome samples.
   - Require at least 3 clean monthly baselines and 3 available 3-month
     outcomes before the strategy can become a `paper_review_candidate`.
   - Keep `order_enabled=false`, `autotrade_eligible=false`, and
     `live_trading_approved=false` in all gate outputs.

2. Expose the gate from `/api/longterm/reviews`.
   - Reuse normalized review entries and already-computed outcomes.
   - Do not call `WebShellService` or any Gateway/broker path.

3. Add UI status in the long-term `성과 추적` tab.
   - Show current stage, blocker count, 3-month evidence count, and next action.
   - Make it clear that even a pass is paper-review only, not live approval.

4. Verify.
   - Unit test gate blocker and pass cases.
   - Contract test API response stays paper-only.
   - Build frontend after type changes.

## Promotion Policy

The gate is intentionally conservative:

- `collect_monthly_baselines`: fewer than 3 saved monthly baselines.
- `collect_clean_baselines`: enough logs exist but fewer than 3 outcome-ready
  baselines with at least 5 candidates.
- `wait_for_3m_outcomes`: 3-month outcomes have not matured yet.
- `needs_more_paper_edge`: enough outcomes exist, but benchmark-positive
  evidence is not strong enough.
- `paper_review_candidate`: paper evidence is strong enough for a separate
  human review. This still does not approve live buying.

## Rollback

Remove the added gate method, remove `validation_gate` from the reviews API
payload, and remove the UI panel. Existing review logs and board caches are not
modified by this change.
