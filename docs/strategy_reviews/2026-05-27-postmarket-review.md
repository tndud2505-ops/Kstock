# 2026-05-27 Post-Market Review

review_date: 2026-05-27
evidence_checked:
- `repo/cache/autotrade_state.json`
- `repo/cache/orders.json`
- `repo/cache/positions.json`
- `repo/cache/latest_scan.json`
- `repo/cache/event_cache.json`
- `repo/cache/watchlist.json`
- `repo/cache/debug/autotrade_loop.jsonl`
- `repo/cache/debug/autotrade_decision.jsonl`
- `repo/cache/debug/account_service.jsonl`
- `repo/cache/debug/session_guard.jsonl`
- `repo/tmp/conditional_real_autotrade_start_2026-05-27.log`
- `repo/tmp/prepare_kiwoom_account_session_2026-05-27.log`
- `repo/tmp/run_real_autotrade_watchdog_2026-05-27.log`
- `repo/tmp/discord_autotrade_ops_2026-05-27.log`

## Executive Verdict

verdict: needs_evidence
confirmed_from_code:
- Runtime still separates scan-time candidates from broker-preview/live execution gates, so `actionable_count` and `preflight_ready=true` are not enough to guarantee a real order.
- The external Gateway path is the active account/runtime source, and session-guard policies are enforcing restart protection decisions.
confirmed_from_test:
- None reviewed in this post-market pass. This was runtime-evidence only.
confirmed_from_docs:
- Current operating rules still prohibit autonomous execution/broker/risk code edits and require human review candidates for broader fixes.
not_confirmed:
- Whether the 09:21 stale Gateway snapshot buy blocks were caused by Gateway freshness policy, stale account snapshot publication, or another contract gap between runtime and Gateway account/order preview.
- Whether the unrealized percent values in `positions.json` are calculation bugs, unit/scale contract bugs, or display-only corruption.
failure_modes:
- Actionable candidates can look live while broker preview still blocks all buys on stale Gateway state.
- Gateway disconnect after the afternoon stop can leave the engine stopped, account disconnected, context feed stale, and restart attempts only partially recoverable.
- Position/cache contract corruption can mislead both operators and autonomous reviews.
required_verification:
- Reproduce a maintenance-window Gateway freshness path where actionable candidates and broker preview both stay fresh through a real start.
- Audit `positions.json` and related UI/API contract math for `unrealized_pct`.
- Verify why the Gateway endpoint was refusing connections at 15:27 KST after runtime credentials were saved.
rollback_condition:
- Keep all live execution behavior unchanged until Gateway freshness and position-contract integrity are verified.
recommended_next_action:
- Treat today as an execution-safety and contract-integrity review day, not a strategy-promotion day. Route Gateway freshness and position-math issues to human code review.

## Strategy Findings

- The scan itself was refreshed at `2026-05-27T12:59:59+09:00`, with 1,141 ranked items and 100 runtime candidates in `autotrade_state.json`. This was not a no-scan day.
- Same-day strategy edge was not proven. The strongest runtime evidence was execution blocking, not selective alpha.
- At `2026-05-27T09:21:59`, `autotrade_decision.jsonl` recorded `actionable_count=9` with several `preflight_ready=true` names, but eight same-minute buy attempts were still blocked before submission because the Gateway snapshot was stale.
- By the last cycle (`2026-05-27T15:36:06+09:00`), the engine was `PAUSED`, `actionable_count=0`, `context_feed_status=STALE`, `context_live_count=0`, and the market regime remained `risk_off` with reason `Consecutive stop-loss limit tightened the engine into risk-off mode.`
- The late-day candidate stack was rebound-heavy again: `rebound=62`, `pullback=8`, `none=30`. No new durable alpha lesson should be promoted from one day of blocked execution.

## Execution Findings

- `repo/cache/orders.json` shows 9 same-day order records:
  - 8 `BUY` records at `09:21:55` to `09:21:59` with `status=PREVIEW_BLOCKED`
  - 1 `SELL` record at `13:00:24` for `007070` with `status=FILLED`, `reason=stop_loss`, `qty=27`, `fill_price=26350.0`
- The stale Gateway blocker repeated across multiple symbols: `383800`, `020560`, `088350`, `060980`, `000430`, `293480`, `000370`, `033530`. This is strong same-day repeated evidence of an execution boundary problem.
- `conditional_real_autotrade_start_2026-05-27.log` shows repeated start blocking from `12:29` through `12:57` because Kiwoom login was disconnected, then a successful conditional start at `12:59:59` after account readiness recovered.
- `autotrade_loop.jsonl` shows only three materially active `RUNNING` cycles:
  - `09:21:59`: `actionable_count=9`, but `buy_actions=0`
  - `13:00:27`: `sell_actions=1`
  - `13:50:04`: `sell_actions=2`
- The end-of-day stop is no longer unexplained. `autotrade_state.json`, `autotrade_loop.jsonl`, and `discord_autotrade_ops_2026-05-27.log` all agree on `stop_requested_source=discord_autotrade_ops` and `stop_requested_reason=discord_stop_command` at `2026-05-27T15:36:29+09:00`.
- `prepare_kiwoom_account_session_2026-05-27.log` shows a later operational relapse: runtime credentials were saved at `15:27:19`, but the next prepare attempt failed with connection-refused Gateway errors (`WinError 10061`), leaving `auth_status=disconnected`.

## UI Or Contract Findings

- `repo/cache/positions.json` still contains contract-quality concerns:
  - `001800` shows `unrealized_pct=-122.0` while price moved from `25050.0` to `24800.0`
  - `217270` shows `unrealized_pct=-1445.0` while price moved from `3570.0` to `3060.0`
- Those percentages are not plausible percentage values and should be treated as a human review candidate in the position/account contract layer, not as trading evidence.
- Mojibake remains present in several cache fields (`latest_scan.json`, `autotrade_state.json`, old order names), so operator-facing trust is still weaker than it should be.
- `watchlist.json` was stale relative to the trading day (`2026-05-09`), but today's main runtime evidence came from candidate/watch snapshots inside `autotrade_state.json`, so this was secondary rather than the main blocker.

## Positive Controls That Worked

- Session-guard enforcement was active. Morning `restart-server` commands at `09:38` and `09:39` were blocked because live session state could not be verified.
- The afternoon stop provenance was preserved with source and reason fields, which closes the main unexplained-stop question left open from the 2026-05-21 review.
- No live duplicate order burst was observed. The only filled same-day order was a sell; all same-day buy attempts were blocked before submission.

## Human Review Candidates

- Gateway freshness contract: why `actionable_count=9` and `preflight_ready=true` still produced eight `PREVIEW_BLOCKED` buy attempts with `gateway snapshot is stale`.
- Position/account contract math: why `positions.json` can emit impossible `unrealized_pct` values.
- Cache/text encoding integrity: why mojibake persists in names and message fields across runtime artifacts.
- Gateway afternoon disconnect: why prepare saw `WinError 10061` after credentials were refreshed.

## Memory Updates

- Promote one repeated/strong execution lesson into durable strategy memory: actionable candidates still need fresh Gateway snapshot state before they are truly executable.
- Mark the 2026-05-21 stop-request provenance task as resolved.
- Keep Gateway freshness, position-percent contract integrity, and Gateway disconnect relapse as open review work.

## Open Hypotheses

- The 09:21 blocked buys may reflect a stale Gateway account snapshot publication gap rather than candidate-ranking weakness.
- The impossible `unrealized_pct` values may come from a percentage scaling bug in a serializer/UI contract rather than from broker data itself.
- The 15:27 Gateway refusal may be a process-lifecycle/orchestration issue rather than bad credentials.

## Recommended Next Action

- Do not change live strategy or execution rules from today’s evidence.
- Ask for human code review on the Gateway freshness boundary and `positions.json` percent contract before trusting future actionable-count dashboards.
