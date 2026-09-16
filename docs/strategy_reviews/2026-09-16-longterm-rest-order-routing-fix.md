# 2026-09-16 Long-Term REST Order Routing Fix

review_date: 2026-09-16 KST

evidence_checked:

- read-only AWS order, position, short-term state, long-term state, and bounded
  runtime-event evidence after market close
- the sealed long-term next-session executor, private API submit bridge, shared
  broker client, and general Kiwoom REST authorizer
- focused long-term, gateway, and REST execution contract tests

confirmed_from_runtime_or_cache:

- short-term submitted and filled three BUY and three SELL orders; current live
  pending orders are zero
- the short-term preclose prepare scan failed before candidate selection with
  `recommendation requires daily lead-lag scores; rebuild scan`, so the separate
  preclose BUY lane attempted and accepted zero orders
- the 09:01 long-term owner event evaluated fourteen sealed BUY actions but all
  fourteen returned `PREVIEW_BLOCKED`; zero reached the broker
- every blocked response came from `kiwoom_rest_operator_liquidation`, whose
  contract permits only an exact full-position operator SELL

confirmed_from_code:

- `_submit_longterm_engine_order` incorrectly sent internal long-term actions
  through `WebShellService.submit_gateway_order`, which reserves the REST branch
  for operator liquidation
- the general Kiwoom REST broker path already has exact long-term plan, action,
  source-session, runtime-commit, 09:01-09:10, current-price, quantity,
  idempotency, account, and cash authorization
- the long-term action ledger treated the pre-submit route block as processed,
  which prevented an ordinary retry even though no broker request was sent

confirmed_from_tests:

- the long-term bridge calls `BrokerClient.place_buy` or
  `BrokerClient.place_sell` with the sealed action identity only for REST;
  other providers retain their existing gateway reservation path
- a daily-budget quantity cap is accepted only as an explicit down-only ledger
  seal bound to the original planned quantity
- only the exact historical September 16 legacy route-block shape with
  `submitted=false` is retryable; ordinary rejection and accepted/ambiguous
  states remain duplicate-suppressed
- 170 targeted tests and 7 subtests passed across the long-term engine, REST
  execution factory, and gateway contracts

strategy_findings:

- verdict: useful_now for execution continuity; profitability remains
  `needs_evidence`
- no ranking, allocation, price-chase, SELL-decision, risk, or sizing rule
  changed

execution_findings:

- the fix restores the intended sealed broker path and does not bypass account,
  cash, shared-budget, source/profile, price, ownership, or idempotency guards
- the September 15 plan remains available for one recovered execution attempt;
  a successful or ambiguous result remains non-retryable
- production is unchanged until an explicitly approved guarded backend/trading
  deployment is completed

preclose_findings:

- the broad preparation retained failed/unavailable scan rows for universe
  integrity but filtered them out before daily lead/lag computation
- those retained rows therefore lacked `rs_scoring_version`, causing the whole
  recommendation build to fail before candidate selection
- initial and targeted-refresh RS computation now receive the complete
  collected set; the existing RS service gives unavailable rows a versioned
  `insufficient_sample` zero contribution
- the partial live rerank gives an unavailable collection the same zero
  identity instead of copying its stale reference score; existing downstream
  eligibility gates remain unchanged
- 95 preclose, scan-refresh, and daily lead/lag tests passed

failure_modes:

- without deployment before the next owner window, the fourteen blocked actions
  remain unsubmitted
- preclose fill quality remains unproven until the corrected preparation and
  rerank complete in the live window

required_verification:

- guarded exact-source deployment outside this review-only implementation step
- pre/post broker-local reconciliation with zero unexpected orders
- one next-session owner event, then terminal broker/order-journal confirmation

recommended_next_action:

- deploy the reviewed source before the next 09:01 long-term window only after
  explicit operator approval; do not manually replay orders after success
- verify the corrected preclose preparation and rerank in the next live window

rollback_condition:

- any account or quantity identity mismatch, duplicate action submission,
  unexpected strategy scope, source/profile mismatch, or SELL behavior change

memory_or_doc_update:

- strategy catalog, AI context, compact agent state, review index, and daily
  history updated; no operator HTML change is needed because the intended
  workflow and visible controls did not change
