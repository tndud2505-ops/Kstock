# KIWOM System Integration Readiness Review — 2026-07-17

Status: **BLOCK LIVE EXPANSION**

This review does not prove a live loss, one-month unattended stability, or
strategy profitability. It identifies release blockers and evidence gaps. No
broker, account, live order, cancellation, Gateway restart, production deploy,
or production server action was performed.

## Scope and evidence rules

- Reviewed the execution, REST pilot, short-term, long-term, RS, anomaly,
  simulation, snapshot, public API, static export, scheduler, and deploy paths.
- Initial review and cross-review rebuttal agents were read-only.
- Code and test facts are separated from runtime artifacts and inference.
- Cache observations are runtime evidence only, not durable project truth.
- Anything not exercised against an authenticated broker or a month-long host
  remains `UNVERIFIED`.

## Integrated verdict

The current repository is **not ready to claim one-month unattended operation
or to expand live execution**. The strongest reason is the long-term execution
boundary: research-only allocation data can reach an order loop that lacks a
durable plan/action gate. The current external Gateway path happens to reject
those calls because account and session identifiers are omitted. That is an
accidental blocker, not an approved safety control.

Short-term behavior is narrower than a broad close-time strategy. The only
preclose exception is a constrained `pullback` lane. The REST pilot explicitly
rejects preclose and CTX-off orders. An explicitly armed legacy external
Gateway path can still reach the preclose lane after other readiness checks,
so source/freshness and threshold inconsistencies remain release work.

## Final adjudicated findings

### HIGH — Long-term research and execution boundaries are not enforced

Confirmed from code:

- Research board/scenario/allocation output is marked `research_only` and
  `paper_only`, with order eligibility false in
  `domains/longterm/research_service_application.py:2883-2927` and
  `:3169-3191`.
- Engine readiness ignores those flags and defaults execution approval fields
  to true in `domains/longterm/engine_service_application.py:44-58` and
  `:83-116`.
- `paper_weight_pct` becomes target quantity and then BUY/SELL action in
  `domains/longterm/rebalance_logic_domain.py:76-138`. A missing decision is
  not rejected.
- `run_next_session_orders` checks only active state and a saved plan, then
  resubmits every action on every call. It does not require a current trading
  date, `READY_FOR_NEXT_SESSION`, plan age, one-shot marker, or reconciled
  working-order state: `domains/longterm/engine_service_application.py:189-250`.
- A failed close cycle preserves the old plan while setting `ERROR` and keeping
  the engine active: `domains/longterm/engine_service_application.py:149-176`.
- The POST endpoint has no confirmation or nonce at
  `platform/api/api_server.py:7616-7618`; its idempotency key changes every
  second at `platform/api/api_server.py:348-375`.
- The operator page exposes next-session execution beside a research-only
  label without a confirmation dialog:
  `KIWOMWEB/src/pages/operator/LongTermEnginePanel.tsx:241-260`.

Rebuttal and residual risk:

- The path is not inactive: the owner loop schedules the long-term order step
  around 09:01 in `scripts/run_kiwoom_auto_prepare_forever.ps1:319-333`.
- The current external Gateway call omits account/session identifiers, while
  the Gateway requires them and defaults live orders off. Therefore the
  present route should reject rather than place an order:
  `platform/api/api_server.py:348-375`,
  `platform/api/web_shell_service.py:6527-6558`, and
  `platform/api/kiwoom_session_gateway.py:1108-1117`.
- The engine still counts rejected results as submitted at
  `domains/longterm/engine_service_application.py:232-239`, and the wrapper can
  record success from exit code zero. A submitted count is not broker proof.
- Immediate live loss is `UNVERIFIED`; the structural risk remains HIGH because
  wiring the missing account/session fields would activate the unsafe path.

### HIGH — Market BUY value protection can evaluate a large order as zero value

Long-term uses market BUY without a reference price at
`platform/api/api_server.py:366-375`. Gateway preview computes requested value
from quantity multiplied by limit price at
`domains/execution/gateway_order_safety.py:180-194`; a market BUY therefore has
requested value zero and can bypass cash and maximum-order-value checks.

An offline harness confirmed that quantity 999, cash 1,000, and maximum order
value 1 could produce `accepted=True` and `requested_value=0.0`. Tests cover
market SELL, not market BUY, at `tests/test_gateway_order_safety.py:106`.
Current long-term calls are blocked earlier by missing account/session values;
actual broker acceptance, gap, slippage, and fill are `UNVERIFIED`.

### HIGH — Execution journals do not form one durable cross-provider fence

- REST pilot intents use a SQLite journal whose schema permits only `RESERVED`
  and `SUBMITTED`: `domains/execution/kiwoom_rest_execution_factory.py:255-471`.
  Reservation occurs before later account/token/freshness checks, so a later
  failure can strand `RESERVED` without a rejected/released terminal state.
- Gateway intents use a separate JSON journal. Parse failure returns an empty
  journal and save uses direct `write_text`, so partial/corrupt writes can erase
  active PREPARED, SUBMITTING, or RECONCILIATION evidence:
  `domains/execution/order_intent_journal.py:51-68`.
- Normal short-term flow has same-side working-order and active-intent checks,
  but REST and Gateway do not share a provider-switch fence. The runbook
  requires reconciliation before switching; code does not enforce it.
- Stop requests are rechecked during the cycle, but the final REST guard does
  not carry a stop-generation token through the broker POST boundary. One
  order can race a late stop request.

These changes affect duplicate prevention and broker submission behavior and
therefore require explicit approval before implementation.

### HIGH — Runtime account credentials are persisted in plaintext state

`runtime_account_password` and `runtime_account_hint` are written into the
general autotrade state at `platform/api/web_shell_service.py:5295-5302` and
later reloaded. The state backup creates another plaintext copy. No public API
leak was confirmed, and no secret value was read or printed during this review.
The local-at-rest exposure is confirmed.

### HIGH — Simulation headline metrics do not share one execution model

- Plan-guard trades exit at exact stop/target thresholds, with stop winning
  when both are crossed, while the portfolio equity curve uses exit-day close:
  `domains/recommendation/simulation_service.py:525-558` and `:619-662`.
- An offline fixture produced a 7.2727 percent trade return but a 5.4545 percent
  cumulative return for the same exit. Public KPI labels expose both as one
  result surface.
- Gap-through fills, fees, spread, liquidity, and partial fills are not modeled.

This is a HIGH evidence-integrity issue, not a live-order loss issue.

### MEDIUM — Simulation is a current-universe replay, not an unbiased backtest

Only the current `BULLISH_CANDIDATE` universe is replayed, and current group/RS
metadata can be reused across historical bars:
`domains/recommendation/simulation_service.py:211-267` and
`shared/testing/strategy_replay.py:130-183`. Signals use the current daily bar
and enter at that same close at
`domains/recommendation/simulation_service.py:376-493`.

Rebuttal narrows the original HIGH claim: the backend describes this as a
read-only replay of current logic and discloses same-day close and omitted
costs. It is not intended as a point-in-time production backtest. The public
copy still says `추천 후 실제 성과`, does not render the backend research note,
and does not disclose current-universe/constant-RS bias. Performance evidence
is therefore misleading, but no order path is involved.

### MEDIUM — Short-term preclose and CTX behavior is narrower but inconsistent

- Broad close-time buying is rejected. The exception is pullback-only,
  14:40-15:20, score and price bounded, and quantity-halved:
  `platform/api/web_shell_service.py:4250-4269` and
  `domains/execution/execution_service_application.py:607-638,1038-1057`.
- The REST pilot rejects preclose and requires CTX enabled/allowed:
  `domains/execution/rest_live_pilot_policy.py:531-542`.
- If preclose refresh fails, the cycle can continue from an older general or
  preclose snapshot. Higher-level live quote, scan age, preflight, pending
  order, position, and risk checks reduce reachability, but do not prove a
  successful preclose refresh or 60-minute preclose source at submit time.
- Missing market proxy return is replaced with zero, so sufficiently fresh
  group members can still generate breakdown/surge relative to a synthetic
  zero market baseline: `platform/api/web_shell_service.py:2573-2628`.
- CTX thresholds differ across docs, trade-plan logic, runtime recomputation,
  and UI. Code intentionally permits some CTX 50-57 candidates; selecting one
  canonical meaning changes strategy behavior.

Current cache evidence showed the engine stopped and stale prior snapshots;
that is not a durable blocker. Residual live risk applies to an explicitly
armed external Gateway route and remains `UNVERIFIED` against a broker.

### MEDIUM — RS math is reproducible, but freshness and presentation are weak

The independent recomputation matched the backend formula:

- 20-session relative return per symbol.
- Leader is maximum RS return.
- follower score is 70 percent positive leader gap plus 30 percent positive
  return correlation; trend is calculated but weighted zero.

Residual issues:

- Inner-joining all members can rewind the group to a stale common end date and
  change the leader without an output `as_of_date`:
  `domains/rs/rs_logic_domain.py:36-60` and
  `domains/rs/rs_service_application.py:14-22`.
- A configured 60-day correlation can use up to 64 returns:
  `domains/rs/rs_logic_domain.py:166-229`.
- `min_corr` adds a warning but does not gate laggard candidacy:
  `domains/rs/rs_logic_domain.py:326-340`.
- The UI re-sorts by follower score and can label a laggard as the top RS stock:
  `ui-shared/components/RsLeaderboardWorkspace.tsx:80-90,232-240`.

RS is one ranking input and does not directly submit an order; downstream
freshness, actionable, risk, and execution gates still apply.

### MEDIUM — One-month unattended deployment reliability is unverified

Confirmed strengths include a fail-closed single-run lock, fixed-IP preflight,
forced live-order flags off, ordered data/research/anomaly/static stages, row
count checks, and atomic public-data swaps:
`scripts/run_rest_morning_pipeline.py:86-139,247,346-496,615-741`.

Gaps:

- Each stage may run for 3 hours while the Windows task has a 4-hour total
  execution limit: `scripts/run_rest_morning_pipeline.py:67` and
  `scripts/register_rest_morning_task.ps1:114-119`.
- The morning task lacks StartWhenAvailable and retry settings; the separate
  daily Pages task has its own scheduler and no shared pipeline lock.
- Public export cleanup removes every matching staging/backup directory, so a
  concurrent exporter can remove another run's active staging directory:
  `scripts/export_public_pages_static_snapshots.ps1:400-418`.
- Status is one `last.json` file with 4,000-character tails. There is no
  heartbeat, failure alert, log rotation, disk alarm, off-host backup, or
  tested host restore.
- The path is Windows/PowerShell specific; Python bootstrap and server
  dependencies are not pinned as a reproducible month-long host image.
- Deployment uses `npx wrangler` without a repository-local Wrangler lock,
  and no production post-deploy probe plus automatic rollback deployment ID
  was found.

No AWS host, Scheduler history, Cloudflare production deployment, or one-month
runtime evidence was inspected. That objective is `UNVERIFIED`.

### MEDIUM — Snapshot persistence is atomic per file, not transactional as a system

- Orders, positions, and engine state use separate saves. A process crash can
  leave a broker result, local order, position, and engine summary from
  different cut points. There is no cross-file transaction or replay ledger.
- Primary-state corruption can recover from a valid backup. If the primary is
  missing or both copies are invalid, the service falls back to an empty,
  stopped, paper-oriented state. That does not prove broker positions are empty.
- Public scanner rows can be selected from `public_scan_snapshot.json` while
  metadata remains from the default operator snapshot. The metadata helper
  adjusts row count, not all provenance fields:
  `platform/api/public_api.py:371-399,636-648,1234-1238`.
  Whether production currently chooses mixed sources is `UNVERIFIED`.
- Strategy/scoring/schema versions are not enforced end-to-end. Some missing
  versions are relabeled as current and future versions are accepted rather
  than rejected at every boundary.

No private account key was found in the reviewed public scanner response.

## Public short-sale and lending semantics

Verdict: **PASS for documented schema and UI meaning; authenticated live payload
remains UNVERIFIED**.

- Local Kiwoom request paths, list keys, units, and continuation headers match
  the documented `ka10014`, `ka20068`, and `ka90012` contracts.
- Trend pagination fails closed if continuation remains beyond the configured
  caps.
- The public UI separates lending balance from executed short-sale activity and
  explains that lending balance is not forecast short-sale volume.
- The reviewed artifact reported market date 2026-07-15, collection time
  2026-07-16T00:53:14+09:00, and short-sale coverage 1,889 of 2,000. This is a
  runtime artifact, not a permanent freshness guarantee. The generic public
  gate can accept a market date up to ten calendar days old at
  `platform/api/public_api.py:127`.

Official-source alignment:

- Kiwoom documents fixed allowed IPs, a 24-hour OAuth token, one account/token
  session, and domestic order/query rate limits of five per second:
  [Kiwoom REST introduction](https://openapi.kiwoom.com/intro?dummyVal=0),
  [service information](https://openapi.kiwoom.com/intro/serviceInfo), and
  [API guide](https://openapi.kiwoom.com/m/guide/apiguide).
- KRX explicitly warns that lending balances include non-short-sale uses and
  can include re-lending duplication, so they cannot be treated as waiting
  short-sale volume:
  [KRX short-sale Q&A](https://data.krx.co.kr/contents/MDC/STAT/srt/MDCSTAT317.jsp).

## PASS / FAIL / UNVERIFIED matrix

| Area | Verdict | Meaning |
| --- | --- | --- |
| Broad close-time next-day-winner strategy | PASS: absent | Only constrained preclose pullback exists |
| REST pilot preclose and CTX-off behavior | PASS | Pilot rejects both |
| Legacy Gateway preclose reachability | UNVERIFIED | Explicit arm plus all other gates can reach it |
| REST/OpenAPI formula path | PARTIAL PASS | Core calculation path is shared; input parity is unproved |
| REST/OpenAPI price, sign, time, page parity | UNVERIFIED | Cache, page, foreign-flow, and quantity rules differ |
| Normal working-order duplicate checks | PASS | Same-side working/active intents are blocked in normal flow |
| Cross-provider duplicate fence | FAIL | REST and Gateway journals are separate |
| Long-term research/execution boundary | FAIL | Research flags are ignored by engine readiness |
| Long-term plan/action idempotency | FAIL | Repeat call can repeat actions |
| Current external long-term broker submission | BLOCKED / UNVERIFIED | Missing account/session fails closed; no broker call made |
| Market BUY cash/value cap | FAIL | Zero limit price produces zero requested value |
| Short/long held-symbol separation | PARTIAL PASS | Held rows filtered; pending cross-scope reservation missing |
| RS arithmetic | PASS | Independent fixture matched |
| RS freshness/as-of semantics | FAIL | Common-date rewind is silent |
| Lending vs short-sale meaning | PASS | Sources and UI are separated |
| Authenticated Kiwoom anomaly payload | UNVERIFIED | Official docs checked; no live request made |
| Simulation as descriptive current-logic replay | PARTIAL PASS | Intent disclosed in backend |
| Simulation as unbiased performance evidence | FAIL | Selection, timing, fill, and KPI model gaps |
| One-month unattended server operation | UNVERIFIED | No host history, alerting, restore, or month-long evidence |
| Public private-data leakage | PARTIAL PASS | No current public account leak found; state secrets remain local plaintext |

## Verification evidence

All verification was offline and used the repository virtual environment.

- Execution, Gateway, restart, JSON, morning-pipeline, and static contracts:
  92 passed and one status-call regression initially failed; 18 subtests passed.
  The isolated regression now passes after the safe fix below.
- Short-term strategy, CTX, live-group, REST parity, refresh, and context suites:
  147 passed; 18 subtests passed.
- Long-term engine/API/state plus Gateway safety/idempotency suites:
  65 passed; 6 subtests passed.
- RS, REST client, anomaly, simulation, and replay suites:
  48 unittest cases passed.
- Post-change focused Gateway/restart/REST account contracts:
  126 passed with 12 deprecation warnings.
- Cross-review offline harnesses reproduced long-term repeat submission,
  stale-plan execution, zero-value market BUY preview, stale RS leader changes,
  and simulation trade/equity divergence. They made no network or broker call.

Passing tests do not prove strategy edge, live fills, host durability, or
one-month operation.

## Safe changes applied in this review

1. `platform/api/web_shell_service.py`
   - Reuses the already fetched backend status when resolving capabilities.
   - Removes repeated Gateway status calls from one read-only status response.
   - Existing restart contract changed from 8 status calls to the expected 2
     across two service instances and now passes.
2. `docs/strategy_memory/strategy-catalog.md`
   - Corrected `seed_15m_fast` documented targets to current code/test truth:
     defensive 30 percent, neutral 50 percent, good 100 percent.
3. `docs/strategy_memory/shortterm-autotrade-runtime-guide.md`
   - Corrected strategy multipliers to pullback 1.0, breakout 0.9, rebound 0.45.

No live order, quantity, stop, risk, account, position, broker, scheduler,
deployment, or runtime state behavior was changed.

## Approval-required remediation packages

### Package A — Long-term fail-closed execution boundary

Recommended first.

- Default every long-term execution approval flag false.
- Reject research/paper boards, missing decisions, stale plans, `ERROR` state,
  wrong trading date/window, and already-executed actions.
- Disable the API/UI order action until the approved executable-allocation
  contract exists.
- Add stable plan/action IDs, a durable one-shot journal, account/open-order
  reconciliation, and cross-scope symbol reservation.
- Reject market BUY when a conservative reference value is unavailable; define
  an approved priced limit or price-band policy before enabling it.
- Count only broker-accepted/reconciliation-required results as submissions and
  make the wrapper fail when all actions are rejected.

Rollback: keep the long-term execution feature flag false; revert the package
commit while retaining research-only pages. Do not restore the current order
button as a rollback mechanism.

### Package B — Shared execution journal and stop boundary

- Make Gateway journal writes atomic with backup and fail closed on parse loss.
- Add terminal release/reject/reconcile states to REST reservations.
- Require provider-switch reconciliation against both journals and broker open
  orders.
- Carry a stop-generation token through the final preview/submit boundary.
- Remove plaintext account password persistence or replace it with an approved
  OS secret mechanism.

Rollback: preserve versioned journal backups and a reader for the prior schema;
turn off new live submission during rollback and reconcile broker state before
returning to one provider.

### Package C — Short-term freshness and semantic alignment

- Require successful same-day preclose refresh, explicit preclose source, and
  the approved maximum age at final submit.
- Neutralize live-group overlay when the market proxy is missing/stale.
- Choose one CTX threshold contract for docs, trade plan, runtime, tests, and UI.
- Add parity observations for provider, bar end date, row count, signs/units,
  and cache source before comparing REST with OpenAPI outcomes.

Rollback: ship each rule behind a named configuration switch, retain the prior
thresholds as one rollback profile, and prove both profiles in paper/replay
before any small-live promotion.

### Package D — Research evidence correction

- Split descriptive current-logic replay from point-in-time backtest labels.
- Reconcile trade and equity exits under one fill model.
- Add next-session execution, gaps, fees, spread, partial-fill/liquidity
  assumptions, historical point-in-time universes, and historical RS values.
- Add RS as-of dates, exact correlation-window tests, and explicit stale-member
  and `min_corr` policy.

Rollback: version the methodology/result schema and keep old snapshots labeled
legacy; never merge old and new headline KPIs without a version boundary.

## User-side meaning and durable-record suggestion

user_meaning:

- 장기 화면의 연구 결과는 지금 주문 가능한 투자 지시가 아니다. 현재 주문 호출은 우연히 Gateway 계약에서 막히지만, 안전하게 설계된 실행 경계는 아니다.
- 시뮬레이션 수치는 현재 로직을 설명하는 재생 결과이지, 과거 시점별 추천을 복원한 실제 성과가 아니다.

confirmed_from_code:

- 장기 연구 전용 플래그가 실행 준비 판단에서 무시된다.
- 반복 호출, 오래된 계획, 시장가 매수 금액 검증, 제출 건수 의미에 결함이 있다.
- 단기 막판 예외는 pullback 전용이고 REST 파일럿에서는 차단된다.

confirmed_from_docs:

- source registry는 장기 점수와 시나리오를 주문·배분 지시가 아닌 검토 가정으로 정의한다.
- runtime guide는 일부 CTX·비중 값을 현재 코드와 다르게 설명하고 있었다.

inference:

- 장기 account/session 전달만 고치면 현재 잠재 결함이 실주문 경로로 활성화될 수 있다.
- 한 달 운영은 현재 스케줄러와 상태 파일만으로 장애 복구까지 보장하기 어렵다.

not_confirmed:

- 실제 장기 주문 체결, 중복 체결, 손실, 실서버 한 달 가동, 전략 수익성은 확인하지 않았다.

why_it_matters_to_user:

- 화면의 실행 가능 표시와 제출 건수만 믿으면 실제 주문 성공과 연구 전용 경계를 잘못 판단할 수 있다.

record_suggestion: `suggest_doc_and_html_update`

suggested_targets:

- 지금: 이 통합 리뷰, 오늘 daily history, compact agent state.
- 승인 구현 후: source registry, strategy catalog, LongTerm operator copy,
  실행 게이트를 설명하는 operator HTML/deck.

suggested_summary_text:

- 장기 연구 산출물은 승인된 실행 계약이 생길 때까지 주문 불가다. 현재 Gateway 거절은 임시 안전장치로 간주하지 않는다.
