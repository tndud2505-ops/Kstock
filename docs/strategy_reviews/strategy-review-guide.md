# Strategy Review Guide

This folder stores generated daily post-market review documents.

### Naming

- Daily review: `YYYY-MM-DD-postmarket-review.md`
- Template: `postmarket-review-template.md`

### Intent

Each file should capture one trading day's:

- Market regime
- Sector leadership and weakness
- Trade outcomes
- Setup quality
- Execution blockers
- Next-day action items

These files are raw daily evidence. Durable lessons should be promoted into
`docs/strategy_memory/durable-strategy-memory.md`.

Do not rewrite their day-by-day content into wiki summaries. Link to the
relevant review instead.

### Writing Rules

- Follow `postmarket-review-template.md` when creating a new daily review.
- Prefer updating the same day's file instead of creating duplicates.
- Keep evidence concrete: file paths, repeated patterns, blocked actions, and
  strategy-level conclusions.
- End each review with watch items for the next session.
- Update `review-index.md` after each review so the next agent can see the
  latest real-trade result, engine start status, core cause, confirmed bug,
  unverified hypothesis, next-live gate, and evidence paths without rereading
  every historical note.

### Relationship To Agent State

The latest review path should be mirrored in
`docs/strategy_memory/agent_state.json` so the agent can resume context across
days.
