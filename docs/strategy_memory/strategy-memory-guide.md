# Strategy Memory Guide

This folder stores accumulated strategy knowledge that should survive beyond a
single daily review.

### Core Files

- `strategy-catalog.md`
- `durable-strategy-memory.md`
- `preset-change-log.md`
- `agent_state.json`
- `review-curriculum.md`
- `strategy-skill-library.md`

### Promotion Rule

Use `strategy-catalog.md` for the current strategy menu and current status.
Use the rest of this folder for durable lessons, review carry-over, and
reusable review procedures.

Only move an insight here when it is durable:

- repeated across multiple days, or
- repeated across multiple symbols in a meaningful way, or
- clearly tied to a strategy or regime pattern with strong evidence

### Agent State

`agent_state.json` is the review agent's compact working memory.

Use it to track:

- what the agent focused on recently
- which hypotheses remain open
- which cleanup candidates are still pending
- which review file was written last
- which preset changes were made recently
- which actions were taken during the latest run
- which review curriculum task is active
- which reusable review skills were used

Do not turn it into a raw event log. The detailed evidence belongs in daily
reviews and memory documents.

### Review Curriculum

`review-curriculum.md` stores the agent's next learning tasks. It should keep
completed, failed, and candidate review tasks small and evidence-based.

### Strategy Skill Library

`strategy-skill-library.md` stores reusable review procedures. A strategy skill
should describe how to inspect evidence, not just what conclusion was reached.
