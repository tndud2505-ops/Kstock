# AWS Operations Strategy

Last updated: 2026-07-23

## Purpose

This document owns AWS runtime, deployment, snapshot, token, audit, and
rollback policy. Trading meaning and strategy clocks belong in
`docs/strategy_memory/trading-operations-strategy.md`.

## Runtime Ownership

| Owner | Responsibility | Must not do |
|---|---|---|
| `morning-pipeline` | 06:20 and 16:20 public collection, validation, static build, Cloudflare Pages deployment | Own private trading clocks or submit orders |
| `trading-scheduler` | Private 08:20, 08:40, 09:01, 13:50, 14:40, 18:05, and 20:30 events | Run the multi-hour public pipeline |
| `trading-api` | Private account, position, order, strategy, and broker adapter state | Export private state into public JSON |
| `public-api` | Read-only public projections | Load broker credentials or execution services |

`KIWOM_LINUX_EMBEDDED_TRADING_EVENTS_ENABLED=0` keeps the public scheduler
from duplicating private trading events.

## Snapshot Policy

- `cache/latest_scan.json` is the canonical recommendation snapshot.
- `cache/latest_scan_preclose.json` is a near-close refresh, not a replacement
  for the canonical public snapshot.
- `cache/preclose_rerank/YYYY-MM-DD.decision.json` is the immutable daily
  current-price rerank decision.
- `cache/preclose_rerank/YYYY-MM-DD.outcome.json` stores next-session evidence.
- Private account, position, order, and long-term engine state stay outside
  public exports.
- Do not delete all caches to fix one stale or corrupt artifact. Resolve the
  exact file, preserve the last good public deployment, quarantine corrupt
  data, rebuild the smallest affected layer, and verify counts and timestamps.
- A pipeline failure must not replace the last good Cloudflare Pages release.

## Kiwoom REST Token Policy

Kiwoom error `8005` means the access token is no longer valid even if a local
expiry timestamp says otherwise.

- Read-only requests may invalidate the cached token, obtain a new OAuth token,
  and retry exactly once.
- Order submit and cancel requests must never be replayed automatically after an
  ambiguous response or token error.
- Submit/cancel ambiguity is reconciled through order/account reads and the
  durable order journal.
- Authentication endpoints return a structured fail-closed response; token
  failure must not become an unclassified HTTP 500.

## Deployment Sequence

1. Create `tmp/linux_autotrade.paused`.
2. Set short-term and long-term live flags off.
3. Back up owner-only environment files without copying secrets into logs or
   Git.
4. Confirm the intended branch, commit, clean execution-critical paths, and
   rollback commit.
5. Build and start the services with the new code.
6. Run the passive runtime audit against the already-running services.
7. Verify public health, private health, scheduler heartbeat, token recovery,
   account reconciliation, live position count, working orders, and journal
   continuity using read-only requests.
8. Remove the pause only after the audit is clean. Enable short-term and
   long-term authority independently; long-term remains off until its own
   evidence gate passes.
9. Re-run the audit with live-order requirements only when live authority is
   intentionally enabled.

Rollback is the reverse: restore the pause first, disable live flags, restore
the prior environment backup and approved commit, recreate only affected
services, then repeat read-only reconciliation.

## Canonical Harness

Passive audit; it does not start or recreate services:

```bash
./scripts/run_real_kstock_harness.sh audit
```

Audit with explicit live-authority requirements:

```bash
./scripts/run_real_kstock_harness.sh audit --require-live-orders
```

Windows equivalent:

```powershell
.\scripts\run_real_kstock_harness.ps1 -Event audit
.\scripts\run_real_kstock_harness.ps1 -Event audit -RequireLiveOrders
```

The audit is a readiness and consistency report. It is not proof that an order
was submitted or filled. Order proof requires a current journal row, broker
order identifier, and reconciliation result from the same execution session.

## Fail-Closed Gates

- stale or missing `trading-scheduler` heartbeat
- execution-critical commit or dirty-worktree mismatch
- broker token or gateway health failure
- stale or failed live account reconciliation
- unknown current positions or working orders
- missing durable journal continuity
- pause marker present
- requested live authority absent
- an entry allowlist that also blocks a verified held-position SELL
- a preclose entry outside the static allowlist without an exact same-session
  decision ID, selected code, runtime commit, and idempotency-key match
- public bundle/data contract failure before deployment

## Verification

- `tests/test_linux_kstock_runtime_audit.py`
- `tests/test_linux_pipeline_health.py`
- `tests/test_linux_autotrade_scheduler.py`
- `tests/test_linux_trading_scheduler.py`
- `tests/test_kiwoom_rest_execution_adapter.py`
- `docker compose config --quiet`
