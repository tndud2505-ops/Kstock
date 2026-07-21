import sys
import unittest
from datetime import datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_WEB_SHELL_SERVICE_PATH = ROOT / "platform" / "api" / "web_shell_service.py"
_WEB_SHELL_SERVICE_SPEC = spec_from_file_location("kiwom_web_shell_service_operator_metrics", _WEB_SHELL_SERVICE_PATH)
if _WEB_SHELL_SERVICE_SPEC is None or _WEB_SHELL_SERVICE_SPEC.loader is None:
    raise RuntimeError(f"Unable to load WebShellService from {_WEB_SHELL_SERVICE_PATH}")
_WEB_SHELL_SERVICE_MODULE = module_from_spec(_WEB_SHELL_SERVICE_SPEC)
_WEB_SHELL_SERVICE_SPEC.loader.exec_module(_WEB_SHELL_SERVICE_MODULE)
_position_management_metrics = _WEB_SHELL_SERVICE_MODULE._position_management_metrics
_trade_setup_priority = _WEB_SHELL_SERVICE_MODULE._trade_setup_priority

KST = timezone(timedelta(hours=9))


class AutoTradeOperatorMetricsTests(unittest.TestCase):
    def test_trade_setup_priority_prefers_pullback_then_breakout_then_rebound(self) -> None:
        self.assertLess(_trade_setup_priority("pullback"), _trade_setup_priority("breakout"))
        self.assertLess(_trade_setup_priority("breakout"), _trade_setup_priority("rebound"))

    def test_position_management_metrics_focus_on_deployment_retention_and_rotation(self) -> None:
        now = datetime(2026, 6, 1, 11, 30, tzinfo=KST)
        positions = [
            {
                "code": "005930",
                "qty": 5,
                "avg_price": 100.0,
                "current_price": 110.0,
                "opened_at": (now - timedelta(minutes=90)).isoformat(timespec="seconds"),
                "partial_taken": True,
                "peak_qty": 10,
            },
            {
                "code": "000660",
                "qty": 4,
                "avg_price": 200.0,
                "current_price": 190.0,
                "opened_at": (now - timedelta(minutes=40)).isoformat(timespec="seconds"),
                "partial_taken": False,
                "peak_qty": 4,
            },
        ]
        orders_today = [
            {
                "ts": "2026-06-01T10:10:00+09:00",
                "action": "BUY",
                "code": "005930",
                "qty": 10,
                "price": 100.0,
                "realized_pnl": 0.0,
                "status": "FILLED",
            },
            {
                "ts": "2026-06-01T11:00:00+09:00",
                "action": "SELL",
                "code": "005930",
                "qty": 5,
                "price": 110.0,
                "realized_pnl": 50.0,
                "status": "FILLED",
            },
            {
                "ts": "2026-06-01T11:05:00+09:00",
                "action": "SELL",
                "code": "002220",
                "qty": 1,
                "price": 0.0,
                "realized_pnl": 0.0,
                "status": "LIVE_SUBMIT_BLOCKED",
                "metadata": {
                    "blockers": ["active gateway order intent already exists"],
                },
            },
        ]

        metrics = _position_management_metrics(
            positions=positions,
            orders_today=orders_today,
            account_equity=2_000.0,
            now=now,
        )

        self.assertEqual(metrics["total_deployed_capital"], 1300.0)
        self.assertAlmostEqual(metrics["total_deployed_ratio"], 0.65, places=4)
        self.assertAlmostEqual(metrics["winner_avg_hold_minutes"], 90.0, places=2)
        self.assertAlmostEqual(metrics["residual_retention_ratio"], 0.5, places=4)
        self.assertAlmostEqual(metrics["gross_turnover_today"], 1550.0, places=4)
        self.assertAlmostEqual(metrics["rotation_efficiency_pct"], (50.0 / 1550.0) * 100.0, places=4)
        self.assertEqual(metrics["blocked_active_sell_intent_count"], 1)
        self.assertEqual(metrics["blocked_active_sell_codes"], ["002220"])


if __name__ == "__main__":
    unittest.main()
