from __future__ import annotations

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import review_longterm_strategy_status


class ReviewLongTermStrategyStatusTests(unittest.TestCase):
    def test_build_report_marks_execution_drift_in_candidates_and_scenarios(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            board_path = tmp_path / "board.json"
            review_log_path = tmp_path / "review_log.json"
            evidence_path = tmp_path / "evidence.json"
            taxonomy_path = tmp_path / "taxonomy.json"
            daily_cache_dir = tmp_path / "daily"
            daily_cache_dir.mkdir()
            evidence_path.write_text('{"schema_version": 1, "purpose": "test", "evidence_items": [{"id": "evt-1"}]}', encoding="utf-8")
            taxonomy_path.write_text("{}", encoding="utf-8")

            fake_board = {
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "capture_readiness": {"status": "ready", "label": "Ready"},
                "portfolio_review": {"source_quality": {"score_input_ready": 1}},
                "candidates": [
                    {
                        "code": "005930",
                        "paper_only": True,
                        "order_enabled": True,
                        "autotrade_eligible": False,
                        "live_trading_approved": False,
                    }
                ],
                "scenario_review": {
                    "paper_only": True,
                    "order_enabled": False,
                    "autotrade_eligible": False,
                    "live_trading_approved": False,
                    "scenarios": [
                        {
                            "scenario_id": "quality_core_monthly",
                            "paper_only": True,
                            "order_enabled": False,
                            "autotrade_eligible": True,
                            "live_trading_approved": False,
                        }
                    ],
                },
            }
            fake_review_log = {"schema_version": 1, "reviews": [{"review_month": "2026-06"}]}

            fake_service = mock.Mock()
            fake_service.load_cached_board.return_value = fake_board
            fake_service.normalize_review_entry.side_effect = lambda item: dict(item)
            fake_service.evaluate_review_outcomes.return_value = {"status": "ok"}
            fake_service.build_paper_validation_gate.return_value = {"promotion_status": "ready"}

            fake_journal = mock.Mock()
            fake_journal.load.return_value = fake_review_log

            fake_store_cls = mock.Mock(return_value=mock.sentinel.store)

            with mock.patch.object(
                review_longterm_strategy_status,
                "_load_longterm_dependencies",
                return_value=(mock.Mock(return_value=fake_service), fake_store_cls, mock.Mock(return_value=fake_journal)),
            ):
                report = review_longterm_strategy_status.build_report(
                    board_path=board_path,
                    review_log_path=review_log_path,
                    evidence_path=evidence_path,
                    daily_cache_dir=daily_cache_dir,
                    taxonomy_path=taxonomy_path,
                )

        self.assertFalse(report["execution_guard"]["execution_disconnected"])
        self.assertEqual(report["execution_guard"]["unsafe_candidate_count"], 1)
        self.assertEqual(report["execution_guard"]["unsafe_candidate_codes_sample"], ["005930"])
        self.assertEqual(report["execution_guard"]["unsafe_scenario_ids"], ["quality_core_monthly"])
        self.assertIn("long-term research payload is not fully execution-disconnected", report["high_signal_findings"])
        self.assertIn("1 long-term candidates expose execution-enabled flags", report["high_signal_findings"])
        self.assertIn(
            "scenario review exposes execution-enabled scenarios: quality_core_monthly",
            report["high_signal_findings"],
        )

    def test_build_report_confirms_execution_disconnected_when_flags_are_safe(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            board_path = tmp_path / "board.json"
            review_log_path = tmp_path / "review_log.json"
            evidence_path = tmp_path / "evidence.json"
            taxonomy_path = tmp_path / "taxonomy.json"
            daily_cache_dir = tmp_path / "daily"
            daily_cache_dir.mkdir()
            evidence_path.write_text('{"schema_version": 1, "purpose": "test", "evidence_items": [{"id": "evt-1"}]}', encoding="utf-8")
            taxonomy_path.write_text("{}", encoding="utf-8")

            fake_board = {
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "capture_readiness": {"status": "ready", "label": "Ready"},
                "portfolio_review": {"source_quality": {"score_input_ready": 1}},
                "candidates": [
                    {
                        "code": "005930",
                        "paper_only": True,
                        "order_enabled": False,
                        "autotrade_eligible": False,
                        "live_trading_approved": False,
                    }
                ],
                "scenario_review": {
                    "paper_only": True,
                    "order_enabled": False,
                    "autotrade_eligible": False,
                    "live_trading_approved": False,
                    "scenarios": [
                        {
                            "scenario_id": "quality_core_monthly",
                            "paper_only": True,
                            "order_enabled": False,
                            "autotrade_eligible": False,
                            "live_trading_approved": False,
                        }
                    ],
                },
            }
            fake_review_log = {"schema_version": 1, "reviews": [{"review_month": "2026-06"}]}

            fake_service = mock.Mock()
            fake_service.load_cached_board.return_value = fake_board
            fake_service.normalize_review_entry.side_effect = lambda item: dict(item)
            fake_service.evaluate_review_outcomes.return_value = {"status": "ok"}
            fake_service.build_paper_validation_gate.return_value = {"promotion_status": "ready"}

            fake_journal = mock.Mock()
            fake_journal.load.return_value = fake_review_log

            fake_store_cls = mock.Mock(return_value=mock.sentinel.store)

            with mock.patch.object(
                review_longterm_strategy_status,
                "_load_longterm_dependencies",
                return_value=(mock.Mock(return_value=fake_service), fake_store_cls, mock.Mock(return_value=fake_journal)),
            ):
                report = review_longterm_strategy_status.build_report(
                    board_path=board_path,
                    review_log_path=review_log_path,
                    evidence_path=evidence_path,
                    daily_cache_dir=daily_cache_dir,
                    taxonomy_path=taxonomy_path,
                )

        self.assertTrue(report["execution_guard"]["execution_disconnected"])
        self.assertEqual(report["execution_guard"]["unsafe_candidate_count"], 0)
        self.assertEqual(report["execution_guard"]["unsafe_scenario_count"], 0)
        self.assertNotIn(
            "long-term research payload is not fully execution-disconnected",
            report["high_signal_findings"],
        )
