# Linux REST general execution runbook

This runbook describes the Linux path that runs the existing KIWOM multi-symbol
engine through the REST execution adapter. It is separate from the public
Cloudflare Pages site and is disabled by default.

## Runtime boundary

- `public-api`: research-only, no account/order/autotrade access.
- `trading-api`: private, no published host port, owns account reads and order
  submission when explicitly enabled.
- The private execution container receives read-only `.git` metadata so its
  commit/worktree gate can verify the exact deployment before live submit.
- The worktree gate excludes only `docs/` and `.workbench/`, which are not part
  of the execution image; code, config, Docker, and policy paths remain gated.
- The production Pages source gate applies the same exclusions plus the
  checkout-only `.gitignore`, `.obsidian/`, and `KIWOMWEB/`; only
  `public-web/public/data/` may be dirty for generated snapshots.
- `morning-pipeline` and `scripts/run_linux_autotrade_scheduler.py`: collect,
  compute, validate, and deploy public JSON/UI at the morning and 16:20 clocks.
  Embedded private trading events are disabled in Compose.
- `trading-scheduler` and `scripts/run_linux_trading_scheduler.py`: own the
  independent private trading clocks. They start/recover the short-term engine
  only after the fresh pipeline and live confirmation gates pass.
- `KIWOM_LINUX_AUTOTRADE_RUN_ON_START=1` is a legacy startup-pipeline alias; it
  does not bypass the scheduled engine start time or the live execution gates.

The execution transport sends `Accept: application/json` and the stable
`KSTOCK-KiwoomREST/1.0` user agent. On the Ubuntu 4 cutover host, Python's
default `urllib` identity was rejected by the Kiwoom token endpoint as HTTP
400 `text/html`, while the same credentials and IP returned HTTP 200 JSON with
the stable identity. Keep these headers on token, read, and order requests;
they do not add retries or relax any order gate. Sanitized protocol errors may
record only status, content type, and byte length, never the response body or
credentials.

## Configuration

Create the non-broker runtime files with
`bash scripts/prepare_linux_server.sh`. Install or migrate the Kiwoom REST
credential env into the external owner-only store:

```bash
python3 scripts/manage_kiwoom_credentials.py install \
  --source-env /secure/input/kiwoom.rest.env \
  --project-root "$PWD"

# When Kiwoom provides the App Key and App Secret as separate downloads, keep
# the existing env as the non-secret/runtime template and replace only the two
# credential values without putting either value on the command line.
python3 scripts/manage_kiwoom_credentials.py install \
  --source-env /secure/input/kiwoom.rest.env \
  --app-key-file /secure/input/00000000_appkey.txt \
  --app-secret-file /secure/input/00000000_secretkey.txt \
  --project-root "$PWD"

python3 scripts/manage_kiwoom_credentials.py verify \
  --runtime-env-file "$HOME/.config/kstock/runtime.env" \
  --project-root "$PWD"
```

The first command writes
`$HOME/.config/kstock/secrets/kiwoom.rest.env`, a timestamped owner-only
backup, and a non-secret `runtime.env` containing the absolute Compose path.
It prints fingerprints and paths only. The source file can be removed from the
checkout after external verification and a successful service restart.

For the general path, set:

```text
KIWOM_EXECUTION_PROVIDER=kiwoom_rest_live_general
KIWOOM_REST_TRADING_MODE=general
KIWOOM_REST_TRADING_LIVE_ORDERS=0
KIWOOM_REST_TRADING_ACCOUNT_NO=<intended account>
KIWOOM_REST_TRADING_HOST_ID=kstock-trading-api
KIWOOM_REST_TRADING_ALLOW_ALL_SYMBOLS=0
KIWOOM_REST_TRADING_COMMIT_HASH=<exact deployed commit>
```

Before private activation, `run_aws_deploy_harness.sh` validates the current
three-month policy and freezes `public_scan_common_equity_v1` into the private
`kiwoom.rest.execution.allowlist.env` artifact. The exact codes, count,
fingerprint, policy ID, and source commit must all match. Generated public
snapshots cannot change live entry authority after startup, and
`KIWOOM_REST_TRADING_ALLOW_ALL_SYMBOLS=1` remains forbidden. The quantity,
notional, and per-cycle buy caps must match the risk approval for the account.
The approved general-mode quantity headroom is `10000` shares and the
independent BUY notional ceiling remains `1000000` KRW. This removes the
accidental 10-share bottleneck without increasing the account-value ceiling.
Rollback is `KIWOOM_REST_TRADING_MAX_ORDER_QTY=10`, applied only after live
orders are disabled and the private runtime is recreated through the harness.

General-mode domestic BUY supports only a positive whole-won limit price
(`hoga=00`). A market BUY (`hoga=03`, price `0`) is rejected before any broker
network call because its notional cannot be proven against the 1,000,000 KRW
pre-submit ceiling. The one-share pilot BUY and risk-reducing SELL contracts are
unchanged.

## Static-only Pages release while Linux is stopped

The AWS/Linux factory does not need to be running to publish an already
validated snapshot. From the Windows checkout, copy and fill
`public_pages.deploy.env`, then run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\deploy_static_pages.ps1 -EnvFile .\public_pages.deploy.env
```

This creates `public-web/dist` from the existing public JSON and deploys only
the static bundle. It never refreshes Kiwoom data and never starts `trading-api`
or `morning-pipeline`. Freshness and completeness gates remain active.

On the AWS/Linux factory, use the explicit cache-only event:

```bash
./scripts/run_real_kstock_harness.sh deploy_cached --deploy
```

`deploy_cached` uses only `compose.public-release.yaml`; that Compose file has
no `public-api`, REST secret/env interpolation, shared network mode, or market-
data dependency. It does not verify or load Kiwoom credentials, probe the fixed
outbound IP, start `public-api`, run the scanner, recompute simulations, or call
the stock-detail API exporter. It performs source static-data quality, `npm`
build, `dist` quality, the production source guard, and the Cloudflare upload.
The status receipt records zero external market-data calls and the exact
anomaly snapshot/membership fingerprint used by the release. The complete
static-data tree must also match `cache/public_static_release_receipt.json`
before and after the build. The entire `dist` tree is hashed after validation
and rechecked immediately before the pinned `wrangler@4.111.0` upload; any
source, data, HTML, JavaScript, or asset drift blocks Cloudflare upload. A
missing `dist` is rebuilt from sealed source data and never falls back to
collection.

## Deploy owner

The current Windows Task Scheduler entry `KIWOM Public Pages Daily Deploy` is
still registered as `Ready`, but its action points to a missing repository-root
script, `scripts/daily_public_pages_deploy.ps1`. It is not a
working deploy path in the current workstation state. Before AWS cutover,
disable or remove that stale task and keep the Linux scheduler as the single
Cloudflare Pages deploy owner.

## Start and rollback

```bash
python3 scripts/verify_docker_stack.py --project-root /app/Kstock
# Load only the managed external credential path for manual Compose commands.
set -a
. "$HOME/.config/kstock/runtime.env"
set +a
python3 scripts/manage_kiwoom_credentials.py verify \
  --runtime-env-file "$HOME/.config/kstock/runtime.env" \
  --project-root "$PWD"

# The default command starts the public API, private API, and schedulers.
docker compose up -d

# For boot persistence, register the same stack with systemd. The unit rebuilds
# images from the already checked-out code before starting the services:
bash deployment/install_kstock_service.sh

# The old profile flags remain accepted for compatibility with existing
# operator scripts, but are no longer required.
```

Keep both `KIWOOM_REST_TRADING_LIVE_ORDERS=0` and
`KIWOM_LINUX_AUTOTRADE_ENABLED=0` until the AWS Docker smoke, account refresh,
paper/read-only checks, and operator approval are complete. To roll back,
disable the two flags, stop `trading-api`, and preserve the SQLite journal for
reconciliation. The pilot provider remains available as a bounded fallback.

Before and after a deployment, run the passive audit against existing services:

```bash
./scripts/run_real_kstock_harness.sh audit
```

It does not start or recreate containers. Add `--require-live-orders` only when
live authority is intentionally expected. See
`docs/process/aws-operations-strategy.md` for the full pause/deploy/rollback
sequence. Default output is a two-line operational summary plus critical or
warning codes; the complete JSON and command output remain in the reported
report/log paths for incident review.

Use the deployment harness instead of assembling Compose commands manually:

```bash
./scripts/run_aws_deploy_harness.sh full --require-live-orders
./scripts/run_aws_deploy_harness.sh quick public
./scripts/run_aws_deploy_harness.sh quick private --require-live-orders
```

Full mode runs the bounded AWS regression set, rebuilds all services,
refreshes the systemd unit, reconciles the account, and performs the final
audit. Quick mode rebuilds only the public or private pair. Private quick mode
still creates the pause marker before activation, validates the exact execution
commit, performs read-only account reconciliation, and retains the pause if
anything fails. Private deployment admission does not depend on market hours:
the harness first confirms all BUY fences, quiesces the engine, records an exact
terminal receipt for any in-flight cycle, applies the fresh `account_prepare`
order history to local state, records exact holdings plus current-session
broker/local pending identities with the lightweight control-state, compares
that receipt after recreation and on rollback, and
restores prior monitoring obligations behind the fences. Any missing or
ambiguous identity keeps the deployment and rollback fail-closed.
The five-service source handoff `stage-only` path performs the same pre/post
receipt comparison before it recreates or continues the scheduler, then retains
the stage-owned scheduler pause, durable BUY brake, API BUY pause, and stopped
engine for the later activation transaction.

If the external key file is lost, restore the newest verified file from
`$HOME/.config/kstock/backups/`, keep mode `600`, and run the verifier before
recreating any service. Never paste App Key or App Secret values into a shell
command, log, issue, or Git file.

## Mid-deployment recovery scenarios

The scheduler treats a container start as a bootstrap event, not as an
additional daily collection window.

- Before 16:20 KST, a successful `startup` pipeline is reused as the same-day
  morning freshness source. The 06:20 catch-up does not collect the same
  dynamically loaded common tradable core again.
- A failed startup is not marked permanently complete. It retries after
  `KIWOM_LINUX_PIPELINE_RETRY_SECONDS`; a failed startup does not immediately
  launch a second morning collection in the same scheduler tick.
- At or after 16:20 KST, startup and morning catch-up are skipped. The
  `post_close` pipeline owns the recovery run and is the only scheduled data
  collection attempted for that tick.
- A transient pipeline failure retries the full pipeline after the cooldown.
- A `public_deploy`-only failure retries Cloudflare Pages without repeating
  Kiwoom collection when the validated `public-web/dist` bundle is still
  present. If the container was recreated and `dist` is missing, the full
  pipeline rebuilds it from the persisted public data.
- A production source/config guard failure does not spend REST calls while the
  guard is still failing. Once the branch, worktree, credentials, and deploy
  configuration are corrected, the same event may retry after the cooldown.
- A private account refresh failure marks the scheduler unhealthy, keeps the
  failure reason in the status JSON/log, and retries only after
  `KIWOM_LINUX_AUTOTRADE_RETRY_SECONDS`; a successful retry clears the failure.
- A fresh `post_close` result can recover the private engine for existing
  positions or working orders after the buy window. It never authorizes new
  morning buys.

The Mock scenario suite covers boot before/after scheduled clocks, startup
reuse, startup retry, post-close-only recovery, production-guard recovery,
deploy-only retry, and the private engine start gate. It does not prove AWS
systemd state, Cloudflare permissions, or broker execution; those still require
an AWS rehearsal with the real Docker daemon and production credentials.

## Hard blockers

The general client fails closed when the account scope, host/commit identity,
symbol scope, order journal, account refresh, orderable cash/holdings, or final
pre-submit freshness check is not valid. An ambiguous REST response leaves the
intent in reconciliation-required state; it is never retried automatically.

Kiwoom error `8005` invalidates the cached access token. Read-only calls may
refresh OAuth and retry once. Submit and cancel requests are not replayed
because their result may already have reached the broker.

## Symbol exclusions

`config/symbol_exclusions.json` is the shared exclusion policy for public data
and autotrade. A symbol with `public_data_excluded=true` is removed from the
public REST refresh, public API projection, and static Pages bundle. A symbol
with `autotrade_blocked=true` is rejected at the execution boundary for new
BUY entries, even if an upstream candidate or allowlist contains it.

Risk-reducing SELL and CANCEL intents are not blocked by this policy so an
existing position or working order cannot be stranded by a market-data
quarantine. The exclusion reason and code remain visible in backend status and
the policy file must be reviewed before a symbol is restored.
