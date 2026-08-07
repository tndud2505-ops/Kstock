# Autotrade Premarket Readiness and Auto-Start

Last updated: 2026-08-07

This is the operator runbook for the next trading day. It is intentionally
strict: if any blocker remains, do not start real autotrade.

## Purpose

1. Confirm Kiwoom login, account selection, password, and financial snapshot.
2. Confirm the candidate scan is fresh enough for real buys.
3. Confirm live holdings, live open orders, and cached order state are
   reconciled before the engine starts.
4. Confirm no submitted live working orders are left unattended.
5. Start real autotrade only through the API gate that rechecks readiness.

## Hard Blockers

- Kiwoom backend is not `real`.
- Kiwoom login is disconnected.
- Server mode is not `real`.
- Resolved account number is missing or wrong.
- Account password is not configured.
- Account auth status is not `ready`.
- `financial_snapshot_ready=false`.
- Candidate scan is stale for real buys.
- The anomaly pair or receipt is missing, has mismatched membership/hashes, or
  its `as_of_date` is not the latest completed KRX session.
- Latest live account sync is missing, stale, or failed.
- Any live working order remains open or has a cancel request that is not yet
  confirmed by live sync.
- Buy window is closed and there are no existing positions or pending orders to
  monitor.

## Morning Checklist

1. Start or confirm the API server.
2. Run account prepare:

```powershell
.\scripts\prepare_kiwoom_account_session.ps1
```

3. Run strict readiness:

```powershell
.\.venv\Scripts\python.exe .\scripts\today_real_trade_check.py
```

4. If there are live working orders that should not remain open, cancel them
   explicitly:

```powershell
Invoke-RestMethod -UseBasicParsing `
  -Method Post `
  -Uri "http://127.0.0.1:8000/api/autotrade/cancel-live-orders" `
  -ContentType "application/json" `
  -Body '{"confirm_live":true,"reason":"premarket_cleanup"}'
```

5. Re-run strict readiness after cancellation. Do not proceed until live sync
   confirms the orders are no longer working.
6. Only then use conditional real start:

```powershell
.\scripts\conditional_real_autotrade_start.ps1
```

## Important Safety Boundary

The current system does not have verified broker-native stop/target bracket
orders. Stop loss, target 1, target 2, break-even, and trailing-stop decisions
are loop-managed by the Python process and require fresh live/current prices.

What is implemented now:

- Live buy/sell submission through Kiwoom `SendOrder`.
- Explicit live working-order cancellation through Kiwoom cancel order types.
- Cancel requests are marked locally as `cancel_requested`.
- Readiness blocks while working live orders remain.
- Engine stop warns about submitted live orders, but does not auto-cancel them.

What is not implemented yet:

- Persistent broker-native OCO/bracket stop-target protection.
- Automatic cancellation on engine stop.
- Guaranteed sell protection if the Python process, Kiwoom session, or live
  price feed is down.

## API Readiness Fields To Check

Use:

```text
GET /api/autotrade/state
```

Key fields:

- `live_trading_available`
- `readiness.live_ready`
- `readiness.live_blockers`
- `real_readiness.live_ready`
- `snapshot_scanned_at`
- `real_scan_fresh`
- `last_live_sync_at`
- `last_live_sync_status`
- `live_open_orders_count`
- `working_live_orders_count`
- `cancel_live_orders_available`
- `protective_order_status`

## Failure Handling

- If readiness fails, fix the blocker and re-run the check.
- If the scan is stale, let the start workflow refresh it or run a fresh scan.
- A `post_close` public receipt with `session_lag=1` and
  `trading_session_ready=false` is a valid public publication result, not a
  premarket trading approval. The scheduler retries it once at 19:00 KST and,
  if the exact close is still unavailable, again in the next 06:20 pipeline.
  Do not bypass the exact-session gate or manually flip the readiness field.
- If account readiness fails, run account prepare again and inspect
  `scripts/search_runtime_events.py --module account_service --severity ERROR`.
- If live working orders remain, use explicit cancel only when the operator
  agrees those orders should not stay open.
- If a cancel is requested, wait for live sync/open-order refresh to confirm it
  disappeared or reached a final canceled/filled state.

## Logs

- `tmp/conditional_real_autotrade_start_YYYY-MM-DD.log`
- `tmp/pre_market_readiness_YYYY-MM-DD.log`
- bounded results from `scripts/search_runtime_events.py`
- `cache/runtime-events/YYYY-MM-DD.jsonl` only through the streaming search
  tool; never load a complete event file into model context
