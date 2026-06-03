# Long-Term Board Hardening Batch 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the long-term research board rank safer and clearer by preventing `risk_review` candidates from appearing ahead of cleaner `core_review` and `watch_review` candidates purely on raw score.

**Architecture:** Keep the change inside the research-only long-term lane. Add regression tests around candidate ordering first, then change backend ordering in `domains/longterm/research_service_application.py` so candidate rank reflects review-bucket safety before raw score, while preserving the existing `data_check` block behavior.

**Tech Stack:** Python, unittest, React TypeScript contract consumer, local `.venv`

---

### Task 1: Add failing regression tests for long-term candidate ordering

**Files:**
- Modify: `tests/test_longterm_research_strategy.py`
- Read: `domains/longterm/research_service_application.py`

- [ ] **Step 1: Write the failing test**

```python
    def test_clean_review_candidates_rank_ahead_of_risk_review_candidates(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "111111", step=0.05)
            write_daily_cache(tmp, "222222", step=0.12)
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)

            board = service.build_board(
                rows=[
                    row("111111", "Clean Core Co", "software", rs_score=62.0, gap20=2.0, gap60=4.0, vol_ratio=1.1, atr=3.0),
                    row("222222", "Hot Risk Co", "software", rs_score=96.0, gap20=22.0, gap60=40.0, vol_ratio=0.5, atr=3.0),
                ],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        by_code = {candidate["code"]: candidate for candidate in board["candidates"]}
        self.assertIn(by_code["111111"]["review_bucket"], {"core_review", "watch_review"})
        self.assertEqual(by_code["222222"]["review_bucket"], "risk_review")
        self.assertLess(by_code["111111"]["rank"], by_code["222222"]["rank"])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv\Scripts\python.exe -m unittest tests.test_longterm_research_strategy.LongTermResearchStrategyTest.test_clean_review_candidates_rank_ahead_of_risk_review_candidates -v`
Expected: FAIL because the current sort still allows the risk candidate to appear ahead on raw score.

- [ ] **Step 3: Add a tie-break regression for blocked rows**

```python
    def test_data_check_candidates_stay_below_risk_review_candidates_even_with_hot_snapshot_scores(self) -> None:
        with TemporaryDirectory() as tmp:
            write_daily_cache(tmp, "111111", step=0.10)
            service = LongTermResearchService(daily_cache_dir=tmp, now_provider=lambda: self.now)

            board = service.build_board(
                rows=[
                    row("111111", "Risk Review Co", "software", rs_score=92.0, gap20=18.0, gap60=28.0, vol_ratio=0.6, atr=3.0),
                    row("999999", "Missing Data Co", "software", rs_score=99.0, gap20=40.0, gap60=80.0, vol_ratio=1.5, atr=3.0),
                ],
                evidence_items=[],
                snapshot_scanned_at="2026-05-24T09:00:00+09:00",
            )

        by_code = {candidate["code"]: candidate for candidate in board["candidates"]}
        self.assertEqual(by_code["999999"]["review_bucket"], "data_check")
        self.assertEqual(by_code["111111"]["review_bucket"], "risk_review")
        self.assertLess(by_code["111111"]["rank"], by_code["999999"]["rank"])
```

- [ ] **Step 4: Run both tests to verify the red state**

Run: `.venv\Scripts\python.exe -m unittest tests.test_longterm_research_strategy.LongTermResearchStrategyTest.test_clean_review_candidates_rank_ahead_of_risk_review_candidates tests.test_longterm_research_strategy.LongTermResearchStrategyTest.test_data_check_candidates_stay_below_risk_review_candidates_even_with_hot_snapshot_scores -v`
Expected: At least the first test fails for the expected ordering reason.

### Task 2: Change backend candidate ranking to reflect review-bucket safety

**Files:**
- Modify: `domains/longterm/research_service_application.py`
- Test: `tests/test_longterm_research_strategy.py`

- [ ] **Step 1: Add a ranking-priority helper**

```python
    @staticmethod
    def _candidate_rank_priority(candidate: dict[str, Any]) -> tuple[int, float, int]:
        bucket = str(candidate.get("review_bucket") or "")
        bucket_priority = {
            "core_review": 4,
            "watch_review": 3,
            "risk_review": 2,
            "low_priority": 1,
            "data_check": 0,
        }.get(bucket, 1)
        score = float(_safe_float(candidate.get("longterm_score")) or 0.0)
        clean_bonus = 1 if not (candidate.get("risk_flags") or []) else 0
        return bucket_priority, score, clean_bonus
```

- [ ] **Step 2: Replace the raw candidate sort with the helper**

```python
        candidates.sort(
            key=lambda item: (
                bool(item.get("rank_eligible")),
                *self._candidate_rank_priority(item),
            ),
            reverse=True,
        )
```

- [ ] **Step 3: Run the new ordering tests**

Run: `.venv\Scripts\python.exe -m unittest tests.test_longterm_research_strategy.LongTermResearchStrategyTest.test_clean_review_candidates_rank_ahead_of_risk_review_candidates tests.test_longterm_research_strategy.LongTermResearchStrategyTest.test_data_check_candidates_stay_below_risk_review_candidates_even_with_hot_snapshot_scores -v`
Expected: PASS

- [ ] **Step 4: Run the broader long-term regression suite**

Run: `.venv\Scripts\python.exe -m unittest tests.test_longterm_research_strategy tests.test_longterm_api_contract`
Expected: PASS

### Task 3: Record the research-board hardening evidence

**Files:**
- Modify: `docs/daily_history/2026-05-26.md`

- [ ] **Step 1: Append today’s long-term board hardening note**

```markdown
## Long-Term Board Ranking Safety Hardening

- Hardened the research-only long-term board ranking so `core_review` and
  `watch_review` candidates rank ahead of `risk_review` candidates even when a
  risk-heavy name has a hotter raw score.
- Kept `data_check` rows at the bottom of rank-eligible ordering and left all
  long-term rows `order_enabled=false` and `autotrade_eligible=false`.
- Added regression coverage proving the safer ordering contract.
- Verified with `.venv\Scripts\python.exe -m unittest tests.test_longterm_research_strategy tests.test_longterm_api_contract`.
```

- [ ] **Step 2: Run a quick final verification**

Run: `.venv\Scripts\python.exe -m unittest tests.test_longterm_research_strategy tests.test_longterm_api_contract`
Expected: PASS
