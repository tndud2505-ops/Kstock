# 2026-09-07 AWS Trading Runtime Normalization

## September 8 continuation

The observations below are historical. See
[September 8 daily history](../daily_history/2026-09-08.md) for the short-term
budget incident, guarded runtime repair and outstanding daily-model evidence.
The current approved daily ceilings are weak/neutral/strong 0/3/5 with the
existing stabilizer. Strategy-lane KRW budgets remain independent hard limits.

## Evening follow-up: existing public auto-deploy recovered; trading readiness is not proven

Latest read-only recheck: the existing scheduled retry passed sealed browser
smoke and completed Cloudflare upload at 21:58:06 KST. Deployment
`https://4c8aa2e2.kiwom-public-web.pages.dev` serves a September 7 20:08:58 scan
with 1,983 rows. The directly fetched row still has no `rs_scoring_version`
and contains legacy gap/correlation: this is the existing AWS source, not the
local daily lead/lag migration. A further scheduled pipeline began at 21:58:38;
its current report is running, not evidence of another completed release.
The earlier Worker timeout below recovered without our deploying a fix.

At 21:21 KST, strict known-host SSH verified `/home/ubuntu/Kstock` at
`31f013066f7cf2832733481dcb49c361f9b1629c`. All five containers were healthy and
`kstock-public-pipeline.service` was enabled/active. The private scheduler's
heartbeat was fresh and live/start confirmation flags were enabled.

The full passive audit initially timed out on private API state/health; a direct
control-state recheck returned in 3.3 seconds. The subsequent private audit still
failed `autotrade_not_startable`, `passive_live_readiness_not_confirmed`, and
`live_sync_stale`. Short-term was real STOPPED, long-term RUNNING, nine positions,
zero pending and one current-session submitted intent. This is not fresh fill
confirmation. Short-term STOPPED is the documented after-hours schedule, but
the profile/consumer issue below remains unresolved until ordinary preparation.
Audit logs: `/tmp/real_kstock_harness.audit.log` and
`/tmp/kstock-leadlag-private-audit.log`. No test orders, restart or gate removal.

Automatic public deployment is enabled and active, but the 21:07 attempt failed
at 21:31 on `timed out waiting for initial simulation Worker response; last=None`.
The existing scheduler resumed export. Provider-insufficient daily calendars for
082640 and 096610 caused reuse of the August 31 public-only tape; no date was
fabricated. At that earlier check the public site snapshot was September 4. The local
daily lead/lag migration fixes descriptor compatibility and other propagation
gaps, but it has not been deployed and is not proof this AWS smoke now passes.

GitHub inspection confirmed `KSTOCK_AWS_AUTO_HANDOFF=0` and no repository
secrets. Latest workflow `34099725273` reports success, which must not be
mistaken for AWS activation. The source-handoff wrapper's read-only preflight
passes for existing canonical `c9668bea3`; the local migration is uncommitted
and is not that tested target. AWS scheduled collection/trading and GitHub
source push handoff remain different automation lanes.

## Earlier activation and remaining profile issue

The no-deploy morning collector completed successfully at 17:47:59 KST;
daily, anomaly, scan, long-term research, static export/build and sealed dist
verification all returned zero. No Cloudflare upload was performed.
Activation of `cc8b39687ba0c4ed8073c6129b193df3a13bcde8` subsequently passed
`ready=yes`, `live-orders=yes` through the existing private harness; log:
`/tmp/kstock-deploy.activate-staged.private.20260907T085936Z.log`.
The approved daily-cap source `f472781bdfade859283853f83d94c92f707ff9e5`
was successfully staged and activated through AWS bridge
`31f013066f7cf2832733481dcb49c361f9b1629c`; target activation log:
`/tmp/kstock-deploy.activate-staged.private.20260907T090501Z.log`.
The deployed config contains neutral=3 and strong=5 (weak remains zero).
Final runtime consumer verification remains pending; do not yet call the new
cap effectively applied or all trading fully recovered.

The independent private audit at about 18:07 returned FAILED:
`autotrade_not_startable`, `passive_live_readiness_not_confirmed`. Nine positions,
zero pending orders and one session order were observed; source and execution
commit match, no deployment/scheduler/durable BUY brake remains. The engine is
STOPPED under `aws_deploy_harness/staged_activation_atomic_release`, which is
the intended after-hours activation behavior, not evidence of an intraday crash.
However, the saved expected profile fingerprint `7949271e...` differs from the
current fallback fingerprint `58768f3e...`; `profile_fingerprint_mismatch` clears
the effective policy/consumer application and keeps new BUY fail-closed.
After-hours activation checks only next-premarket scheduling, not current profile
consumer equality. The fresh scheduler reports next preparation at
2026-09-08 08:20 KST. The user subsequently requested deletion of the Codex
recovery heartbeat, and automation `aws` was deleted. No automatic Codex
follow-up remains; AWS scheduler operation was not changed. Scheduled preparation
and startup are still unverified; do not forge the session, edit fingerprints,
force after-hours execution or repeat this already completed source deployment.

The initial owned restage refused an empty durable brake whose renewed stage
token lacked exact source-handoff evidence. No marker was edited or removed
manually. Successful ordinary `activate-staged` recovery of the current version
retired the owned brakes, allowing a normal source handoff. The bridge preserves
the prior tracked public-data tree and matches the approved canonical source
everywhere else; independent Git identity review passed.

## Earlier activation verdict (historical)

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

Follow-up capacity audit: the fast seed overlay still provides defensive,
neutral, and good position targets of 6/9/12 and cycle caps of 1/2/3. The
separate daily market overlay then retained the historical 0/1/2 new-BUY count policy;
the August 24 capacity restoration and August 26 capital increase explicitly
left daily risk limits unchanged. At the follow-up read, raw market strength
33.825 was weaker than smoothed 68.1379, so the effective daily count was zero.
The fallback profile's base day-count of one is not today's effective limit.
Risk preflight enforces that zero even when the fast cycle ceiling is one.
The execution counter counts eligible BUY order records, not unique symbols,
so operator wording should describe daily BUY counts rather than promise a
number of distinct new symbols.
That counter is short-term-only. Long-term next-session execution uses its
separate plan and lane allocation within the shared daily/rolling KRW budget;
it does not use the short-term daily count gate. The long-term default of ten
selected positions is a planning bound, not a global cap to add to twelve.
Existing-position monitoring still iterates all holdings, including holdings
above the regime target; that target is not a forced-liquidation instruction.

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

## Collector authentication follow-up

- Canonical fix: `33d08621a`; AWS source bridge:
  `cc8b39687ba0c4ed8073c6129b193df3a13bcde8`.
- On the same AWS collector and credentials, the urllib OAuth transport
  returned HTTP 400 HTML while requests authenticated successfully. The
  read-only default now uses requests with redirects disabled and sanitized
  network exceptions. All 25 market-data client tests passed.
- The five-service stage completed with exact source identity, healthy
  containers, and zero deployment orders. Activation subsequently retained
  BUY brakes because the anomaly receipt's `expected_as_of_date` was stale.
  Its existing recovery path started guarded position monitoring (nine
  positions, zero pending orders).
- A no-deploy morning collection is running against the scheduler-owned
  `tmp/linux_pipeline_morning.last.json`, using loopback public API
  `http://127.0.0.1:8100`. Both daily partitions completed all 1,983 symbols
  with zero failures and provider-confirmed 20260907 data (1,978 refreshed,
  three reused, two existing public-chart fallbacks). The anomaly stage is
  running; its first progress was short_sale 100/1983 with seven failures,
  which is not yet a terminal coverage verdict. Final collection and
  activation are pending; this is not a completed BUY recovery receipt.
- Thread heartbeat `aws` continues this bounded recovery every five minutes:
  observe the existing collector, resolve actual failures, retry the existing
  staged activation after valid data, verify runtime and brake ownership,
  and disable itself on completion. It must not start duplicate collection,
  synthesize readiness or use test orders. The later explicit daily-cap approval
  below supersedes the earlier prohibition on changing that particular limit.

## Approved daily BUY ceiling and SELL/fault verification

The operator approved a daily maximum of five short-term BUY orders. Checked-in
`daily_overlay.daily_buy_limits` now targets weak/neutral/strong 0/3/5, separately
from concurrent positions. The existing +1 per day stabilizer and no same-session
relaxation remain: a fresh strong session can apply four, then five on the next
qualifying session. Target and effective counts remain distinct in receipts.
Working/top-up BUY orders consume the count; SELL does not refund it. Existing
cash, risk, position, pending-order and readiness gates remain authoritative.
Runtime and replay use the same helper and fingerprint the operator limits.

Verification: 188 policy/replay/risk/runtime-profile tests passed; 14 selected
fault/SELL tests plus 18 subtests passed. They cover stale-data BUY-only fencing,
missing-quote SELL skip, timeout/pending duplicate prevention, cancel-before-
reprice, public-only failure isolation and pause ownership. ATR-null uses the
existing percentage trailing fallback. Today's actual evidence is one filled
10-share stop-loss SELL of 104700, no BUY, and nine protected positions.

The cached holdings valuation was KRW 5,066,128 and orderable cash KRW 13,570,361.
KRW 50 million planning capital is not confirmed deposited capital. The operator
subsequently clarified that the two-month KRW 30–40 million goal is stock holdings
under an assumed KRW 50 million account, not guaranteed total-equity growth.
The existing account harness now reports this advisory session-40 goal after
SELLs. Synthetic evidence is in
`C:/DeVelop/KIWOM_Data/strategy-reviews/2026-09-07-holdings-goal-scenarios.json`.
Five scenarios ran; strong/outage/protective-SELL end at KRW 12 million under
the twelve-position/KRW1m-order assumptions. The subsequent parity fix confirmed
that live top-up also repairs only positions below the effective minimum; it
does not generally scale existing holdings. Replay now shares that eligibility,
preserves protective plans/marks, uses explicit50m planning capital/cost exposure,
releases cancelled unfilled money, handles cumulative partial fills and recycles
SELL proceeds next session. 147 focused tests passed. Weak stays in cash; pending
is not counted as holdings. General scaling and a broader capacity policy were
not introduced. Daily-bar/lane/readiness limitations remain. Allocation curve,
rolling caps and SELL rules remain unchanged. Rollback: restore operator daily limits
through the existing exact-source staged transaction. The historical
neutral=1/strong=2 values are not the current normal rollback target: retain
neutral=3/strong=5 and the existing stabilizer. A rollback of the budget-reader
repair must retain the BUY pause until strategy-lane accounting is correct.
- Additional existing REST execution factory/adapter tests: 47 passed.

## Earlier normalization verification

- 280 runtime/scheduler/pipeline/AWS/order tests passed, 7 skipped.
- 48 REST execution-adapter tests passed.
- 52 REST execution-factory tests passed.
- 142 AWS deploy/source-handoff/execution-adapter tests passed, 6 skipped.
- Python compile, shell syntax, JSON validation, and `git diff --check` passed.

Rollback remains the existing staged deployment backup/fast-forward contract.
No Cloudflare deployment, manual BUY-pause release, reset-credit use, or live
order verification was performed.
