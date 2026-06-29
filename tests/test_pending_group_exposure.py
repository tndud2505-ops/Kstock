import sys
import tempfile
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.execution.order_store_infra import OrderStore
from domains.risk.risk_service_application import RiskService

_WEB_SHELL_SERVICE_PATH = ROOT / "platform" / "api" / "web_shell_service.py"
_WEB_SHELL_SERVICE_SPEC = spec_from_file_location("kiwom_web_shell_service_pending_group", _WEB_SHELL_SERVICE_PATH)
if _WEB_SHELL_SERVICE_SPEC is None or _WEB_SHELL_SERVICE_SPEC.loader is None:
    raise RuntimeError(f"Unable to load WebShellService from {_WEB_SHELL_SERVICE_PATH}")
_WEB_SHELL_SERVICE_MODULE = module_from_spec(_WEB_SHELL_SERVICE_SPEC)
_WEB_SHELL_SERVICE_SPEC.loader.exec_module(_WEB_SHELL_SERVICE_MODULE)
WebShellService = _WEB_SHELL_SERVICE_MODULE.WebShellService


class PendingGroupExposureTests(unittest.TestCase):
    def test_pending_buy_orders_count_toward_projected_group_exposure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            order_store.add(
                {
                    "action": "BUY",
                    "code": "000660",
                    "group_key": "semiconductor",
                    "qty": 1,
                    "price": 100_000.0,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                }
            )
            order_store.add(
                {
                    "action": "BUY",
                    "code": "042700",
                    "group_key": "semiconductor",
                    "qty": 1,
                    "price": 20_000.0,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                }
            )
            service = object.__new__(WebShellService)
            service.order_store = order_store

            count = WebShellService._pending_buy_group_count(service, group_key="semiconductor")

        self.assertEqual(count, 2)

    def test_runtime_candidate_preflight_counts_pending_group_buys(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            order_store.add(
                {
                    "action": "BUY",
                    "code": "042700",
                    "group_key": "semiconductor",
                    "qty": 1,
                    "price": 100_000.0,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                }
            )
            service = object.__new__(WebShellService)
            service.order_store = order_store
            service.position_service = SimpleNamespace(
                list_positions=lambda: [{"code": "000660", "group_key": "semiconductor"}],
                get_position=lambda _code: None,
            )
            service.execution_service = SimpleNamespace(
                _stop_loss_summary_today=lambda now=None: {
                    "daily_stop_loss_count": 0,
                    "recent_stop_loss_count": 0,
                    "stop_loss_symbol_count": 0,
                    "stop_loss_group_count": 0,
                },
                _portfolio_unrealized_pnl=lambda positions: 0.0,
                _buy_count_today_total=lambda: 0,
                _buy_count_today=lambda code: 0,
                _consecutive_stop_loss_count=lambda: 0,
                _has_pending_order=lambda code, action: False,
                config=SimpleNamespace(max_buys_per_symbol_per_day=1),
            )
            service.risk_service = RiskService()
            service._runtime_execution_status = lambda item: "wait"
            service._candidate_tier_for_runtime = lambda item: "priority"
            service._watch_level_for_candidate = lambda item: ("SLOW", "watch")

            decorated = WebShellService._decorate_candidate_for_runtime(
                service,
                {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "group_key": "semiconductor",
                    "trade_setup": "breakout",
                    "execution_status": "wait",
                    "entry_min": 99.0,
                    "entry_max": 101.0,
                    "stop_loss": 95.0,
                    "target_1": 110.0,
                    "risk_reward_1": 1.8,
                    "suggested_position_pct": 10.0,
                },
                mode="paper",
                available_cash=2_000_000.0,
                account_equity=2_000_000.0,
                price_map={"005930": 100.0},
                source_by_code={"005930": "snapshot"},
                buy_window_open=True,
                buy_gate_reason=None,
                snapshot_built_at=None,
                snapshot_scanned_at=None,
                context_watch_set={"categories": {}},
                context_feed={"status": "OFF", "reason": ""},
                live_group_context={},
                runtime_context={
                    "positions": [{"code": "000660", "group_key": "semiconductor"}],
                    "position_by_code": {},
                    "group_position_counts": {"semiconductor": 1},
                    "pending_buy_group_counts": {"semiconductor": 1},
                    "pending_buy_codes": {"042700"},
                    "buy_count_today_total": 0,
                    "buy_count_by_code": {},
                    "consecutive_stop_losses": 0,
                    "stop_loss_summary": {
                        "daily_stop_loss_count": 0,
                        "recent_stop_loss_count": 0,
                        "stop_loss_symbol_count": 0,
                        "stop_loss_group_count": 0,
                    },
                    "daily_unrealized_pnl": 0.0,
                    "daily_realized_pnl": 0.0,
                },
                context_brake_enabled=True,
            )

        self.assertEqual(decorated["pending_buy_group_count"], 1)
        self.assertEqual(decorated["current_group_count"], 2)
        self.assertIn("Group exposure limit reached.", decorated["preflight_blockers"])


if __name__ == "__main__":
    unittest.main()
