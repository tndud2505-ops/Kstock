# Isolated chart validation run

This is an offline, one-shot A/B replay, not a second live account engine. It never imports the broker, scheduler or account state. Production Compose must not include this service.

## Deployment prerequisite and completion

The user requested this sequence: finish the other task and confirm its final deployment, then add this independent research container. The other task is `01a12dbe-c46d-7502-bcbd-7399f4e64ca6` (장기·단기 매매와 사이트 검토). Read its actual deployment/recovery receipt and verify target, source/runtime identity and account/pending reconciliation before invoking the launcher. A completed chat or existing receipt filename alone is insufficient. The launcher's `--production-receipt` records that independently verified receipt hash; it does not interpret or certify production state.

Before launch, record production container IDs, image IDs, start/restart/OOM/health state, engine status and existing account/pending receipt. Run on the Linux Docker host with the already installed `kstock.slice`: the launcher requires its approved 3397MiB aggregate maximum, no swap, group OOM kill disabled and at least 768MiB unused in the pool before starting. It also requires at least 1536MiB host MemAvailable and 2GiB disk space. It never creates/resizes the slice. Build/pull resources are outside replay CPU/memory limits; prefer an off-host build and exact image transfer if production is tight. Do not lower existing trading capacity or recreate production for this experiment. If headroom is inadequate, defer this run.

## Evidence and launch

Copy the three non-private files and manifest from `C:/DeVelop/KIWOM_Data/strategy-reviews/2026-10-13-no-symmetric/sealed/` to a dedicated server research directory outside production's cache/tmp. Give UID 65532 read access. Never mount the broader project or parent raw-data directory. The host output must be new, outside the evidence tree and production state; the launcher creates it and assigns UID 65532 on Linux. Run the launcher as a user with Docker access and permission to create/chown the dedicated output directory.

Reviewed manifest SHA256:

`17499d488395bcdea221bf470665bb02579bd3863d3228313e4f932ed4a1e7da`

Use the checked-in launcher with actual dedicated host paths:

```text
python scripts/run_chart_validation_docker.py --input EVIDENCE_DIRECTORY --output NEW_RESULTS_DIRECTORY --manifest-sha256 17499d488395bcdea221bf470665bb02579bd3863d3228313e4f932ed4a1e7da --production-receipt VERIFIED_PRODUCTION_RECEIPT
```

The launcher creates a unique `kstock-chart-...` Compose project and uniquely tagged image, checks effective Docker configuration before starting, then runs all-pattern and excluded-pattern replays sequentially. Both require the same inputs/source identities, research-only authority and exact exclusion policy. The container has no network or ports, read-only rootfs, no credentials or Docker socket, dropped capabilities, no added capabilities, default security profiles, no-new-privileges, PID 32, CPU 0.25, memory/swap 768MiB and a 16MiB temporary filesystem. Only evidence is read-only and the dedicated output bind is writable. Its parent is `kstock.slice`, so research and production together remain inside 3397MiB; the research child's 768MiB ceiling bounds a disposable experiment and does not reserve memory. OOM score 500 gives production APIs/scheduler preference, not an uptime guarantee. Actual process cgroup membership is checked immediately after start and saved in the completion receipt. Independent output directories are not a global concurrency lock: run one research job at a time.

`receipt.json` means both replays completed. The adjacent `.container.json` records image ID, project/container ID, configuration hashes, mounted paths, input seal and prerequisite receipt. No receipt means incomplete, even if a partial result exists. Never retry into a used directory or delete it to hide failure. Use a new output path after addressing the cause.

After completion, compare both `runs` arrays to the saved local simulations (financial tolerance 0.01 won, exact identifiers and quantities). Record production container identities/restarts/OOM/health and engine/account/pending state again. Do not require a live account's balances to remain frozen while normal trading is running; account changes must reconcile to its own normal order records and must not originate from this networkless job. Check disk and memory. Stop on unexplained production changes. Only this evidence permits a claim of observed noninterference during the run.

## Completed run — 2026-10-13

At 12:54:42 KST the research source `b09b69c566eace94a16147be5413238c534c8477` completed on AWS after independently verifying production source `2ee507f9b73529db71d1e411ae967164faa32137` and its successful final handoff. Dedicated root: `/home/ubuntu/kstock-chart-validation-b09b69c56`; project: `kstock-chart-4cceeced2a96`; output: `results/run-1`. Do not relaunch this completed run or reuse its output directory.

Container `bdaa5e5f2421735fc980855921d23dbc943c8f21f4374b824f83e1f94ca9f6f6` exited 0 without OOM. Image ID: `sha256:a85d808b1e930dbd4bb4200f7a50a0eb8e2dbaf46b4679c323796b5750854895`. Actual inspect confirmed network/filesystem/resource isolation; the original parent-budget exception is explained below. Both replays matched local results across 24 portfolio and 4 paired-exit scenarios. This completed one-shot container remains exited; it is not an active trading service.

The original run predates the main-integration hardening: its `CgroupParent` was empty, so its 768MiB allowance was outside Kstock's shared pool. It proves that earlier run's isolation/parity, not the later parent binding or strengthened capability/security-option checks. See today's [integration verification](../../docs/daily_history/2026-10-13.md) for subsequent evidence.

Evidence is saved under `C:/DeVelop/KIWOM_Data/strategy-reviews/2026-10-13-no-symmetric/deployment/`: `container.json`, `docker-receipt.json`, `parity.json`, `before.json`, `after.json`, `order-followup.json`, `package.json`, and JSON-reserialized Docker results. Those collected copies support semantic parity; their bytes do not match the remote receipt's hashes. Production service identities, health, restart/OOM counts and engine progress showed no interruption in the observed 12:52:53–12:55:17 KST window. The live ledger hash changed and the later read shows continuing synchronization of an existing pending order; exact whole-ledger parity was not captured. See the [evidence and limits](../../docs/strategy_reviews/2026-10-13-no-symmetric-validation.md). Follow-up automation `kstock` is paused after success.

## Verified main integration — 2026-10-13 13:32 KST

The main-integrated launcher was additionally verified on AWS at 13:32:46 KST from merge `f069c102a`. Project `kstock-chart-b5b002eef45b` completed exit 0 inside the actual `/kstock.slice/docker-af524e8e3eb1aad9d6effda7538fae71c5223c32e14d8afc04f2d53a7122d40b.scope` process path. The shared 3397MiB budget, isolation and 24/4 replay parity passed; raw result bytes now verify against the remote receipt. Production identities/health/restarts/OOM remained unchanged and engine cycles progressed. Evidence is in `C:/DeVelop/KIWOM_Data/strategy-reviews/2026-10-13-no-symmetric/deployment-main-f069c102a/`; see [the timestamped record](../../docs/daily_history/2026-10-13.md). This completed research container is also exited. Do not relaunch either completed run.

## Rollback

Stop/remove **only** the research container/project ID in its receipt. Do not run `down` against the production Compose project, change BUY fences, change the engine schedule, or remove its data. Keep research receipts and output for audit. The experimental image can be retained for reproduction. Completion is not a reason to activate live trading.

## Separate real-account review

Existing production services share cache/tmp, broker configuration, state and callback routes. A new live account requires a distinct project root, exact account-ID validation (no prefix/single-account fallback), credential/session, state/orders/intent journals, arm/lock files, callback queue, API, scheduler, risk/cash ownership and independent reconciliation/rollback. These live connections are not implemented or authorized by this research lane.
