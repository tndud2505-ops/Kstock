# Memory Pointer

This project already has an established memory layout.

Official durable memory lives in:

- `docs/strategy_memory/`
- `docs/daily_history/`
- `docs/decision_history/`
- `docs/strategy_reviews/`

Do not create a second durable memory source under `.workbench/memory/` unless a
future project explicitly lacks those structures.

Existing `promotion-ledger.json` counters and target-layer metadata are kept as
historical support evidence. Capture no longer increments them or creates
candidates from repetition thresholds. Record useful new lessons in the durable
documents above rather than creating a second memory source here.
