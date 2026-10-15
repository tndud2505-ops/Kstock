# Synthetic strategy engine deployment

This is an isolated, one-shot **paper integration rehearsal**, not an operating
live strategy. Two separate decision containers publish synthetic candidate
envelopes; one paper account executor runs both through the existing
`ExecutionService`, shared risk gates, and atomic owner/cash ledger. It has no
broker transport, credentials, network, scheduler, or real-market input.

Both strategies retain a KRW50m planning basis. The account ceiling remains
KRW50m; actual available cash, existing shared daily/rolling buy budgets and risk
limits still bind. They are not two independent pools of money. Existing holdings
belong to legacy; another strategy cannot buy or sell that symbol. The SQLite
transaction atomically commits the event identity, owner, cash, and immediate
paper fill. The JSON position/order stores are recoverable projections. The reused
journal's `SUBMITTED` is an admission state; `paper_fills` records the actual fake
fill. It must never be interpreted as a real broker receipt.

The chart adapter uses the shared risk window's first four minutes (currently
09:15–09:18 KST), not the research backtest's next open. Trend pullbacks validate
entry reward/risk against the first obstacle but persist no fixed profit target;
the common engine follows confirmed structure for their stop. Existing chart
positions reject legacy minimum-notional top-ups, preserving one event's context
until flat. The 20-completed-exchange-session exit uses the
common scoped engine's quote/window, pending, sellability and stop guards; the
paper adapter no longer bypasses those guards with its own time-exit loop.
The proof does not establish a
profitable strategy or model real pending orders, partial broker fills, fees,
slippage, market impact, or broker reconciliation.

## Run and evidence

The existing manual **Linux Docker smoke** workflow builds the image and runs
`scripts/run_strategy_paper_docker.py`. Its `strategy-paper-evidence` artifact
contains the source commit/image ID, complete pre/post inspect, container logs,
worker outputs and final report. Private account state stays inside the isolated
execution output and is not exported by CI. Local Linux
Docker usage with an already built, revision-labelled image:

```sh
python3 scripts/run_strategy_paper_docker.py --image IMAGE_ID --source-commit COMMIT --output /tmp/NEW-PAPER-RUN
```

The runner refuses an existing output root, freezes the image ID, creates a unique
Compose project and inspects isolation before starting any container. Each worker
can write only its own output; the executor reads those outputs and writes only
its private account directory. All containers use non-root, read-only rootfs,
no network, dropped capabilities, 512MiB/0.5CPU limits and no injected secrets.
Completed containers remain exited for inspection. This Compose file never
recreates the operating stack. Recovery is to stop/remove only the exact private
project from `receipt.json`; retain its evidence until review is complete.

The synthetic fixture adds a KRW100k per-order test cap so both engines can
exercise their buy/exit paths within the unchanged shared daily budget. This
fixture cap is not an operating strategy allocation. Legacy worker input is a
representative frozen candidate, chart worker input is a frozen non-symmetric
signal; these workers do not run the complete production selection pipeline.

The production factory composes the existing registry and planning-capital
setting into the general adapter. The prepared source now enables both strategies;
production handoff is left to the operator and has not been executed. Exact dated
positive KRX/day-order evidence can restore the current cycle's fill session,
but never an exact first-fill timestamp. The API source
now composes chart entries into its existing BUY cycle after sealed input,
known group mapping, live quote and structural entry checks. The first four
minutes of the shared risk window give chart entries first consideration; legacy
keeps its ordering/keys, and both consume the same cash and cycle limits, including
pending orders. Chart rank is not substituted for legacy quality. A bounded
interleaved quote list avoids starving either strategy without another collector.
This is tested source, not an operating-server deployment. The operating cycle also
has optional scoped legacy/chart SELL monitors sharing the existing engine's
stores, runtime settings and lifecycle writer. When composed, the existing API
also owns the existing Node decision worker using its read-only market mount.
It reuses the live child, replaces an exited child and closes it at API shutdown;
broker secrets and Node preload hooks are not inherited. No additional service,
timer or mount is required. This source wiring is not a production receipt.
Broker pending
order/cancel reconciliation, unknown-submit recovery, real quote ingestion and
operational activation have not been established by this rehearsal.

The existing source-level suites also exercise optional general-adapter wiring
with fake transport: atomic admission, NOT_SENT recovery, scoped sell/cancel
identities and account-checked holding-owner reconstruction from the existing
journal. Run `tests/test_strategy_paper_engine.py`,
`tests/test_strategy_instance_ledger.py` and
`tests/test_kiwoom_rest_execution_factory.py` through the existing pytest harness.
These tests are part of the existing safety lane and do not replace a real
deployment receipt or establish actual production chart worker generation.
The common engine now owns structural-stop evaluation as well as the 20-session
exit. The paper adapter only supplies frames and confirmed synthetic fills;
it no longer overrides stop evaluation or repairs same-day stops afterward.
Missing/stale/broken frame input retains the stored stop. Actual broker-fill
session reconstruction is covered separately by exact-account/current-cycle
tests in test_live_holdings_sync; this synthetic rehearsal is not broker proof.
