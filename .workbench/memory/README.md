# Memory Pointer

This project already has an established memory layout.

Official durable memory lives in:

- `docs/strategy_memory/`
- `docs/daily_history/`
- `docs/decision_history/`
- `docs/strategy_reviews/`

Do not create a second durable memory source under `.workbench/memory/` unless a
future project explicitly lacks those structures.

One exception is lightweight workbench support state such as:

- `promotion-ledger.json`: repeated feedback counters and target-layer metadata
  used only to decide when a candidate draft should be auto-created
  - `blocked-pattern` defaults to a 3-strike skill-candidate promotion flow
  - `forbidden-pattern` defaults to a 3-strike ban-harness-candidate
    promotion flow
