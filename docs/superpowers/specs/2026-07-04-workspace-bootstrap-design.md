# Workspace Bootstrap Design

## Goal

Make a freshly cloned private repo usable on another Windows PC with the same
project docs, harness, frontend workspaces, launchers, and runtime entrypoints
available quickly, while keeping real secrets machine-local.

## Decision

- Add a root `README.md` as the human entrypoint for new-machine setup.
- Add `scripts/bootstrap_dev_env.ps1` to create `.venv`, install Python and
  Node dependencies, prepare Playwright, copy example env files, and recreate
  Desktop `DEVELOP` launchers for the cloned path.
- Add tracked example env files for Gateway and operator runtime:
  - `kiwoom.gateway.env.example`
  - `kiwoom.runtime.env.example`
- Add `scripts/import_key_value_env.ps1` so launchers can load machine-local
  env files without committing real values.
- Update launcher scripts to consume the new env templates where it helps
  startup reproducibility.

## Boundary

- Commit docs, `.workbench`, startup scripts, tests, and tracked static assets.
- Do not commit live credentials, personal secrets, or filled env files.
- Treat real trading as a machine-local readiness layer on top of the cloned
  workspace, not something git alone can make safe.
