## Review Curriculum

This file is the autonomous review agent's learning agenda, adapted from
Voyager's automatic curriculum pattern.

### Active Review Task

- Task: Trace 2026-05-21 stop-request provenance and cache contract corruption.
- Why it matters: An unexplained live-engine stop plus malformed evidence files
  can make unattended trading and post-market review both untrustworthy.
- Evidence to inspect:
  - `cache/autotrade_state.json`
  - `cache/positions.json`
  - `cache/orders.json`
  - `cache/debug/autotrade_decision.jsonl`
  - `cache/debug/autotrade_loop.jsonl`
  - `tmp/discord_autotrade_ops_2026-05-21.log`
  - `tmp/prepare_kiwoom_account_session_2026-05-21.log`
  - `tmp/run_kiwoom_auto_prepare_forever_2026-05-21.log`
- Success signal: The next review can identify whether the stop came from an
  operator, automation, or stale state writer, and can name the contract owner
  for malformed cache evidence or document the blocker precisely.

### Completed Review Tasks

- Reviewed stale scan damage across buys and sells on 2026-05-21. Result: no
  direct same-day stale-scan damage confirmed; the engine stopped at 09:27 KST
  and all reviewed running cycles already had `actionable_count=0`.
- Implemented first-pass 50m risk and execution safety blockers:
  `seed_50m`, unrealized drawdown new-buy blocker, missing-current-price sell
  skip visibility, and pending-buy group exposure counting.
- Implemented explicit live working-order cancel workflow and strict premarket
  readiness blockers for remaining live working orders.

### Failed Or Partial Review Tasks

- None recorded yet.

### Candidate Next Tasks

- Investigate why unattended prepare fell into repeated
  `account_bundle_cli` timeouts after 10:15 KST despite stored credentials.
- Compare raw `execution_status=now` counts against `preflight_ready=false`
  and `actionable_count=0` to decide whether operator UI should emphasize
  actionability more clearly.
- Evaluate preclose entries against next-session gap and follow-through.

### Update Rules

- Keep tasks small and evidence-based.
- Move an active task to completed only after critic verification passes.
- Move an active task to failed or partial when key evidence was missing or the
  review did not answer the task.
- Add no more than three candidate next tasks per run.
