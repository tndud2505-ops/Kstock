# 2026-07-27 AWS Autotrade Runtime Review

review_date: 2026-07-27 09:42-09:45 KST

verdict: risky

rollback_condition: No AWS runtime, live authority, account session, or order
setting was changed during this read-only review.

## Evidence checked

- `tmp/real_kstock_harness.audit.last.json`
- `tmp/linux_trading_orchestrator.last.json`
- `cache/autotrade_state.json`
- `cache/longterm_engine_state.json`
- `cache/debug/autotrade_decision.jsonl`
- Docker Compose health, scheduler processes, and deployed Git identity

## Confirmed from code

- `PAUSED` is included in `_ACTIVE_ENGINE_STATES`.
- `optimize_candidate_weights_before_market()` rejects every active engine
  state with `reason=autotrade_engine_active`.
- Therefore an engine left in post-market `PAUSED` can block the next
  session's 08:20 automatic weight application.

## Confirmed from runtime or cache

- The strict passive audit failed with `ready=false` and
  `live_order_ready=false`.
- Current account state is not ready:
  - Kiwoom error `8005: Token이 유효하지 않습니다`
  - account unresolved
  - financial snapshot not ready
  - last successful-looking live sync is stale
- The external credential guard passed. This is an invalid/expired broker
  access token or session state, not evidence that the external App Key/Secret
  files were forgotten.
- The short-term engine is `RUNNING` in real mode with three positions and zero
  pending orders, but it is not live-ready.
- Current short-term candidate evidence is about 3,890 minutes old. All
  observed top candidates are `actionable=false`; blockers include stale scan,
  drawdown, loss reassessment, insufficient available cash, and sometimes
  missing live quotes.
- CTX is currently `LIVE` for 32/32 watched symbols.
- At 08:20 and 08:40, account sync was still recent and the real engine was
  pre-open `PAUSED`, as expected before the 09:15 buy window.
- The 08:20 weight event retried through `08:38:25` but ended
  `status=blocked`, `reason=autotrade_engine_active`. Active weights remain
  dated `2026-07-22T16:00:45+09:00`.
- At `09:01:26`, the long-term scheduler consumed the exact plan generated
  from the July 24 close. The plan contained zero actions, so submitted,
  rejected, and skipped counts were all zero.
- From `09:02:01`, short-term live sync changed to
  `account_cash_snapshot_missing`. At review time the persisted account state
  also reports token error 8005.
- The short-term engine entered `RUNNING` at `09:15:43`, but had zero
  actionable candidates and zero buy/sell actions.
- The durable REST order journal has zero all-time intents and zero current
  session submissions.
- Deployment identity matches exactly:
  `7b1b3bad0cc7f5ec453e2da01f402028b774f9ec`.
- Container health is 3/4:
  - `public-api`: healthy
  - `trading-api`: healthy
  - `trading-scheduler`: healthy
  - `morning-pipeline`: unhealthy
- The public pipeline initially carried the July 24 concurrent-deployment
  failure. That historical source-change failure came from `quick private`
  rebuilding only the two private services while `morning-pipeline` retained
  older source baked into its image and read newer host `.git` metadata.
- A later read-only source preflight returned no error and found no
  non-generated host source changes. The current `morning-pipeline` unhealthy
  result is therefore not proof that the old source mismatch still exists.
- The current healthcheck is coupled to private broker authentication:
  embedded trading events are disabled for `morning-pipeline`, but its
  autotrade flag still causes account readiness to be checked. Token error
  8005 therefore makes the public pipeline container unhealthy.
- The current startup result carries `manual_recovery=true`; it is synthetic
  recovery state, not evidence that a real public pipeline run succeeded.

## Confirmed from tests

No tests were needed for this read-only runtime review. The observed
`autotrade_engine_active` result matches the deployed code guard.

## Not confirmed

- No broker order or fill occurred today.
- The zero-action long-term run does not prove that a non-empty plan could
  submit successfully under the current invalid account token.
- A running engine label does not prove that stop-loss or target exits can be
  submitted for the three holdings.
- No strategy edge, profit, or next-session prediction quality is established.

## Strategy findings

- Automatic candidate weighting is not operating as intended across sessions.
  The Friday engine remained active as `PAUSED`, which blocked Monday's
  premarket optimizer.
- CTX market-data collection is live, but it cannot compensate for stale
  candidate data or missing account readiness.
- Long-term orchestration ran correctly only in the narrow zero-action case.

## Execution findings

- The main account risk is not an accidental order. It is the opposite:
  three holdings exist while the broker account session is invalid and live
  reconciliation is stale.
- Multiple candidate gates currently prevent new short-term buys, and the
  durable order journal remains empty.
- `live_retry_not_fenced_during_failure` is a critical audit result: the engine
  remains `RUNNING` without an explicit pause/fence while account readiness is
  failed.

## Site or contract findings

- The four-container contract is not met because `morning-pipeline` is
  unhealthy.
- The private trading scheduler itself is alive with a fresh heartbeat and
  verified owner, but its recovery action is blocked by the failed public
  pipeline evidence.

## Failure modes

1. Cross-session `PAUSED` state blocks the next 08:20 weight optimizer.
2. Public pipeline health is incorrectly coupled to private account
   authentication, so token failure also marks the public pipeline unhealthy.
3. Broker token 8005 removes current account/order readiness.
4. Stale live account sync weakens protection for existing holdings.
5. Zero-action long-term evidence can look healthy without exercising broker
   submission.
6. Synthetic `manual_recovery=true` state can look like pipeline success unless
   explicitly rejected.

## Root-cause analysis

### Premarket weights

- This is a deterministic lifecycle defect, not an intermittent API failure.
  Post-market `PAUSED` intentionally remains active so positions continue to
  be monitored, but the 08:20 weight endpoint rejects every active state.
- Removing `PAUSED` from the global active-state set is unsafe because it can
  permit duplicate starts or concurrent scans.
- Preferred repair: stage session-dated pending weights and apply them
  atomically at a runtime cycle boundary. A smaller repair may allow only
  premarket `PAUSED` under a dedicated cycle lock, with state revalidation at
  commit time.

### Broker authentication

- The read-only 8005 recovery path already invalidates the execution token,
  obtains a new token, and retries once. The persisted 8005 result means that
  bounded recovery did not restore a valid account read.
- Market-data and execution clients currently maintain separate in-process
  token caches. This is a confirmed design fact but not yet a proven cause of
  the broker rejection; broker token issuance/rejection timing must be
  instrumented without logging token values before assigning causality.
- While live sync is not ready, the cycle suppresses both sells and buys. This
  prevents accidental orders, but it also means the three current holdings do
  not have application-level protective exits.

### Pipeline health

- The July 24 source error was caused by a baked-image/live-`.git` revision
  mismatch after `quick private`. The current source preflight passes.
- The present unhealthy status is driven by broker-auth coupling and preserved
  or synthetic status, not a currently reproduced source preflight failure.
- Preferred repair: give images immutable build commit/tree identity, reject
  stale non-target images during quick deployment, keep public health
  independent when embedded trading is disabled, and reject
  `manual_recovery=true` as real pipeline success.

## Required verification

- Restore account authentication and prove a fresh financial snapshot,
  holdings sync, and open-order sync.
- Create the scheduler retry fence and separately keep new buys paused while
  account readiness is failed. Preserve read-only position monitoring.
- Restore broker authentication with one bounded token refresh, then prove a
  fresh financial snapshot, holdings sync, and open-order sync before lifting
  the buy fence.
- Decouple public pipeline health from broker auth when embedded trading is
  disabled; replace the synthetic recovery state with a real pipeline result
  and prove all four containers healthy.
- Make the 08:20 optimizer compatible with the expected cross-session
  `PAUSED` state using atomic staged weights or a dedicated cycle lock, then
  verify same-session weight freshness.
- Re-run strict passive audit and require zero critical failures before calling
  either strategy live-ready.

## Recommended next action

Do not describe AWS autotrade as healthy. Diagnose and repair the account-token,
pipeline, and premarket-weight lifecycle in a controlled recovery with no
order submission, then repeat the passive audit.

## Memory or doc update

Recorded this review in `docs/strategy_memory/agent_state.json` and
`docs/daily_history/2026-07-27.md`.

## Local runtime ownership follow-up

follow_up_time: 2026-07-27 12:19-13:22 KST

follow_up_verdict: The bounded live runtime was moved from AWS to the local
Docker owner and is operational, but ordinary multi-symbol short-term BUY
authority remains intentionally limited by the existing static symbol fence.

### Confirmed recovery evidence

- AWS was fenced first. `kstock-public-pipeline.service` is disabled and
  inactive, the AWS pause marker is present, and zero KSTOCK containers remain
  on the host.
- The downloaded App Key and App Secret files were atomically installed into
  the external Windows credential store. Account prepare and passive auth now
  report connected real-server state, a resolved account, and a ready
  financial snapshot.
- The credential manager now accepts separate downloaded key files through
  `--app-key-file` and `--app-secret-file`. It preserves the non-secret env
  template, creates a rotation backup, and reports fingerprints rather than
  credential values.
- The local runtime uses a clean execution checkout. A full four-service
  rebuild deployed exact commit
  `fa3329c6fe8c2478783773096ba11e71c8bb8ddd`; the configured and deployed
  execution commits match.
- After account reconciliation, the real short-term engine was explicitly
  restarted under a new-BUY deployment brake. The strict live-authority audit
  then had zero critical failures:
  - short-term `RUNNING`
  - long-term `RUNNING`
  - account auth ready
  - CTX `LIVE`
  - three holdings
  - zero pending orders
  - zero current-session order intents or submissions
- All four local containers are healthy. The startup public pipeline is still
  collecting after the full rebuild, so the audit retains only
  `public_deploy_not_proven` until that run finishes.
- The local Windows power plan has sleep disabled and Docker Desktop has a
  user-login startup entry. This proves restart-on-login intent, not operation
  while Windows is powered off or before user login.

### Implemented lifecycle fixes

- The cross-session 08:20 defect was repaired without treating `PAUSED` as
  globally inactive. When the engine is active, selected weights are stored as
  session-dated pending weights and applied at the next cycle boundary.
- The private scheduler writes its success marker only after it observes
  `status=ready`; a staged result is retried.
- The first local public export exposed a second deterministic race: the live
  engine rotated the scan snapshot while 946 stock detail/chart files were
  being exported. The exporter now retries the static-only export once when
  the failure is a confirmed snapshot-consistency mismatch. It does not repeat
  broker or order work.
- Verification passed:
  - 79 focused credential, weights, scheduler, start, and audit tests
  - 26 public static export contract tests
  - 108 combined pipeline and trading regression tests

### Remaining live-scope restriction

- The fresh local scan produced 146 candidates and two actionable candidates.
  Both BUY intents were rejected by the sealed live authorizer because the
  existing static live symbol allowlist contains only `012860` and
  `KIWOOM_REST_TRADING_ALLOW_ALL_SYMBOLS=0`.
- Exact long-term and preclose plan authorization remains available through
  its separate plan/decision contracts. The ordinary short-term engine is not
  authorized to buy arbitrary scanner candidates.
- This symbol scope was not broadened during recovery. Enabling all scanner
  symbols or expanding the allowlist is a live-risk decision requiring a
  separate explicit approval.
- One current `012860` holding is classified as manual/legacy and has no
  persisted application stop-loss/target plan. The engine can observe it, but
  broker-native protective exit coverage is not proven. Do not infer that the
  three holdings have complete automated protection.

### Rollback

- Keep the local pause marker present and `new_buys_paused=true` if a future
  deployment or reconciliation fails.
- Restore the backed-up local execution env, check out
  `96f32f76f7cb79bf84524d2535c678d6f78b19b6`, rebuild all four local images,
  and repeat account reconciliation before removing the pause.
- AWS must not be restarted while the local runtime owns live authority.

## Local scheduled-event proof and residual readiness defect

follow_up_time: 2026-07-27 13:50-14:47 KST

follow_up_verdict: The local four-service runtime, full public pipeline, 13:50
preclose preparation, and 14:40 live-price rerank all executed successfully.
No current-session order was attempted. A separate stale-error merge defect can
keep passive live readiness blocked after a transient broker timeout and is
patched locally but not deployed.

### Confirmed runtime evidence

- The startup public pipeline completed all eight stages at `14:02:19 KST`,
  including the 946-row static export, bundle quality check, and production
  public deployment.
- The 13:50 preclose preparation scanned the full 2,000-symbol universe and
  finished `prepared` at `14:31:21 KST`. It took 2,457.786 seconds, reported
  zero provider-overload events, and kept `orders_allowed=false`.
- The 14:40 rerank started at `14:40:06 KST`. It obtained live prices for all
  17 rerank candidates, ranked all 17, found three setup-eligible rows, and
  selected zero because none met the current-price entry gate.
- The resulting cycle had zero actionable preclose candidates, zero BUY/SELL
  actions, three observed holdings, zero pending orders, and zero
  current-session order intents or submissions.
- CTX remained live and account/position cycles continued during both scans.
  Two isolated broker-read timeouts caused fail-closed `PAUSED` transitions;
  both recovered automatically after a successful account sync.
- The local four containers remain healthy. AWS remains fenced with its service
  disabled/inactive and zero KSTOCK containers.

### Residual readiness defect

- After the second transient timeout, later account and position reads
  succeeded, but `last_gateway_error` retained the old timeout text. The strict
  passive audit therefore failed `account_auth_not_ready` even while the
  gateway reported connected real-server state, a resolved account, a ready
  financial snapshot, live orders enabled, three positions, and zero open
  orders.
- Root cause: `_build_payload_from_bundle` merged a previous ready snapshot
  into a clean current bundle, and `_merge_current_auth_with_snapshot` restored
  the previous `last_error` when the current bundle had no error.
- A non-deployed patch now skips the previous-snapshot merge when the current
  financial bundle is complete and error-free. The regression proves that a
  successful full refresh clears the stale error while partial/failed refreshes
  still preserve safety evidence.
- Verification passed: 50 live-holdings/account-sync tests and 117 gateway,
  audit, and scheduler tests.

### Deployment and rollback boundary

- The running live containers still use exact commit
  `fa3329c6fe8c2478783773096ba11e71c8bb8ddd`; the readiness patch was not
  deployed during the active session.
- Deploying the patch can restore order readiness after a successful full
  account refresh, so it requires an explicit live-deployment approval.
- Rollback is to retain the current runtime commit or revert the patch commit,
  rebuild under the new-BUY pause, reconcile the account, and lift the pause
  only after a zero-critical strict audit.
- The 41-minute full-universe 13:50 preparation is a performance risk even
  though it finished before 14:40. A later change should use a bounded
  candidate universe or a non-blocking worker, with unchanged order gates.

## 15:55 local recovery follow-up

follow_up_time: 2026-07-27 15:06-15:55 KST

follow_up_verdict: The old runtime eventually completed its unintended
in-cycle full-universe rescan and resumed position-monitoring cycles, but the
strict live audit still fails because the stale timeout error remains. The
local runtime is therefore not fully healthy.

### Confirmed recovery evidence

- The in-process `preclose_intraday` rescan started at `15:06:41 KST`, blocked
  the active cycle in `PRICE_WARMUP`, and finished at `15:47:29 KST`.
- It processed 2,000/2,000 symbols, passed 824, and reported one missing symbol.
  During the scan, the strategy state API also timed out once, proving that the
  synchronous work impaired API responsiveness as well as cycle liveness.
- After completion, four consecutive cycles finished `OK` at `15:48:36`,
  `15:49:52`, `15:51:46`, and `15:53:41 KST`. Live account synchronization
  advanced to `15:54:43 KST`; the engine returned to after-window `PAUSED`
  between cycles and the buy gate remained closed after 15:20.
- The gateway continued to report a connected real-server session, resolved
  account, ready financial snapshot, three holdings, and zero live open orders.
  The current-session order journal remained at zero intents and submissions.
- The long-term engine remained `RUNNING` with its schedule proven, the
  configured and deployed execution commit stayed exactly `fa3329c6`, and AWS
  remained disabled/inactive with zero KSTOCK containers.

### Remaining strict failure

- A clean live sync after the scan did not clear
  `Kiwoom REST network request failed: timed out` from `last_gateway_error`.
  The strict audit consequently failed `account_auth_not_ready`,
  `live_retry_not_fenced_during_failure`, and
  `passive_live_readiness_not_confirmed`.
- At `15:55 KST`, `morning-pipeline` had a 13-check unhealthy streak for the
  same stale account error. The other three local containers were healthy.
  Container-process liveness therefore does not prove full trading readiness.
- The non-deployed recovery branch now preserves the scheduled preclose
  snapshot, prevents an in-cycle full-universe preclose rescan, fails closed
  for new buys while continuing position monitoring, clears a stale account
  error only after a complete clean bundle, and makes strict audit report a
  stalled cycle explicitly. The latest branch commit is
  `083e044bcf0d7ba5bba346851581e04abeacdde5`.
- No live deployment, restart, account refresh, credential rotation, or order
  mutation was performed. Deployment still requires explicit approval and the
  rollback procedure described above.

## Approved local recovery deployment

deployment_time: 2026-07-27 16:10-16:17 KST

deployment_verdict: The explicitly approved recovery patch was deployed to the
local live owner with a quick private rollout. Account readiness, position
monitoring, container health, commit identity, and strict live audit recovered.

### Rollout and safety

- The operator approved the account-error recovery patch deployment. The
  rollout did not expand general short-term symbol authority, order limits,
  long-term authority, or AWS scope.
- New buys were paused while sells, cancels, and position monitoring remained
  available. The pre-deployment state and env files were copied to
  `C:\DeVelop\Kstock-local-runtime-src\tmp\deploy-backups\20260727-1610-pre-43db0a85`.
- Rollback was anchored at
  `codex/backup-local-pre-43db0a85-20260727-1610` on exact commit `fa3329c6`.
  The previous trading image is
  `sha256:11b57b12bbe9975bb395f9a1af922fd5674a277bfcfb6dcdb518e6e8b9ad5a7e`.
- Because the approved changes affect private strategy/account logic only,
  the rollout used the quick private lane: rebuild and recreate
  `trading-api` only. The other three local services and the AWS fence were
  retained.
- The deployed and configured execution commit is exactly
  `43db0a85788d55674f00faafc6410906d5a83857`.

### Post-deployment proof

- The same managed key authenticated successfully. Gateway state reported a
  connected primary real-server session, resolved account, ready financial
  snapshot, three holdings, zero live open orders, and
  `last_gateway_error=null`.
- The scheduler restarted the real short-term monitoring engine. A post-restart
  cycle completed `OK`, and after the temporary deployment brake was released,
  another cycle completed `OK` at `16:16:41 KST`.
- All four local containers became healthy, including `morning-pipeline`,
  whose stale account-error health failure cleared.
- The strict `--require-live-orders` audit exited zero with no critical
  failures. It proved passive live readiness, no cycle stall, three monitored
  holdings, zero pending orders, zero current-session intents/submissions,
  long-term `RUNNING` with schedule proven, and exact commit identity.
- The sole warning was `ctx_feed_not_live`. At this time the buy window had
  closed at 15:20 and the engine was in after-window `PAUSED`; this is not
  next-session CTX proof.
- The temporary new-buy pause was removed only after the strict audit passed.
  The unchanged general scope remains
  `KIWOOM_REST_TRADING_ALLOW_ALL_SYMBOLS=0` with explicit allowlist `012860`.
- AWS remained `disabled` and `inactive` with zero KSTOCK containers. No order
  was submitted or filled during deployment.

### Remaining next-session proof

- Verify the approved runtime through the next market session: 08:20 candidate
  weights, 08:40 short-term start, live CTX, 09:01-09:10 long-term plan,
  account sync, order journal, and 13:50/14:40/15:15 preclose chain.
- Readiness and healthy containers do not prove that a candidate will exist,
  an order will be submitted, a fill will occur, or the strategy will profit.

## Post-close pipeline recovery

recovery_time: 2026-07-27 16:20-17:27 KST

recovery_verdict: The scheduled 16:20 public-data job initially failed a
deterministic deployment guard, was repaired without widening order authority,
and then completed every collection, quality, build, and deployment stage.
The final strict live audit and four-container health contract both passed.

### Failure and root cause

- At 16:20 the production Pages source guard rejected the runtime checkout
  because the approved deployment had temporarily left the exact commit on
  branch `codex/local-runtime-approved-recovery`, while production requires
  `main`.
- Moving `43db0a85788d55674f00faafc6410906d5a83857` back to `main` revealed that
  the quick private rollout had replaced `trading-api` but not
  `morning-pipeline`. The latter still contained the old source image while
  mounting the new read-only `.git`, so the source guard correctly reported
  the commit's changed files as dirty.
- This was a deployment image/source-identity defect, not a credential failure
  and not a trading-engine failure. The same managed market-data key continued
  to authenticate.

### Controlled recovery

- Preserved the old pipeline image
  `sha256:df05a265e871381aaf8a6b701aa85b652ff235a08c11b7d4930f9ff4dbafe1d4`.
- Rebuilt and recreated only `morning-pipeline` at the already approved commit.
  Its production preflight then returned no error. The service has embedded
  trading events disabled and all broker-order environment gates off.
- The existing scheduler catch-up and 15-minute retry cooldown automatically
  restarted `post_close` at 16:35:42. No manual broker request, engine start,
  or order mutation was used for the recovery.

### Post-close evidence

- The run finished `ok` at 17:26:03 with all eight stage exit codes equal to
  zero: daily REST refresh, 946-symbol scan, long-term research, anomaly
  collection, static export, public build, bundle quality, and Pages deploy.
- Daily refresh accounted for all 2,000 symbols with zero hard failures.
  Scanner collection succeeded for 946/946 symbols; 335 passed the strategy
  filters. The progress field named `failed` represented filter rejection, not
  provider failure.
- Anomaly coverage was 1,902/2,000 (95.1%) for short-sale data and 200/200 for
  lending candidates. Static detail and chart exports succeeded for 946/946
  symbols. Strict quality reported zero issues and 33
  `no_trade_recent_candles` warnings.
- Cloudflare Pages production deployment completed successfully. The final
  scheduler status is `running`, its latest pipeline is `post_close/ok`, and
  all four local containers are healthy.

### Final execution-safety evidence

- The strict `--require-live-orders` audit exited zero with
  `critical_failures=[]`. Account auth is ready; holdings are three; pending
  orders are zero; today's order intents and submissions are zero.
- Short-term is after-window `PAUSED`, passive live readiness is true, and the
  cycle is not stalled. Long-term remains `RUNNING`, with its external scheduler
  ownership and next-session/close schedules proven.
- Configured and deployed commit identities both equal `43db0a85`. General
  short-term expansion remains sealed; the public pipeline has no order
  capability.
- AWS remains fenced: `kstock-public-pipeline.service` is `disabled` and
  `inactive`, with zero KSTOCK containers.

### Deployment-harness lesson

- Quick private deployment is safe only when non-target service images remain
  source-identical to the mounted Git commit. If an approved commit changes
  files copied into another service image, that image is part of the deployment
  scope even when its runtime responsibility is public/read-only.
- Completion must continue to require service image/source identity, production
  source preflight, four healthy containers, strict audit critical zero, and
  the AWS ownership fence.

## AWS sole-owner transfer review

review_time: 2026-07-27 22:20-23:13 KST

review_verdict: AWS is now the sole live runtime owner. The transfer preserved
the approved strategy and order scope, completed a fresh eight-stage
post-close pipeline, and passed the strict live audit with no critical
failures. No order or fill occurred during the transfer.

### Confirmed runtime facts

- Local Docker Desktop is stopped: no Docker process is running and its engine
  socket is unavailable. This is the duplicate-order ownership fence.
- AWS `kstock-public-pipeline.service` is `enabled` and `active`; all four
  Compose services are `healthy`.
- Configured and deployed execution commits both equal
  `bdd1fb9d82a62cae0901f76a951035b1de8a0058`. The deployed tree
  `3e2254993fae1db792dd35e5acf2b6883a1e20cb` equals the approved local source
  tree.
- Account auth is ready and connected. The live snapshot contains three
  positions and zero pending orders. The short-term engine is after-window
  `PAUSED`, passive live readiness is true, live sync is recent, and the cycle
  is not stalled.
- Long-term is `READY_FOR_NEXT_SESSION`; its scheduler, close cycle, next
  session order event, live-execution approval, and confirmation gates are all
  proven.
- The 22:30-23:11 post-close run completed all eight stages with exit code
  zero. Scanner collection was 946/946, anomaly coverage was 1,886/2,000,
  lending requests were 200/200, static detail/chart export was 946/946, and
  bundle quality reported zero issues.
- Current-session order intents and submissions are both zero. The historical
  journal still contains one older submitted intent, but this transfer does
  not prove its broker fill, profitability, or strategy edge.
- Strict audit exited zero with `critical_failures=[]`. Its only warning,
  `ctx_feed_not_live`, is expected after the buy window and is not proof of
  next-session CTX.

### Safety scope and rollback

- Short-term general expansion remains off:
  `KIWOOM_REST_TRADING_ALLOW_ALL_SYMBOLS=0`; the explicit symbol allowlist
  remains `012860`.
- Long-term authority remains enabled only behind the existing exact
  plan/action and live-confirmation gates. This transfer did not create a new
  plan or action.
- The pre-transfer AWS commit is retained on
  `backup/aws-pre-bdd1fb9d-20260727-2220`. Runtime and source archives are
  retained under
  `/home/ubuntu/kstock-deploy-backups/owner-transfer-20260727-2220`.

### Deployment defect found and contained

- A systemd activation that ran `docker compose up -d --build --wait`
  recreated the freshly prepared containers and cleared account-auth readiness
  before the health wait. This created an account-auth/health startup deadlock.
- The active AWS unit now reuses the harness-built images with
  `docker compose up -d --no-build --wait`. The tracked service template and
  installer were updated to the same rule, and the installer now fails closed
  if systemd does not reach `active`.
- Five deployment contract tests and shell syntax validation pass. No trading,
  position, risk, allowlist, or broker-order logic changed.

### Required next-session evidence

- At 08:45 verify the actual AWS 08:20 weight application, 08:40 real
  short-term start, account auth, holdings/open orders, journal deltas, commit
  identity, four-container health, and live CTX.
- At 09:12 verify the 09:01-09:10 long-term plan/action result and CTX.
- At 15:16 verify 13:50 preparation, 14:40 current-price rerank, 15:15 close
  handling, and order-journal evidence.
- Readiness is not evidence that a candidate, order, fill, or profit will
  occur.
