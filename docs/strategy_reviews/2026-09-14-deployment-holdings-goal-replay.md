# 2026-09-14 Deployment Holdings Goal Replay

## Conclusion

Every actual source deployment now checks whether the combined short-term and
long-term account model can represent the approved 30–40m holdings goal. The
check observes and explains capacity; it does not force the account to reach a
number and cannot authorize an order.

## Implemented contract

- One cash ledger combines short-term and long-term intents.
- Position capacity remains separated at 24 short-term and 16 long-term slots.
- The deployment receipt records each scenario checkpoint's holdings value,
  target range, shortfall, holdings by lane, pending/cash state, and BUY
  blockers.
- The receipt also preserves those fields plus that day's BUY blocker counts
  for each of the 40 replay sessions.
- The latest historical shared-account replay is included when its harness
  report exposes goal evidence.
- Goal misses and missing legacy goal evidence are warnings.
- Broken source identity, replay arithmetic, combined-lane structure, or
  accidental order authority blocks deployment.

## Evidence and limitation

The deterministic strong-capacity stress reaches 33.32m in the goal range,
split into 19.96m short-term and 13.36m long-term holdings. Weak signals,
outages, protective exits, and reserved cash can remain below target and are
reported with their reasons. These synthetic scenarios prove accounting and
capacity behavior only. They do not prove future returns, signal quality, or
that production must buy enough to reach the target.

The current historical parameter-harness artifact predates the optional
combined goal field. Until a fresh compatible harness run exists, deployment
records `combined_historical_holdings_goal_not_found` as a warning rather than
inventing historical evidence.

## Safety and rollback

No live score threshold, safety condition, sizing rule, broker gate, SELL rule,
or runtime order path changed. Rollback is an ordinary BUY-fenced source
handoff to the preceding commit; old deployments simply stop producing the new
receipt. Existing broker and account state must never be altered to make this
check pass.

## Deployment verification

- Exact AWS source: `6fda4e6e2fb61599d91fc7170bbbf44fac631a53`.
- Immutable receipt:
  `14d656e2178d705f610e4fffab96b17cb49af74aa8d33fffd741206fa15174bb`.
- All five scenarios contain exactly 40 daily records. The strong scenario
  closes at 33.32m: 19.96m short-term and 13.36m long-term.
- All four services are healthy. The passive audit reports ready/live-orders,
  11 positions, zero pending orders, and three same-day orders already present
  before the final deployment. Source-handoff receipts matched, so deployment
  created no order.
- Short-term is paused after the 15:15 entry window; long-term remains running.
  `partitioned_research_last_run_failed` and after-hours `ctx_feed_not_live`
  remain non-authoritative warnings.

The first activation attempt crossed the 14:40–15:20 preclose freshness window
and failed closed. A later attempt occurred after the completed-session date
advanced while anomaly data still ended on September 10, so it also rolled back
before the existing 15:45 provider-transition allowance applied. The final
owned-brake recovery ran after that boundary and succeeded without weakening
the anomaly integrity rule. Fresh combined historical goal evidence and the
next ordinary public-data refresh remain pending; neither was fabricated.
