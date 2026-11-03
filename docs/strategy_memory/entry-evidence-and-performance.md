# Entry evidence and performance

Last reviewed: 2026-11-03 KST. This contract owns original-fact retention,
identity links, reproducible outcomes and review interpretation. Exact trading
values belong in the [strategy catalog](strategy-catalog.md#approved-entry-quantity-and-long-term-risk-policy);
runtime clocks belong in [trading operations](trading-operations-strategy.md).
[October30 history](../daily_history/2026-10-30.md) distinguishes approval,
implementation, tests, deployment and normal live-fill confirmation.

## Responsibilities and source files

| Responsibility | Owner |
| --- | --- |
| Score/type/risk meaning | Existing scoring modules, `entry_risk_policy.py`, strategy catalog |
| Immutable original facts and links | `domains/execution/entry_evidence.py` |
| Current holding's contributing BUY facts | `domains/execution/holding_evidence.py` |
| Candidate returns / average-cost fills | `domains/execution/entry_performance.py` |
| Reproducible private report / backup | `scripts/review_entry_evidence.py` |
| Existing evening outcome owner | `scripts/run_linux_trading_scheduler.py::_preclose_outcome_tick` |
| Safe deployment and rollback | [AWS operations](../process/aws-operations-strategy.md#entry-evidence-preservation) |
| Review format and research limits | [Review protocol](../process/autonomous-review-agent-protocol.md) |

This extends the existing research journal and order ledger. It is not an order
authority, another broker journal, a new strategy or an automatic optimizer.

## Private storage and identities

Resolve `KIWOM_STRATEGY_RESEARCH_JOURNAL_ROOT` using the existing configuration.
The default is `cache/strategy_parameter_research_journal/entry_evidence.sqlite3`.
The API and scheduler use the same root. SQLite uses WAL, FULL synchronous
writes, immutable fact/intent rows and append-only events. It is outside bounded
review/debug JSONL cleanup. Use an online SQLite backup; copying the main file
alone can miss committed WAL data.

A candidate is identified by strategy owner, symbol, source trading session and
chart signal where applicable. Repeated observation is one performance sample.
Changed decisions and attempts are linked events, not new independent candidates.
Facts have a canonical content hash `entry_evidence_id`; mutation invalidates it.
Equal observation timestamps preserve the immutable store's append order, not
hash order, so a later decision cannot replace the candidate's first sample.

| Link | Meaning |
| --- | --- |
| `candidate_id` | Original candidate sample |
| `entry_evidence_id` | Immutable source/decision/sizing fact |
| `entry_decision_id` | Decision event |
| `entry_intent_id` | Existing idempotent order intention bound before BUY |
| Broker account/day/order/side/symbol identity | Existing actual order/fill authority |
| Holding episode ID | Owner/symbol from flat through next flat; reentry is new |

Existing private order/state responses carry references. REST reserves the exact
intent/evidence binding before transport. Gateway preserves it in the request,
intent journal and local reservation; cumulative fill sync retains original
metadata. Positions accumulate original BUY evidence references. Actual SELL
and holding-episode events link back to the contributing BUY facts. Accepted
quantity is never substituted for an actual fill.

Rebuild the current holding's references from all actual cumulative BUY/SELL
records in the same account and strategy episode, not just the latest BUY.
An initial BUY and an add first observed together retain both references; a
later rejected order does not replace them. Flat/reentry boundaries and ambiguous
fill chronology must not import an older episode's facts.

Every new/add BUY persists its fact and intent link before a broker call.
Disk/SQLite/configuration failure blocks that BUY with a reason. Other symbols
and existing SELL monitoring continue. A recorded fact with failed/unsubmitted
order is visible as such. Final risk/order ledgers still decide permission.

Long-term v4 hashes the close fact, current policy and wait history without
including the resulting plan ID back in the fact hash. The execution fact links
the sealed close fact and current holdings/quote/budget proof. Old versions are
not renamed v4; the ordinary close path generates a new plan.

## What an original fact contains

Common fields: strategy owner, symbol, new/add kind, type, observation/source
session, calculation/model/policy/profile identifiers, reference price,
entry/stop/targets, pass/fail/unknown checks, final reason, quantity coefficient,
budget/risk/minimum adjustments and identity references.

Legacy retains actual four-factor components and consumed weights, setup
evidence, reward/risk, entry/chase/context/risk checks. Chart retains the actual
pattern event/family, known/signal session, boundaries/support/objectives and gap,
net reward/risk/time checks; placeholder four-factor zeroes are not score samples.
Long-term retains industry/stock state, recovery/liquidity scores, allocation
scenario, runup proof and wait history, then current execution checks.
Every long-term candidate, including rejected/unselected candidates without a
runup guard, carries the original daily fetch's verified adjustment basis,
coverage dates and source close before the first immutable observation. Missing
or inconsistent fetch provenance stays unknown. A later adjusted-price download
cannot repair or overwrite an earlier fact; historical missing outcomes remain
separate from newly measurable cohorts.

Only original fields are restored from historical BUY records. Such facts are
`restored_order_only` with `unknown_historical_policy`; missing scores, weights,
industry/type state or adjustment basis remain unknown. Current state must not
fill historical holes. Later corrections are separately linked facts/events.

## Candidate outcomes

An anchor (`price_basis` with `source_close`) is saved only from a settled
daily bar. Every ka10081 fetch stores `basis_fetched_at`, and
`final_session_close` accepts a source-session close only when that fetch
happened at least ten minutes after the session's close. The verified basis
range alone is not enough, because an intraday capture also covers the same day.
On October 30, short-term facts observed after the close saved intraday closes
(030190: 17,350 vs final 17,320). The evaluator then read the difference as a
price adjustment and dropped 28 of 35 samples.

A short-term or chart fact observed before its source bar settled carries
`price_basis_reason=source_session_bar_not_final` and no anchor. The evening
outcome run appends one `source_close_confirmation` event with the settled
close, at most one session after the source. Only facts carrying that explicit
reason are confirmed. Older facts and facts with a saved anchor are never
repaired. Long-term provenance is unchanged.

Use the stored reference price and completed trading sessions:1/5/10 for all,
plus21/63/126 for long-term. Return is `100 × (future close / reference − 1)`.
The sample is the first immutable observation, not every poll. Mature valid,
pending and missing counts accompany each score-band/type/condition/policy group.

Pending periods and unavailable/suspended/zero-volume/adjustment-inconsistent
bars return null with a reason. Verify the original source close and adjustment
coverage before evaluating later bars. No in-progress daily bar is admitted.
Excess return needs the same period and price basis and an explicitly named
benchmark kind. A universe average is not an index. Without a matching benchmark
the excess-return field is null. The default updater does not manufacture one.

Report count, mean, median, benchmark coverage and missing scope. Overlapping
horizons and repeated symbols are dependent observations. Elapsed4–6weeks alone
does not establish sufficient validation or causal effect.

## Actual trading outcomes

Use positive recorded `filled_qty` and `fill_price`, deduplicated by the
existing exact broker identity (intent fallback where necessary). For repeated
cumulative updates, use the latest fill amount once, including cancelled orders
with actual partial fills. Original intraday partial-fill timing may be missing.
The synchronization timestamp is an observation time, not a fill time. Use proven
broker sessions and execution chronology; ambiguous ordering must remain visible
rather than sorting BUY/SELL by a hash. An actual fill with missing price or
quantity invalidates the affected episode's closed statistics even if the
remaining priced rows appear to return to zero. Preserve independently proven
episodes and report incomplete-record/ordering coverage separately.

BUY changes weighted average cost; SELL realizes quantity × (sale − average
cost). A holding episode ends only at zero. Mixed entry types receive SELL PnL
in proportion to remaining type quantities and are marked **allocation estimate**.
Open/partial episodes are separate from fully closed samples. Missing-BUY SELL,
unknown types and unreconciled holdings do not enter closed win-rate/PF claims.

Unrealized value requires a matching current holding quantity and valid supplied
price; mismatch remains null. Report realized, unrealized and their total without
calling an amount an account return or annualized result. A saved position price
is only as current as that snapshot.

Actual fee/tax fields are used only when available. Otherwise show gross and
the existing common **40bp roundtrip estimate** separately. The estimate is
buy capital ×0.004, including a hypothetical full-roundtrip allowance for open
positions; it is not paid/confirmed cost. Do not reuse the old23bp assumption as
fact. Gross closed win rate/PF is explicitly before costs.

Reconciliation reports each known ledger realized value, calculated value,
difference and missing fields. Missing ledger PnL is not confirmed zero.
Partial coverage or residuals stay unresolved, even when some totals match.

## Reproduction and review

Use the intended checkout's Python environment:

```powershell
python scripts/run_test_suite.py entry-evidence
python scripts/review_entry_evidence.py --as-of YYYY-MM-DD --output C:/DeVelop/KIWOM_Data/strategy-review/YYYY-MM-DD/performance.json
python scripts/review_entry_evidence.py --status
python scripts/review_entry_evidence.py --backup C:/DeVelop/KIWOM_Data/strategy-review/YYYY-MM-DD/evidence-backup.sqlite3
```

A report is read-only by default: outcomes are recomputed in memory and the
store is untouched. `--persist` writes events like the scheduled run. An
`--as-of` later than the latest completed session is clamped to it, so an
intraday run reports today's targets as pending, never missing.

For frozen historical analysis pass explicit `--orders`, `--positions` and a
separate `--database`; `--restore-order-facts` creates original-order-only
facts without editing order/position files. Never overwrite an older analysis
output accidentally. Same frozen inputs produce the same canonical report.

Review order: strategy → entry type → observed score/conditions → actual fills →
outcomes → multiplier recommendation. Include current multiplier, actual capital
share with period and denominator, suggested value/maintain, sample/missing-data
scope, mixed policies and cost assumptions, and a condition for reconsideration
or reverting. Insufficient evidence means maintain. Automatic policy changes,
type exclusion and score-weight optimization from these reports are absent.

The [corrected initial review](../strategy_reviews/2026-10-29-strategy-performance-and-score-alignment-review.md)
is a frozen11:16KST snapshot, not live account state. Tests establish software
contracts; normal post-release fills are required to confirm operational
end-to-end links. Never send a trial live order for this verification.
