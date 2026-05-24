import sys
import unittest
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "platform"))

from api import web_shell_service


class _MemoryStateStore:
    def __init__(self, payload: dict) -> None:
        self.payload = dict(payload)

    def load(self) -> dict:
        return dict(self.payload)

    def save(self, payload: dict) -> None:
        self.payload = dict(payload)


class AutotradeStartScanRefreshTests(unittest.TestCase):
    def test_start_autofixable_blocker_detection(self) -> None:
        self.assertTrue(
            web_shell_service._only_start_autofixable_blockers(
                [
                    "Candidate scan is older than 180 minutes.",
                    "A fresh live account sync is required before real trading.",
                ]
            )
        )
        self.assertTrue(
            web_shell_service._only_start_autofixable_blockers(
                ["Candidate scan time is unknown."]
            )
        )
        self.assertFalse(
            web_shell_service._only_start_autofixable_blockers(
                ["Candidate scan is older than 180 minutes.", "Kiwoom login is required."]
            )
        )

    def test_real_scan_command_uses_full_scan_without_limit(self) -> None:
        command = web_shell_service._real_scan_command(scan_limit=0)

        self.assertEqual(command[0], sys.executable)
        self.assertTrue(command[1].endswith("scripts\\run_real_scan.py") or command[1].endswith("scripts/run_real_scan.py"))
        self.assertNotIn("--limit", command)

    def test_real_scan_command_can_limit_explicitly(self) -> None:
        command = web_shell_service._real_scan_command(scan_limit=10000)

        self.assertIn("--limit", command)
        self.assertIn("10000", command)
        self.assertIn("--publish-partial", command)

    def test_existing_session_scan_wrapper_checks_login_once_per_scan(self) -> None:
        class _Client:
            def __init__(self) -> None:
                self.connected_checks = 0

            def is_connected(self) -> bool:
                self.connected_checks += 1
                return True

        client = _Client()
        wrapper = web_shell_service._ExistingSessionOnlyKiwoomClient(client)

        wrapper.ensure_login()
        wrapper.ensure_login()

        self.assertEqual(client.connected_checks, 1)

    def test_runtime_cycle_refreshes_stale_real_buy_scan_when_window_is_open(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service.execution_service = type("Execution", (), {"_is_preclose_window": lambda self, now: False})()
        stale_scan = (web_shell_service._now_kst() - web_shell_service.timedelta(minutes=181)).isoformat(timespec="seconds")
        calls = []

        def refresh(**kwargs) -> dict:
            calls.append(kwargs)
            return {
                "ok": True,
                "refreshed": True,
                "reason": "start_scan_refresh_done",
                "snapshot_scanned_at": web_shell_service._now_iso(),
            }

        service._refresh_scan_before_real_start_if_needed = refresh

        result = web_shell_service.WebShellService._refresh_scan_during_real_cycle_if_needed(
            service,
            candidate_snapshot={"scanned_at": stale_scan},
            mode="real",
            buy_window_open=True,
        )

        self.assertTrue(result["ok"])
        self.assertTrue(result["attempted"])
        self.assertTrue(result["refreshed"])
        self.assertEqual(result["trigger"], "runtime_buy_scan_stale")
        self.assertEqual(calls, [{"max_age_minutes": None}])

    def test_runtime_cycle_refreshes_preclose_scan_when_older_than_preclose_limit(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service.execution_service = type("Execution", (), {"_is_preclose_window": lambda self, now: True})()
        older_preclose_scan = (web_shell_service._now_kst() - web_shell_service.timedelta(minutes=61)).isoformat(timespec="seconds")
        calls = []

        def refresh(**kwargs) -> dict:
            calls.append(kwargs)
            return {
                "ok": True,
                "refreshed": True,
                "reason": "start_scan_refresh_done",
                "snapshot_scanned_at": web_shell_service._now_iso(),
            }

        service._refresh_scan_before_real_start_if_needed = refresh

        result = web_shell_service.WebShellService._refresh_scan_during_real_cycle_if_needed(
            service,
            candidate_snapshot={"scanned_at": older_preclose_scan},
            mode="real",
            buy_window_open=True,
        )

        self.assertTrue(result["ok"])
        self.assertTrue(result["attempted"])
        self.assertTrue(result["refreshed"])
        self.assertEqual(result["trigger"], "runtime_preclose_scan_due")
        self.assertEqual(result["preclose_refresh_max_age_minutes"], 60.0)
        self.assertEqual(calls, [{"max_age_minutes": 60.0}])

    def test_runtime_cycle_does_not_refresh_stale_scan_when_buy_window_is_closed(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.client = type("Client", (), {"is_connected": lambda self: True})()
        service.execution_service = type("Execution", (), {"_is_preclose_window": lambda self, now: False})()
        stale_scan = (web_shell_service._now_kst() - web_shell_service.timedelta(minutes=181)).isoformat(timespec="seconds")
        service._refresh_scan_before_real_start_if_needed = lambda: self.fail("refresh should not run")

        result = web_shell_service.WebShellService._refresh_scan_during_real_cycle_if_needed(
            service,
            candidate_snapshot={"scanned_at": stale_scan},
            mode="real",
            buy_window_open=False,
        )

        self.assertFalse(result["ok"])
        self.assertFalse(result["attempted"])
        self.assertEqual(result["reason"], "buy_window_closed")

    def test_stopped_state_without_stop_timestamp_does_not_cancel_active_cycle(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "engine_state": "STOPPED",
                "stop_requested_at": None,
            }
        )
        cycle_started_at = web_shell_service._now_iso()

        self.assertFalse(
            web_shell_service.WebShellService._stop_requested_since(
                service,
                cycle_started_at,
            )
        )

    def test_stop_timestamp_after_cycle_start_cancels_active_cycle(self) -> None:
        service = object.__new__(web_shell_service.WebShellService)
        cycle_started_at = web_shell_service._now_iso()
        service.state_store = _MemoryStateStore(
            {
                "engine_state": "STOPPED",
                "stop_requested_at": web_shell_service._now_iso(),
            }
        )

        self.assertTrue(
            web_shell_service.WebShellService._stop_requested_since(
                service,
                cycle_started_at,
            )
        )

    def test_stop_autotrade_records_source_and_reason(self) -> None:
        class _Execution:
            def __init__(self) -> None:
                self.stopped = False

            def stop(self) -> None:
                self.stopped = True

        class _Orders:
            def list_pending(self, limit: int) -> list[dict]:
                return []

        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore({"engine_state": "RUNNING", "mode": "real"})
        service.execution_service = _Execution()
        service.order_store = _Orders()
        service.get_autotrade_state = lambda: service.state_store.load()

        result = web_shell_service.WebShellService.stop_autotrade(
            service,
            source="discord_autotrade_ops",
            reason="discord_stop_command",
        )

        self.assertTrue(service.execution_service.stopped)
        self.assertEqual(result["engine_state"], "STOPPING")
        self.assertEqual(result["stop_requested_source"], "discord_autotrade_ops")
        self.assertEqual(result["stop_requested_reason"], "discord_stop_command")
        self.assertIsNotNone(result["stop_requested_at"])

    def test_start_autotrade_rejects_concurrent_start_request(self) -> None:
        class _Execution:
            def start(self, mode: str) -> None:
                raise AssertionError("concurrent start must be rejected before engine start")

        class _Positions:
            def list_positions(self) -> list[dict]:
                return []

        class _Orders:
            def list_pending(self, limit: int) -> list[dict]:
                return []

        service = object.__new__(web_shell_service.WebShellService)
        service.state_store = _MemoryStateStore({"engine_state": "STOPPED", "mode": "paper"})
        service.execution_service = _Execution()
        service.position_service = _Positions()
        service.order_store = _Orders()
        service._engine_start_lock = threading.Lock()
        service._engine_start_lock.acquire()
        service.get_account_auth_status = lambda: {"connected": False}
        service._build_autotrade_readiness = lambda **kwargs: {"live_ready": False, "live_blockers": [], "can_start": True}
        service._buy_window_status = lambda: (True, None)
        service._save_state_patch = lambda **updates: service.state_store.save({**service.state_store.load(), **updates})
        service.get_autotrade_state = lambda: service.state_store.load()

        try:
            with self.assertRaisesRegex(RuntimeError, "Autotrade engine start is already in progress"):
                web_shell_service.WebShellService.start_autotrade(service, mode="paper")
        finally:
            service._engine_start_lock.release()


if __name__ == "__main__":
    unittest.main()
