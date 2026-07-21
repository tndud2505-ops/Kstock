# 2026-05-28 Post-Market Review

review_date: 2026-05-28
evidence_checked:
- `repo/cache/orders.json`
- `repo/cache/positions.json`
- `repo/cache/autotrade_state.json`
- `repo/cache/latest_scan.json`
- `repo/cache/latest_scan_preclose.json`
- `repo/cache/debug/autotrade_loop.jsonl`
- `repo/cache/debug/autotrade_decision.jsonl`
- `repo/cache/debug/account_service.jsonl`
- `repo/tmp/conditional_real_autotrade_start_2026-05-28.log`
- `repo/tmp/discord_autotrade_ops_2026-05-28.log`
- `repo/tmp/run_kiwoom_auto_prepare_forever_2026-05-28.log`

## Executive Verdict

verdict: needs_evidence
confirmed_from_code:
- The runtime still hard-stops new buys when the market regime reaches `risk_off`, and the end-of-day buy gate still pauses new buys after `15:20 KST`.
- The external Gateway remains the live broker path for same-day accepted real orders.
confirmed_from_test:
- None reviewed in this post-market pass. This was runtime-evidence only.
confirmed_from_docs:
- Autonomous review is still limited to documentation and compact memory updates; broader runtime fixes must stay human-review candidates.
not_confirmed:
- Why the 15:35 runtime candidate snapshot still pointed to `cache\\latest_scan.json` from `14:39:34 KST` even though `last_start_scan_refresh_result` confirms a successful `cache\\latest_scan_preclose.json` refresh at `14:49:38 KST`.
- Why `orders.json`, `positions.json`, and `autotrade_state.json` now contain invalid JSON/escaping while still being used as review evidence.
- Whether the repeated `C:\DeVelop\Stock_Trading\scripts\prepare_kiwoom_account_session.ps1` parser failure is a stale external automation path only, or an active contract the KIWOM repo still depends on.
failure_modes:
- Real trades can execute in the morning, then the runtime can collapse into `risk_off` and leave the rest of the session effectively buy-disabled.
- Review evidence is no longer parse-safe: the main cache artifacts cannot be deserialized cleanly, and account-snapshot percent fields disagree with `positions.json`.
- A successful preclose scan refresh can be operationally invisible to the runtime summary if candidate snapshot selection stays on the older default scan path.
required_verification:
- Trace the snapshot-selection owner that chooses `cache\\latest_scan.json` over the fresher `cache\\latest_scan_preclose.json`.
- Add a parse-safe cache contract check for `orders.json`, `positions.json`, and `autotrade_state.json`.
- Audit the serializer/escaping path that lets symbol names break JSON and lets `unrealized_pct` drift between `account_snapshot.holdings` and `positions.json`.
- Review why the background prepare loop is still calling `C:\DeVelop\Stock_Trading\scripts\prepare_kiwoom_account_session.ps1`.
rollback_condition:
- Keep live execution behavior unchanged until snapshot selection, cache integrity, and position/account contract integrity are verified.
recommended_next_action:
- Treat today as a mixed execution and evidence-integrity day. Promote no new live strategy behavior. Route snapshot-selection and cache-contract issues to human code review.

## Strategy Findings

- This was a real-trading day, not another preview-block day. Unlike 2026-05-27, same-day `orders.json` shows accepted and filled real orders rather than `PREVIEW_BLOCKED` buys.
- Morning execution happened in a concentrated burst:
  - `09:15:49` buys for `037760` and `161390`
  - `09:16:13` buy for `347890`
  - `09:17:41` buy for `060980`
  - `09:33:54` buy for `000430`
- By late afternoon, the runtime had no same-day buy opportunity left in reviewed traces:
  - `autotrade_loop.jsonl` at `15:19:31` and `15:19:53` still showed `engine_state=RUNNING`, `candidate_count=100`, `actionable_count=0`, `buy_actions=0`, `sell_actions=0`
  - from `15:20:14` onward the engine was `PAUSED`
- The late-day candidate mix was weak for promotion:
  - `trade_setup_distribution` at the final cycle was `rebound=64`, `pullback=7`, `none=29`
  - `market_regime.reason` was `Consecutive stop-loss limit tightened the engine into risk-off mode.`
- No same-day evidence promotes CTX, preclose, or rebound logic as stronger edge today. The dominant same-day story was morning fills followed by stop-loss damage and risk-off contraction.

## Execution Findings

- Same-day filled orders visible in `orders.json`:
  - buys: `037760`, `161390`, `347890`, `060980`, `000430`
  - sells: `347890` at `09:23:38`, `000400` at `10:18:19`, `060980` at `12:43:01`, `161390` at `12:43:46`
- `account_service.jsonl` confirms the live account remained queryable through the close:
  - `holdings_loaded count=4`
  - `open_orders_loaded count=9`
  - `recent_order_history_loaded count=9`
- `conditional_real_autotrade_start_2026-05-28.log` shows premarket stale-scan pressure still existed:
  - `07:48:42` and `07:49:10`: stale prior-day scan plus missing live sync blocked clean readiness
  - `07:52:32`: stale scan remained the live blocker, and the previous refresh attempt failed because the market-data window was closed
- `discord_autotrade_ops_2026-05-28.log` shows an operator/API recovery cycle before the session:
  - `07:55:56` `restart-server`
  - `08:55:27` and `08:55:28` `ensure_api_server exit_code=1`
  - no same-day Discord stop command or same-day unexplained stop provenance issue was seen in this log

## UI Or Contract Findings

- The core cache artifacts are not parse-safe today:
  - PowerShell `ConvertFrom-Json` failed on `cache/orders.json`
  - PowerShell `ConvertFrom-Json` failed on `cache/positions.json`
  - PowerShell `ConvertFrom-Json` failed on `cache/autotrade_state.json`
- The parse failures are consistent with bad escaping in symbol names and make autonomous review less trustworthy than the raw line-oriented traces.
- Position percent contract drift is now directly visible across artifacts:
  - `positions.json` still shows decimal-like values such as `000430 unrealized_pct=5.0829` and `037760 unrealized_pct=5.074`
  - `autotrade_state.json account_snapshot.holdings` shows the same symbols with scaled/implausible values such as `486.0` and `483.0`
- The runtime summary also shows a snapshot-selection mismatch:
  - `candidate_snapshot.source_path = cache\\latest_scan.json`
  - `candidate_snapshot.scanned_at = 2026-05-28T14:39:34+09:00`
  - but `last_start_scan_refresh_result.scan_result.path = cache\\latest_scan_preclose.json`
  - and that refresh completed at `2026-05-28T14:49:38+09:00`
- That mismatch matters because the review surface can look only 56-59 minutes stale while still ignoring the fresher preclose refresh result.

## Human Review Candidates

- Snapshot-selection boundary: why the runtime review snapshot stayed on `cache\\latest_scan.json` after a successful `cache\\latest_scan_preclose.json` refresh.
- Cache integrity: why the main review artifacts are no longer valid JSON.
- Position/account contract: why `account_snapshot.holdings.unrealized_pct` and `positions.json` disagree by scale and plausibility.
- External automation pathing: why the forever-prepare loop still calls `C:\DeVelop\Stock_Trading\scripts\prepare_kiwoom_account_session.ps1` and repeatedly hits parser errors outside this repo root.

## Memory Updates

- Close the old active question that focused only on 2026-05-27 Gateway preview freshness. Today confirmed real same-day fills did occur through the Gateway path.
- Keep the broader evidence-integrity thread open because cache parse safety, percent-field integrity, and snapshot-selection consistency are still unresolved.
- Promote one durable review lesson: do not trust raw cache artifacts as strategy evidence unless parse safety and field-scale integrity are intact.

## Open Hypotheses

- The current stale-review problem may now be less about Gateway preview freshness and more about candidate snapshot selection staying on the wrong scan file after preclose refresh.
- The invalid JSON and scaled `unrealized_pct` values may share one serializer/escaping bug rather than being separate account and UI issues.
- The failing forever-prepare loop may be running against a stale sibling workspace rather than the active `C:\DeVelop\KIWOM\repo` scripts.

## Recommended Next Action

- Do not change strategy thresholds or live execution rules from today’s evidence.
- Ask for human code review on snapshot selection, cache serialization, and account/position percent contracts before trusting future autonomous post-market summaries.
