from __future__ import annotations

import json
import sys
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.execution.preclose_outcome_service import (
    build_preclose_outcome,
    collect_pending_preclose_outcomes,
    save_preclose_outcome,
)


class PrecloseOutcomeServiceTests(unittest.TestCase):
    def test_friday_catchup_excludes_friday_decisions_and_later_prices(self) -> None:
        import pandas as pd

        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            decisions = root / "cache/preclose_rerank"
            prices = root / "cache/daily"
            decisions.mkdir(parents=True)
            prices.mkdir()
            for day in ("2026-11-26", "2026-11-27"):
                decision = {"session_date": day, "candidates": [{"code": "005930", "preclose_price": 100}]}
                (decisions / f"{day}.decision.json").write_text(json.dumps(decision), encoding="utf-8")
            pd.DataFrame([{"date": "20261130", "close": 105}]).to_pickle(prices / "005930.pkl")

            result = collect_pending_preclose_outcomes(project_root=root, completed_session=date(2026, 11, 27))

            self.assertTrue(result["ok"])
            self.assertEqual(result["pending_count"], 1)
            self.assertEqual(result["completed_count"], 0)
            self.assertTrue((decisions / "2026-11-26.outcome.json").is_file())
            self.assertFalse((decisions / "2026-11-27.outcome.json").exists())

    def test_tracks_next_session_for_selected_and_blocked_rows(self) -> None:
        decision = {
            "decision_id": "pcr_1",
            "session_date": "2026-07-22",
            "candidates": [
                {
                    "code": "005930",
                    "preclose_price": 100.0,
                    "preclose_selected": True,
                    "preclose_gate_reasons": [],
                },
                {
                    "code": "000660",
                    "preclose_price": 200.0,
                    "preclose_selected": False,
                    "preclose_gate_reasons": ["setup_shadow_only"],
                },
            ],
        }
        daily_rows = {
            "005930": [
                {"date": "20260722", "open": 99, "high": 102, "low": 98, "close": 100},
                {"date": "20260723", "open": 103, "high": 108, "low": 99, "close": 106},
            ],
            "000660": [
                {"date": "20260723", "open": 198, "high": 204, "low": 190, "close": 202},
            ],
        }

        outcome = build_preclose_outcome(decision=decision, daily_rows_by_code=daily_rows, orders=[])

        self.assertEqual(outcome["status"], "complete")
        self.assertEqual(outcome["observed_count"], 2)
        selected = next(row for row in outcome["outcomes"] if row["code"] == "005930")
        shadow = next(row for row in outcome["outcomes"] if row["code"] == "000660")
        self.assertEqual(selected["next_open_gap_pct"], 3.0)
        self.assertEqual(selected["next_close_return_pct"], 6.0)
        self.assertEqual(selected["next_high_mfe_pct"], 8.0)
        self.assertEqual(selected["next_low_mae_pct"], -1.0)
        self.assertFalse(shadow["selected"])
        self.assertEqual(shadow["blocked_reasons"], ["setup_shadow_only"])

    def test_fill_and_slippage_are_joined_from_order_journal(self) -> None:
        decision = {
            "decision_id": "pcr_2",
            "session_date": "2026-07-22",
            "candidates": [
                {
                    "code": "005930",
                    "preclose_price": 100.0,
                    "preclose_selected": True,
                    "preclose_gate_reasons": [],
                }
            ],
        }
        orders = [
            {
                "code": "005930",
                "action": "BUY",
                "preclose_decision_id": "pcr_2",
                "fill_price": 100.5,
                "filled_qty": 1,
                "fees": 12,
            }
        ]

        outcome = build_preclose_outcome(
            decision=decision,
            daily_rows_by_code={
                "005930": [{"date": "20260723", "open": 101, "high": 103, "low": 99, "close": 102}]
            },
            orders=orders,
        )

        row = outcome["outcomes"][0]
        self.assertEqual(row["actual_fill_price"], 100.5)
        self.assertEqual(row["slippage_pct"], 0.5)
        self.assertEqual(row["fees"], 12.0)

    def test_missing_next_session_stays_pending(self) -> None:
        outcome = build_preclose_outcome(
            decision={
                "decision_id": "pcr_3",
                "session_date": "2026-07-22",
                "candidates": [{"code": "005930", "preclose_price": 100.0}],
            },
            daily_rows_by_code={"005930": [{"date": "20260722", "close": 100}]},
            orders=[],
        )

        self.assertEqual(outcome["status"], "pending")
        self.assertEqual(outcome["observed_count"], 0)

    def test_outcome_artifact_uses_decision_session_name(self) -> None:
        with TemporaryDirectory() as temp_dir:
            target = save_preclose_outcome(
                {"decision_id": "pcr_4", "session_date": "2026-07-22", "status": "complete"},
                root=Path(temp_dir),
            )

            self.assertEqual(target.name, "2026-07-22.outcome.json")
            self.assertTrue(target.is_file())


if __name__ == "__main__":
    unittest.main()
