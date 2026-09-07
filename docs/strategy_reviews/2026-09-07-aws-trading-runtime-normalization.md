# 2026-09-07 AWS Trading Runtime Normalization

## Verdict

The AWS short-term engine is active again and existing-position monitoring is
using live Kiwoom REST quotes. The final private audit passed with
`ready=yes` and `live-orders=yes`; its verdict is `DEGRADED`, not failed,
because the public collection/research lane is still unhealthy. New BUY is
therefore intentionally sell-only behind the scheduler-owned
`public_trading_data_not_ready` pause. No operator or deployment brake remains.

## Confirmed runtime evidence

- AWS host: `ubuntu@13.125.31.116`, repository `/home/ubuntu/Kstock`.
- Canonical runtime source: `47e316f20c047b533b805b0205288abcd3b4d3b6`.
- AWS deployment commit: `9008af81e1dd70ebcfd302cb2e639754921e909a`.
- The deployment bridge preserves the prior tracked
  `public-web/public/data` tree and changes only the intended source/tests.
- `activate-staged --require-live-orders` completed successfully. The private
  audit then reported short-term active, long-term `RUNNING`, nine positions,
  zero pending orders, and one order for the KST session.
- The live context watch set reached `LIVE` with 32/32 quotes, including all
  nine positions and both market proxies. The last cycle was fresh, non-stalled,
  and had no price errors.
- The missed 14:40 preclose work completed through the engine's bounded
  catch-up path: 103/103 live prices, 100% coverage, zero quote errors, exact
  membership fingerprint, and `orders_allowed=false`.

## Today's order evidence

The order store still contains exactly one 2026-09-07 order and no BUY:

- `SELL 104700 한국철강`, quantity 10, broker order `0151850`.
- Submitted at 09:09:16 KST and terminally reconciled `FILLED` at 9,490 KRW.
- Remaining quantity is zero; recorded realized PnL is -3,100 KRW.

No test order, cancel, broker mutation for verification, or manufactured order
was used during recovery.

## Applied quantity and capital settings

The increased hard ceilings are present in the AWS runtime:

- maximum order/BUY quantity: 10,000 shares;
- maximum order/BUY notional: 1,000,000 KRW;
- gateway maximum new BUYs per cycle: 4;
- strategy planning capital: 50,000,000 KRW (`seed_50m`);
- fast deployment overlay requested and applied (`seed_15m_fast`).

Those are ceilings, not activity targets. In the observed defensive regime the
effective cycle cap was one BUY and the daily BUY cap was 866,538.2146 KRW.
Nine current holdings also exceeded the defensive target of six, the actionable
candidate count was zero, and the public-data BUY pause was active. Therefore
the correct current result is no new BUY despite the larger configured limits.

## Root causes and durable fixes

1. A public simulation-only partitioned feature tape had two daily-cache
   calendar outliers. That failure incorrectly contaminated trading readiness.
   The feature-tape stage is now classified as public-site-only for trading,
   while exact daily, scan, anomaly, long-term, and membership gates remain.
2. Scheduled `startup`, `morning`, and `post_close` events may reuse a strict
   last-known-good public simulation tape only when exit code 42, no order
   authority, bounded mismatch, coherent counts, exact identity, and age at
   most seven days all match. Manual runs remain fail-closed.
3. A cycle could snapshot BUY pause state before the broker boundary. The final
   broker account-context path now reloads persisted state immediately before
   BUY submission. SELL remains available for protective monitoring.
4. The live execution adapter delegated quotes to a second market-data client,
   which attempted another OAuth token issuance and returned HTTP 400 HTML.
   Live quote reads now reuse the already verified execution token; the daily
   history delegate remains read-only. This restored 32/32 live quotes.
5. Staged activation treated a scheduler-owned data pause as failed scheduler
   observation. It now accepts only the exact safe combination: real active
   non-stalled engine, durable brake released, owner
   `linux_autotrade_scheduler`, and reason
   `public_trading_data_not_ready`. Any other pause still fails closed.

## Remaining bounded warning

An order-disabled, no-deploy public collection retry at 14:38 failed during
`rest_daily_core` because the separate collector process also received HTTP 400
HTML while issuing a Kiwoom REST token. This does not stop live position/SELL
monitoring, but it correctly retains the scheduler-owned new-BUY pause. The
pause may auto-release only after an ordinary qualifying current-session public
checkpoint; it was not manually released here. The partitioned research warning
and long-term review-log cleanup warning are also still open and do not grant or
remove order authority.

## Verification

- 280 runtime/scheduler/pipeline/AWS/order tests passed, 7 skipped.
- 48 REST execution-adapter tests passed.
- 52 REST execution-factory tests passed.
- 142 AWS deploy/source-handoff/execution-adapter tests passed, 6 skipped.
- Python compile, shell syntax, JSON validation, and `git diff --check` passed.

Rollback remains the existing staged deployment backup/fast-forward contract.
No Cloudflare deployment, manual BUY-pause release, reset-credit use, or live
order verification was performed.
