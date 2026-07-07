from __future__ import annotations

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.longterm.engine_service_application import LongTermEngineService


class LongTermEngineContractTests(unittest.TestCase):
    def _build_service(
        self,
        *,
        board: dict | None = None,
        positions: list[dict] | None = None,
        orders: list[dict] | None = None,
        total_equity_krw: float = 10_000_000.0,
        available_cash_krw: float = 4_000_000.0,
        submitter=None,
    ) -> LongTermEngineService:
        payload = board or {
            "generated_at": "2026-06-30T18:10:00+09:00",
            "freshness_status": "fresh",
            "candidates": [],
            "scenario_review": {"scenarios": []},
        }
        submitted: list[dict] = []
        order_submitter = submitter or (lambda action: submitted.append(dict(action)) or {
            "ok": True,
            "action": action.get("action"),
            "code": action.get("code"),
            "qty": action.get("qty"),
            "status": "FILLED",
            "strategy_scope": action.get("strategy_scope"),
        })
        temp_dir = TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        return LongTermEngineService(
            board_loader=lambda force_refresh=False: payload,
            positions_provider=lambda: list(positions or []),
            orders_provider=lambda: list(orders or []),
            account_context_provider=lambda: {
                "total_equity_krw": total_equity_krw,
                "available_cash_krw": available_cash_krw,
            },
            order_submitter=order_submitter,
            state_path=Path(temp_dir.name) / "longterm_engine_state.json",
        )

    def test_default_state_is_stopped_and_board_refresh_does_not_start_engine(self) -> None:
        service = self._build_service()

        state = service.get_state()

        self.assertEqual(state["engine_state"], "STOPPED")
        self.assertFalse(state["is_active"])
        self.assertEqual(state["strategy_scope"], "longterm")

    def test_close_cycle_builds_next_session_rebalance_plan_from_core_allocations(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [
                {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "sector": "semiconductor",
                    "review_bucket": "core_review",
                    "longterm_score": 82.0,
                    "data_quality": "daily_cache",
                    "risk_flags": [],
                    "close": 80_000,
                }
            ],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "label": "quality_core_monthly",
                        "rebalance_interval": "monthly_review_only",
                        "max_positions": 10,
                        "max_single_weight_pct": 10.0,
                        "max_sector_weight_pct": 30.0,
                        "allocations": [
                            {
                                "code": "005930",
                                "name": "Samsung Electronics",
                                "sector": "semiconductor",
                                "review_bucket": "core_review",
                                "paper_weight_pct": 10.0,
                                "risk_flags": [],
                                "data_quality": "daily_cache",
                            }
                        ],
                    }
                ]
            },
        }
        service = self._build_service(board=board, positions=[])
        service.start()

        result = service.run_close_cycle()

        self.assertEqual(result["engine_state"], "READY_FOR_NEXT_SESSION")
        self.assertEqual(result["rebalance_plan"]["actions"][0]["action"], "BUY")
        self.assertEqual(result["rebalance_plan"]["actions"][0]["strategy_scope"], "longterm")

    def test_close_cycle_skips_buy_when_symbol_is_owned_by_other_strategy_scope(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [
                {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "sector": "semiconductor",
                    "review_bucket": "core_review",
                    "longterm_score": 82.0,
                    "data_quality": "daily_cache",
                    "risk_flags": [],
                    "close": 80_000,
                }
            ],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "label": "quality_core_monthly",
                        "rebalance_interval": "monthly_review_only",
                        "max_positions": 10,
                        "max_single_weight_pct": 10.0,
                        "max_sector_weight_pct": 30.0,
                        "allocations": [
                            {
                                "code": "005930",
                                "name": "Samsung Electronics",
                                "sector": "semiconductor",
                                "review_bucket": "core_review",
                                "paper_weight_pct": 10.0,
                                "risk_flags": [],
                                "data_quality": "daily_cache",
                            }
                        ],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            positions=[{"code": "005930", "qty": 3, "avg_price": 79000, "strategy_scope": "shortterm"}],
        )
        service.start()

        result = service.run_close_cycle()

        action = result["rebalance_plan"]["actions"][0]
        self.assertEqual(result["rebalance_plan"]["actionable_count"], 0)
        self.assertEqual(action["action"], "SKIP")
        self.assertEqual(action["reason"], "symbol_owned_by_other_strategy_scope")
        self.assertEqual(action["conflicting_strategy_scope"], "shortterm")

    def test_next_session_orders_only_submit_longterm_owned_delta(self) -> None:
        submitted: list[dict] = []
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [
                {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "sector": "semiconductor",
                    "review_bucket": "core_review",
                    "longterm_score": 82.0,
                    "data_quality": "daily_cache",
                    "risk_flags": [],
                    "close": 80_000,
                }
            ],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "label": "quality_core_monthly",
                        "rebalance_interval": "monthly_review_only",
                        "max_positions": 10,
                        "max_single_weight_pct": 10.0,
                        "max_sector_weight_pct": 30.0,
                        "allocations": [
                            {
                                "code": "005930",
                                "name": "Samsung Electronics",
                                "sector": "semiconductor",
                                "review_bucket": "core_review",
                                "paper_weight_pct": 10.0,
                                "risk_flags": [],
                                "data_quality": "daily_cache",
                            }
                        ],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            positions=[
                {"code": "000660", "qty": 15, "avg_price": 120000, "strategy_scope": "shortterm"},
                {"code": "005930", "qty": 2, "avg_price": 79000, "strategy_scope": "longterm"},
            ],
            total_equity_krw=12_000_000.0,
            available_cash_krw=6_000_000.0,
            submitter=lambda action: submitted.append(dict(action)) or {
                "ok": True,
                "status": "FILLED",
                "code": action["code"],
                "qty": action["qty"],
                "action": action["action"],
                "strategy_scope": action["strategy_scope"],
            },
        )
        service.start()
        service.run_close_cycle()

        result = service.run_next_session_orders()

        self.assertEqual(result["submitted_count"], 1)
        self.assertEqual(submitted[0]["strategy_scope"], "longterm")
        self.assertEqual(submitted[0]["code"], "005930")

    def test_next_session_orders_skip_buy_when_symbol_becomes_owned_by_other_strategy_scope(self) -> None:
        submitted: list[dict] = []
        positions: list[dict] = []
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [
                {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "sector": "semiconductor",
                    "review_bucket": "core_review",
                    "longterm_score": 82.0,
                    "data_quality": "daily_cache",
                    "risk_flags": [],
                    "close": 80_000,
                }
            ],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "label": "quality_core_monthly",
                        "rebalance_interval": "monthly_review_only",
                        "max_positions": 10,
                        "max_single_weight_pct": 10.0,
                        "max_sector_weight_pct": 30.0,
                        "allocations": [
                            {
                                "code": "005930",
                                "name": "Samsung Electronics",
                                "sector": "semiconductor",
                                "review_bucket": "core_review",
                                "paper_weight_pct": 10.0,
                                "risk_flags": [],
                                "data_quality": "daily_cache",
                            }
                        ],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            positions=positions,
            total_equity_krw=12_000_000.0,
            available_cash_krw=6_000_000.0,
            submitter=lambda action: submitted.append(dict(action)) or {
                "ok": True,
                "status": "FILLED",
                "code": action["code"],
                "qty": action["qty"],
                "action": action["action"],
                "strategy_scope": action["strategy_scope"],
            },
        )
        service.start()
        service.run_close_cycle()
        positions.append({"code": "005930", "qty": 2, "avg_price": 79000, "strategy_scope": "shortterm"})

        result = service.run_next_session_orders()

        self.assertEqual(submitted, [])
        self.assertEqual(result["submitted_count"], 0)
        self.assertEqual(result["skipped_count"], 1)
        self.assertEqual(result["skipped"][0]["reason"], "symbol_owned_by_other_strategy_scope")
        self.assertEqual(result["skipped"][0]["conflicting_strategy_scope"], "shortterm")


if __name__ == "__main__":
    unittest.main()
