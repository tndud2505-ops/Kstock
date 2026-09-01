import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.analysis_gateway.view_models_domain import AutoTradeCandidateView
from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.execution_service_application import ExecutionService
from domains.execution.order_store_infra import OrderStore
from domains.position.position_service_application import PositionService
from domains.position.position_store_infra import PositionStore
from domains.risk.risk_service_application import RiskService

_KST = timezone(timedelta(hours=9))


class IntradayExecutionStrategyTests(unittest.TestCase):
    def _make_service(self, root: Path) -> ExecutionService:
        return ExecutionService(
            position_service=PositionService(PositionStore(root / "positions.json")),
            risk_service=RiskService(),
            order_store=OrderStore(root / "orders.json"),
            state_store=AutoTradeStateStore(root / "autotrade_state.json"),
        )

    def test_trailing_stop_exits_remaining_position_after_partial_take(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            service = self._make_service(root)
            service.start("paper")
            service.position_service.upsert_buy(
                code="108320",
                name="LX세미콘",
                group_key="semiconductor",
                qty=2,
                price=100.0,
                stop_loss=92.0,
                target_1=110.0,
                target_2=130.0,
                strategy_scope="shortterm",
            )
            service.position_service.merge_strategy_contexts(
                {
                    "108320": {
                        "partial_taken": True,
                        "atr": 2.0,
                        "highest_price": 120.0,
                    }
                }
            )

            actions = service.monitor_and_sell(
                current_price_by_code={"108320": 117.8},
                now=datetime(2026, 5, 15, 13, 10, tzinfo=_KST),
            )

            self.assertEqual(len(actions), 1)
            self.assertEqual(actions[0]["action"], "SELL_ALL")
            self.assertEqual(actions[0]["reason"], "trailing_stop")
            self.assertIsNone(service.position_service.get_position("108320"))
            self.assertEqual(
                service.order_store.list_recent(1)[0]["strategy_scope"],
                "shortterm",
            )

    def test_preclose_pullback_entry_allows_discounted_half_size_buy(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            candidate = AutoTradeCandidateView(
                code="005850",
                name="에스엘",
                group_key="auto",
                signal_state="BULLISH_CANDIDATE",
                pattern_name="UP_CHANNEL",
                total_score=68.0,
                rs_score=67.0,
                quality_score=66.0,
                trade_setup="pullback",
                execution_status="wait",
                entry_min=100.0,
                entry_max=102.0,
                stop_loss=95.0,
                target_1=110.0,
                target_2=116.0,
                risk_reward_1=1.8,
                risk_reward_2=2.6,
                warning_text="",
                suggested_position_pct=12.0,
                atr=2.0,
                gap20=1.0,
                vol_ratio=1.0,
            )

            regular_service = self._make_service(root / "regular")
            regular_service.start("paper")
            regular = regular_service.evaluate_and_buy(
                candidate=candidate,
                available_cash=2_000_000.0,
                account_equity=2_000_000.0,
                current_price=101.0,
                current_group_count=0,
                snapshot_age_minutes=15.0,
                actionable_candidates_count=5,
                top_candidate_score=68.0,
                now=datetime(2026, 5, 15, 14, 0, tzinfo=_KST),
            )

            preclose_service = self._make_service(root / "preclose")
            preclose_service.start("paper")
            setattr(candidate, "preclose_entry_ready", True)
            setattr(candidate, "preclose_decision_id", "pcr_test")
            setattr(candidate, "preclose_rank", 1)
            setattr(candidate, "snapshot_scanned_at", "2026-05-15T14:45:00+09:00")
            setattr(candidate, "preclose_price_at", "2026-05-15T14:49:30+09:00")
            preclose = preclose_service.evaluate_and_buy(
                candidate=candidate,
                available_cash=2_000_000.0,
                account_equity=2_000_000.0,
                current_price=99.4,
                current_group_count=0,
                snapshot_age_minutes=15.0,
                actionable_candidates_count=5,
                top_candidate_score=68.0,
                now=datetime(2026, 5, 15, 14, 50, tzinfo=_KST),
            )

            self.assertTrue(regular["ok"])
            self.assertTrue(preclose["ok"])
            self.assertEqual(
                preclose["qty"],
                max(
                    1,
                    int(
                        preclose["order_plan"]["preclose_original_qty"]
                        * preclose_service.config.preclose_entry_position_scale
                    ),
                ),
            )
            self.assertNotIn("entry_staging_policy", preclose["order_plan"])
            self.assertTrue(preclose.get("preclose_entry"))
            journal_row = preclose_service.order_store.list_recent(1)[0]
            self.assertEqual(journal_row["strategy_scope"], "shortterm")
            self.assertEqual(journal_row["entry_reason"], "preclose_current_price_rerank")
            self.assertEqual(journal_row["preclose_decision_id"], "pcr_test")
            self.assertEqual(journal_row["preclose_rank"], 1)
            self.assertEqual(
                preclose_service.position_service.get_position("005850")[
                    "strategy_scope"
                ],
                "shortterm",
            )

    def test_buy_window_closes_at_1520_boundary(self) -> None:
        service = RiskService()

        open_at_1510, reason_at_1510 = service.buy_window_status(
            now=datetime(2026, 5, 15, 15, 10, tzinfo=_KST),
        )
        closed_at_1520, reason_at_1520 = service.buy_window_status(
            now=datetime(2026, 5, 15, 15, 20, tzinfo=_KST),
        )
        closed_at_1521, reason_at_1521 = service.buy_window_status(
            now=datetime(2026, 5, 15, 15, 21, tzinfo=_KST),
        )

        self.assertTrue(open_at_1510)
        self.assertIsNone(reason_at_1510)
        self.assertFalse(closed_at_1520)
        self.assertEqual(reason_at_1520, "New buys stop at 15:20 KST.")
        self.assertFalse(closed_at_1521)
        self.assertEqual(reason_at_1521, "New buys stop at 15:20 KST.")

    def test_pre_submission_blocks_do_not_consume_daily_buy_limits(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            service = self._make_service(root)
            today = datetime.now(_KST).date().isoformat()
            for minute, status in enumerate(
                ("PREVIEW_BLOCKED", "ORDER_NOT_AUTHORIZED", "RISK_BLOCKED", "BLOCKED"),
                start=31,
            ):
                service.order_store.add(
                    {
                        "action": "BUY",
                        "code": "003650",
                        "qty": 19,
                        "price": 123100.0,
                        "reason": "rule_engine_buy",
                        "status": status,
                        "broker_mode": "real",
                        "fill_pending": False,
                        "ts": f"{today}T09:{minute}:33+09:00",
                    }
                )

            self.assertEqual(service._buy_count_today(code="003650"), 0)
            self.assertEqual(service._buy_count_today_total(), 0)
            self.assertEqual(service._trade_count_today_total(), 0)


if __name__ == "__main__":
    unittest.main()
