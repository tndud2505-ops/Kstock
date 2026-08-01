# Retired Reference Universes

`manual_universe_kr_2000_reference.json` is a restoration-only snapshot of the
retired expanded universe. It must not be imported by runtime, recommendation,
RS, anomaly, long-term, simulation, public export, or active contract tests.

- archived from: `data/manual_universe_kr.json`
- archived on: 2026-07-31
- SHA-256: `2be397085c57d8daf1edf3515b9302c054b18b0b39c6026b64ecc9bf9f9aa964`
- reason: the expanded set caused duplicate calculations outside the shared
  tradable core
- restoration: copy only in a separate review branch, then rerun universe,
  simulation, public-data, and deployment validation before any activation

The active metadata source is `data/tradable_core_reference_kr.json`, whose
codes must exactly match the current scanner snapshot membership.