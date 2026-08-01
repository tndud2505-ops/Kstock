# Strategy Memory Guide

This folder stores accumulated strategy knowledge that should survive beyond a
single daily review.

## Authority Order

Use the smallest authoritative file for the question:

1. `trading-operations-strategy.md`: trading clock, order meaning, live trust
   boundaries, and SELL safety.
2. `premarket-parameter-inventory.md`: parameter hierarchy, checked-in
   defaults, consumer ownership, and promotion state.
3. `strategy-catalog.md`: current strategy menu, implementation status,
   evidence level, and safe next action.
4. `shortterm-autotrade-runtime-guide.md`: short-term implementation reference;
   it must link to, not redefine, the authorities above.

Code and executable configuration win when a document drifts. Correct the
document; do not silently reinterpret runtime behavior from history files.

## Core Files

- `strategy-catalog.md`
- `trading-operations-strategy.md`
- `premarket-parameter-inventory.md`
- `shortterm-autotrade-runtime-guide.md`
- `durable-strategy-memory.md`
- `agent_state.json`
- `review-curriculum.md`

Supporting records:

- `docs/strategy_reviews/review-index.md`: compact evidence router.
- `preset-change-log.md`: inactive template retained for compatibility.
- `strategy-skill-library.md`: retired historical procedure library; current
  reusable workflow lives in
  `.agents/skills/kiwom-trading-review-agent/SKILL.md`.

## Promotion Rule

Use `strategy-catalog.md` for the current strategy menu and current status.
Use the rest of this folder for durable lessons and compact review carry-over.
Current reusable review procedures live in the project skill, not in a second
strategy-memory library.

Only move an insight here when it is durable:

- repeated across multiple days, or
- repeated across multiple symbols in a meaningful way, or
- clearly tied to a strategy or regime pattern with strong evidence

## Agent State

`agent_state.json` is the review agent's compact working memory.

Use it to track:

- what the agent focused on recently
- which hypotheses remain open
- which cleanup candidates are still pending
- which review file was written last
- which review curriculum task is active

Do not turn it into a raw event log. The detailed evidence belongs in daily
reviews and memory documents. Keep only current policy, the latest few completed
items, open hypotheses, and next-session checks. Past-dated checks and long
completed-task ledgers belong in dated reviews.

## Review Curriculum

`review-curriculum.md` stores the agent's next learning tasks. It should keep
one active task, current evidence gaps, and no more than three candidate next
tasks. Completed history belongs in `docs/strategy_reviews/` and its index.

## Retired And Template Files

- Do not delete `strategy-skill-library.md` or `preset-change-log.md` while old
  references may still exist.
- Do not treat either file as current strategy or operating truth.
- New reusable review logic belongs in the project skill; approved preset
  changes belong in current strategy/decision/daily evidence with rollback.
