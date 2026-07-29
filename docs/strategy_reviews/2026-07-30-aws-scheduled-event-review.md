# 2026-07-30 AWS Scheduled Event Review

review_date: 2026-07-30 08:45-08:48 KST

verdict: risky

evidence_checked:

- AWS `systemctl`, `docker compose ps`, container health, and Git identity
- `scripts/run_real_kstock_harness.sh audit --require-live-orders`
- `tmp/real_kstock_harness.audit.last.json`
- `tmp/linux_trading_orchestrator.last.json`
- `tmp/linux_orchestrator_premarket_weights_2026-07-30.done`
- `public-web/public/data/candidate-weight-policy.json`
- private `cache/autotrade_state.json` and `cache/longterm_engine_state.json`
- current-session order-journal counts from the strict audit

confirmed_from_runtime_or_cache:

- AWS remained the sole runtime owner. Its service was `enabled/active`; local
  Docker was stopped.
- `public-api`, `trading-api`, and `trading-scheduler` were healthy.
  `morning-pipeline` was unhealthy with scheduler failure status.
- The 08:20 weight job succeeded. Weights RS 65 / pattern 15 / quality 20 were
  applied at 08:22:19, the done marker was written at 08:22:29, the target
  session was today, and the exact universe count was 946.
- The weight result is not strategy-edge proof: its three-month replay used
  current-core membership, excluded fees/slippage and anomaly history, had
  `promotion_eligible=false`, and required the existing operator override.
- At 08:40 the real short-term engine was blocked by the failed/missing morning
  pipeline state. It remained `PAUSED`; CTX was not live.
- Account state was connected and financially populated, but passive auth was
  not ready because Kiwoom REST broker error 4007 remained.
- Three positions and zero pending orders were monitored with recent live sync
  and a non-stalled cycle. Current-session journal intents and submissions were
  both zero.
- Long-term was `READY_FOR_NEXT_SESSION`; its 09:01 event had not yet occurred.
- Host checkout commit `aa433d3b` and tree `3feff79d` matched local canonical
  commit `9b895521`, but the running trading container still declared
  configured commit `402f4dd4`, so strict execution identity failed.

confirmed_from_tests:

- No new tests were run by this read-only heartbeat.

not_confirmed:

- A successful 06:20 morning pipeline for the July 30 session
- Real short-term start at 08:40
- Live CTX
- Account auth readiness after broker error 4007
- Long-term 09:01 plan consumption
- Any order, fill, cancellation, profit, or predictive edge

strategy_findings:

- `recommendation-quality-reviewer`: the daily policy is same-session fresh and
  exact-universe, but its evidence limitations remain explicit; applying it
  does not authorize or validate a trade.
- `strategy-edge-critic`: positive cumulative replay return does not override
  the negative average trade return, low win rate, missing costs, current-core
  replay membership, or absent point-in-time anomaly history.

execution_findings:

- `execution-safety-reviewer`: the engine correctly did not start through the
  pipeline and account-auth failures. However, `new_buys_paused=true` was not
  backed by the durable live-retry fence required during this failure.
- General short-term expansion remained sealed at
  `ALLOW_ALL_SYMBOLS=0` with allowlist `012860`. Long-term gates remained
  unchanged.

site_or_contract_findings:

- The startup pipeline completed collection, research, static export, build,
  and quality stages but failed before public deployment because its production
  source guard observed deployment-harness/test changes during the run.
- The current host checkout is clean for those files, but no rerun was
  attempted by this read-only review.

failure_modes:

- Missing current-session morning status keeps the scheduler in
  `blocked_by_pipeline`.
- Broker error 4007 keeps passive auth not-ready despite recent position sync.
- Host/container execution commit divergence prevents strict release identity.
- An unhealthy pipeline plus no durable live-retry fence leaves recovery
  behavior insufficiently fenced.

required_verification:

- Engage and prove the durable BUY/live-retry fence before any recovery.
- Reconcile broker error 4007 without submitting or replaying orders.
- Align the running private container commit with the approved host tree, then
  require strict audit `critical_failures=[]`.
- Produce a successful current-session pipeline marker before retrying the
  short-term engine.
- At 09:12 verify the 09:01 long-term result, CTX, account state, journal delta,
  and whether the earlier failures remain.

recommended_next_action:

- Keep new buys blocked. Perform a controlled, rollback-tagged recovery rather
  than widening live authority. Do not infer an order or fill.

rollback_condition:

- Any loss of position monitoring, nonzero unexplained journal delta, pending
  order ambiguity, auth deterioration, or commit mismatch keeps the engine
  blocked and requires rollback to the last verified private images.

memory_or_doc_update:

- Recorded this failed 08:45 checkpoint here and in today's daily history.
