# Premarket Trading Parameter Inventory

Last updated: 2026-08-02 KST

status: `fallback_active_aws_staged_v2_published_next_0820_unproven`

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
`live_applied=true`; a missing, stale, corrupt, or non-promotable profile becomes
one complete checked-in fallback. WebShell now loads that profile, activates it
when stopped, stages it at the cycle boundary when running, and uses its
short-term score weights, score internals, anomaly parameters, minimum score,
minimum RR, and WAIT tolerance. The locally validated fallback artifact is
`fallback_applied`, not an evidence-approved profile. The AWS private scheduler
completed the Sunday 07:00 run with 58,652 short observations, but mature long
observations remained zero. Its `needs_evidence` verdict correctly prevented
promotion, so the checked-in fallback remains active. Parameter application reports
`orders_authorized=false` and does not grant broker authority.

## Current Automatic Authority And Remaining Evidence Gap

The 2026-07-31 operator decision supersedes the earlier manual
`operator_approved_auto_3m` parameter switch. The 08:20 scheduler now prepares
one dated short/long runtime profile automatically. A research profile may be
used only when the all-lane promotion artifact passes; otherwise both lanes use
the checked-in fallback. Parameter application itself never grants broker or
order authority.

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
| Anomaly | Integrated risk | today/5-session/20-session short flow, short-flow/lending mix, conversion ranges | `compute_anomaly_risk_score` |
| Anomaly | Operator/public control | maximum deduction 0-10 only | current short-term candidate ranking, long-term research score, read-only display, and simulation; never direct order/SELL authority |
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
| Short RS | gap/upside 40..85 by 5, similarity=`100-gap`, cap 80/90/100; trend is not sampled because it is a no-op |
| Short pattern | eight weights 5..30 by 5 with sum 100, positive adjustment generated as 0/2/.../14, negative adjustment -25..0, range scale 0.8/1.0/1.2 |
| Short quality | four weights 10..40 by 5 with sum 100, range scale 0.8/1.0/1.2 |
| Short final | RS 30..70, pattern 15..50, quality 10..30 by 5 with sum 100 |
| Short trade | score 50..70, RR 1.3..2.2, WAIT 0..1%, positions 4..12, new BUY/day 1..8, new BUY/cycle 1..4 |
| Anomaly | short windows 30..70 / 20..50 / 10..40 with sum 100, short-flow share 75/80/85/90, range scale 0.8/1.0/1.2, maximum deduction 0..10 |
| Long scoring | three outer weights 10..70 with sum 100, internal multiplier/adjustment scale 0.75/1.0/1.25, range scale 0.8/1.0/1.2 |
| Long portfolio | six score thresholds, position count 6..16, name cap 5..12.5%, sector cap 20..35%, rebalance 5/10/20/40 sessions, hold 10/20/40/60 sessions |
| Shared deployment | market-strength weights 20..60 with sum 100; target-anchor scale 0.85/1.0/1.15 below immutable ceilings; BUY pace baseline 1.0 or defensive 0.75 only; short-share shift -5/0/+5 points; ramp 20/40/60/80 sessions; bounded short/long daily entry-response parameters |
| Shared daily response | short score anchor deviation 1/2 and daily relaxation 0.5/1; new-BUY anchor strength 40/50/60 and maximum multiplier 1/1.125/1.25; long entry anchor deviation 0.5/1 and daily relaxation 0.25/0.5 |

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

This is a bounded coordinate-plus-interaction sample, not every mathematical
combination. The checked-in defaults are always included. Shared deployment is
selected once from the combined short/long objective and then copied exactly to
both lanes. EMA, maximum daily target movement, minimum profile hold, hard
ceilings, loss/stop gates, and no-force-BUY/SELL rules remain fixed safety
guards rather than search axes.

## How A Weight Is Chosen

The search has two separate jobs. Weekly research looks for a robust score and
trade profile; daily preparation controls how much of the account may be
deployed. Daily market strength does not refit RS, pattern, quality, or anomaly
coefficients.

| Stage | What happens | What is deliberately not done |
|---|---|---|
| 1. Fixed research baseline | Next-session open entry, rank then TOP 3, a 40 bps short-term cost proxy, stop or target 1, then at most one-session close are held constant | Position sizing, cash, pending orders, concurrent positions, trailing exits, target 2, and partial exits are not reproduced by the current adapter |
| 2. Candidate generation | Checked-in defaults, one-coordinate mutations, and deterministic multi-parameter interactions are generated within the configured domains | The harness does not enumerate every mathematical combination or claim a global optimum |
| 3. Time split | The final test-sized segment is sealed first; the remaining chronology forms training, validation, and fold-test windows | The sealed final holdout is never used to choose a fold winner or the consensus profile |
| 4. Robust fold selection | Profiles within 2% or 0.25 objective points of the best validation result enter the near-best set; the winner maximizes the weaker of training/validation, then minimizes their gap | The single highest validation return is not automatically selected |
| 5. Cross-fold consensus and sealed holdout | The most frequently selected exact profile is fixed from development folds, then evaluated once against the checked-in baseline on the sealed final holdout | The consensus profile is not retroactively replayed on fold tests that helped select it |
| 6. Atomic promotion | Both score lanes and the shared deployment search must pass walk-forward, account-ledger, bounded optimizer, and independent-holdout gates; one exact allocation/overlay payload is copied to both lanes | Independent short/long allocation winners, partial lane application, or missing shared evidence are rejected and apply the whole checked-in fallback |
| 7. Daily allocation | Current net equity and smoothed 0-100 market strength interpolate exposure, short/long share, and daily/5/20-session BUY limits | The target is not mandatory spend and never forces a BUY or SELL |

The short objective is net return after the configured cost proxy minus
drawdown, inactivity, and target-tracking penalties. The long objective also
uses benchmark excess return and turnover. Fold consensus is a separate
stability gate. The previously unused `instability_penalty` setting was removed
rather than presenting a no-op as an active parameter. This is a robust bounded
research search, not “find the largest historical profit and deploy it.”

### Search, fixed, and daily values

| Class | Values |
|---|---|
| Weekly searched | short RS/pattern/quality internals and outer weights; anomaly internals and maximum deduction; minimum score/RR/WAIT and activity limits; long score internals/outer weights and portfolio thresholds/caps; one shared allocation/ramp/daily-response profile evaluated on the combined short/long objective |
| Fixed during comparison | simplified next-open/stop/target-1/one-session-close outcome contract, TOP 3, cost assumptions, direct-SELL prohibition, broker/order gates |
| Daily recalculated | evidence/profile freshness, account net equity, market strength, EMA/change/hold stability, exposure gap, and daily/5/20-session remaining BUY capacity |
| Fixed safety envelope | allocation ceilings, checked-in maximum daily/5/20-session BUY ratios, EMA/change/hold smoothing, absolute score floors/ceilings, long hold/trim/exit thresholds, hard losses/stops, and no-force-BUY/SELL rules |
| UI-adjustable | integrated anomaly maximum deduction 0-10 only; internal short-flow/lending weights and conversion ranges remain hidden research values |

## Weekly And Daily Cadence

### Weekly validated profile

The expensive research lane runs automatically on Sunday at 07:00 KST and can
also be invoked with `--prepare-weekly-parameter-cache`. It never calls the
trading API or starts an engine. At 08:20 on each trading day the scheduler only
applies a reusable weekly result. A missing, seven-day-old, or evidence-mismatched
cache causes an immediate complete checked-in fallback; it never starts the
multi-minute search in the market-start critical path. A Sunday cache remains
valid on Monday when its evidence fingerprint is unchanged.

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

The weekly search covers short and long score internals, outer weights, anomaly
internals, entry thresholds, position limits, and long portfolio limits. A
separate bounded shared-deployment search evaluates allocation anchors,
market-strength weights, lane split, ramp, and daily entry response using the
combined short/long objective. Its account-ledger and optimizer/independent-
holdout evidence is mandatory; otherwise both lanes fall back. Selection uses
the candidate market-strength weights only when every evaluated row provides
raw market-risk, breadth-weakness, and CTX-weakness components. A precomputed
market-strength fallback remains usable for curve replay but is explicitly
weight-untested and cannot promote the shared deployment profile. Selection uses
training/validation/test development folds after first
removing the final test-sized segment from all development. The exact consensus
profile is then evaluated once on that sealed final holdout.

Optimizer completion is produced by this internal bounded search itself:
bounded/evaluated candidate counts and the selected development objective are
recorded before the final holdout runs, then the sealed selected/baseline
objectives and delta are attached. External optimizer data may assert matching
candidate/profile identity only; it cannot override the internal outcome.

The shared holdout is also unavailable to upstream short/long base-profile
selection. Shared evaluation replays the daily overlay chronologically from a
verified prior state, including EMA smoothing, immediate defensive tightening,
and bounded daily relaxation. Its objective comes only from an exact-window,
candidate-specific combined account ledger. That replay filters verified order
templates by the candidate's session decisions and applies daily, rolling-5,
and rolling-20 BUY caps against each session's actual starting equity carried
from the prior ending ledger state. Excluding a candidate pending BUY also
excludes its later fill/cancel update. The initial overlay must identify the
immediately preceding session and window end and match its source fingerprint;
same-window or tampered state is rejected. Missing window, prior overlay state,
equity, order lifecycle, cap materiality, costs, cash
reservations, or equity-curve evidence rejects promotion; lane trade averages
remain diagnostics and cannot select the deployed shared profile.

The default input builder reads the canonical read-only research journal but
accepts only a complete entry with a valid entry fingerprint and an embedded
complete `account_replay_window` with its own valid fingerprint. Raw snapshots
are never hindsight-composed into replay evidence. Multi-session windows are
formed only from those verified daily windows when universe, policy, ending to
next-start equity/cash, position-state fingerprints, and pending-state
fingerprints are continuous; otherwise composition fails closed. Until future
captures have enough exact windows, shared promotion remains fail-closed.

The short and long research APIs are unpaginated and bind the full dynamic
source universe, candidate membership, payload, freshness, and point-in-time
source to exact fingerprints. A complete calculation that produces zero
candidates remains a valid no-trade session so inactivity is not removed from
the objective; an unproven or stale zero is rejected. Candidate signals become
non-broker `RESEARCH_BUY_INTENT` rows. The evaluator derives hypothetical
quantity and exit policy from the tested profile and sequential account state,
while actual working orders keep their real pending/fill/cancel lifecycle.

The promoted lane payloads are the exact prefinal short/long bases plus the
selected shared profile that the sealed holdout evaluated. Their two lane
fingerprints and the shared-profile fingerprint form one required deployment
fingerprint at the promotion and runtime top levels. A missing or mismatched
required flag/fingerprint, non-positive account objective, zero-or-negative
paired baseline delta, or drawdown below -20% keeps the complete checked-in
fallback. A baseline tie is not an optimization win.

The goal is not the single highest historical return. Candidate choice uses
training and validation only: a near-best validation set is narrowed by the
weaker training/validation objective and their gap. The unseen test segment is
evaluated only after that fold's profile is selected. A missing fold,
insufficient activity, unstable result, or dead/non-material parameter prevents
promotion. The legacy short adapter keeps next-session open entry,
rank-then-TOP-3, stop/target-1 and maximum one-session close fixed. A new
optional account-ledger adapter can replay cash, reservations, accepted and
pending BUYs, concurrent positions, costs, stop, target-1 partial exit,
target-2, trailing exit, and maximum holding time. The canonical historical
evidence adapter does not yet populate that ledger, so the latest promotion
result remains account-evidence incomplete.

### Daily premarket selection

The daily lane does not re-fit every coefficient. When a fully validated
weekly profile is available through the automatic promotion artifact, it can
be supplied as one profile; the current implementation has no promotable weekly
profile and therefore uses the complete checked-in fallback. It:

1. selects an automatically validated weekly profile or the checked-in fallback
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

If runtime-profile input is missing, stale, corrupt, or non-promotable, the
complete checked-in defensive profile is used. A readiness failure zeroes BUY
caps, clears policy and the consumer-current marker, and makes real start fail
closed. The active candidate profile remains stored; operators must read the
consumer marker/preview, not stored profile presence, as live-application truth.

## Continuous Allocation Defaults

| Market strength | Target / ceiling | Short share | Daily hard BUY | Rolling 5 / 20-session BUY |
|---:|---:|---:|---:|---:|
| 0 | 10% / 15% | 30% | 0.5% | 1% / 2% |
| 25 | 15% / 20% | 35% | 1% | 2% / 4% |
| 50 | 35% / 45% | 50% | 2% | 4% / 8% |
| 75 | 55% / 65% | 55% | 3% | 7% / 12% |
| 100 | 70% / 75% | 60% | 4% | 10% / 16% |

Values between rows are linearly interpolated. For 20,000,000 KRW, strength 25
targets 3,000,000 KRW and strength 100 targets 14,000,000 KRW. These are
portfolio destinations, not mandatory spend. The checked-in default ramp is 60
trading sessions. The 20/40/60/80-session values are an active shared weekly
search axis, evaluated with the target curve, BUY pace, lane split, and daily
response on the same combined account ledger.

At the same equity, the curve's uncapped policy limits are 200,000 / 600,000 /
800,000 KRW at strengths 25 / 75 / 100. They are not the executable daily
limits. From zero exposure, the effective 60-session ramp caps are 50,000 /
about 183,333 / about 233,333 KRW, respectively. Holdings and working BUY
reservations are subtracted first;
the executable cap is the minimum of the policy limit, target divided by ramp
sessions, remaining target gap, and ceiling room. The target-gap term closes
the final partial session without
overshoot. Actual BUY may therefore be lower or zero. A strong market raises
the multi-month destination instead of requiring 700,000 KRW of purchases in a
day. With constant equity and market strength, the stateless ramp can reach the
target from cash within 60 trading sessions instead of asymptotically slowing.

Existing holdings above a target or ceiling stop new-BUY capacity. Market
strength, target exposure, and anomaly data never force a SELL.

The production collector requests both short-sale and lending history for every
member of the active dynamic common universe. Failed symbols remain explicitly
missing and production publication requires at least 90% coverage for each
component. A successful production pair is first stored in an immutable
point-in-time archive with publication time, snapshot ID, membership
fingerprint, and public/private content hashes. Before publication, both
payloads must contain the exact same unique six-digit membership and match the
recomputed fingerprint. All archive files are completed in one sibling
temporary directory and promoted with one atomic directory rename.
Provider-supplied historical rows remain marked as unverified point-in-time
history.

## Short-Sale And Lending Contract

- consumer/scoring version: `short-loan-composite-risk-v2`
- new collector/source rows must carry
  `risk_policy_version=short-loan-composite-risk-v2`; v1 is accepted only as a
  legacy-read compatibility value and must not pass the current production gate
- short-flow windows: today 50%, trailing 5 sessions 30%, trailing 20 sessions
  20%
- integrated mix: short flow 85%, lending-balance change 15%
- lending contributes only after integrated short flow confirms pressure
- reported net short balance is excluded until a verified collector exists
- the operator/public UI exposes the integrated risk score and one adjustable
  value only: maximum deduction 0-10; internal weights and conversion ranges
  stay internal research parameters
- no UI control changes the approved runtime profile, broker settings, or order
  authority; the live fallback remains 50/30/20, 85/15, and maximum deduction
  10 until a separate evidence-backed promotion
- public anomaly uses one searchable/sortable full-common-universe table;
  private scoring retains additional history, component coverage, fingerprint,
  and paired-snapshot evidence

The internal weights and conversion ranges remain research candidates because
their optimality is not yet proven. They are not direct exit signals.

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

The latest real 2026-08-01 harness used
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
- promotion status `rejected`, `live_apply_allowed=false`; both lanes therefore
  use the checked-in fallback automatically

Verdict remains `needs_evidence`. The framework is automatic and fail-closed,
but the current evidence does not support a non-default live profile or a claim
of maximum or near-maximum profit.

The weekly input is now generated automatically before the Sunday search. Its
scheduled representation keeps the short-term replay base by fingerprinted
reference instead of embedding 237,214 rows a second time. Long-term
observations require point-in-time membership, features, signal price, full raw
score inputs, an explicit benchmark, and exact +21/+63/+126 benchmark-market
sessions. The current review log contains no eligible rows. Candidate-specific
account-ledger replay is now reachable from future complete premarket/close
journal windows. The 2026-08-01 artifact still predates both that contract and
the sealed final holdout, so it remains rejected; the new automatic promotion
path opens only for a newly generated complete run.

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

## AWS Staged Runtime And Automatic Recovery At 2026-08-02

- Exact commit `1de63fdf` is staged on all four AWS services. OCI revision and
  `/opt/kstock/source-commit` match; the containers are healthy, the private
  engine is `STOPPED`, all three BUY brakes remain engaged, and orders are zero.
- The active common universe is never authorized by a fixed count. Canonical
  reference starts collection; its validated scan, anomaly pair,
  recommendation/simulation inputs, static release, and execution allowlist
  must then have the exact same membership and SHA-256 fingerprint. This run
  observed 946 members, which is evidence only.
- Full short-sale and lending collection defaults to the latest completed KRX
  session, not the calendar date. A successful public/private v2 pair writes an
  atomic `premarket_data_ready` receipt bound to the exact membership,
  snapshot ID, policy versions, and both file hashes. The completed run also
  wrote the immutable PIT archive. Public export completed 946/946 with zero
  failures, the canonical site harness passed, and Cloudflare production
  deployment `55335620-9f02-437d-a389-95829109cf10` serves the exact v2 hash.
- Normal collection, static generation, and Cloudflare upload are separate.
  `deploy_cached` performs no Kiwoom/KRX collection, fixed-IP probe, scanner,
  simulation API, or stock-detail API export. A complete static-tree SHA-256
  receipt must match source data and `dist/data` before upload.
- Staged activation uses a two-state receipt. It keeps the engine stopped and
  every BUY path blocked through validation, starts the real engine only while
  the API BUY pause is still engaged, records `activated`, clears the unfinished
  guard, and releases the API pause last. systemd `OOMPolicy=stop` and
  `ExecStopPost` restore the durable brake if SIGKILL/OOM leaves the guard.
- The earlier OAuth maintenance failures published no partial data. The later
  read-only retry completed the full v2 pair and archive. Sunday precompute ran
  as `needs_evidence`; the next KRX session still must prove automatic 08:20
  fallback/profile application and the staged 08:30/08:38/08:50 activation
  checks with current-session account evidence.
- OAuth, completed-session anomaly receipt, exact dynamic membership, current
  profile, account reconciliation, container identity, or strict audit failure
  retains every BUY brake. A healthy container, checked-out commit, or stored
  candidate profile alone is not evidence of automatic trading or a fill.

## Promotion And Rollback

Promotion requires:

1. at least five valid walk-forward folds and 60% consensus
2. complete raw inputs for every optimized score path
3. long-term 1/3/6-month returns and benchmark series
4. account-ledger replay with cash, marks, quantities, pending BUY reservations,
   short/long exposure, costs, and rolling limits
5. no unexplained dead parameter
6. the exact consensus profile evaluated once on a final holdout sealed before
   all development folds, aligned validators/tests, and verified atomic
   consumption across scoring and execution/risk

Rollback is the checked-in fallback plus current live order gates: outer
weights 50/35/15, minimum score 55, `short-loan-composite-risk-v2` maximum
deduction 10, price-confirmed exits, and new BUY pause during reconciliation.
The manual parameter approval switch is retired. Until the evidence gates pass,
keep the automatically selected checked-in fallback and existing broker/order
gates as the trusted operating baseline.
