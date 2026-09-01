# KIWOM AI Context

Last updated: 2026-09-01

## Purpose

KIWOM is a Korean-stock research, recommendation, review, and autotrading
system. It includes public read-only market research, a private operator UI,
strategy engines, broker/execution boundaries, AWS automation, and durable
review memory.

This file is the compact current-state entrypoint. It is not a command runbook,
full file map, or strategy specification.

Read in this order:

1. `AI_CONTEXT.md`
2. `docs/project-map.md`
3. `docs/process/operating-system.md`
4. the task-specific strategy, process, module, code, and test paths selected by
   the project map

Code and explicit user-approved decisions win when a document disagrees.

## Current Product And Runtime Shape

- `KIWOMWEB` is the private/local operator console. `/autotrade` remains
  operator-only.
- `public-web` is the public read-only KSTOCK product. Public-safe data must not
  expose account, order, position, execution, broker, or private research state.
- `ui-shared` owns shared read-only scanner, anomaly, RS, simulation, long-term,
  methodology, and stock-detail UI primitives. Shared code does not grant a
  public route or execution authority.
- Public methodology is canonical at `/methodology`; `/manual` is a permanent
  redirect. `/anomaly` is enabled; `/news` remains disabled and returns a real
  404.
- Public collection/deployment and private trading are separate services and
  trust boundaries. See `docs/process/aws-operations-strategy.md`.
- Public static release now uses one quality pass and one sealed release build.
  An isolated malformed stock detail/chart is quarantined and the coherent
  accepted subset may publish at or above the normal 90% coverage floor.
  Unreadable core indexes, private-field leakage, zero/below-floor output, and
  seal/hash mismatch still block. This publication tolerance does not change
  the exact source calculation universe or grant trading authority.

## Current Trading And Safety Truth

- Real short-term execution now uses a fixed `50,000,000 KRW` strategy-planning
  base and stops new BUYs when exact remaining strategy capital is at or below
  `500,000 KRW`. Holdings at average cost and working BUY reservations consume
  that capital. Broker orderable cash remains the independent hard ceiling, and
  score, RR, stop, time, position, daily/rolling risk, and order-authority gates
  remain unchanged. The `seed_50m` capital profile preserves the existing
  `seed_15m_fast` defensive six-position overlay; it does not extend that
  overlay to non-seed profiles.
- Short-term entry execution is candidate-first and sequential. When the full
  calculated quantity can be split without weakening either tranche's minimum
  notional, the engine submits about half first, waits for exact full-fill
  reconciliation tied to the current live account, order number, and quantity,
  then rechecks the same candidate's live price and every
  normal cash, risk, group, daily/rolling budget, and order-authority gate before
  one optional second tranche in the same KST session. Any working BUY pauses
  further candidate submits; a terminal reject or cancel lets the ranked loop
  consider the next candidate. The ordinary one-buy-per-symbol limit remains
  intact except for this exact stage-2 context, which is hard-capped at two
  same-session BUYs. Each stage has a stable same-session idempotency identity,
  so rejection or cancellation cannot resubmit that stage. If the second
  preflight reduces quantity, that reduced completed quantity becomes the final
  staged target. Stage 2 preserves
  the original ATR/setup/stop/targets/trailing anchor. Preclose keeps its
  existing single 50% scale; SELL, risk, and position-exit semantics are unchanged.
- The default private Linux execution composition is
  `kiwoom_rest_live_general`. The one-symbol/one-share REST pilot and Windows
  OpenAPI Gateway are rollback/diagnostic lanes, not the normal provider story.
- Live order capability remains fail-closed behind explicit enablement, account,
  host, commit, symbol-scope, reconciliation, idempotency, cap, and pre-submit
  gates. Public-data collection never grants order authority.
- The canonical private clock and service ownership live in
  `docs/strategy_memory/trading-operations-strategy.md` and
  `docs/process/aws-operations-strategy.md`. `morning-pipeline` owns public data
  collection/deployment; `trading-scheduler` owns the private trading clock.
  At the autotrade start clock, a failed public pipeline no longer prevents
  the confirmed private scheduler from connecting the gateway and refreshing
  account/order/position caches. Public readiness remains a hard gate for
  engine start and every new BUY, and a scheduler pause prevents even the
  private readiness calls.
- `scripts/run_aws_release_handoff.py` is the local-first AWS release entrypoint.
  It may seal current AWS public inputs and precompute the public feature tape
  in a credential-free, network-isolated Linux Docker image built from the
  exact target commit. The server adopts a transfer only after exact commit,
  session, active-universe, membership, daily-prefix, profile, and logic checks
  under the existing heavy-work lock. Missing or rejected precompute evidence
  falls back to the existing server calculation without changing the named
  morning-pipeline stage. This adds no service, timer, environment authority,
  manual date, broker access, or order authority.
- The checked-in short-term fallback is RS/pattern/quality `45/40/15`.
  The latest-63-session outer search remains automatic research but cannot
  promote itself. A separate, explicitly user-approved internal-weight canary
  runs Sunday at 21:00 on one sealed replay of at most 1,000 symbols, after the
  public pipelines. The current sample contains 946 symbols; that observed
  count is not a separate configured requirement. It searches outer, RS
  gap/similarity, and quality component
  weights, then opens the sealed OOS receipt. Non-positive development
  evidence may still open the OOS under the recorded operator approval, but
  live packaging now requires the candidate to have strictly higher net return
  and objective than the exact checked-in baseline, with no worse drawdown, on
  the same sealed evidence. The external grid is the complete positive
  10-point simplex: 36 combinations from 10 through 80, plus the checked-in
  45/40/15 baseline for 37 exact evaluations. Absolute drawdown above
  20%, stale/tampered evidence, low host memory, worker RSS above 700 MiB, or
  any runtime-profile mismatch rejects the candidate. A valid
  candidate is prepared at 08:20 with base canary limits of four total
  positions, one daily research anchor, and one new BUY per cycle. The
  operational daily market overlay
  maps weak/neutral/strong markets to zero/two/four short-term BUY
  opportunities per day. A newly relaxed strong band starts at three because
  the existing daily increase guard permits only one additional opportunity,
  then reaches four on the next compatible strong session. The checked-in
  strong threshold is 80; the per-cycle limit remains one. A weekly
  activity-only replay compares exactly 27 combinations
  of strong threshold 70/80/90, minimum score 53/55/57, and minimum
  risk/reward 1.5/1.8/2.0 without adding a scheduler. Historical market
  strength uses the sealed session gap20 breadth proxy because intraday cycle
  timing is not present in the replay base. Parameter application
  never grants broker or order authority; the normal account, brake, readiness,
  allowlist, price, risk, and activation gates still own every order.
- Filled-order cost learning runs after close. It records adverse fill and fee
  basis points, keeps 40 bps as a non-decreasing evaluation floor, and never
  changes a live order price. With no fills, the report remains `no_evidence`.
  The current sealed AWS calculation and execution membership contains 1,984
  symbols. A separate Sunday 12:30-20:30 research lane evaluates that dynamic
  membership in partitions under a 700 MiB child RSS ceiling. Its report keeps
  live apply, promotion, runtime connection, and order authority disabled; the
  production membership was activated through the separate deployment and
  execution-allowlist path. PIT membership and physical low-memory Android
  evidence remain limits on historical and browser claims.
- Long-term next-session BUY uses a current-price limit order and blocks prices
  above 103% of the plan price. It is not a market-order contract.
- The broad premarket path loads, validates, activates or stages a runtime
  profile and feeds short-term scoring, quality, anomaly, minimum-score, RR,
  WAIT, allocation, execution, and risk inputs. WebShell calls
  `ExecutionService.apply_runtime_parameters`, which forwards to RiskService;
  parameter application reports `orders_authorized=false` and submits no order.
  `recent_window_best_applied` identifies a candidate that passed the exact
  fallback comparison; `fallback_applied` remains the missing, invalid, tied, or
  non-improving rollback. A readiness failure
  zeroes BUY caps, clears the premarket policy and consumer-current marker, and
  makes real start/restart fail closed; the activated candidate profile remains
  stored, so state rollback is not whole-snapshot. The preview now reports
  `shadow_only=false` and derives `live_applied` from the actual consumer marker.
  Broker authority and SELL rules are unchanged.
- `fallback_applied` still activates continuous net-equity allocation when
  readiness passes; fixed defensive/neutral/good KRW bands are used only when
  runtime allocation is inactive. At 20,000,000 KRW, strengths 25/75/100 have
  uncapped curve limits of 200,000/600,000/800,000 KRW, but executable
  60-session caps from cash are about 50,000/183,333/233,333 KRW. The actual
  cap is the minimum of that ramp amount, the curve limit, remaining target
  gap, and ceiling room. Actual spend can be lower or zero; 700,000 KRW is not
  a guaranteed good-day spend.
- Market regime, short-sale/lending pressure, recommendation rank, or research
  state must not force a SELL. Short-term exits remain owned by explicit stop,
  target, trailing, or break-even rules. Long-term trim/exit also requires an
  explicit price-trigger field; no production producer exists yet, so long-term
  automatic SELL remains disabled rather than falling back to score-only exit.

## Common Calculation Universe

- Stage 1 collection starts from `data/tradable_core_reference_kr.json`. A
  successful full scan atomically becomes the active scan snapshot; scanner,
  recommendation, RS, short-sale/lending risk, short- and long-term research,
  trading-candidate evaluation, simulation, and export then require that exact
  run membership and fingerprint. The count is always derived, never fixed.
- Smaller counts are downstream score, signal, or eligibility results; they do
  not define another universe.
- `data/reference/manual_universe_kr_2000_reference.json` is recovery evidence
  only. Runtime, export, deployment, and tests must not read or restore it into
  active calculation without a separate reviewed decision.

## Short-Sale And Lending Contract

- Current calculation/scoring versions are `kiwoom-rest-anomaly-v3` and
  `short-value-loan-composite-risk-v3`. Readers remain compatible with v1/v2
  artifacts; those artifacts keep their legacy short-ratio/lending meaning and
  do not synthesize v3 value evidence.
- Kiwoom `ka10014` supplies short-sale trade quantity, trade value, and average
  price. `ka10015` supplies the same-day total trade value denominator. The
  current short-value ratio is short trade value divided by total trade value.
- The 5-session and 20-session short ratios are averages of exactly 5 and 20
  observed trading days. The value-spike input compares today's short trade
  value with the average of the prior 40 observed days. That 40-day comparison
  is a KSTOCK internal metric, not an official KRX 40-day ratio.
- Default short evidence is quantity-ratio flow 70%, current value ratio 15%,
  and the prior-40-day value spike 15%. The final mix is short evidence 85% and
  five-session lending-balance change 15%; lending contributes only after
  observed short evidence confirms pressure.
- Missing windows or evidence keep their fixed denominator share; weights are
  not reallocated. The defensive deduction remains capped at 10 points.
- Reported net short balance and KRX short-sale-overheat designation are
  uncollected and excluded. Executed short flow and lending balance are not
  remaining net short positions.
- Public research screens expose browser-local window, short-evidence,
  short/loan, conversion-range, and maximum-deduction candidates. The deployed
  profile supplies reset values, but these research controls never mutate it.
- These browser controls recompute public comparison and simulation results
  only. They do not alter the approved runtime profile, broker configuration,
  order authority, or live scoring contract.
- The result is a defensive recommendation/research deduction. It is not a
  direct BUY block, SELL trigger, forecast, or proven alpha source.
- Current v3 requires one `risk_pressure` row per common-universe code; TOP20
  arrays are compatibility projections only.

## Public Disclosure Contract

- Stock-detail disclosures come only from the official OpenDART disclosure
  search API and link to the official DART viewer by 14-digit receipt number.
- `OPENDART_API_KEY` is a server-side collection secret. It belongs in the
  protected AWS `public_pipeline.env`; it must never enter Git, a browser
  bundle, a `VITE_*` variable, or a Cloudflare Pages environment value.
- Static export writes `data/disclosures/<code>.json` only when the complete
  active-universe export validates. Missing credentials or an OpenDART failure
  quarantines disclosure files without blocking the rest of the public bundle.
- The stock-detail list and chart `D` marker are factual context only. They do
  not change recommendation scores, autotrade candidates, orders, or risk.
- OpenDART is the collected source. KIND may be used for manual exchange-event
  verification, but the UI must not claim KIND ingestion unless a separate
  collector and receipt are implemented.
- Historical production evidence from 2026-08-02 is v2: short-flow coverage
  903/946 and lending coverage 946/946 for the observed dynamic membership.
  Cloudflare deployment `55335620-9f02-437d-a389-95829109cf10` published
  artifact hash
  `d4161e8208dd4f2ea85f63d927626bcb83e7c918ab817538fcdaab6d6db65917`.

Detailed ownership belongs in:

- `docs/strategy_memory/premarket-parameter-inventory.md`
- `docs/strategy_memory/trading-operations-strategy.md`
- `docs/process/modules/public-web-service/IMPLEMENTATION.md`

## Strategy Evidence Boundary

- Short-term live setups are pullback, breakout, rebound, and the constrained
  preclose pullback exception. The runtime guide owns their exact conditions and
  blockers.
- Simulation/replay is descriptive evidence. Current-core survivorship, missing
  point-in-time membership, fees/slippage, and incomplete historical anomaly
  evidence prevent claims of unbiased performance.
- Short-sale/lending data is a defensive risk input. Lending balance is not
  equivalent to actual short selling.
- Fixture replay, one fold, local benchmarks, or a good recent result is not
  proof of durable live edge.
- Long-term public outputs remain research-only unless code and an explicit
  decision prove a separate execution path.

Strategy sources of truth:

- menu and implementation/evidence status:
  `docs/strategy_memory/strategy-catalog.md`
- exact short-term runtime behavior:
  `docs/strategy_memory/shortterm-autotrade-runtime-guide.md`
- trading clock, order meaning, and trust boundaries:
  `docs/strategy_memory/trading-operations-strategy.md`
- parameter ownership and promotion status:
  `docs/strategy_memory/premarket-parameter-inventory.md`

## High-Risk Areas

Use explicit verification and a rollback path before touching:

- broker login, account, order, cancel, pending-order, position, or live engine
  behavior
- risk caps, BUY budgets, sizing, stop/target/SELL behavior, or long-term
  next-session orders
- AWS services, credentials, fixed-IP assumptions, scheduler ownership, or
  production deployment
- public/private data boundaries and generated static-data promotion
- session/Gateway restart behavior while real state may exist

Do not run readiness, login, account-prepare, order, cancel, service restart, or
deployment commands unless the user request authorizes that operation.

## Knowledge Architecture

- Internal Vault: repository root, currently `C:\DeVelop\Kstock`
- reusable external knowledge: `C:\DeVelop\Common_Knowledge_Vault`
- raw logs, screenshots, CSV/JSON, and large evidence:
  `C:\DeVelop\KIWOM_Data`
- `.workbench/`: validation and review support only, excluded from default reads

Durable layers:

- routing: `docs/project-map.md`, `wiki/`, `00_Hubs/`
- operating rules: `docs/process/operating-system.md`
- decisions: `docs/decision_history/`
- daily change evidence: `docs/daily_history/`
- strategy review evidence: `docs/strategy_reviews/`
- repeated lessons: `docs/strategy_memory/durable-strategy-memory.md`
- open hypotheses: `docs/strategy_memory/review-curriculum.md`
- compact next-session state: `docs/strategy_memory/agent_state.json`
- operator communication: `project-communication/README.md` and
  `70_Communication/00_Hub.md`

The active reusable trading-review procedure is
`.agents/skills/kiwom-trading-review-agent/SKILL.md`.
`docs/strategy_memory/strategy-skill-library.md` is a retired reference, and
`preset-change-log.md` is an inactive template unless a real preset promotion
uses it.

Runtime review evidence is now bounded. Python runtime events are written to
daily `cache/runtime-events/YYYY-MM-DD.jsonl` files with redaction, record and
daily limits, retention, and healthy-cycle sampling. Reviews must query them
through `scripts/search_runtime_events.py`; retired high-volume per-module
debug JSONL files must not be loaded into model context.

## Current Gaps And Required Evidence

- Reconcile the remaining runtime-profile migration gaps. Runtime production,
  deploy verification, and focused contract tests use `runtime_profile:*`, and
  execution/risk consumers are wired. The 2026-07-29 authority decision still
  describes the removed operator source. Readiness failure is fail-closed for
  live entry through zero caps and a cleared consumer marker, but it leaves the
  candidate profile stored rather than rolling back the entire state snapshot.
- `validate_runtime_profile` now verifies session/config/fingerprints, configured
  search-domain values, lane semantics, and cross-field constraints. The current
  all-lane `fallback_applied` artifact directly validates. Non-fallback live use
  remains blocked by insufficient point-in-time evidence and the unamended
  2026-07-29 authority record, not by a missing semantic validator.
- Prove the new strict cache-only release path on AWS end to end. It must read
  the sealed source receipt, run source quality, build, validate `dist`, verify
  the same receipt and whole-bundle tree, then upload; it must perform zero
  Kiwoom/KRX/scanner/public-API export calls.
- Keep the automatic 08:20 runtime-profile authority fail-closed: activate the
  exact all-lane profile only after current-session semantic, evidence, and
  consumer checks; otherwise apply the complete checked-in fallback so stored
  candidate state cannot be mistaken for live application.
- Build point-in-time constituent, cost/slippage, and historical anomaly
  evidence before claiming broader simulation promotion quality.
- Collect enough long-term and short-term out-of-sample outcomes before
  promoting broad parameter profiles or continuous allocation.
- AWS stage-only state was directly inspected on 2026-08-08: five containers
  were healthy on exact commit `6a6c2c95956726296db5498632c6ceab1b14c5f3`,
  the trading engine was inactive, API/stage-owned/durable BUY brakes were
  retained, three positions and zero open orders were reconciled, and the
  effective weights remained 50/35/15. A server-safe manual cache run evaluated
  all 36 profiles on 63 sessions and selected 40/45/15 over fallback by
  objective, but both profiles lost heavily. The cache is reusable; the next
  real 08:20 application and 08:30 activation remain future evidence and must
  not be reported as proven.

## Preferred Workflow

1. Classify the request with `docs/process/operating-system.md`.
2. Read only the relevant sources selected by `docs/project-map.md`.
3. Separate code facts, document facts, runtime evidence, inference, and unknowns.
4. Challenge trading benefit before changing money behavior.
5. Prefer warning/scoring/review-first changes before execution blocks or
   automatic promotion.
6. Verify with the smallest relevant tests, contracts, data checks, and rendered
   UI checks.
7. Update decision history when the why changes; update daily history for
   meaningful feature, strategy, operations, or governance changes.
8. Keep `agent_state.json` compact and do not copy raw logs into durable docs.
