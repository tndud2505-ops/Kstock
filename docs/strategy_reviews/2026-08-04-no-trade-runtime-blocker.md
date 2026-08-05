# No-trade runtime blocker review — 2026-08-04

review_date: 2026-08-04 KST

verdict: risky

## Evidence checked

- Read-only AWS `/api/autotrade/state`, `/api/autotrade/candidates`, positions,
  orders, and compact scheduler status between 14:58 and 15:01 KST
- AWS durable pause and rollback-state files
- Bounded AWS runtime-event summary for 2026-08-04
- Failed private deploy and staged-activation log excerpts
- Existing 2026-08-03 no-trade review and focused contract-test evidence

## Confirmed from runtime

- The real-mode short-term engine was `STOPPED`, with
  `new_buys_paused=true`, `sell_only=true`, and reason
  `aws_deploy_rollback`.
- The trading scheduler was healthy but returned `paused` because
  `/app/tmp/linux_autotrade.paused` existed. No runtime cycle or order was
  recorded on August 4.
- The pause was retained after the August 3 private deployment failed while
  Docker read `cache/anomaly_point_in_time/...` with `permission denied`.
  Rollback restored the images but remained `retry_required` because
  `rollback_account_prepare` failed.
- The staged-activation service also remained failed after its passive audit
  reported `position_monitoring_not_active` while three positions existed.
- The current API readiness probe at 14:58 KST reported Kiwoom REST error
  `8005` (`Token이 유효하지 않습니다`), no financial snapshot, and no current
  account/order authority.
- The latest successful live sync was 08:19 KST. Three positions and no live
  working orders were recorded then, but the stopped engine supplied no current
  intraday protective-monitoring evidence.
- The latest scan was from August 3 and exceeded the 180-minute real-trading
  limit. The current top-20 candidate projection had zero preflight-ready and
  zero actionable rows.
- Every projected candidate was blocked by open-position drawdown, stale
  candidate/scan evidence, and insufficient available cash. Additional setup,
  loss-reassessment, stop, target, and live-quote blockers also appeared.
- Long-term next-session execution was independently paused at 09:09 by the
  same durable pause file. Its prior plan contained zero actions, and current
  allocation readiness was unavailable.

## Root cause order

1. Durable deployment rollback pause prevented the engine from starting.
2. Current Kiwoom REST authentication/account readiness was invalid.
3. No fresh August 4 candidate scan or fresh live-account sync existed.
4. Even the stale candidate projection had zero actionable rows because
   drawdown, cash, setup, and plan-quality gates remained closed.

This was therefore an operational fail-closed session, not a healthy engine
declining otherwise executable candidates.

## ATR assessment

- The new standard Wilder ATR work remains local and was not deployed to the
  AWS rollback images. It did not cause the August 4 zero-trade session.
- Its inherited thresholds can reduce future setup conversion materially once
  deployed, so a fresh shadow funnel must be compared before any threshold is
  changed.

## Safety finding

The highest current risk is not missed BUY activity. It is three recorded
positions while the Python loop that owns stop/target monitoring is stopped and
the latest live sync is stale. Do not remove the pause or force-start the engine
before rollback/account reconciliation, current scan, current live sync, and a
passive audit all pass.

## Recommended next action

1. Repair the Docker build-context ownership problem and complete
   `rollback_account_prepare` with explicit operator approval.
2. Re-establish the Kiwoom REST token/account financial snapshot.
3. Refresh the current-session scan and live account/order/position state.
4. Run the passive audit and verify position monitoring before deliberately
   clearing either BUY brake.
5. Only after a healthy full session exists, review setup/actionable frequency
   and the standard-ATR shadow funnel. Do not relax score, ATR, RR, stop,
   authority, or reconciliation gates to manufacture trades.

rollback_condition:

- Keep the durable pause and new-BUY brake engaged whenever rollback is
  incomplete, account authentication is invalid, scan/live sync is stale, or
  position monitoring is not active.

memory_or_doc_update:

- Recorded the August 4 incident as an operational rollback/readiness failure.
  No service, pause marker, account session, order, cancel, or trading rule was
  changed during this review.
