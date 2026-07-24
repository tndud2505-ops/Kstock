# 2026-07-23 AWS Autotrade Runtime Review

review_date: 2026-07-23 KST

verdict: risky

evidence_checked:

- AWS Lightsail host clock, systemd state, Docker Compose service health
- read-only `audit_linux_kstock_runtime.py --require-live-orders`
- scheduler and pipeline status JSON
- `trading-api` error logs
- redacted runtime cache summaries and order-journal counts
- short-term, CTX, long-term, close-cycle, and Linux scheduler code/tests

confirmed_from_runtime_or_cache:

- `kstock-public-pipeline.service` is enabled and active.
- `public-api`, `trading-api`, and `morning-pipeline` containers are healthy.
- The 2026-07-23 startup public-data pipeline completed all stages at
  09:22:29 KST. The deployed scanner snapshot is from 09:01:03 KST with
  946 rows.
- Live-order confirmation flags are enabled, but the private autotrade audit
  fails because `/api/autotrade/state` returns HTTP 500.
- The immediate cause is Kiwoom error `8005`: the cached REST token is no
  longer valid. `get_account_numbers()` propagates the broker error through
  the state endpoint instead of returning a fail-closed readiness state.
- The persisted short-term engine state is `ERROR`. Its last cycle was
  2026-07-23 00:20:51 KST and the last live sync was 00:19:49 KST.
- The last successful sync reported three positions and no pending/open
  orders. This is stale evidence, not current broker truth.
- The scheduler repeatedly records `start_blocked` because the private API
  returns invalid JSON with status 500. No current engine monitoring cycle is
  proven.
- Today's private candidate weights were not newly applied. The persisted
  weights remain `RS 60 / pattern 30 / quality 10`, applied on 2026-07-22.
- The AWS long-term engine is `STOPPED`, `last_close_cycle_at` is null, and no
  long-term engine-state file exists.
- The REST order-intent journal contains zero rows. No AWS REST order
  submission or fill is proven by this runtime.
- The configured execution commit does not match the deployed repository
  HEAD, so the clean-commit execution gate is another blocker even after
  authentication recovery.

confirmed_from_code:

- A real short-term start normally runs candidate-weight optimization before
  engine start. It selects the best in-sample one-year replay grid result; it
  is not a same-day market-regime optimizer.
- Pullback, breakout, rebound, constrained preclose pullback, risk sizing,
  CTX, and live-group buy brakes are execution-connected.
- `_post_api()` does not invalidate and retry the token when Kiwoom returns
  `8005`. The scheduler asks for `/api/autotrade/state` before its conditional
  `/api/account/connect`, so the HTTP 500 prevents recovery.
- AWS Linux schedules 06:20 public collection, 16:20 post-close public/data
  refresh, and 08:40 short-term start. It does not schedule the Windows-only
  18:05 long-term close cycle or 09:01 next-session order path.
- A broad close-time "buy tomorrow risers" strategy does not exist. The only
  close-time short-term BUY is the constrained preclose pullback exception.

confirmed_from_tests:

- Short-term/CTX/weights/start/risk/REST tests: 154 passed, 23 subtests passed.
- Long-term/API/scheduler tests: 46 passed.
- These are code-path tests, not proof of current AWS execution or trading
  edge.

strategy_findings:

- The short-term and CTX logic exists, but it is not currently operating on
  AWS because the private engine is in `ERROR`.
- The automatic weights are execution-connected but statistically risky:
  current-universe in-sample optimization has no walk-forward, cost, turnover,
  stability, or minimum-trade-count gate.
- CTX remains a defensive new-entry brake, not a prediction or sell signal.
- AWS long-term autotrade and next-session rebalance are not operating.

execution_findings:

- Existing-position protection is loop-based rather than broker-native OCO.
  With the engine stopped on an expired token, current protective monitoring
  is not proven.
- Do not repair the token or call account-connect/refresh during this review:
  live flags are enabled and scheduler retry could immediately reopen the
  start path.
- Long-term execution additionally lacks AWS scheduling, REST-general submit
  wiring, stable plan/action idempotency, stale-plan rejection, working-order
  reconciliation, and price-band protection.

failure_modes:

- Expired broker token appears connected until a broker read returns `8005`.
- State endpoint failure prevents the scheduler from reaching its reconnect
  branch.
- Restart/reconnect can unexpectedly unblock live trading because all three
  live flags are already enabled.
- A deployed/configured commit mismatch blocks final execution identity.
- Long-term repeated calls can resubmit the same plan if that path is later
  enabled without stronger idempotency.

required_verification:

1. Approve a fail-closed repair package before touching the live runtime.
2. Disable or fence new live starts during maintenance.
3. Handle `8005` by invalidating the token and performing one controlled
   re-authentication retry; make state/auth endpoints return structured
   readiness failures instead of HTTP 500.
4. Align the approved execution commit with the deployed image.
5. Reconcile the three stale position records against the broker before
   claiming monitoring safety.
6. Run a read-only state/account smoke, then a no-order engine-monitoring
   smoke, before re-enabling new buys.
7. Keep AWS long-term execution disabled until scheduling, REST submission,
   idempotency, plan date, reconciliation, and price protection are implemented
   and separately approved.

rollback_condition:

- If authentication, account scope, current positions/open orders, commit
  identity, or no-order monitoring cannot be proven, keep the engine stopped
  and live starts fenced.

recommended_next_action:

- Obtain explicit approval for the short-term AWS recovery/fail-closed patch.
  Treat long-term and broad close-buy work as a separate design and approval
  package.

memory_or_doc_update:

- Recorded this review and updated compact agent continuity. No live broker,
  order, account, risk, or runtime configuration was changed.

## Approved Recovery Follow-up

implementation_status: locally verified, AWS deployment/reconciliation pending

runtime_safety_actions:

- Created the AWS pause marker before recovery work.
- Disabled short-term, REST live-order, and run-on-start flags in the owner-only
  AWS environment files after making timestamped backups.
- Moved secret-bearing rollback files out of the execution worktree so they no
  longer create a false dirty-commit blocker.
- Did not submit, cancel, or replay an order.

implemented_code_facts:

- Kiwoom `8005` invalidates the cached token. Read-only calls obtain a new OAuth
  token and retry once; submit/cancel calls never replay.
- Auth/state failures are structured and fail closed, and scheduler connect/
  state transitions recheck the pause marker.
- Public collection/deployment and private trading clocks are split. The new
  private scheduler owns 08:20 weights, 08:40 short-term recovery, 09:01
  long-term open, 13:50 preclose preparation, 14:40 current-price rerank,
  18:05 long-term close plan, and 20:30 outcome collection.
- The preclose strategy now requires the complete eligible universe within a
  48-code cap, 100% fresh live-price coverage, CTX/risk/setup gates, stable
  decision evidence, pullback-only live eligibility, and a 15:15 deadline.
  The 16:20 event remains data-only.
- Long-term execution now has default-off explicit authority, stable plan/action
  IDs, source-session gating, processed/working-order fencing, ambiguity
  reconciliation, live-current-price limits, and a 103% price guard.
- The passive audit reads existing services without starting or recreating
  them and fails closed on missing live authority, stale strategy heartbeat,
  commit mismatch, stale reconciliation, or absent current evidence.

review_lenses:

- `strategy-edge-critic`: the preclose lane is implemented, but next-session
  edge remains a hypothesis; breakout/rebound stay shadow-only.
- `recommendation-quality-reviewer`: weights remain in-sample replay-selected;
  they are not a same-day forecast and need stability evidence.
- `execution-safety-reviewer`: pause, non-replay token recovery, stable IDs,
  deadline, coverage, current-price, and reconciliation gates materially reduce
  duplicate/ambiguous order risk.
- `qa-evidence-reviewer`: local contract tests prove code behavior, not AWS
  broker truth or a submitted/filled order.
- `research-source-reviewer`: no news, AI explanation, or unofficial claim was
  promoted into a long-term or preclose order signal.

residual_blockers:

- Deploy the exact implementation commit to AWS.
- Run the passive audit and prove fresh token/auth/state responses.
- Reconcile the three stale position records and all working orders against the
  current broker account.
- Prove durable journal continuity and scheduler heartbeats.
- Deploy and verify the public site without exposing private state.
- Keep long-term live authority off until its separate AWS evidence gate passes.

local_verification:

- Python syntax checks passed.
- Combined token, weights, short-term, CTX, preclose, outcome, long-term,
  sell-safety, scheduler, audit, and pipeline-health suite:
  `312 passed, 18 subtests passed`.

## Final AWS Recovery And Deployment Evidence

final_runtime_verdict: short-term/live monitoring recovered; long-term schedule
proven but long-term live-order authority intentionally remains off

confirmed_runtime_facts:

- Canonical source commit `ae19f8f8377210474c7a41b2841b67df6f390126`
  was deployed through AWS commit
  `0f39b55218defc5f2623ba02a043d9776787f3ec`; both resolve to tree
  `71cf4f312bfc58d2a12f85096dfe72c228a57daa`.
- The configured execution commit exactly matches the deployed AWS commit and
  the execution-critical worktree is clean. Generated public-data changes are
  classified separately.
- `public-api`, `trading-api`, `morning-pipeline`, and
  `trading-scheduler` are healthy.
- Passive account status is connected, account-resolved, financially ready,
  and free of token error `8005`.
- Broker reconciliation returned three current holdings and zero current
  working orders. The real short-term engine is active in expected after-hours
  `PAUSED` state with a fresh successful monitoring cycle.
- The durable order journal remains zero intents and zero submitted intents.
  Recovery, deployment, account preparation, and audit did not prove an order,
  fill, profit, or strategy edge.
- The public post-close pipeline completed all eight stages and deployed the
  scanner snapshot dated `2026-07-23T16:48:57+09:00` with 946 rows.

harness_interpretation:

- The normal passive audit has no critical failure. It remains `degraded`
  because it preserves three warnings: today's missed 08:20 weight event,
  expected after-hours CTX staleness, and long-term live authority off.
- The strict `--require-live-orders` audit fails only
  `longterm_live_execution_not_confirmed`.
- The audit now reports the active KST phase. Weight freshness is required only
  from 08:20 through 15:20, live CTX freshness only from 09:00 through 15:20,
  and preclose freshness only in its trading window. Outside those windows the
  values remain visible warnings rather than false immediate outages.

next_verified_events:

- 18:05 KST: long-term close-plan build, no same-day order.
- 08:20 KST: premarket replay-weight selection.
- 08:40 KST: short-term engine recovery.
- 09:01 KST: long-term next-session path, still non-live until its separate
  double opt-in is approved.
- 13:50 KST: read-only preclose universe preparation.
- 14:40-15:15 KST: full current-price rerank and constrained pullback-only BUY.
- 16:20 KST: public data refresh/deploy only, never a BUY event.

residual_risk:

- Existing-position protection is application-loop based, not broker-native
  OCO. The fresh loop is proven now, but an AWS or process outage still removes
  that protection.
- Tomorrow's scheduled events have not yet occurred under this deployment.
  Their schedules and gates are proven; their future execution and trading
  results are not.

## Paused AWS Recovery Evidence

confirmed_runtime_facts:

- The deployed execution commit and configured commit now match.
- `account/prepare`, `account/auth-status`, `gateway/status`,
  `autotrade/state`, and `strategy/health` returned HTTP 200 after the new
  read-only token recovery path was deployed; Kiwoom `8005` did not recur.
- Current broker reconciliation returned three holdings and zero open orders.
  No order submit, cancel, or replay endpoint was called.
- The independent trading scheduler heartbeat is fresh and advertises 08:20
  weights, 09:01 long-term open, 13:50 preparation, and 14:40 rerank.
- All four Compose services became healthy while the pause marker and live
  order switches remained off.

additional_execution_safety_finding:

- The configured one-symbol entry allowlist excluded two of the three current
  holdings. Because the same check applied to every side, it could block a
  protective SELL for a real held position.
- The same static allowlist would also make a correctly selected preclose
  candidate non-executable unless it happened to be that one symbol.

implemented_correction:

- Keep the static allowlist closed for ordinary BUY entries.
- Permit a SELL outside that entry allowlist only when fresh broker state shows
  enough sellable quantity in the intended account; permit cancel only for an
  observed working order.
- Permit a non-allowlisted preclose BUY only when the current-session decision
  file proves the exact strategy ID, ready status, selected code, runtime
  commit, 14:40-15:15 window, and
  `preclose-buy-{decision_id}-{code}` idempotency key.
- Keep after-hours reconciliation available, but prohibit real protective SELL
  submission outside 09:00-15:20 KST so a recovery start cannot create a
  market-close order attempt.

## Long-Term Live Approval And Activation

activation_verdict: live authority enabled and runtime-ready; no long-term
order was submitted because the current plan contains zero actions

confirmed_runtime_facts:

- The operator explicitly approved long-term real orders.
- Canonical commit `b736a0d32cc6f803c830c06dcbe59efe3c197fcf`
  was deployed as AWS commit
  `c05ea05feff2c9ab63bb10c5850d4016cc9e6952`; both use tree
  `ac3623674073aa08545c7b1c7fc385e85be628b4`.
- Deployment used a pause marker, live-off intermediate restart, owner-only
  environment/public-data backups, a fast-forward deployment commit, and
  rollback branch `backup/aws-pre-c05ea05f-20260723`.
- The ordinary one-symbol BUY allowlist was not widened. A long-term BUY may
  bypass it only for the exact persisted plan action during 09:01-09:10 KST,
  with matching runtime commit, stable plan/action IDs, source session, code,
  quantity, 103% price cap, and `SUBMITTING` ledger state.
- Account preparation completed with a connected real broker session,
  financially ready snapshot, three holdings, and zero open orders.
- Short-term real monitoring restarted and reached expected after-hours
  `PAUSED` with a fresh successful cycle.
- Long-term state reports `paper_only=false`, `order_enabled=true`,
  `autotrade_eligible=true`, and `live_trading_approved=true`.
- The close plan was regenerated at `2026-07-23T20:19:54+09:00` under the
  deployed commit. It is fresh and ready but contains zero actions.
- Strict passive audit `--require-live-orders` returned no critical failures
  and `live_order_ready=true`. The durable journal remains zero all-time and
  for the current session, so this activation is not order or fill evidence.

review_lenses:

- `strategy-edge-critic`: enabling authority does not validate predictive
  edge; the zero-action plan correctly refuses to manufacture a trade.
- `recommendation-quality-reviewer`: the next non-empty plan must be reviewed
  from its completed-session evidence, not from the fact that live authority
  exists.
- `execution-safety-reviewer`: exact-plan dynamic authorization avoids both
  the nonfunctional one-symbol block and the excessive risk of global
  all-symbol permission.
- `qa-evidence-reviewer`: `72 passed`, `6 subtests passed`, exact-tree AWS
  deployment, and strict runtime audit prove the control path, not a broker
  fill.
- `research-source-reviewer`: no news, disclosure, or AI narrative was added
  as a long-term order signal.

next_session_proof:

- 08:20: verify same-session automatic weights.
- 08:40: verify short-term real recovery and fresh account synchronization.
- 09:01-09:10: verify the long-term scheduler consumes the zero-action plan
  without creating an order intent.
- 13:50 and 14:40-15:15: verify preclose preparation, current-price rerank,
  exact decision authorization, and journal reconciliation.
