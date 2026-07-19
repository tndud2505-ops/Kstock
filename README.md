# KIWOM Workspace Bootstrap

This repository is the full local KIWOM workspace: code, docs, thin workbench
support layer, startup scripts, public-web bundle, operator web shell, and
trading/runtime support scripts.

Use this README when you want a new Windows PC to become usable quickly after
`git clone`, while keeping real credentials and broker-side secrets out of git.

## What You Get After Clone

- Python backend and trading/runtime scripts
- `KIWOMWEB` local operator/public-safe web app
- `public-web` read-only public site
- `docs/`, `wiki/`, `00_Hubs/`, and daily history
- `.workbench` validators, reviews, and site workbench support
- root BAT launchers for Gateway, Trading Center, local web, public API, and
  public web

Start reading here after bootstrap:

1. `AI_CONTEXT.md`
2. `docs/project-map.md`
3. `docs/process/operating-system.md`

## Host Requirements

- Windows 10 or Windows 11
- Python 3.11.x available as `python` or `py -3.11`
- Node.js 24.x and npm 11.x
- Google Chrome
- Git
- For real trading only:
  - Kiwoom HeroS / Kiwoom OpenAPI+
  - the same Kiwoom account, certificate, and local broker-side setup prepared
    on that PC

Current repo/runtime baseline used on this machine:

- Python 3.11.9
- Node.js v24.15.0
- npm 11.12.1

## One-Command Bootstrap

```powershell
git clone <your-private-repo-url>
cd Stock_Trading
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\bootstrap_dev_env.ps1 -CopyExampleEnvFiles
```

Primary bootstrap entrypoint: `scripts/bootstrap_dev_env.ps1`

What the bootstrap does:

- creates `.venv` if missing
- upgrades `pip`
- installs `requirements.txt`
- installs Playwright Chromium for local workbench/browser checks
- installs `KIWOMWEB` and `public-web` Node dependencies
- creates missing `tmp/` and `output/`
- copies local env templates when the real files do not exist yet
- creates Desktop `DEVELOP` launcher BAT files that point at this cloned repo

## Local Env Templates

These example files are tracked. Fill the copied real files on each PC.

- `kiwoom.gateway.env.example` -> `kiwoom.gateway.env`
- `kiwoom.runtime.env.example` -> `kiwoom.runtime.env`
- `public_api.env.example` -> `public_api.env`
- `public_pages.deploy.env.example` -> `public_pages.deploy.env`
- `public_pages.adsense.env.example` -> `public_pages.adsense.env`
- `public-web/.env.example` -> `public-web/.env`

Important:

- actual filled `*.env` files stay ignored by git
- do not commit real account passwords, API tokens, or personal secrets
- this is true even for a private repo

## Launcher Map

Root launchers:

- `start_kstock_site_harness.bat`
  - canonical **배포 전 KSTOCK 사이트** entrypoint
  - rebuilds the current `public-web` workspace as a deployable static bundle,
    validates it, and opens
    `http://127.0.0.1:4175/methodology?view=loan` without deploying
- `start_gateway_login_server.bat`
  - starts or reuses the external Kiwoom Gateway login/session app
- `start_trading_server.bat`
  - opens the Trading Center on `/autotrade`
- `start_kiwoom_web_app.bat`
  - opens the local operator/public-safe web shell on `127.0.0.1:8000`
- `start_public_api_server.bat`
  - starts the read-only public API app
- `start_public_web_app.bat`
  - starts the source-development server on `127.0.0.1:5174/`; this is not
    the canonical user meaning of `사이트`

Bootstrap also writes Desktop `DEVELOP` BAT launchers for the same repo path so
the next PC can feel closer to this workstation setup.

## Public Web And Docs/Workbench Work

Useful commands after bootstrap:

```powershell
.venv\Scripts\python.exe -m unittest tests.test_repo_bootstrap_contract -v
powershell -NoProfile -ExecutionPolicy Bypass -File .workbench\validators\validate_web_surface_split.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .workbench\sites\kiwom-local-web\validators\validate_local_web_service.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .workbench\sites\kiwom-public-web\validators\validate_public_web_service.ps1
```

The thin workbench support layer lives under `.workbench`. It is support-only,
but it is part of the repo and should be cloned with everything else so docs,
validators, and review flows work immediately on the new PC.

## Real Trading Boundary (실거래 경계)

`scripts/bootstrap_dev_env.ps1` gets the repo and workbench support ready, but
real trading still needs machine-local broker preparation.

Real-trading checklist:

1. Install and verify Kiwoom OpenAPI+ on that PC.
2. Confirm the Kiwoom account, certificate, and login environment are usable on
   that PC.
3. Fill `kiwoom.gateway.env` and `kiwoom.runtime.env`.
4. Open `start_gateway_login_server.bat` and verify the Gateway session page.
5. Only if you explicitly want live orders, set hard caps in
   `kiwoom.gateway.env` before enabling live orders.
6. Open `start_trading_server.bat`.
7. Run `.\.venv\Scripts\python.exe scripts\today_real_trade_check.py` before
   trusting the machine for live use.

Recommended gateway/runtime files:

- `kiwoom.gateway.env`
  - `KIWOM_SESSION_GATEWAY_URL`
  - `KIWOM_GATEWAY_ENABLE_LIVE_ORDERS`
  - `KIWOM_GATEWAY_MAX_ORDER_QTY`
  - `KIWOM_GATEWAY_MAX_ORDER_VALUE`
- `kiwoom.runtime.env`
  - `KIWOM_SESSION_GATEWAY_URL`
  - `KIWOM_RESEARCH_ONLY_API`
  - `KIWOM_ALLOW_AFTER_HOURS_REAL_START`

## Public API And Pages Deploy

Tracked examples already exist for the public path:

- `public_api.env.example`
- `public_pages.deploy.env.example`
- `public_pages.adsense.env.example`
- `public-web/.env.example`

Common commands:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\run_public_api_server.ps1 -EnvFile .\public_api.env
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\deploy_public_pages_from_env.ps1 -EnvFile .\public_pages.deploy.env
```

## Git Hygiene

The repo is meant to carry code, docs, and the workbench support layer together.

- push `docs/`, `wiki/`, `00_Hubs/`, `.workbench/`, scripts, tests, and app code
- keep real filled env files untracked
- if you add a new durable workflow rule, update daily history too
