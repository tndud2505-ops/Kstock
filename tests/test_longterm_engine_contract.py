from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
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
        live_execution_enabled: bool = False,
        now: datetime | None = None,
        current_prices: dict[str, float] | None = None,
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
        inferred_prices = {
            str(row.get("code") or "").strip().upper(): float(row.get("close") or 0.0)
            for row in list(payload.get("candidates") or [])
            if isinstance(row, dict) and str(row.get("code") or "").strip() and float(row.get("close") or 0.0) > 0.0
        }
        price_map = dict(inferred_prices if current_prices is None else current_prices)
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
            live_execution_enabled=live_execution_enabled,
            runtime_commit_hash="test-runtime-commit",
            now_provider=lambda: now or datetime(2026, 7, 1, 9, 1, tzinfo=timezone(timedelta(hours=9))),
            current_price_provider=lambda codes: {
                code: price_map[code]
                for code in codes
                if code in price_map
            },
        )

    def test_default_state_is_stopped_and_board_refresh_does_not_start_engine(self) -> None:
        service = self._build_service()

        state = service.get_state()

        self.assertEqual(state["engine_state"], "STOPPED")
        self.assertFalse(state["is_active"])
        self.assertEqual(state["strategy_scope"], "longterm")
        self.assertTrue(state["paper_only"])
        self.assertFalse(state["order_enabled"])
        self.assertFalse(state["live_trading_approved"])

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
        self.assertTrue(result["rebalance_plan"]["plan_id"])
        self.assertEqual(result["rebalance_plan"]["runtime_commit"], "test-runtime-commit")
        self.assertEqual(result["rebalance_plan"]["source_session_date"], "2026-06-30")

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
            live_execution_enabled=True,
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
            live_execution_enabled=True,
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

    def test_next_session_orders_fail_closed_without_explicit_live_execution_enablement(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [{"code": "005930", "paper_weight_pct": 10.0}],
                    }
                ]
            },
        }
        submitted: list[dict] = []
        service = self._build_service(
            board=board,
            submitter=lambda action: submitted.append(dict(action)) or {"ok": True, "status": "FILLED"},
        )
        service.start()
        service.run_close_cycle()

        result = service.run_next_session_orders()

        self.assertFalse(result["ran"])
        self.assertEqual(result["reason"], "longterm_live_execution_not_approved")
        self.assertEqual(submitted, [])

    def test_next_session_orders_are_idempotent_for_same_plan_action(self) -> None:
        submitted: list[dict] = []
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [{"code": "005930", "paper_weight_pct": 10.0}],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            live_execution_enabled=True,
            submitter=lambda action: submitted.append(dict(action)) or {
                "ok": True,
                "status": "SUBMITTED",
                "order_no": "A-1",
            },
        )
        service.start()
        service.run_close_cycle()

        first = service.run_next_session_orders()
        second = service.run_next_session_orders()

        self.assertEqual(first["submitted_count"], 1)
        self.assertEqual(second["submitted_count"], 0)
        self.assertEqual(second["skipped"][0]["reason"], "action_already_processed")
        self.assertEqual(len(submitted), 1)

    def test_next_session_orders_block_when_same_symbol_side_is_working(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [{"code": "005930", "paper_weight_pct": 10.0}],
                    }
                ]
            },
        }
        submitted: list[dict] = []
        service = self._build_service(
            board=board,
            orders=[
                {
                    "code": "005930",
                    "action": "BUY",
                    "status": "SUBMITTED",
                    "strategy_scope": "longterm",
                }
            ],
            live_execution_enabled=True,
            submitter=lambda action: submitted.append(dict(action)) or {"ok": True, "status": "SUBMITTED"},
        )
        service.start()
        service.run_close_cycle()

        result = service.run_next_session_orders()

        self.assertEqual(result["submitted_count"], 0)
        self.assertEqual(result["skipped"][0]["reason"], "working_order_exists")
        self.assertEqual(submitted, [])

    def test_same_session_order_execution_is_blocked(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [{"code": "005930", "paper_weight_pct": 10.0}],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            live_execution_enabled=True,
            now=datetime(2026, 6, 30, 18, 30, tzinfo=timezone(timedelta(hours=9))),
        )
        service.start()
        service.run_close_cycle()

        result = service.run_next_session_orders()

        self.assertFalse(result["ran"])
        self.assertEqual(result["reason"], "next_session_not_reached")

    def test_rejected_order_is_not_counted_as_submitted_and_is_not_retried(self) -> None:
        calls: list[dict] = []
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [{"code": "005930", "paper_weight_pct": 10.0}],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            live_execution_enabled=True,
            submitter=lambda action: calls.append(dict(action)) or {
                "ok": False,
                "status": "REJECTED",
                "reason": "price_guard",
            },
        )
        service.start()
        service.run_close_cycle()

        first = service.run_next_session_orders()
        second = service.run_next_session_orders()

        self.assertEqual(first["submitted_count"], 0)
        self.assertEqual(first["rejected_count"], 1)
        self.assertEqual(second["submitted_count"], 0)
        self.assertEqual(second["skipped"][0]["reason"], "action_already_processed")
        self.assertEqual(len(calls), 1)

    def test_next_session_buy_requires_a_current_price(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [{"code": "005930", "paper_weight_pct": 10.0}],
                    }
                ]
            },
        }
        submitted: list[dict] = []
        service = self._build_service(
            board=board,
            live_execution_enabled=True,
            current_prices={},
            submitter=lambda action: submitted.append(dict(action)) or {"ok": True, "status": "FILLED"},
        )
        service.start()
        service.run_close_cycle()

        result = service.run_next_session_orders()

        self.assertEqual(result["submitted_count"], 0)
        self.assertEqual(result["skipped"][0]["reason"], "current_price_unavailable")
        self.assertEqual(submitted, [])

    def test_next_session_buy_blocks_price_more_than_three_pct_above_close_reference(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [{"code": "005930", "paper_weight_pct": 10.0}],
                    }
                ]
            },
        }
        submitted: list[dict] = []
        service = self._build_service(
            board=board,
            live_execution_enabled=True,
            current_prices={"005930": 82_500},
            submitter=lambda action: submitted.append(dict(action)) or {"ok": True, "status": "FILLED"},
        )
        service.start()
        service.run_close_cycle()

        result = service.run_next_session_orders()

        self.assertEqual(result["submitted_count"], 0)
        self.assertEqual(result["skipped"][0]["reason"], "price_above_next_session_guard")
        self.assertEqual(submitted, [])

    def test_next_session_buy_carries_current_and_max_price_to_order_submitter(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [{"code": "005930", "paper_weight_pct": 10.0}],
                    }
                ]
            },
        }
        submitted: list[dict] = []
        service = self._build_service(
            board=board,
            live_execution_enabled=True,
            current_prices={"005930": 81_000},
            submitter=lambda action: submitted.append(dict(action)) or {"ok": True, "status": "FILLED"},
        )
        service.start()
        service.run_close_cycle()

        result = service.run_next_session_orders()

        self.assertEqual(result["submitted_count"], 1)
        self.assertEqual(submitted[0]["current_price"], 81_000)
        self.assertEqual(submitted[0]["max_buy_price"], 82_400)


if __name__ == "__main__":
    unittest.main()
