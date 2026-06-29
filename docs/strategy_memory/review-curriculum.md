# Review Curriculum

## Review Curriculum

This file is the autonomous review agent's learning agenda, adapted from
Voyager's automatic curriculum pattern.

### Active Review Task

- Task: Trace 2026-05-28 snapshot-selection mismatch and cache-contract corruption.
- Why it matters: The runtime did execute real orders today, but the review
  surface still used `cache/latest_scan.json` after a fresher
  `latest_scan_preclose.json` refresh succeeded, and the core cache artifacts
  are no longer parse-safe.
- Evidence to inspect:
  - `cache/autotrade_state.json`
  - `cache/orders.json`
  - `cache/positions.json`
  - `cache/latest_scan.json`
  - `cache/latest_scan_preclose.json`
  - `cache/debug/autotrade_decision.jsonl`
  - `cache/debug/autotrade_loop.jsonl`
  - `cache/debug/account_service.jsonl`
  - `tmp/conditional_real_autotrade_start_2026-05-28.log`
  - `tmp/run_kiwoom_auto_prepare_forever_2026-05-28.log`
  - `tmp/discord_autotrade_ops_2026-05-28.log`
- Success signal: The next review can name the owner of the scan-file selection
  boundary, explain why the cache files break JSON parsing, or narrow the
  percent-field mismatch to a specific serializer/API path.

### Completed Review Tasks

- Reviewed 2026-05-28 real-trading runtime. Result: this was not another
  same-day Gateway preview-block day; morning real buys and later stop-loss
  sells did execute through the external Gateway path.
- Reviewed 2026-05-27 stop-request provenance. Result: the end-of-day stop was
  operator-triggered through `discord_autotrade_ops` with
  `stop_requested_reason=discord_stop_command`; this is no longer unexplained.
- Reviewed stale scan damage across buys and sells on 2026-05-21. Result: no
  direct same-day stale-scan damage confirmed; the engine stopped at 09:27 KST
  and all reviewed running cycles already had `actionable_count=0`.
- Implemented first-pass 50m risk and execution safety blockers:
  `seed_50m`, unrealized drawdown new-buy blocker, missing-current-price sell
  skip visibility, and pending-buy group exposure counting.
- Implemented explicit live working-order cancel workflow and strict premarket
  readiness blockers for remaining live working orders.

### Failed Or Partial Review Tasks

- Partial: the old 2026-05-27 Gateway freshness question is now narrower. Same-day
  real orders on 2026-05-28 prove the Gateway can submit live orders, but the
  broader cache/snapshot contract corruption is still unresolved.

### Candidate Next Tasks

- Investigate why `candidate_snapshot` still used `cache/latest_scan.json`
  after `last_start_scan_refresh_result` successfully produced
  `cache/latest_scan_preclose.json`.
- Audit `orders.json`, `positions.json`, and `autotrade_state.json` escaping so
  review artifacts remain valid JSON even when symbol names contain problematic
  characters.
- Audit `positions.json` / account snapshot percent math so
  `unrealized_pct` stays scale-consistent across review surfaces.

### Update Rules

- Keep tasks small and evidence-based.
- Move an active task to completed only after critic verification passes.
- Move an active task to failed or partial when key evidence was missing or the
  review did not answer the task.
- Add no more than three candidate next tasks per run.
