## Strategy Reviews

This folder stores generated daily post-market review documents.

### Naming

- Daily review: `YYYY-MM-DD-postmarket-review.md`
- Template: `TEMPLATE.md`

### Intent

Each file should capture one trading day's:

- Market regime
- Sector leadership and weakness
- Trade outcomes
- Setup quality
- Execution blockers
- Next-day action items

These files are raw daily evidence. Durable lessons should be promoted into
`docs/strategy_memory/strategy_memory.md`.

### Writing Rules

- Follow `TEMPLATE.md` when creating a new daily review.
- Prefer updating the same day's file instead of creating duplicates.
- Keep evidence concrete: file paths, repeated patterns, blocked actions, and
  strategy-level conclusions.
- End each review with watch items for the next session.

### Relationship To Agent State

The latest review path should be mirrored in
`docs/strategy_memory/agent_state.json` so the agent can resume context across
days.
