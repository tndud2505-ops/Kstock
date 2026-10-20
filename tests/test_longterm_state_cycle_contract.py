from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.longterm.rebalance_logic_domain import build_rebalance_plan
from domains.longterm.research_service_application import LongTermResearchService
from domains.longterm.state_cycle_domain import (
    classify_industry_state,
    classify_trade_decision,
    industry_state_label,
)


class LongTermStateCycleContractTests(unittest.TestCase):
    def _service(self) -> LongTermResearchService:
        return LongTermResearchService(
            daily_cache_dir=ROOT / "cache" / "daily",
            taxonomy_path=None,
            theme_taxonomy_path=None,
            news_topic_taxonomy_path=None,
            issue_policy_path=None,
        )

    def test_rebalance_plan_defaults_to_checked_in_proportional_budget(self) -> None:
        board = {
            "generated_at": "2026-07-10T14:30:00+09:00",
            "candidates": [],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "label": "quality_core_monthly",
                        "rebalance_interval": "daily_close_review_next_session_execution",
                        "max_single_weight_pct": 10.0,
                        "allocations": [],
                    }
                ]
            },
        }

        plan = build_rebalance_plan(
            board=board,
            positions=[],
            total_equity_krw=10_000_000.0,
            available_cash_krw=10_000_000.0,
        )

        self.assertEqual(plan["engine_budget_pct"], 9.75)
        self.assertEqual(plan["budget_krw"], 975_000.0)

    def test_scenario_review_allocates_only_buy_states_and_sizes_turnaround_smaller(self) -> None:
        service = self._service()

        payload = {
            "candidates": [
                {
                    "code": "111111",
                    "name": "Uptrend Strong",
                    "sector": "display",
                    "review_bucket": "core_review",
                    "longterm_score": 82.0,
                    "risk_flags": [],
                    "data_quality": "daily_cache",
                    "industry_state": "uptrend",
                    "industry_state_label": "상승 추세",
                    "stock_state": "strong",
                    "stock_state_label": "종목 강함",
                    "trade_decision": "buy_or_hold",
                },
                {
                    "code": "222222",
                    "name": "Turnaround Confirmed",
                    "sector": "steel",
                    "review_bucket": "watch_review",
                    "longterm_score": 79.0,
                    "risk_flags": [],
                    "data_quality": "daily_cache",
                    "industry_state": "turnaround",
                    "industry_state_label": "전환 초입",
                    "stock_state": "recovery_confirmed",
                    "stock_state_label": "종목 회복 확인",
                    "trade_decision": "small_new_buy",
                },
                {
                    "code": "333333",
                    "name": "Recovery Synchronized",
                    "sector": "semiconductor",
                    "review_bucket": "watch_review",
                    "longterm_score": 77.0,
                    "risk_flags": [],
                    "data_quality": "daily_cache",
                    "industry_state": "recovery",
                    "industry_state_label": "회복 진행",
                    "stock_state": "synchronized",
                    "stock_state_label": "종목 동행",
                    "trade_decision": "buy_or_add",
                },
                {
                    "code": "444444",
                    "name": "Mixed Watch",
                    "sector": "shipping",
                    "review_bucket": "core_review",
                    "longterm_score": 91.0,
                    "risk_flags": [],
                    "data_quality": "daily_cache",
                    "industry_state": "mixed",
                    "industry_state_label": "혼조 구간",
                    "stock_state": "mixed",
                    "stock_state_label": "관찰",
                    "trade_decision": "watch_only",
                },
                {
                    "code": "555555",
                    "name": "Cooling Trim",
                    "sector": "battery",
                    "review_bucket": "core_review",
                    "longterm_score": 88.0,
                    "risk_flags": [],
                    "data_quality": "daily_cache",
                    "industry_state": "cooling",
                    "industry_state_label": "과열 후 둔화",
                    "stock_state": "cooling_weakness",
                    "stock_state_label": "최근 둔화",
                    "trade_decision": "trim_hold",
                },
                {
                    "code": "666666",
                    "name": "Weak Exit",
                    "sector": "auto",
                    "review_bucket": "core_review",
                    "longterm_score": 95.0,
                    "risk_flags": [],
                    "data_quality": "daily_cache",
                    "industry_state": "weak",
                    "industry_state_label": "약세 지속",
                    "stock_state": "weak",
                    "stock_state_label": "약세",
                    "trade_decision": "exit",
                },
            ],
            "portfolio_review": {"warnings": []},
            "snapshot_stale": False,
            "research_stale": False,
        }

        review = service._build_scenario_review(payload)
        primary = review["scenarios"][0]
        codes = [item["code"] for item in primary["allocations"]]
        weights = {item["code"]: item["paper_weight_pct"] for item in primary["allocations"]}

        self.assertEqual(codes, ["111111", "222222", "333333"])
        self.assertLess(weights["222222"], weights["111111"])
        self.assertEqual(weights["111111"], weights["333333"])

    def test_scenario_review_caps_soft_risk_and_excludes_hard_risk(self) -> None:
        service = self._service()
        payload = {
            "candidates": [
                {
                    "code": "111111",
                    "name": "Clear",
                    "sector": "display",
                    "review_bucket": "core_review",
                    "longterm_score": 82.0,
                    "risk_flags": [],
                    "data_quality": "daily_cache",
                    "trade_decision": "buy_or_add",
                },
                {
                    "code": "222222",
                    "name": "Soft review",
                    "sector": "steel",
                    "review_bucket": "risk_review",
                    "longterm_score": 80.0,
                    "risk_flags": ["high_drawdown_6m", "high_volatility_60d"],
                    "data_quality": "daily_cache",
                    "trade_decision": "buy_or_add",
                },
                {
                    "code": "333333",
                    "name": "Hard risk",
                    "sector": "semiconductor",
                    "review_bucket": "risk_review",
                    "longterm_score": 90.0,
                    "risk_flags": ["thin_volume"],
                    "data_quality": "daily_cache",
                    "trade_decision": "buy_or_add",
                },
            ],
            "portfolio_review": {"warnings": []},
            "snapshot_stale": False,
            "research_stale": False,
        }

        primary = service._build_scenario_review(payload)["scenarios"][0]
        allocations = {
            item["code"]: item for item in primary["allocations"]
        }

        self.assertEqual(set(allocations), {"111111", "222222"})
        self.assertEqual(allocations["222222"]["scenario_risk_tier"], "soft_review")
        self.assertEqual(
            allocations["222222"]["scenario_soft_risk_flags"],
            ["high_drawdown_6m", "high_volatility_60d"],
        )
        self.assertLess(
            allocations["222222"]["paper_weight_pct"],
            allocations["111111"]["paper_weight_pct"],
        )
        self.assertEqual(primary["excluded_counts"]["hard_risk_flags"], 1)

    def test_backend_industry_classifier_matches_ui_cycle_examples(self) -> None:
        source = (ROOT / "ui-shared" / "utils" / "longTermIndustryStates.ts").read_text(encoding="utf-8")
        state_blocks = re.findall(r'"([^"]+)":\s*\{(.*?)exampleConfirmations:\s*\{([^}]+)\}', source, re.S)

        self.assertTrue(state_blocks)
        for label, body, confirmation_source in state_blocks:
            returns_match = re.search(r"exampleReturns:\s*\[([^\]]+)\]", body)
            self.assertIsNotNone(returns_match, f"{label} must keep exampleReturns")
            assert returns_match is not None
            returns = [float(value.strip()) for value in returns_match.group(1).split(",")]
            confirmations = {
                key.strip(): float(value.strip())
                for key, value in (item.split(":") for item in confirmation_source.split(","))
            }
            return_3m, return_6m, return_12m, return_1m, return_5d = returns
            state = classify_industry_state(
                return_5d=return_5d,
                return_1m=return_1m,
                return_3m=return_3m,
                return_6m=return_6m,
                return_12m=return_12m,
                persistence_score=confirmations.get("persistenceScore"),
                turnaround_score=confirmations.get("turnaroundScore"),
                leader_ratio=confirmations.get("leaderRatio"),
                leader_count=confirmations.get("leaderCount"),
            )
            self.assertEqual(label, industry_state_label(state))

    def test_trade_decision_matrix_covers_all_operator_cycle_rules(self) -> None:
        cases = [
            ("상승 추세", "uptrend", "strong", "buy_or_hold", "보유 유지 또는 신규 편입"),
            ("전환 초입", "turnaround", "recovery_confirmed", "small_new_buy", "소규모 신규 편입"),
            ("회복 진행", "recovery", "synchronized", "buy_or_add", "신규 편입/추가"),
            ("혼조 구간", "mixed", "mixed", "watch_only", "관찰만"),
            ("과열 후 둔화", "cooling", "cooling_weakness", "trim_hold", "신규 금지, 필요시 비중 축소"),
            ("약세 지속", "weak", "weak", "exit", "청산 또는 신규 금지"),
        ]

        for label, industry_state, stock_state, expected, _ in cases:
            with self.subTest(label=label):
                self.assertEqual(
                    classify_trade_decision(industry_state=industry_state, stock_state=stock_state),
                    expected,
                )

    def test_rebalance_plan_holds_existing_mixed_state_position_instead_of_forcing_exit(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "source_session_date": "2026-06-30",
            "candidates": [
                {
                    "code": "444444",
                    "name": "Mixed Watch",
                    "sector": "shipping",
                    "trade_decision": "watch_only",
                    "industry_state": "mixed",
                    "stock_state": "mixed",
                    "close": 12000,
                }
            ],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "label": "quality_core_monthly",
                        "rebalance_interval": "daily_close_review_next_session_execution",
                        "max_single_weight_pct": 10.0,
                        "allocations": [],
                    }
                ]
            },
        }

        plan = build_rebalance_plan(
            board=board,
            positions=[
                {
                    "code": "444444",
                    "name": "Mixed Watch",
                    "qty": 9,
                    "avg_price": 11800,
                    "current_price": 12000,
                    "strategy_scope": "longterm",
                    "group_key": "shipping",
                }
            ],
            total_equity_krw=10_000_000.0,
            available_cash_krw=4_000_000.0,
        )

        action = next(item for item in plan["actions"] if item["code"] == "444444")
        self.assertEqual(action["action"], "HOLD_NO_ADD")
        self.assertEqual(action["reason"], "watch_only_state")

    def test_rebalance_plan_trims_existing_cooling_state_position_without_allowing_new_buy(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "source_session_date": "2026-06-30",
            "candidates": [
                {
                    "code": "555555",
                    "name": "Cooling Trim",
                    "sector": "battery",
                    "trade_decision": "trim_hold",
                    "price_trim_confirmed": True,
                    "return_5d_pct": -2.0, "return_1m_pct": -3.0, "return_3m_pct": 1.0,
                    "price_as_of_date": "2026-06-30", "feature_as_of_date": "2026-06-30",
                    "industry_state": "cooling",
                    "stock_state": "cooling_weakness",
                    "close": 25000,
                }
            ],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "label": "quality_core_monthly",
                        "rebalance_interval": "daily_close_review_next_session_execution",
                        "max_single_weight_pct": 10.0,
                        "allocations": [],
                    }
                ]
            },
        }

        plan = build_rebalance_plan(
            board=board,
            positions=[
                {
                    "code": "555555",
                    "name": "Cooling Trim",
                    "qty": 10,
                    "avg_price": 24500,
                    "current_price": 25000,
                    "holding_sessions": 20,
                    "strategy_scope": "longterm",
                    "group_key": "battery",
                }
            ],
            total_equity_krw=10_000_000.0,
            available_cash_krw=4_000_000.0,
        )

        action = next(item for item in plan["actions"] if item["code"] == "555555")
        self.assertEqual(action["action"], "SELL")
        self.assertEqual(action["qty"], 5)
        self.assertEqual(action["reason"], "state_trim_reduce")

    def test_rebalance_plan_exits_existing_weak_state_position(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "source_session_date": "2026-06-30",
            "candidates": [
                {
                    "code": "666666",
                    "name": "Weak Exit",
                    "sector": "auto",
                    "trade_decision": "exit",
                    "price_exit_confirmed": True,
                    "return_5d_pct": -2.0, "return_1m_pct": -3.0, "return_3m_pct": 1.0,
                    "price_as_of_date": "2026-06-30", "feature_as_of_date": "2026-06-30",
                    "industry_state": "weak",
                    "stock_state": "weak",
                    "close": 18000,
                }
            ],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "label": "quality_core_monthly",
                        "rebalance_interval": "daily_close_review_next_session_execution",
                        "max_single_weight_pct": 10.0,
                        "allocations": [],
                    }
                ]
            },
        }

        plan = build_rebalance_plan(
            board=board,
            positions=[
                {
                    "code": "666666",
                    "name": "Weak Exit",
                    "qty": 7,
                    "avg_price": 18200,
                    "current_price": 18000,
                    "holding_sessions": 20,
                    "strategy_scope": "longterm",
                    "group_key": "auto",
                }
            ],
            total_equity_krw=10_000_000.0,
            available_cash_krw=4_000_000.0,
        )

        action = next(item for item in plan["actions"] if item["code"] == "666666")
        self.assertEqual(action["action"], "SELL")
        self.assertEqual(action["qty"], 7)
        self.assertEqual(action["reason"], "state_exit")


if __name__ == "__main__":
    unittest.main()
