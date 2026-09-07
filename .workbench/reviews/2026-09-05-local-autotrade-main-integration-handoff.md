# Local `/autotrade` Main Integration Handoff

Date: 2026-09-05
Source branch: `codex/short-sale-v3-recovery-20260904`

## Integration Decision

Do not merge the whole source branch into `main`. At handoff time the histories
have diverged (`main`-only 47 commits, source-only 60 commits). Integrate only
the single cleanup commit identified in the handoff message with `cherry-pick`.

Never stage or copy these untracked support trees:

- `.workbench/external/`
- `.worktrees/`

The source checkout may still show two intentionally excluded unstaged files
after this commit: `docs/daily_history/2026-09-04.md` and the independent
`_save_state_patch()` atomic-update hunk in
`platform/api/web_shell_service.py`. They are not part of this cleanup commit;
do not scoop them into the main integration.

## Intended Result

- `KIWOMWEB` is the private/local trading-engine console.
- Its only route is `/autotrade`; unknown local routes redirect there.
- Public scanner, anomaly, RS, simulation, long-term research, methodology, and
  stock-detail pages remain owned by `public-web`.
- `/autotrade` retains the short-term engine console, embedded long-term engine
  lane, live weights/capital/BUY-limit basis, monitored counts, trade/order
  state, and CTX chase-defense status.
- No strategy score, sizing, stop, SELL, broker, order-authority, or deployment
  behavior is intentionally changed by the local-GUI cleanup.

## Removed As Obsolete

- Local public-safe route pages and their route-only APIs, stores, types,
  layout/navigation components, CSS, and helpers under `KIWOMWEB`.
- `KIWOMWEB/tests/strategy/rs-leader-contract-recovery.test.mjs`.
- `KIWOMWEB/tests/strategy/rs-leaderboard-derivation.test.mjs`.
- `KIWOMWEB` package command `test:strategy`.
- Unused `vite-plugin-pwa`, Workbox lock entries, and Zustand dependency.
- Twenty-three unused local GUI variables/helpers/imports reported by lint.
- Completed plans/reviews whose instructions would recreate retired local
  public routes.
- Stale docs claiming that the local app also serves public research pages.

The removed RS files did contain exact frontend tie-break and legacy-fallback
coverage. That precision suite was intentionally retired because it belongs to
the public/shared product, was wired only through the local package, and does
not protect money, authority, security, or data integrity. Overlapping public
and backend RS contracts remain; do not recreate this suite under `KIWOMWEB`.

## Guardrails That Must Remain

These are not duplicate local GUI implementations:

1. `.workbench/sites/kiwom-local-web/validators/validate_local_web_service.ps1`
   proves that the local build still has `/autotrade` and that the retired
   public route tree, navigation links, and stale manifest text do not return.
2. `.workbench/validators/validate_web_surface_split.ps1` checks the trust
   boundary and now propagates child-validator failures through `$LASTEXITCODE`.
3. `scripts/run_kstock_site_harness.ps1` validates `public-web` itself. It is
   unrelated to local GUI ownership and should remain with the public product.

This follows the essential-guardrail rule: keep only route/trust-boundary and
failure-propagation checks that prevent a real regression; remove duplicate
feature-specific harnesses and dead tests.

## Important Integration Hotspots

- `KIWOMWEB/src/app/App.tsx`: retain only `/autotrade` plus fallback redirect.
- `KIWOMWEB/src/pages/operator/AutoTradePage.tsx`: preserve current `main`
  trading fields while applying dead-code cleanup and removed-route unlinking.
- `KIWOMWEB/src/api/longtermApi.ts`: retain only the six embedded engine-console
  calls; do not restore public long-term research APIs locally.
- `platform/api/web_shell_service.py`: preserve current `main` safety logic and
  include the read-only control-state fields needed by the live status rail.
- `scripts/launch_kiwoom_web_app.ps1`: default to
  `http://127.0.0.1:8000/autotrade`, always build the current source before
  starting Gateway/API, and verify `KIWOMWEB/dist/index.html` exists.
- Docs and tests must describe the same public/local boundary; do not resolve a
  conflict by restoring old local public routes.

The cleanup commit does not intentionally modify `public-web` source. If a
cherry-pick conflict appears there, stop and inspect the selected commit before
accepting any public-site change.

## Verified On The Source Worktree

- `KIWOMWEB`: lint passed with zero warnings; typecheck and production build
  passed.
- `public-web`: typecheck passed.
- Focused Python contracts: 31 passed.
- The new zero-CTX-count regression assertion was added, but its direct module
  run is blocked in this checkout because the active 32-bit Python environment
  has no loadable pandas/NumPy. Staged Python AST parsing passed; rerun that
  targeted test in the normal 64-bit dependency environment during integration.
- Local validator passed.
- Manifest JSON, Python, and PowerShell syntax checks passed.
- Mocked read-only browser QA passed at 1366x900 and 390x844: `/autotrade`
  loaded, record-tab interaction worked, required APIs were requested, and no
  console error or horizontal overflow was observed.
- No Gateway, broker, live engine, start/stop, order, or cancel control was
  operated during verification.

The combined split validator correctly fails on an unrelated public-data
condition: the public scan snapshot was about 913 hours old versus the 72-hour
limit. Do not hide that failure. Refresh public data only as a separately
authorized public release/data operation.

## Main Integration Procedure

Use a clean worktree based on the intended local `main` tip. Replace
`<cleanup-commit>` with the hash from the handoff message.

```powershell
git status --short
git switch -c codex/integrate-local-autotrade-cleanup main
git cherry-pick <cleanup-commit>
```

If conflicts occur, preserve current `main` trading/runtime safety changes and
apply the behavior in **Intended Result** rather than blindly choosing either
side. Do not use `git reset --hard`, and do not add `.worktrees/` or
`.workbench/external/`.

Then run:

```powershell
Push-Location KIWOMWEB
npm ci
npm run lint
npm run typecheck
npm run build
Pop-Location

Push-Location public-web
npm run typecheck
Pop-Location

.\.venv\Scripts\python.exe -m unittest tests.test_web_surface_split_contract tests.test_operator_ui_copy_contract tests.test_shared_public_ui_contract.SharedPublicUiContractTest.test_operator_web_is_autotrade_only_and_reuses_shared_primitives tests.test_repo_bootstrap_contract

powershell -NoProfile -ExecutionPolicy Bypass -File .\.workbench\sites\kiwom-local-web\validators\validate_local_web_service.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\.workbench\validators\validate_web_surface_split.ps1
```

Before advancing `main`, confirm:

- `git status --short` contains no unintended generated or untracked trees.
- `KIWOMWEB/src/pages/public-safe` does not exist.
- `KIWOMWEB/package.json` has no `test:strategy`, `vite-plugin-pwa`, or Zustand.
- `/autotrade` renders with mocked read-only APIs on desktop and mobile.
- No live trading service was started for UI verification.
- A split-validator failure is classified correctly; public snapshot staleness
  is not a reason to restore deleted local GUI code.

After verification, fast-forward the selected `main` worktree from the
integration branch. If rollback is required after integration, revert the
cleanup commit; do not rewrite shared history.
