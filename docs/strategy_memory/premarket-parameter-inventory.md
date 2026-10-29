# Premarket Trading Parameter Inventory

## Entry policy versus ranking weights

The October 29 [approved quantity/risk policy](strategy-catalog.md#approved-entry-quantity-and-long-term-risk-policy)
is separate from the four candidate-score weights, account allocation and
long-term score/profile weights. This task preserves those weight values and
the public settings UI. A source release uses the existing
`--retain-candidate-weights` path: a fresh tool-free model review is required by
the existing harness, but the adopted numeric weights remain the verified prior
selection. `--reuse-installed-profile` is not a substitute.

Persist actual consumed weights, calculation/model version, source session and
profile fingerprints in the [entry fact](entry-evidence-and-performance.md)
before BUY. Performance reports only recommend a future multiplier; they never
apply weights or exclude a type automatically.

Last updated: 2026-10-30 KST

status: `shared_four_factor_v2; fresh_ai_selection_required_per_source_release`

## Approved candidate-score override

The candidate outer weights are now `lead_lag / chart_type / trend_structure /
quality`, initially45/10/30/15. Each GPT deployment proposal uses five-point steps,
sums100, and stays within30–55 /5–25 /20–45 /10–25. The score model is
`candidate-four-factor-v2`; legacy score records remain read-only history.
Quality uses ATR/volume only. Trend uses confirmed highs/lows and level reactions;
chart uses pattern structure/direction/progress from120 completed bars. Both are
neutral at50 and unavailable factors cannot enter BUY ranking. Short/loan remains
a separate deduction capped at0 live.

Source deployments require a successful current-context local GPT decision and
seal; a repeated numeric choice is valid, but input/AI failure stops the new
release instead of automatically rebinding the prior choice. Weekly37-grid selection is disabled,
and08:20 checks source/model/data/profile identity rather than rerunning a search.
Public default export reads this seal but cannot materialize or replace the private
runtime profile. Browser settings are local-only. Account allocation and every
non-score order/risk parameter below remain unchanged; historical research results
do not authorize this new score schema. Details and failure/rollback behavior:
`shortterm-autotrade-runtime-guide.md`, current approved four-factor section.

## Operating Meaning

This file is authoritative for parameter hierarchy, checked-in defaults,
consumer ownership, and promotion state. The executable config, loader, and
tests must agree before a value is treated as valid; an invalid config does not
win merely because it exists. Trading clocks and live-order meaning remain in
`docs/strategy_memory/trading-operations-strategy.md`.

The broad parameter contract no longer treats defensive/neutral/good as three
fixed spending tables. It derives a continuous market-strength value from 0 to
100, combines it with account net equity, and interpolates target exposure,
ceiling, short/long split, and gradual BUY limits. When readiness passes,
WebShell applies this allocation through ExecutionService to RiskService even
when the dated profile status is `fallback_applied`. The fixed KRW regime table
is used only when runtime allocation is inactive; it is not the active profile's
automatic rollback.

The checked-in profile is a research default, not a proven optimum:

- source: `config/premarket_parameter_policy.json`
- builder: `domains/risk/premarket_parameter_policy.py`
- research harness: `scripts/run_trading_parameter_harness.py`
- public artifact: `public-web/public/data/parameter-defaults.json`
- persisted daily snapshot: `premarket_parameter_policy`

The config and builder emit `mode=automatic`, `shadow_only=false`, and
`live_applied=true`; a missing, stale, corrupt, or invalid profile becomes one
complete checked-in fallback. WebShell loads the selected profile, activates it
when stopped, stages it at the cycle boundary when running, and uses its
short-term score weights, score internals, anomaly parameters, minimum score,
minimum RR, and WAIT tolerance. Under the active recent-window rule, only the
short-term RS/pattern/quality outer weights are compared on the latest 63
completed sessions. A candidate may replace the exact checked-in 45/40/15
profile only when its objective is strictly greater on the same sessions and
the checked-in fallback fingerprint matches. Long-term, allocation, risk, and
order settings retain their checked-in defaults. Parameter application reports
`orders_authorized=false` and does not grant broker authority. A sealed result
may be negative in absolute terms: promotion depends only on strict objective
improvement over the exact baseline on the same 63 sessions. Ties, worse
results, incomplete ledgers, and identity drift use the complete fallback. The
2026-08-08 40/45/15 cache belongs to the former 50/35/15 config fingerprint and
is invalid after the 2026-08-10 fallback amendment.

## Current Automatic Authority And Remaining Evidence Gap

The 2026-08-03 operator decision supersedes the earlier manual
`operator_approved_auto_3m` switch and walk-forward/holdout promotion rule. The
Sunday harness evaluates the short-term outer-weight grid on the latest 63
completed sessions. No later validation window, test window, fold consensus,
or long-term-evidence gate is used. Live selection is nevertheless conditional:
the exact checked-in 45/40/15 profile must be included and fingerprinted, and a
candidate objective must be strictly greater on the same sessions. The 08:20
scheduler packages the winning candidate only after that comparison; otherwise
it packages the checked-in fallback with the checked-in long-term/shared
defaults. Parameter application itself never grants broker or order authority.

Candidate ranking and candidate-level entry thresholds consume the profile.
WebShell calls `ExecutionService.apply_runtime_parameters`, which forwards the
same short-term/allocation values to RiskService without authorizing or
submitting orders. When readiness fails, BUY caps become zero, the premarket
policy and in-memory consumer-current marker are cleared, and real start/restart
retries then fails closed. The active candidate profile remains stored, so this
is not whole-snapshot rollback and must not be presented as a live-applied
profile. The read-only preview now reports `shadow_only=false` and derives
`live_applied` from that consumer-current marker.

`validate_runtime_profile` verifies the session, config identity, fingerprints,
all configured short/long search-domain values, and cross-field ordering and
count constraints. A recomputed fingerprint cannot make an out-of-range profile
valid. Consumers still clamp their own safety limits as a second boundary.

## Parameter Hierarchy

| Horizon | Parent score or control | Child parameters | Main consumer |
|---|---|---|---|
| Short | RS | gap/upside weight, similarity weight, score maximum; legacy `trend_score` is an explicit no-op | `compute_rs_follow_score` |
| Short | Pattern | 8 component weights, slope/gap/pullback/rebound/ATR/volume ranges, pattern adjustments | `score_pattern` |
| Short | Quality | ATR/20-day gap/60-day gap/volume weights, valid ranges, ideals, distance spans, score bounds | `compute_quality_score` |
| Short | Final recommendation | RS/pattern/quality outer weights, integrated anomaly deduction | recommendation and research evaluator |
| Short | Entry/activity | minimum total score, minimum RR, WAIT-to-NOW tolerance, maximum positions, daily/cycle new-BUY counts | short-term research evaluator |
| Anomaly | Integrated risk | current/exact 5-day/exact 20-day quantity-ratio flow, current value ratio, prior-40-day value spike, short-evidence/lending mix, conversion ranges | `compute_anomaly_risk_score` |
| Anomaly | Public research control | browser-local period, short-evidence, short/loan, range-scale, and maximum-deduction candidates | public scanner, read-only anomaly display, and simulation only; never runtime-profile, direct order, or SELL authority |
| Long | Industry turnaround | fallback weights, return ranges/multipliers, acceleration/slowdown, breadth/MA/RS adjustments | `compute_industry_turnaround_score` |
| Long | Stock recovery | return ranges/multipliers, MA120/cycle bonuses, overheat penalty, fallback weights | `compute_stock_recovery_score` |
| Long | Liquidity/stability | volume and ATR thresholds/bonuses/penalties, trading-value confirmation | `compute_liquidity_risk_score` |
| Long | Final score | checked-in defaults: industry 60, stock recovery 25, liquidity/stability 15; integrated anomaly deduction | `compute_longterm_score` |
| Long | Portfolio | watch/core/add/hold/trim/exit scores, position/name/sector caps, rebalance and minimum holding sessions | long-term evaluator and rebalance plan |
| Shared | Market strength | checked-in defaults: market risk 40, breadth weakness 30, context weakness 30 | `derive_market_strength` |
| Shared | Allocation | bounded target-curve anchors, market-strength weights, short/long split, BUY pace, and 20/40/60/80-session ramp | combined weekly evaluator, premarket policy, and deployment plan |
| Shared | Daily response | short score relaxation, new-BUY response, and long entry/add relaxation within fixed safety bounds | combined weekly evaluator and daily premarket overlay |

Every group above has a setting-to-consumer row in
`domains/strategy_parameters/effectiveness_audit.py`. Mutation tests cover the
production score functions. Runtime evidence audits separately report values
that cannot be exercised because the stored replay lacks their raw inputs.

### Active weekly search map

| Parent | Values actually sampled by the current harness |
|---|---|
| Short final | RS, pattern, and quality each use 10..80 by 10 with sum 100; this is the complete 36-combination positive 10-point simplex |
| Retained defaults | short score internals, trade thresholds/activity caps, anomaly, long-term, shared allocation/ramp, daily response, broker, order, and risk settings are not search axes in the active rule |

The long internal scale groups mutate these named checked-in inputs together:
industry 3/6/12-month return floors, ceilings, multipliers, overheat cap,
acceleration/slowdown thresholds and adjustments, breadth/MA/RS centers and
multipliers; stock-recovery 3/6/12-month ranges, multipliers, MA120/cycle
bonuses, overheat penalty and RS/gap fallback weights; liquidity/stability
volume and ATR thresholds, bonuses/penalties, and trading-value confirmation.
The exact defaults and search domains in
`config/premarket_parameter_policy.json` are the machine-readable source of
truth; this table names every searched family without becoming a duplicate
configuration file.

This is a bounded 37-profile outer-weight set: all 36 positive 10-point grid
combinations plus the exact checked-in fallback baseline. Quality is no longer
capped at 30 and can reach 80, as can RS and pattern. It is not a finer-than-
10-point search or a global optimum. The checked-in default is always included. The
prior broader coordinate/walk-forward implementation remains dormant as a
rollback/research path. EMA, maximum daily target movement, minimum profile hold, hard
ceilings, loss/stop gates, and no-force-BUY/SELL rules remain fixed safety
guards rather than search axes.

## How A Weight Is Chosen

The search and daily allocation remain separate. The weekly harness chooses
only RS/pattern/quality outer weights from the latest 63 completed sessions;
daily preparation controls how much of the account may be deployed. Daily
market strength does not refit score weights or anomaly coefficients.

| Stage | What happens | What is deliberately not done |
|---|---|---|
| 1. Fixed research baseline | Next-session open entry, rank then TOP 3, a 40 bps short-term cost proxy, stop or target 1, then at most one-session close are held constant | Position sizing, cash, pending orders, concurrent positions, trailing exits, target 2, and partial exits are not reproduced by the current adapter |
| 2. Candidate generation | The checked-in equal fallback plus all 36 configured grid combinations are evaluated, for 37 exact profiles total | Score internals, thresholds, allocation, long-term, risk, and order settings are not optimized |
| 3. Recent window | Exactly the latest 63 completed trading sessions are used | No following validation or test period is reserved |
| 4. Selection | The highest short objective is the winner. Its absolute value and return may both be negative; the candidate is eligible when its objective is strictly greater than the exact checked-in baseline on the same sealed evidence | Ties, worse objectives, incomplete results, or missing/substituted fallback identity apply the complete fallback |
| 5. Runtime packaging | The winner's exact weights are packaged with checked-in long-term/shared defaults | A weight mismatch or profile-fingerprint mismatch is rejected before deployment verification succeeds |
| 7. Daily allocation | Current net equity and smoothed 0-100 market strength interpolate exposure, short/long share, and daily/5/20-session BUY limits | The target is not mandatory spend and never forces a BUY or SELL |

The short objective is net return after the configured cost proxy minus
drawdown, inactivity, and target-tracking penalties. The long objective also
uses benchmark excess return and turnover in the dormant broader research path.
There is no active fold-consensus gate. The selected recent-window result is
historical fit, not proof of future profit.

### Search, fixed, and daily values

| Class | Values |
|---|---|
| Weekly searched | only the 37 configured short RS/pattern/quality outer-weight profiles; every other parameter family remains checked in |
| Fixed during comparison | simplified next-open/stop/target-1/one-session-close outcome contract, TOP 3, cost assumptions, direct-SELL prohibition, broker/order gates |
| Daily recalculated | evidence/profile freshness, account net equity, market strength, EMA/change/hold stability, exposure gap, and daily/5/20-session remaining BUY capacity |
| Fixed safety envelope | allocation ceilings, checked-in maximum daily/5/20-session BUY ratios, EMA/change/hold smoothing, absolute score floors/ceilings, long hold/trim/exit thresholds, hard losses/stops, and no-force-BUY/SELL rules |
| UI-adjustable | public browser-local anomaly candidates: current/5-day/20-day mix, quantity flow/value ratio/value spike mix, short-evidence/loan mix, range scale, and maximum deduction 0-10; the deployed effective profile supplies reset values but the controls are research-only and do not mutate it |

## Weekly And Daily Cadence

### Weekly recent-window profile

The bounded weight search runs automatically on Sunday at 07:00 KST and can
also be invoked with `--prepare-weekly-parameter-cache`. It never calls the
trading API or starts an engine. At 08:20 on each trading day the scheduler only
applies a reusable weekly result. A missing, seven-day-old, or evidence-mismatched
cache causes an immediate complete checked-in fallback; it never starts the
search in the market-start critical path. A Sunday cache remains
valid on Monday when its evidence fingerprint is unchanged. The automatic
Sunday tick checks for that reusable cache before rebuilding the harness input
or starting the optimizer, so a completed manual/recent run is not duplicated.
Only an explicit forced preparation bypasses this reuse check.

At 08:10 KST the private scheduler first writes the immutable premarket account
research anchor. Only a complete candidate set, account/position/pending state,
policy, prior overlay provenance, and exact fingerprints can create its success
marker. The 08:20 apply step never substitutes for this evidence. At 18:10 KST,
after the independent 18:05 long-term PIT/close cycle, the scheduler joins that
unchanged premarket anchor to session outcomes and writes a close replay window.
Either capture may retry within its configured window after a rejected
diagnostic, but an incomplete file never becomes a canonical success marker.

If the Sunday 07:00 result is unavailable, only the first KRX trading session
of that week may launch one isolated catch-up at 05:40. The child process has a
07:20 hard deadline and no broker, order, or engine authority; timeout or
failure preserves the checked-in fallback and cannot delay 08:10/08:20. The
semantic evidence identity excludes `generated_at`, and new Tuesday-Friday
journal rows are inputs for the next weekly cycle rather than a reason to rerun
the optimizer every day.

The active weekly search covers only the 37 configured short-term
RS/pattern/quality outer-weight profiles. It evaluates them on exactly the
latest 63 completed sessions and records the selected and exact checked-in
45/40/15 objectives. The candidate must be strictly better for live promotion;
a tie, lower/invalid comparison, missing exact baseline profile, or baseline
fingerprint mismatch applies the complete fallback. There is no following
validation/test window or fold-consensus requirement.
Long-term parameters, shared allocation, daily overlay, anomaly, thresholds,
and activity/risk/order limits retain their checked-in defaults. The older
walk-forward, sealed-holdout, and combined-ledger evaluator remains available
as a dormant research/rollback path but is not an active deployment gate.

The selector keeps the legacy next-session open, TOP-3, cost, stop/target-1,
and maximum one-session close model fixed. It records inactivity rather than
manufacturing a minimum trade count. A selected profile is still rejected if
the 63-session evidence is incomplete or if its identity, fingerprint, or
consumer-applied weights do not match.

### Daily premarket selection

The daily lane does not re-fit coefficients. When a current recent-window
selection artifact is available, its exact outer weights are supplied as one
profile; otherwise the complete checked-in fallback is used. It:

1. selects the current recent-63-session weight profile or the checked-in fallback
2. checks market-data, account-equity, position-snapshot, and profile freshness
3. derives continuous market strength
4. applies a five-session EMA, 2.5 percentage-point daily target change cap,
   and a three-session minimum hold for the displayed regime label (not the
   weekly score profile)
5. tightens score and BUY-count gates immediately when raw market strength
   deteriorates, but relaxes them only through stabilized daily steps
6. subtracts current holdings and working BUY reservations from the
   equity-proportional target before calculating gradual new-BUY capacity
7. writes the full parameter set atomically and invalidates recommendation
   cache identity when the daily policy or overlay fingerprint changes

If runtime-profile input is missing, stale, corrupt, or invalid, the
complete checked-in defensive profile is used. A readiness failure zeroes BUY
caps, clears policy and the consumer-current marker, and makes real start fail
closed. The active candidate profile remains stored; operators must read the
consumer marker/preview, not stored profile presence, as live-application truth.

## Continuous Allocation Defaults

| Market strength | Target / ceiling | Short share | Daily hard BUY | Rolling 5 / 20-session BUY |
|---:|---:|---:|---:|---:|
| 0 | 10% / 15% | 30% | 0.5% | 1% / 2% |
| 25 | 15% / 20% | 35% | 1% | 2% / 4% |
| 50 | 35% / 45% | 50% | 2% | 5% / 17.5% |
| 75 | 60% / 65% | 55% | 3% | 7.5% / 30% |
| 100 | 80% / 80% | 60% | 4% | 10% / 40% |

Values between rows are linearly interpolated. For 20,000,000 KRW, strength 25
targets 3,000,000 KRW and strength 100 targets 16,000,000 KRW. These are
portfolio destinations, not mandatory spend. The checked-in default ramp is 40
trading sessions. The 20/40/60/80-session values are an active shared weekly
search axis, evaluated with the target curve, BUY pace, lane split, and daily
response on the same combined account ledger.

At the same equity, the curve's uncapped policy limits are 200,000 / 600,000 /
800,000 KRW at strengths 25 / 75 / 100. The target/ramp amount is a soft pace,
not another hard turnover cap. Holdings and working BUY reservations reduce
target/ceiling room; daily and rolling budgets, actual cash and risk still cap
execution. The 40-session default ramp does not
guarantee reaching a destination. SELL can reopen exposure room, and verified
prior-session SELL capital can recycle rolling budget; same-day gross BUY
amount/count is not refunded. The replay snapshot now also keeps soft pace
separate from hard capacity.

### Operator holdings goal (2026-09-07)

`evaluation.holdings_goal` binds the user's assumed KRW 50 million account to
an advisory KRW 30–40 million filled-stock valuation at session 40 (a rough
two-month proxy, not a calendar deadline). The account evidence reports that
checkpoint after SELLs, separately from cash, reservations, total equity and
the adaptive market target. Shortfall is a warning, never a promotion objective,
forced BUY/SELL or a reason to loosen broker cash, risk or quality gates.

Run the existing harness's offline capacity scenarios:

```powershell
.\.venv\Scripts\python.exe scripts/run_trading_parameter_harness.py --holdings-goal-scenarios --output C:/DeVelop/KIWOM_Data/strategy-reviews/2026-09-07-holdings-goal-scenarios.json
```

These synthetic scenarios cover strong/weak markets, absent BUY intents during
data outages, a protective SELL, and pending/cash reservation. They are not a
historical return backtest or runtime readiness proof. The ledger now supports
the exact live minimum-position top-up eligibility through the shared pure
helper: it repairs a position below the effective minimum (normally100/200/300k),
not general pyramiding. It preserves average-cost merging, original stops,
targets, opened date, partial state and the current mark. Terminal partial fills
below minimum become cleanup-only rather than a new top-up opportunity.

The50m scenarios explicitly set `policy.planning_capital_krw=50000000`, use
cost holdings plus working reservations for exposure and retain actual cash
as an independent ceiling. The remaining-capital stop defaults to500k. Historical
equity-based replay remains available when planning capital is omitted.
Rolling caps are independent of the remaining exposure gap. Money usage follows
filled notional plus working reservation: cancellation releases unfilled money,
price improvement uses actual fill cost, and gross SELL proceeds recycle from
the next session. Cancellation does not erase the accepted-order event/count.
Pending updates accept cumulative `filled_quantity` and cumulative-average
`fill_price`; identical partial/terminal updates do not double debit cash.

The remaining evidence limitations are daily-bar ordering, simplified count
stabilization, lane budgets and broker/account/quote readiness. Initial partially
filled pending snapshots are not synthesized from incomplete input. Live curve,
rolling caps and general-add authority are unchanged. The12-position,1m/order
flat-price scenario still ends at12m because neither live nor replay permits
general additions to already adequately funded positions. This is a capacity
limit under those assumptions, not a simulator failure or proof about every
combined short/long portfolio. Reaching30–40m needs a separately specified
capacity/position-sizing policy, not a top-up parity fix or forced BUY.

September 8 supersedes that old capacity limit: the approved default now has
24 short-term and 16 long-term slots, 60-80% favorable-market exposure and a
40-session soft pace. Funded lane slots scale with target and feasible daily
ticket size; short-term exposure excludes long-term holdings. At strength100,
the shared 20-session gross BUY cap is 40% instead of 16%, while daily and
per-order hard limits are unchanged. The watch set is 48 and prioritizes all
held/pending symbols. The goal remains non-mandatory, but the live capacity
policy now supports it. Sufficient real cash, qualified signals and protective
SELL behavior still determine the actual result.

Existing holdings above a target or ceiling stop new-BUY capacity. Market
strength, target exposure, and anomaly data never force a SELL.

Every actual Git source handoff now runs one combined short-term and long-term
account-ledger check before deployment. The structural stress uses the approved
24 short-term and 16 long-term position caps in one cash account and records
each scenario checkpoint's holdings, the 30–40m goal range, shortfall, lane
values, and reasons a scenario could not buy. A goal miss or unavailable older historical goal field
is no longer a deployment warning or dependency. It remains a scenario result,
never a request to lower a score/risk condition or manufacture an order. Only a
broken replay contract, lane identity, account arithmetic, or
evidence receipt blocks the handoff. The check is offline and has no broker or
order authority. The immutable receipt retains the same values and per-session
BUY blocker counts for all 40 replay sessions, not only the last checkpoint.

The production collector requests both short-sale and lending history for every
member of the active dynamic common universe. Failed symbols remain explicitly
missing; non-zero collected coverage is reported in the receipt rather than
used as a default percentage gate. A special release may request an explicit
floor. A successful production pair is first stored in an immutable
point-in-time archive with publication time, snapshot ID, membership
fingerprint, and public/private content hashes. Before publication, both
payloads must contain the exact same unique six-digit membership and match the
recomputed fingerprint. All archive files are completed in one sibling
temporary directory and promoted with one atomic directory rename.
Provider-supplied historical rows remain marked as unverified point-in-time
history.

## Short-Sale And Lending Contract

- current calculation/scoring versions: `kiwoom-rest-anomaly-v3` and
  `short-value-loan-composite-risk-v3`
- v1/v2 artifacts remain readable for backward compatibility and retain their
  legacy short-ratio/lending meaning; readers do not synthesize v3 trade-value
  evidence for them
- `ka10014` supplies short-sale trade quantity, trade value, trade ratio, and
  average price; `ka10015` supplies same-day total trade value as the denominator
  for the current short-value ratio
- the 5-day and 20-day ratio inputs are averages of exactly 5 and 20 observed
  trading days; partial windows remain unavailable
- the value-spike input is current short trade value divided by the average of
  the prior 40 observed days, excluding today; it is a KSTOCK internal metric,
  not an official KRX 40-day ratio
- short evidence uses quantity-ratio flow 70%, current short-value ratio 15%,
  and prior-40-day value spike 15%; the final mix is short evidence 85% and
  five-day lending-balance change 15%
- lending contributes only after observed short evidence confirms pressure;
  missing evidence keeps its fixed denominator share and is never reallocated
- the public research/simulation deduction is `risk score / 100 * max_penalty`
  with `max_penalty` bounded to 0..10
- reported net short balance and KRX short-sale-overheat designation are
  uncollected and excluded; executed short flow and lending balance are not
  remaining net short positions
- public research UI exposes browser-local candidates for the period,
  short-evidence, short/loan, conversion-range, and maximum-deduction settings;
  the effective deployed profile supplies reset values
- no browser control changes the approved runtime profile, broker settings, or
  order authority; `needs_evidence` keeps the checked-in research fallback at
  50/30/20, 70/15/15, 85/15, range-scale 1.0, and maximum deduction 10
- live candidate consumers additionally enforce `mode=shadow` and
  `live_max_penalty=0`; a non-zero live cap requires a separate reviewed change
  and rolls back directly to `shadow` plus zero
- public anomaly uses one searchable/sortable full-common-universe table;
  private scoring retains additional history, component coverage, fingerprint,
  and paired-snapshot evidence

The browser-adjustable weights and conversion range remain research candidates
because their optimality is not yet proven. They are not direct exit signals,
and browser changes are not runtime-profile promotion evidence.

## Long-Term SELL Boundary

Industry/sector caps, rank loss, short pressure, lending pressure, or removal
from a target allocation cannot independently liquidate an existing holding.
An out-of-target holding becomes `HOLD_NO_ADD`.

Only explicit `trim_hold` or `exit` state plus a concrete
`price_trim_confirmed` or `price_exit_confirmed` trigger and the minimum holding
period can create a long-term SELL. The current production board does not yet
produce those price-trigger fields, so this lane intentionally remains
`HOLD_NO_ADD` rather than claiming that long-term stop/target/trailing exits are
operational. An end-to-end price-trigger producer test is required before that
SELL path can be enabled.

## Current Evidence

The 2026-08-08 server-safe manual run used exact SHA-256 copies of the AWS
`trading_parameter_harness_input.json` and Friday
`public_shortterm_simulation_base.json`, evaluated off-host with deployed source
commit `6a6c2c95` and no network or broker/order API access:

- 63 complete sessions from 2026-05-07 through 2026-08-06
- all 36 short outer-weight profiles evaluated
- exact fallback 50/35/15 objective -184.666810, cumulative return -87.2211%,
  maximum drawdown -87.9219%
- selected 40/45/15 objective -164.943859, cumulative return -76.4560%,
  maximum drawdown -79.7577%
- objective improvement 19.722951, so the candidate is eligible under the
  operator-approved strict relative comparison
- both profiles lost heavily; this is not profitability evidence
- AWS current-code validation accepts the report as a reusable weekly cache and
  validates a hypothetical Monday `recent_window_best_applied` profile, while
  the actual active runtime remains 50/35/15 behind all BUY brakes

The first AWS-isolated attempt used a 900 MiB hard memory cap and only its
disposable container was OOM-killed. It changed no report, active profile,
engine, order, or brake state. The prior report and promotion artifact are
backed up at
`/home/ubuntu/Kstock/cache/manual_weight_learning_backups/20260808T0145KST`.
A temporary pre-created Sunday marker was removed after independent review:
marker-first return would bypass fingerprint validation if evidence changed.
The deployed scheduler instead validates the recent cache at the Sunday tick
and writes the normal success marker only after `status=reused` is confirmed.

The 2026-08-03 local recent-window harness used
`cache/public_shortterm_simulation_base.json` and completed successfully:

- 63 sessions from 2026-04-24 through 2026-07-28
- 36 short outer-weight profiles evaluated
- selected RS 55 / pattern 15 / quality 30
- 130 modeled trades and 11 no-trade sessions
- objective -128.312359, cumulative return -52.9218%, maximum drawdown -66.6604%
- research winner 55/15/30; the historical artifact did not satisfy the later
  strict checked-in-fallback comparison contract, so current AWS runtime uses
  `fallback_applied` at 50/35/15
- no AWS deployment and no live order occurred

This result proves the research selection mechanism, not profitability or live
promotion. Even the best configured weight profile lost heavily in this replay.
The strict relative comparison gate can accept a less-negative candidate when
both profiles lose, so it must not be described as an absolute safety or profit
gate. The following 2026-08-01 result is retained as historical evidence from
the superseded walk-forward rule.

The 2026-08-01 harness used
`cache/public_shortterm_simulation_base.json` and the final config fingerprint
`9242ebf14a6cdc94f2627c85f9b4ba1bd4d4cec61bdcff3436296dd4a0554fa9`:

- 429 short and 396 long candidate profiles, including deterministic
  interaction samples; this is bounded sampling, not a global optimum proof
- 237,214 short observations across the complete available replay base; the
  active membership happened to contain 946 symbols for this run, but the
  count is derived dynamically and is not a target
- seven short folds, six with enough fold-test evidence, consensus 0.166667
- the previously reported exact-consensus average -19.72955%, latest
  -51.4336%, and worst drawdown -51.4336% came from the superseded
  consensus-on-fold-test calculation; they are rejection history, not sealed
  final-holdout OOS evidence
- zero long-term observations and therefore zero long-term folds; 72 long-term
  parameter paths were untested
- raw coverage: RS 0, pattern 121,310, quality 231,314, point-in-time anomaly
  0, WAIT distance 0; 13 short parameter paths were dead
- bounded price outcomes existed for 228,458 observations; the account replay
  engine and immutable daily-window producer are now implemented, but the
  legacy canonical run did not supply its required cash, pending-order,
  concurrent-position, fill, and equity-curve evidence
- promotion status under the old rule was `rejected`,
  `live_apply_allowed=false`; both lanes therefore used the checked-in fallback

That old verdict was `needs_evidence`. It no longer gates the active
recent-63-session weight selection, but it remains relevant risk evidence and
does not support a claim of maximum or near-maximum profit.

The weekly input is generated automatically before the Sunday search. Its
scheduled representation keeps the short-term replay base by fingerprinted
reference instead of embedding the observations a second time. Long-term and
combined account-ledger observations remain useful for research, but their
absence no longer blocks the active short outer-weight selection.

The production long-term writer now captures this point-in-time contract for
new reviews and recalculates its membership, feature, price, and source identity
before marking the snapshot verified. At 18:05 the scheduler refreshes and
captures every dynamically eligible candidate independently from engine/order
activation. The snapshot also requires actual held state, holding sessions,
price-exit/trim confirmation, rebalance due state, and sessions since rebalance;
missing context or zero candidates cannot create the success marker. It stores
every raw scoring input, signal close/date, and selected benchmark. This enables
future evidence to mature without making existing legacy reviews eligible
retroactively.

## AWS Staged Runtime And Automatic Recovery At 2026-08-08

- Exact commit `6a6c2c95` is staged on all five AWS services. OCI revision and
  `/opt/kstock/source-commit` match; the containers are healthy, the private
  engine is `STOPPED`, API/stage-owned/durable BUY brakes remain engaged, three
  positions and zero open orders are reconciled, and the effective profile is
  the checked-in 50/35/15 fallback. The reusable 40/45/15 cache is research
  input for the next 08:20 profile build; it is not yet the active consumer
  profile.
- The active common universe is never authorized by a fixed count. Canonical
  reference starts collection; its validated scan, anomaly pair,
  recommendation/simulation inputs, static release, and execution allowlist
  must then have the exact same membership and SHA-256 fingerprint. This run
  observed 946 members, which is evidence only.
- In the historical 2026-08-08 run, full short-sale and lending collection used
  the latest completed KRX session, not the calendar date. Its successful
  public/private v2 pair wrote an atomic `premarket_data_ready` receipt bound to
  the exact membership,
  snapshot ID, policy versions, and both file hashes. The completed run also
  wrote the immutable PIT archive. Public export completed 946/946 with zero
  failures, the canonical site harness passed, and Cloudflare production
  deployment `55335620-9f02-437d-a389-95829109cf10` serves the exact v2 hash.
- Normal collection, static generation, and Cloudflare upload are separate.
  `deploy_cached` performs no Kiwoom/KRX collection, fixed-IP probe, scanner,
  simulation API, or stock-detail API export. A complete static-tree SHA-256
  receipt must match source data and `dist/data` before upload.
- Staged activation uses a two-state receipt. It keeps the engine stopped and
  every BUY path blocked through initial validation, starts the real engine only
  while API and stage-owned pauses fence new BUYs, then reruns the strict live
  audit after startup. Exact container/source identity is rechecked, the
  stage-owned scheduler pause is released next, and the API BUY pause is the
  final authority released. systemd `OOMPolicy=stop` and `ExecStopPost` restore
  the durable brake if SIGKILL/OOM leaves the guard.
- The earlier OAuth maintenance failures published no partial data. The later
  read-only retry completed that historical v2 pair and archive. The next KRX
  session still must prove automatic 08:20 selected/fallback profile application
  and the staged 08:30/08:38/08:50 activation checks with current-session account
  evidence.
- OAuth, completed-session anomaly receipt, exact dynamic membership, current
  profile, account reconciliation, container identity, or strict audit failure
  retains every BUY brake. A healthy container, checked-out commit, or stored
  candidate profile alone is not evidence of automatic trading or a fill.

## Selection, Deployment Parity, And Rollback

Selection and application require:

1. exactly the latest 63 completed short-term replay sessions
2. all 37 configured RS/pattern/quality outer-weight profiles evaluated under
   the same fixed replay contract
3. exact presence and checked-in fingerprint identity of the 45/40/15 fallback
4. candidate objective strictly greater than that fallback objective on the
   same sessions; tie, lower, missing, or invalid comparison applies fallback
5. no later validation, test, holdout, or fold-consensus gate
6. checked-in long-term, shared allocation, daily overlay, anomaly, threshold,
   activity, risk, and order settings retained
7. a valid selected profile and artifact fingerprint
8. exact RS/pattern/quality equality between the selected harness result, dated
   runtime profile, 08:20 consumer response, and deployment verification

Rollback is the checked-in fallback plus current live order gates: outer
weights 45/40/15, RS 70/30, quality 25/25/30/20, minimum score 55,
`short-value-loan-composite-risk-v3` public-research maximum deduction 10, live
maximum deduction zero in `shadow` mode, price-confirmed exits, and new BUY
pause during reconciliation.
The manual parameter approval switch is retired. Missing, stale, incomplete,
or mismatched selection evidence uses that fallback and existing broker/order
gates as the trusted operating baseline.
