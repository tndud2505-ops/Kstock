# Market Context Review Phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a read-only market-context review path that compares the current recommendation snapshot with external Korea-market index, FX, and breadth context without touching trading behavior.

**Architecture:** Keep external data fetches behind optional-import helpers and keep review math in a pure module under `shared/testing/`. The CLI script only orchestrates loading the existing snapshot, calling the helpers, and printing or saving the review payload.

**Tech Stack:** Python standard library, existing snapshot-store and recommendation models, `unittest`, optional `pykrx`, optional `FinanceDataReader`.

---

### Task 1: Review contract tests

**Files:**
- Create: `tests/test_market_context_review.py`
- Create: `shared/testing/market_context_review.py`

- [ ] Write failing tests for external breadth normalization, internal snapshot aggregation, and alignment verdict shape.
- [ ] Run `.\.venv\Scripts\python.exe -m unittest tests.test_market_context_review -v` and confirm failure from missing review helpers.
- [ ] Implement minimal dataclasses and pure review helpers in `shared/testing/market_context_review.py`.
- [ ] Re-run the new test file and keep it green.

### Task 2: Optional external source helpers

**Files:**
- Create: `shared/testing/market_context_sources.py`
- Test: `tests/test_market_context_review.py`

- [ ] Add failing tests for missing optional dependencies and fake-provider fetch normalization.
- [ ] Run the same targeted test file and confirm the new failure is from missing source helpers.
- [ ] Implement optional-import source helpers for `pykrx` and `FinanceDataReader` with injected fetchers for tests.
- [ ] Re-run `.\.venv\Scripts\python.exe -m unittest tests.test_market_context_review -v`.

### Task 3: CLI script

**Files:**
- Create: `scripts/review_market_context_alignment.py`
- Test: `tests/test_market_context_review.py`

- [ ] Add failing CLI tests for JSON output and default output-path behavior using synthetic snapshots.
- [ ] Run the targeted test file and confirm the CLI tests fail before implementation.
- [ ] Implement the CLI script with `--snapshot`, `--json`, and `--output` options.
- [ ] Re-run `.\.venv\Scripts\python.exe -m unittest tests.test_market_context_review -v`.

### Task 4: Documentation and verification

**Files:**
- Modify: `docs/daily_history/2026-05-28.md`
- Modify: `docs/strategy_reviews/2026-05-28_github_project_applicability_review.md`

- [ ] Update the existing 2026-05-28 review docs to point to the new read-only script as the implemented first step.
- [ ] Run `.\.venv\Scripts\python.exe -m unittest tests.test_market_context_review -v`.
- [ ] Run `.\.venv\Scripts\python.exe scripts\review_market_context_alignment.py --json`.
- [ ] Confirm the script reports partial/skip status cleanly when `pykrx` and `FinanceDataReader` are not installed.
