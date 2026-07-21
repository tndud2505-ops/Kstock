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
- `morning-pipeline`: collects, computes, validates, deploys public JSON/UI,
  and asks the private API to refresh account state after close.
- `scripts/run_linux_autotrade_scheduler.py`: starts the engine only after the
  same-day fresh morning pipeline and live confirmation gates pass.

## Configuration

Copy the examples with `bash scripts/prepare_linux_server.sh` and protect the
real files with mode `600`.

For the general path, set:

```text
KIWOM_EXECUTION_PROVIDER=kiwoom_rest_live_general
KIWOOM_REST_TRADING_MODE=general
KIWOOM_REST_TRADING_LIVE_ORDERS=0
KIWOOM_REST_TRADING_ACCOUNT_NO=<intended account>
KIWOOM_REST_TRADING_HOST_ID=kstock-trading-api
KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST=<comma-separated KRX codes>
KIWOOM_REST_TRADING_COMMIT_HASH=<exact deployed commit>
```

`KIWOOM_REST_TRADING_ALLOW_ALL_SYMBOLS=1` is an explicit broad-scope choice;
an allowlist is preferred. The quantity, notional, and per-cycle buy caps must
match the risk approval for the account.

Domestic BUY supports either a positive whole-won limit price (`hoga=00`) or
an explicit market order (`hoga=03`, price `0`). The same account, symbol,
freshness, cash, idempotency, and order-cap gates apply to both.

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

## Start and rollback

```bash
python3 scripts/verify_docker_stack.py --project-root /app/Kstock
# The default command starts only public-api. Use the all-profile service for
# the unattended Linux factory and private runtime:
sudo cp deployment/kstock-public-pipeline.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now kstock-public-pipeline

# Equivalent one-shot Compose command for troubleshooting:
docker compose --profile private-execution --profile data-pipeline up -d
```

Keep both `KIWOOM_REST_TRADING_LIVE_ORDERS=0` and
`KIWOM_LINUX_AUTOTRADE_ENABLED=0` until the AWS Docker smoke, account refresh,
paper/read-only checks, and operator approval are complete. To roll back,
disable the two flags, stop `trading-api`, and preserve the SQLite journal for
reconciliation. The pilot provider remains available as a bounded fallback.

## Hard blockers

The general client fails closed when the account scope, host/commit identity,
symbol scope, order journal, account refresh, orderable cash/holdings, or final
pre-submit freshness check is not valid. An ambiguous REST response leaves the
intent in reconciliation-required state; it is never retried automatically.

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
