# Strategy Test Harness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a reusable strategy verification harness that can generate fixed daily-cache fixtures, replay the current strategy over them, and cover edge cases with synthetic market data.

**Architecture:** Add a small testing support package under `shared/testing` for fixture building and replay, keep fixture generation as a standalone script under `scripts/`, and verify behavior with focused regression tests under `tests/`. The harness should depend on existing strategy logic for pattern analysis, signal scoring, and trade-plan generation rather than re-implementing the rules in tests.

**Tech Stack:** Python 3.11, pandas, unittest, pickle, JSON, existing domain strategy modules

---

### Task 1: Add failing tests for fixture generation

**Files:**
- Create: `C:\DeVelop\KIWOM\tests\test_strategy_fixture_builder.py`
- Create: `C:\DeVelop\KIWOM\tests\fixtures\strategy\fixture_config.json`
- Test: `C:\DeVelop\KIWOM\tests\test_strategy_fixture_builder.py`

- [ ] **Step 1: Write the failing test**

```python
def test_build_fixture_set_normalizes_and_trims_daily_cache():
    manifest = build_fixture_set(...)
    assert manifest["fixtures"][0]["row_count"] > 100
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_strategy_fixture_builder.py -v`
Expected: FAIL with import or missing-function errors for the new fixture helpers.

- [ ] **Step 3: Write minimal implementation**

```python
def build_fixture_set(...):
    raise NotImplementedError
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_strategy_fixture_builder.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_strategy_fixture_builder.py tests/fixtures/strategy/fixture_config.json shared/testing/strategy_fixture_utils.py scripts/build_strategy_fixtures.py
git commit -m "feat: add strategy fixture builder harness"
```

### Task 2: Add failing tests for replay over real fixtures

**Files:**
- Create: `C:\DeVelop\KIWOM\tests\test_strategy_replay_harness.py`
- Create: `C:\DeVelop\KIWOM\tests\fixtures\strategy\daily\*.pkl`
- Test: `C:\DeVelop\KIWOM\tests\test_strategy_replay_harness.py`

- [ ] **Step 1: Write the failing test**

```python
def test_real_fixture_replay_finds_expected_setup():
    replay = replay_strategy_fixture(...)
    assert any(row.trade_setup == "pullback" for row in replay.rows)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_strategy_replay_harness.py -v`
Expected: FAIL because the replay helper does not exist yet.

- [ ] **Step 3: Write minimal implementation**

```python
def replay_strategy_fixture(...):
    return ReplayResult(rows=[])
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_strategy_replay_harness.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_strategy_replay_harness.py tests/fixtures/strategy/daily shared/testing/strategy_replay.py
git commit -m "feat: add strategy replay regression harness"
```

### Task 3: Add synthetic edge-case regression coverage

**Files:**
- Modify: `C:\DeVelop\KIWOM\tests\test_strategy_replay_harness.py`
- Modify: `C:\DeVelop\KIWOM\shared\testing\strategy_replay.py`
- Test: `C:\DeVelop\KIWOM\tests\test_strategy_replay_harness.py`

- [ ] **Step 1: Write the failing test**

```python
def test_breakdown_synthetic_series_never_emits_actionable_long_signal():
    replay = replay_dataframe(...)
    assert all(row.signal_state != "BULLISH_CANDIDATE" for row in replay.rows[-5:])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_strategy_replay_harness.py -v`
Expected: FAIL because the helper does not yet support direct dataframe replay.

- [ ] **Step 3: Write minimal implementation**

```python
def replay_dataframe(...):
    ...
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_strategy_replay_harness.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_strategy_replay_harness.py shared/testing/strategy_replay.py
git commit -m "test: cover synthetic replay edge cases"
```

### Task 4: Verify the harness end to end

**Files:**
- Modify: `C:\DeVelop\KIWOM\scripts\build_strategy_fixtures.py`
- Test: `C:\DeVelop\KIWOM\tests\test_strategy_fixture_builder.py`
- Test: `C:\DeVelop\KIWOM\tests\test_strategy_replay_harness.py`

- [ ] **Step 1: Run focused tests**

Run: `python -m pytest tests/test_strategy_fixture_builder.py tests/test_strategy_replay_harness.py -v`
Expected: PASS with all new harness tests green.

- [ ] **Step 2: Run adjacent regression tests**

Run: `python -m pytest tests/test_trade_plan_logic.py tests/test_intraday_execution_strategy.py tests/test_adaptive_risk_and_execution.py -v`
Expected: PASS with no regressions in strategy logic.

- [ ] **Step 3: Smoke test the fixture script**

Run: `.\\.venv\\Scripts\\python scripts/build_strategy_fixtures.py --config tests/fixtures/strategy/fixture_config.json --source-dir cache/daily --output-dir tmp/strategy_fixture_smoke`
Expected: exit code 0 and fixture files written under `tmp/strategy_fixture_smoke`.

- [ ] **Step 4: Review diff for unintended edits**

Run: `git diff --stat`
Expected: only new testing harness files plus any deliberate small wiring changes.

- [ ] **Step 5: Commit**

```bash
git add docs/superpowers/plans/2026-05-19-strategy-test-harness.md
git commit -m "docs: add strategy test harness plan"
```
