# Strategy Skill Library

status: `retired_reference`

This file is retained for historical compatibility only. It is not the current
review workflow or strategy authority. New and repeated review procedures must
be maintained in
`.agents/skills/kiwom-trading-review-agent/SKILL.md` and the reviewer lenses in
`docs/process/operating-system.md`.

The procedures below may help interpret old reviews, but their
`Last confirmed` fields show they were never promoted. Do not add new active
skills here.

## Historical Template

### Skill Template

- Skill name:
- When to use:
- Required evidence files:
- Review steps:
- Success signal:
- Failure signal:
- Last confirmed:

## Historical Procedures

#### Stale Scan Damage Review

- When to use: Use after every trading day where `source_stale`, scan age, or
  stale candidate warnings appear.
- Required evidence files:
  - `cache/latest_scan.json`
  - `cache/autotrade_state.json`
  - `cache/debug/autotrade_decision.jsonl`
  - `cache/debug/autotrade_loop.jsonl`
  - `cache/orders.json`
- Review steps:
  - Check whether scan age exceeded the configured stale threshold.
  - Separate buy blocks from sell blocks.
  - Identify symbols and timestamps affected by stale state.
  - Estimate whether the stale condition reduced returns, increased risk, or
    only created harmless skipped actions.
- Success signal: The review names the exact stale condition and whether it hit
  buys, sells, or both.
- Failure signal: The review mentions stale scan generally without evidence
  files, timestamps, or affected action type.
- Last confirmed: Not yet confirmed by an autonomous run.

#### Semiconductor Leader Weakness Review

- When to use: Use when semiconductor candidates or holdings are present, or
  when Samsung Electronics and SK Hynix weaken before smaller semiconductor
  names.
- Required evidence files:
  - `cache/latest_scan.json`
  - `cache/watchlist.json`
  - `cache/event_cache.json`
  - `cache/debug/autotrade_decision.jsonl`
- Review steps:
  - Check whether Samsung Electronics or SK Hynix broke VWAP or made lower
    highs first.
  - Check whether semiconductor breadth weakened across monitored names.
  - Check whether the held or candidate symbol failed to reclaim its prior high.
  - Check whether market risk appetite also weakened.
- Success signal: The review scores leader, sector, own-symbol, and market
  weakness separately.
- Failure signal: The review treats one weak leader as proof of a full sector
  reversal without breadth or market confirmation.
- Last confirmed: Not yet confirmed by an autonomous run.
