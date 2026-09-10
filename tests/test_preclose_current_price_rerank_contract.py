from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.execution.preclose_rerank_contract import (
    build_preclose_rerank_decision,
    save_preclose_rerank_decision,
)


KST = timezone(timedelta(hours=9))


def _candidate(
    code: str,
    *,
    setup: str = "pullback",
    preclose_score: float = 70.0,
    total_score: float = 72.0,
    rs_score: float = 65.0,
    live: bool = True,
    ready: bool = True,
    group_key: str = "G1",
) -> dict:
    return {
        "code": code,
        "signal_state": "BULLISH_CANDIDATE",
        "preclose_entry_score": preclose_score,
        "runtime_total_score": total_score,
        "total_score": total_score,
        "rs_score": rs_score,
        "group_key": group_key,
        "trade_plan": {
            "trade_setup": setup,
            "entry_min": 9_900,
            "entry_max": 10_100,
            "stop_loss": 9_500,
            "target_1": 11_000,
        },
        "preclose_price": 10_000,
        "preclose_price_at": "2026-07-23T14:40:30+09:00",
        "preclose_price_source": "live" if live else "cache",
        "preclose_entry_ready": ready,
        "preflight_ready": ready,
        "runtime_execution_status": "now" if ready else "wait",
    }


class PrecloseCurrentPriceRerankContractTests(unittest.TestCase):
    def _build(self, candidates: list[dict], **kwargs) -> dict:
        return build_preclose_rerank_decision(
            candidates=candidates,
            snapshot_scanned_at="2026-07-23T14:35:00+09:00",
            now=datetime(2026, 7, 23, 14, 41, tzinfo=KST),
            weights={
                "lead_lag": 50,
                "chart_type": 10,
                "trend_structure": 25,
                "quality": 15,
            },
            scoring_version="preclose-v1",
            runtime_commit="abc123",
            **kwargs,
        )

    def test_explicit_rank_uses_preclose_score_then_total_rs_and_code(self) -> None:
        decision = self._build(
            [
                _candidate("000003", preclose_score=71, total_score=80),
                _candidate("000001", preclose_score=75, total_score=70),
                _candidate("000002", preclose_score=75, total_score=72),
            ]
        )

        self.assertEqual([row["code"] for row in decision["candidates"]], ["000002", "000001", "000003"])
        self.assertEqual([row["preclose_rank"] for row in decision["candidates"]], [1, 2, 3])

    def test_more_than_quote_batch_size_is_allowed_when_all_quotes_are_live(self) -> None:
        decision = self._build(
            [
                _candidate(f"{index:06d}", group_key=f"G{index}")
                for index in range(49)
            ],
            quote_batch_size=48,
        )

        self.assertEqual(decision["status"], "ready")
        self.assertNotIn("eligible_universe_exceeds_live_quote_cap", decision["blockers"])
        self.assertEqual(decision["selected_count"], 2)
        self.assertTrue(decision["orders_allowed"])
        self.assertEqual(decision["quote_batch_size"], 48)

    def test_missing_or_non_live_quote_blocks_all_live_buys(self) -> None:
        decision = self._build([_candidate("000001"), _candidate("000002", live=False)])

        self.assertEqual(decision["price_coverage_pct"], 50.0)
        self.assertIn("live_price_coverage_incomplete", decision["blockers"])
        self.assertEqual(decision["selected_count"], 0)

    def test_first_batch_quote_cannot_borrow_last_batch_freshness(self) -> None:
        candidate = _candidate("000001")
        candidate["preclose_price_at"] = "2026-07-23T14:38:59+09:00"

        decision = self._build([candidate])

        self.assertEqual(decision["status"], "blocked")
        self.assertIn("live_price_quote_stale", decision["blockers"])
        self.assertEqual(decision["selected_count"], 0)

    def test_disabled_quote_batch_size_blocks_all_live_buys(self) -> None:
        decision = self._build([_candidate("000001")], quote_batch_size=0)

        self.assertEqual(decision["status"], "blocked")
        self.assertIn("live_quote_cap_disabled", decision["blockers"])
        self.assertEqual(decision["selected_count"], 0)
        self.assertFalse(decision["orders_allowed"])

    def test_live_pullbacks_are_selected_but_other_setups_remain_shadow_only(self) -> None:
        decision = self._build(
            [
                _candidate("000001", setup="breakout", preclose_score=90),
                _candidate("000002", setup="pullback", preclose_score=80, group_key="G1"),
                _candidate("000003", setup="pullback", preclose_score=79, group_key="G1"),
                _candidate("000004", setup="pullback", preclose_score=78, group_key="G2"),
            ],
            max_selected=2,
            max_selected_per_group=1,
        )

        self.assertEqual(decision["status"], "ready")
        self.assertEqual([row["code"] for row in decision["candidates"] if row["preclose_selected"]], ["000002", "000004"])
        breakout = next(row for row in decision["candidates"] if row["code"] == "000001")
        self.assertEqual(breakout["preclose_gate_status"], "shadow")
        self.assertIn("setup_shadow_only", breakout["preclose_gate_reasons"])

    def test_submit_deadline_is_fail_closed_and_never_catches_up_at_post_close(self) -> None:
        decision = build_preclose_rerank_decision(
            candidates=[_candidate("000001")],
            snapshot_scanned_at="2026-07-23T14:35:00+09:00",
            now=datetime(2026, 7, 23, 16, 20, tzinfo=KST),
            weights={},
            scoring_version="preclose-v1",
            runtime_commit="abc123",
        )

        self.assertEqual(decision["status"], "blocked")
        self.assertIn("outside_preclose_submit_window", decision["blockers"])
        self.assertEqual(decision["selected_count"], 0)

    def test_snapshot_freshness_accepts_exactly_fifteen_minutes_and_rejects_older(self) -> None:
        now = datetime(2026, 9, 10, 14, 55, tzinfo=KST)
        candidate = _candidate("000001")
        candidate["preclose_price_at"] = "2026-09-10T14:54:00+09:00"

        exact = build_preclose_rerank_decision(
            candidates=[candidate],
            snapshot_scanned_at="2026-09-10T14:40:00+09:00",
            now=now,
            weights={},
            scoring_version="preclose-v1",
            runtime_commit="abc123",
        )
        older = build_preclose_rerank_decision(
            candidates=[candidate],
            snapshot_scanned_at="2026-09-10T14:39:59.999000+09:00",
            now=now,
            weights={},
            scoring_version="preclose-v1",
            runtime_commit="abc123",
        )

        self.assertNotIn("preclose_snapshot_stale", exact["blockers"])
        self.assertIn("preclose_snapshot_stale", older["blockers"])

    def test_future_snapshot_and_quote_are_never_treated_as_fresh(self) -> None:
        candidate = _candidate("000001")
        candidate["preclose_price_at"] = "2026-09-10T14:56:00+09:00"
        decision = build_preclose_rerank_decision(
            candidates=[candidate],
            snapshot_scanned_at="2026-09-10T14:56:00+09:00",
            now=datetime(2026, 9, 10, 14, 55, tzinfo=KST),
            weights={},
            scoring_version="preclose-v1",
            runtime_commit="abc123",
        )

        self.assertIn("snapshot_scanned_at_missing", decision["blockers"])
        self.assertIn("live_price_coverage_incomplete", decision["blockers"])

    def test_same_inputs_create_same_decision_id(self) -> None:
        first = self._build([_candidate("000001")])
        second = self._build([_candidate("000001")])

        self.assertEqual(first["decision_id"], second["decision_id"])

    def test_decision_artifact_is_written_atomically_to_session_path(self) -> None:
        decision = self._build([_candidate("000001")])
        with TemporaryDirectory() as temp_dir:
            target = save_preclose_rerank_decision(decision, root=Path(temp_dir))

            self.assertEqual(target.name, "2026-07-23.decision.json")
            self.assertTrue(target.is_file())
            self.assertTrue(target.with_name("2026-07-23.decision.bak.json").is_file())


if __name__ == "__main__":
    unittest.main()
