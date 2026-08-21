from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.check_trading_api_auth_health import evaluate_auth_health


ROOT = Path(__file__).resolve().parents[1]


def _gateway(*, error: str | None = None, connected: bool = False) -> dict:
    return {"connected": connected, "last_gateway_error": error}


def _strategy(*, engine_state: str = "PAUSED", pending: int = 0) -> dict:
    return {"engine_state": engine_state, "pending_orders_count": pending}


class TradingApiAuthHealthTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 8, 7, 0, 0, tzinfo=timezone.utc)
        self.liveness = {"ok": True}

    def test_normal_auth_never_requests_restart(self) -> None:
        code, report, state, restart = evaluate_auth_health(
            liveness=self.liveness,
            gateway=_gateway(connected=True),
            strategy=_strategy(),
            auto_restart_enabled=True,
            now=self.now,
        )
        self.assertEqual(code, 0)
        self.assertEqual(report["status"], "auth_ready")
        self.assertEqual(state["consecutive_8005"], 0)
        self.assertFalse(restart)

    def test_three_consecutive_8005_failures_request_one_safe_restart(self) -> None:
        state: dict = {}
        for offset in (0, 60, 120):
            code, report, state, restart = evaluate_auth_health(
                liveness=self.liveness,
                gateway=_gateway(error="Kiwoom error 8005"),
                strategy=_strategy(engine_state="PAUSED", pending=0),
                previous_state=state,
                auto_restart_enabled=True,
                now=self.now + timedelta(seconds=offset),
            )
        self.assertEqual(code, 1)
        self.assertEqual(report["status"], "docker_restart_requested")
        self.assertEqual(len(state["restart_attempts"]), 1)
        self.assertTrue(restart)

    def test_single_8005_waits_for_confirmation(self) -> None:
        code, report, state, restart = evaluate_auth_health(
            liveness=self.liveness,
            gateway=_gateway(error="8005"),
            strategy=_strategy(),
            auto_restart_enabled=True,
            now=self.now,
        )
        self.assertEqual(code, 1)
        self.assertEqual(report["status"], "waiting_for_consecutive_confirmation")
        self.assertEqual(state["consecutive_8005"], 1)
        self.assertFalse(restart)

    def test_working_order_or_running_engine_blocks_restart(self) -> None:
        previous = {
            "consecutive_8005": 2,
            "last_8005_at": (self.now - timedelta(seconds=60)).isoformat(),
        }
        for strategy in (
            _strategy(engine_state="PAUSED", pending=1),
            _strategy(engine_state="RUNNING", pending=0),
        ):
            code, report, _state, restart = evaluate_auth_health(
                liveness=self.liveness,
                gateway=_gateway(error="8005"),
                strategy=strategy,
                previous_state=previous,
                auto_restart_enabled=True,
                now=self.now,
            )
            self.assertEqual(code, 1)
            self.assertEqual(report["status"], "restart_blocked_by_runtime_state")
            self.assertFalse(restart)

    def test_operator_or_deploy_brake_suppresses_restart(self) -> None:
        previous = {
            "consecutive_8005": 2,
            "last_8005_at": (self.now - timedelta(seconds=60)).isoformat(),
        }
        code, report, _state, restart = evaluate_auth_health(
            liveness=self.liveness,
            gateway=_gateway(error="8005"),
            strategy=_strategy(),
            previous_state=previous,
            scheduler_pause_engaged=True,
            auto_restart_enabled=True,
            now=self.now,
        )
        self.assertEqual(code, 0)
        self.assertEqual(report["status"], "restart_suppressed_by_brake")
        self.assertFalse(restart)

    def test_restart_cooldown_and_daily_limit_are_fail_closed(self) -> None:
        previous = {
            "consecutive_8005": 2,
            "last_8005_at": (self.now - timedelta(seconds=60)).isoformat(),
            "restart_attempts": [(self.now - timedelta(minutes=2)).isoformat()],
        }
        _code, report, _state, restart = evaluate_auth_health(
            liveness=self.liveness,
            gateway=_gateway(error="8005"),
            strategy=_strategy(),
            previous_state=previous,
            auto_restart_enabled=True,
            now=self.now,
        )
        self.assertEqual(report["status"], "restart_cooldown")
        self.assertFalse(restart)

        previous["restart_attempts"] = [
            (self.now - timedelta(hours=hour)).isoformat() for hour in (1, 2, 3, 4)
        ]
        _code, report, _state, restart = evaluate_auth_health(
            liveness=self.liveness,
            gateway=_gateway(error="8005"),
            strategy=_strategy(),
            previous_state=previous,
            auto_restart_enabled=True,
            now=self.now,
        )
        self.assertEqual(report["status"], "restart_limit_reached")
        self.assertFalse(restart)

    def test_compose_uses_bounded_auth_health_guard(self) -> None:
        compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        trading = compose.split("  trading-api:", 1)[1].split(
            "  morning-pipeline:", 1
        )[0]
        self.assertIn("scripts/check_trading_api_auth_health.py", trading)
        self.assertIn("--auto-restart", trading)
        self.assertIn("--consecutive-threshold", trading)
        self.assertIn("--restart-cooldown-seconds", trading)
        self.assertIn("--max-restarts-24h", trading)

    def test_probe_uses_lightweight_autotrade_control_receipt(self) -> None:
        content = (ROOT / "scripts" / "check_trading_api_auth_health.py").read_text(
            encoding="utf-8"
        )
        main_body = content.split("def main(", 1)[1]
        self.assertIn('fetch("strategy", "/api/autotrade/control-state")', main_body)
        self.assertNotIn('fetch("strategy", "/api/autotrade/state")', main_body)


if __name__ == "__main__":
    unittest.main()
