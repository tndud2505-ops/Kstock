# Workspace Bootstrap Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make a cloned KIWOM repo usable on a new Windows PC with docs, harness, app workspaces, and launchers ready quickly.

**Architecture:** Add a repo-root bootstrap entrypoint, machine-local env templates, and launcher-side env loading. Keep secrets out of git while making the cloned workspace feel close to the original workstation.

**Tech Stack:** PowerShell, Python virtualenv, pip, npm, Markdown, unittest contract tests

---

### Task 1: Add reproducibility contract coverage

**Files:**
- Create: `tests/test_repo_bootstrap_contract.py`

- [x] Add failing contract tests for the root README, bootstrap script, env import helper, example env files, and launcher env loading.
- [x] Run `python -m unittest tests.test_repo_bootstrap_contract -v` and confirm the initial failures are about missing reproducibility files.

### Task 2: Add bootstrap and machine-local env support

**Files:**
- Create: `scripts/bootstrap_dev_env.ps1`
- Create: `scripts/import_key_value_env.ps1`
- Create: `kiwoom.gateway.env.example`
- Create: `kiwoom.runtime.env.example`
- Modify: `scripts/launch_gateway_login_app.ps1`
- Modify: `scripts/launch_trading_center_app.ps1`
- Modify: `scripts/launch_kiwoom_web_app.ps1`
- Modify: `scripts/launch_public_api_app.ps1`
- Modify: `scripts/launch_public_web_app.ps1`

- [ ] Add bootstrap automation for `.venv`, pip, npm, Playwright, Desktop launchers, and example env file copying.
- [ ] Load machine-local env files in the launchers before startup decisions are made.

### Task 3: Add root handoff docs and daily-history memory

**Files:**
- Create: `README.md`
- Modify: `docs/daily_history/2026-07-04.md` or `docs/daily_history/2026-07-03.md`
- Modify: `docs/daily_history/daily-history-index.md`

- [ ] Document new-machine setup, launcher usage, harness presence, and the real-trading boundary in the root README.
- [ ] Record the durable repo/bootstrap change in daily history and keep the index current.

### Task 4: Verify and publish

**Files:**
- Modify as needed after verification

- [ ] Run focused unittest coverage for the new bootstrap contract.
- [ ] Run a PowerShell parse check on the new scripts.
- [ ] Install `public-web` dependencies if needed so its lockfile can be committed for reproducibility.
- [ ] Stage, commit, and push only the reproducibility-related changes.
