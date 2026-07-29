# Trading Operations Strategy

Last updated: 2026-07-28

## Meaning

The system is long-only and risk-gated. Recommendation rank is not an order.
Every live order still needs current market data, account reconciliation,
working-order checks, strategy gates, risk sizing, explicit live authority, and
an unpaused runtime.

AWS deployment and rollback policy belongs in
`docs/process/aws-operations-strategy.md`.

## Canonical Trading Clock

| KST | Event | Order meaning |
|---|---|---|
| 08:20 | Premarket weight refresh | Recomputes the full common-core rolling three-month grid and applies only the operator-approved, provenance-matched result; otherwise falls back to RS 50 / chart 35 / quality 15; no order |
| 08:40 | Short-term engine start/recovery | Reconciles account, positions, and working orders; no pre-09:15 new buy |
| 09:01-09:10 | Long-term next-session execution | Separate double opt-in only; current-price limit BUY, stable action ID, and reconciliation gates |
| 09:15 | Normal short-term BUY window opens | Pullback, breakout, and rebound may trade only after all runtime gates |
| 13:50-14:40 | Preclose preparation | Full read-only scan creates the near-close candidate universe; no order |
| 14:40-15:15 | Current-price rerank and constrained BUY | Reprice every eligible candidate, rerank, and allow only the selected pullback rows through the normal execution path |
| 15:15 | Preclose submit deadline | No new preclose decision may submit after this boundary |
| 15:20 | General short-term BUY boundary | Existing position and order monitoring may continue |
| 16:20 | Post-close public data refresh/deploy | Data update only; never a close BUY event |
| 18:05 | Long-term close cycle | Builds the next-session plan; no same-day order |
| 20:30 | Preclose outcome collection | Records next-session gap/return/MFE/MAE and fill evidence when available; no order |

The private clocks are owned by `scripts/run_linux_trading_scheduler.py`.
The public data clocks are owned separately by
`scripts/run_linux_autotrade_scheduler.py`.

## Harness Interpretation

The runtime audit separates current obligation from the next scheduled event.

- Premarket weights are required from 08:20 through the 15:20 new-entry
  boundary. Before 08:20 or after 15:20, a prior-session weight is reported as
  a warning plus the next 08:20 schedule, not as a current runtime outage.
- The simulation reranks each historical date's full common tradable core and
  uses signal-day close followed by next-session open. It still replays today's
  core membership, excludes fees/slippage, and has no point-in-time
  short-sale/lending history. The operator approved a recurring three-month
  override with these limits explicitly recorded.
- `operator_approved_auto_3m` is valid only for the current KST session and
  only when the exact core count/fingerprint, logic versions, date-local
  selection, and next-open basis match. Any mismatch restores 50/35/15.
- A live CTX feed is required only during 09:00-15:20. `STALE` after the
  market is expected while the engine remains active for account and position
  reconciliation.
- Preclose freshness is required only during 14:40-15:20. The immutable
  decision deadline remains 15:15.
- The 16:20 public refresh is always reported separately and never satisfies a
  trading-clock requirement.
- Long-term scheduling and long-term live-order authority are separate fields.
  A complete 18:05/09:01 schedule does not imply that double opt-in live
  execution has been approved.

## 1. Premarket Weights

- Candidate weights are selected from the rolling 63-trading-bar replay, not
  from a prediction of the coming session.
- The 08:20 event runs every trading day and records selected weights, replay
  base ID, common-core fingerprint, known bias acceptance, and applied time.
- The selected weights are applied to the existing previous-close reference
  snapshot without forcing a duplicate full scan.
- A successful same-session weight decision is reused when the engine starts.
- Calculation failure, stale/mismatched membership, malformed weights, or
  provenance failure restores the fixed 50/35/15 safety weights.
- Weight changes never bypass broker, price, CTX, risk, position, notional,
  quantity, or order gates.

## 2. Normal Short-Term Strategies

- `pullback`: primary trend-support entry.
- `breakout`: active only when live CTX/group/risk gates do not indicate chase
  risk.
- `rebound`: smaller and more defensive.
- Normal entries begin at 09:15 and stop at the general 15:20 boundary.
- Existing positions, partial fills, pending orders, stops, and targets remain
  monitored independently of new-buy eligibility.

## 3. Long-Term Strategy

- The 18:05 close cycle creates a stable plan and stable action IDs from the
  completed source session.
- Orders may run only on a later session date.
- Long-term live execution requires both
  `KIWOM_LONGTERM_LIVE_EXECUTION_ENABLED=1` and
  `KIWOM_LONGTERM_CONFIRM_LIVE=1`.
- A BUY requires a live current price and is blocked above 103% of its plan
  reference price.
- A non-allowlisted BUY is authorized only from 09:01 through 09:10 KST when
  the persisted engine state is actively submitting and the runtime commit,
  source session, stable plan/action IDs, code, quantity, reference-price
  guard, and `SUBMITTING` ledger row all match exactly.
- BUY uses a current-price limit order; SELL keeps the existing market-exit
  behavior.
- Existing same-side working orders, cross-strategy holdings, processed action
  IDs, and ambiguous submissions block another attempt.
- Long-term research quality is not live-order evidence. Live authority may be
  enabled only after the deployed plan, quote, submit, journal, and
  reconciliation control chain passes its separate AWS gate.

AWS long-term authority was explicitly approved and enabled on 2026-07-23.
This changes permission, not strategy meaning: a zero-action 18:05 plan
correctly produces zero next-session orders. The first future non-empty plan
still requires broker quote, price, account, working-order, ownership,
idempotency, and reconciliation gates before submission.

## 4. CTX And Live-Group Logic

CTX is a defensive brake, not a tomorrow-price predictor.

- Scan-time CTX measures leader weakening, group breadth, market risk-off, and
  own-symbol weakness.
- Runtime live-group state observes recent live quotes for group surge or
  breakdown.
- `CTX >= 58` blocks the final breakout/rebound and preclose live decision.
- `CTX >= 70` is a stronger wait condition.
- `market_risk_off` blocks new buys.
- A group surge may improve ranking but never forces a buy.
- A group breakdown can reduce size or block entry.

## 5. Preclose Current-Price Rerank BUY

Canonical strategy ID:
`shortterm_preclose_current_price_rerank`.

This is the concrete implementation of the operator phrase “장마감할 때 현재가로
다시 등급을 매겨 내일 오를 가능성이 있는 종목을 산다.” It is not a claim
that tomorrow's rise is guaranteed.

Contract:

1. At 13:50, refresh the broad candidate basis in read-only mode.
2. At 14:40, select the complete structured bullish setup universe.
3. Block when the universe exceeds the live-quote cap of 48; never silently
   truncate candidates.
4. Require 100% live-price coverage, quotes no older than 120 seconds, and a
   candidate snapshot no older than 15 minutes.
5. Recompute and sort by preclose score, total score, RS, then code.
6. Apply CTX, market risk, live-group, setup, price-range, account, and order
   gates.
7. Select at most two rows for the session and at most one row per group.
8. Live-submit only `pullback` rows through the existing short-term order path.
   `breakout` and `rebound` remain shadow outcomes until evidence supports a
   separate approval.
9. A symbol outside the static entry allowlist is authorized only when the
   current-session decision file names the exact selected code, decision ID,
   runtime commit, and `preclose-buy-{decision_id}-{code}` idempotency key
   during the 14:40-15:15 window.
10. Persist a stable decision ID, price timestamp/source, ranking, selection,
   attempts, accepted order IDs, and blockers.
11. Stop new preclose submissions at 15:15. The 16:20 job only refreshes public
    data.

The common-core-derived symbol allowlist restricts entries, not risk reduction. A SELL for
an actually held and sellable position, or a cancel for an actually working
order, may pass outside the entry allowlist after the same fresh account and
final pre-submit checks. This prevents a pilot entry restriction from disabling
protection for an existing holding. Real SELL submission is additionally
bounded to 09:00-15:20 KST; outside that window the engine may reconcile and
monitor state but does not send a protective market order.

## Evidence And Review

The strategy is implemented and contract-tested, but its predictive edge is
still a hypothesis. Review selected rows and blocked/shadow rows using:

- next-session open gap
- next-session close return
- next-session high MFE and low MAE
- actual fill, slippage, and fees
- decision ID to order-journal reconciliation

Do not promote breakout/rebound to live preclose orders or loosen the 48-code,
100%-coverage, CTX, quote-age, or deadline gates without reviewed outcome
evidence and explicit approval.

## Canonical Code And Tests

- `domains/execution/preclose_rerank_contract.py`
- `domains/execution/preclose_outcome_service.py`
- `platform/api/web_shell_service.py`
- `domains/execution/execution_service_application.py`
- `domains/execution/kiwoom_rest_execution_factory.py`
- `scripts/run_linux_trading_scheduler.py`
- `tests/test_kiwoom_rest_execution_factory.py`
- `tests/test_preclose_current_price_rerank_contract.py`
- `tests/test_preclose_intraday_scan.py`
- `tests/test_preclose_outcome_service.py`
- `tests/test_longterm_engine_contract.py`
- `tests/test_linux_trading_scheduler.py`
