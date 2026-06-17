# Worktree Recovery And Split Plan - 2026-06-13

## Confirmed Facts

- `C:\DeVelop\Stock_Trading` is the real working directory.
- `C:\DeVelop\KIWOM` is a junction that points to `C:\DeVelop\Stock_Trading`.
- `C:\DeVelop\Stock_Trading\.git\HEAD` and the index were missing; `HEAD` was restored to `refs/heads/web-service`, and the index was rebuilt from `HEAD`.
- Current branch: `web-service`.
- Current branch tip at the time of this note: `aabc068e feat: add public user guide page`.
- `C:\DeVelop\Stock_Trading_intraday` is a separate worktree on `intraday-f32b548`.
- Codex worktree metadata exists for `C:\Users\local-user\.codex\worktrees\9d9b\KIWOM` on `web-service`.
- No remote URL is currently recoverable from `.git/config`; `git remote -v` is empty.

## Runtime Facts

- Operator API is listening on `127.0.0.1:8000`.
- External Gateway process is listening on `127.0.0.1:18765`.
- Operator API is bound to `KIWOM_SESSION_GATEWAY_URL=http://127.0.0.1:18765`.
- Gateway status source is `external_session_gateway`.
- Gateway currently reports `connected=false`; this is not an API relogin loop.
- No `prepare`, `connect`, `login`, `logout`, or `session-reset` endpoint should be called automatically while investigating this state.

## Folder Ownership

Operator runtime / existing UI:

- `KIWOMWEB/`
- `platform/api/api_server.py`
- `platform/api/web_shell_service.py`
- `platform/api/kiwoom_session_gateway.py`
- `domains/execution/`
- `domains/position/`
- `domains/risk/`
- `domains/scan/`
- `cache/` as runtime data, not source

Public deployment:

- `public-web/`
- `ui-shared/`
- `public_api.py`
- `public_api.env.example`
- `public_pages.deploy.env.example`
- `scripts/*public*`
- `scripts/*cloudflare*`

Intraday / morning recovery:

- `C:\DeVelop\Stock_Trading_intraday`
- branch `intraday-f32b548`
- primarily scripts such as `conditional_real_autotrade_start.ps1`, `ensure_api_server.ps1`, and `pre_market_readiness_check.ps1`

## Current Mixed State

The root worktree is not ready for a broad commit. Current rough counts from `git status --porcelain`:

- operator: 43 paths
- public deployment: 49 paths
- backend/runtime: 44 paths
- docs: 77 paths
- scripts: 57 paths
- deleted paths: 89
- untracked paths: 182

This means a single commit would mix operator runtime, public deployment, deleted legacy files, docs, generated assets, and untracked new modules.

Latest direct status grouping:

- modified: 108 paths
- deleted: 89 paths
- untracked: 183 paths

Git repository health notes:

- `.git/config` was missing and has been restored with minimal local core settings only.
- `git remote -v` returns no remotes.
- `git fsck --connectivity-only --no-dangling` produced no output in the latest check.
- Branch and object lookup work: `web-service` at `aabc068e`.
- Packed refs still contain remote ref names (`legacy-origin/*`, `origin/*`), but no local evidence contains the remote URL.

Latest bucket classification from `git status --porcelain=v1 --untracked-files=all`:

- `operator-runtime`: 95 paths
- `public-deploy`: 54 paths
- `tests-review`: 76 paths
- `docs-memory`: 103 paths
- `scripts-review`: 42 paths
- `governance-research-review`: 39 paths
- `shared-or-review`: 51 paths
- `legacy-delete-review`: 10 paths

Operator fix commit candidates currently visible:

- `platform/api/api_server.py`
- `platform/api/web_shell_service.py`
- `KIWOMWEB/src/pages/AutoTradePage.tsx`
- `KIWOMWEB/src/api/longtermApi.ts`
- `KIWOMWEB/src/utils/autotradeOperatorSummary.ts`
- `KIWOMWEB/src/utils/localizeSystemReason.ts`
- `tests/test_longterm_api_contract.py`

Important staging caution:

- The tracked diffs for `platform/api/api_server.py`, `platform/api/web_shell_service.py`, and `KIWOMWEB/src/pages/AutoTradePage.tsx` are very large relative to the narrow Gateway wording/performance fix.
- Do not stage these tracked files wholesale without reviewing hunks.
- The Gateway wording fix specifically includes `KIWOMWEB/src/utils/localizeSystemReason.ts`, where `gateway_disconnected` and external Gateway start blockers must render as `Gateway 연결 끊김`, `Gateway 연결 확인`, or `Gateway 상태 확인`, not as a new Kiwoom login instruction.

Do not stage without separate review:

- `.harness/`
- `config/longterm_*.json`
- `tests/fixtures/`
- `project-communication/`
- broad deleted docs/archive/report files
- broad `public-web/` page deletions
- `shared/` model and testing changes

## Recommended Next Moves

1. Treat `C:\DeVelop\Stock_Trading` and `C:\DeVelop\KIWOM` as the same location.
2. Do not use `git reset --hard` or broad checkout until the useful untracked files are classified.
3. Restore remote config only after the correct remote URL is confirmed externally.
4. Split work into at least three review buckets:
   - operator API/UI fix bucket
   - public-web deployment bucket
   - intraday script bucket
5. For the operator fix bucket, review these paths first:
   - `platform/api/api_server.py`
   - `platform/api/web_shell_service.py`
   - `KIWOMWEB/src/pages/AutoTradePage.tsx`
   - `KIWOMWEB/src/utils/autotradeOperatorSummary.ts`
   - `KIWOMWEB/src/utils/localizeSystemReason.ts`
   - `KIWOMWEB/src/api/longtermApi.ts`
   - `tests/test_longterm_api_contract.py`
   - `docs/daily_history/2026-06-13.md`
6. For public deployment, review only `public-web/`, `ui-shared/`, `public_api.py`, and public deployment scripts.
7. For intraday, work from `C:\DeVelop\Stock_Trading_intraday`, not from the root mixed worktree.

## Verified After Operator Fix

- `npm run typecheck` in `KIWOMWEB` passed.
- `npm run build` in `KIWOMWEB` passed.
- `python -m py_compile platform\api\api_server.py platform\api\web_shell_service.py` passed.
- `.venv\Scripts\python.exe -m unittest tests.test_longterm_api_contract.LongTermApiContractTest.test_scan_rows_use_snapshot_payload_without_daily_cache_fanout tests.test_longterm_api_contract.LongTermApiContractTest.test_longterm_cached_board_does_not_force_universe_refresh_on_get` passed.
- Browser-rendered `/autotrade` has no console errors and no loading text.
- In external Gateway disconnected state, `/autotrade` now shows `Gateway 끊김`, `Gateway 상태 확인`, and `Gateway 콘솔 열기` instead of telling the operator to log in again.
- Browser verification after the localization fix showed `loginNeededCount=0`, `kiwoomLoginCount=0`, `externalLoginCount=0`, `gatewayDisconnectedCount=7`, `gatewayCheckCount=15`, and no console errors.
- A later `/autotrade` browser check showed `Unexpected end of JSON input` because the operator API on `127.0.0.1:8000` was down while Vite on `127.0.0.1:5173` was still serving the UI.
- Restarting only the operator API with `KIWOM_SESSION_GATEWAY_URL=http://127.0.0.1:18765` restored `/api/gateway/status` and `/api/autotrade/summary` JSON responses through both `8000` and the Vite proxy on `5173`.
- After the API-only restart, `/autotrade` showed `loginNeededCount=0`, `kiwoomLoginCount=0`, `externalLoginCount=0`, `jsonErrorCount=0`, `serverCheckCount=0`, `gatewayDisconnectedCount=7`, and no console errors.
- At that time the Gateway port `18765` was not listening; `/api/gateway/status` correctly reported `source=external_session_gateway`, `backend=external_gateway`, `connected=false`, `gateway_owner=external`, and a connection-refused `last_gateway_error`. No Gateway login/connect/prepare/logout/session-reset endpoint was called.
