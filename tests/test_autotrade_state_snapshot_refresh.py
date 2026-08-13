import sys
import unittest
from datetime import timedelta
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_WEB_SHELL_SERVICE_PATH = ROOT / "platform" / "api" / "web_shell_service.py"
_WEB_SHELL_SERVICE_SPEC = spec_from_file_location("kiwom_web_shell_service_snapshot_refresh", _WEB_SHELL_SERVICE_PATH)
if _WEB_SHELL_SERVICE_SPEC is None or _WEB_SHELL_SERVICE_SPEC.loader is None:
    raise RuntimeError(f"Unable to load WebShellService from {_WEB_SHELL_SERVICE_PATH}")
_WEB_SHELL_SERVICE_MODULE = module_from_spec(_WEB_SHELL_SERVICE_SPEC)
_WEB_SHELL_SERVICE_SPEC.loader.exec_module(_WEB_SHELL_SERVICE_MODULE)
WebShellService = _WEB_SHELL_SERVICE_MODULE.WebShellService


class _MemoryStateStore:
    def __init__(self, payload: dict):
        self.payload = dict(payload)

    def load(self) -> dict:
        return dict(self.payload)

    def save(self, data: dict) -> None:
        self.payload = dict(data)


class _DummyPositionService:
    def list_positions(self) -> list[dict]:
        return []


class _DummyOrderStore:
    def list_pending(self, _limit: int) -> list[dict]:
        return []

    def realized_pnl_today(self) -> float:
        return 0.0


class _DummyExecutionConfig:
    max_new_buys_per_cycle = 2


class _DummyExecutionService:
    config = _DummyExecutionConfig()


class AutoTradeStateSnapshotRefreshTests(unittest.TestCase):
    def test_latest_public_refresh_prefers_manifest_when_status_file_has_stale_oversize_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            project_root = Path(tmpdir)
            tmp_path = project_root / "tmp"
            tmp_path.mkdir(parents=True, exist_ok=True)
            status_path = tmp_path / "public_web_refresh.last.json"
            status_path.write_text(
                (
                    '{"ok": false, "status": "failed", "error": '
                    '"Static scanner snapshot is too small for launch. rows=937 min=949"}'
                ),
                encoding="utf-8",
            )
            manifest_path = project_root / "public-web" / "public" / "data" / "manifest.json"
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            manifest_path.write_text(
                (
                    '{"generated_at":"2026-06-24T13:40:00+09:00","api_base":"local-public-api",'
                    '"scan_rows":972,"min_scan_rows":900}'
                ),
                encoding="utf-8",
            )

            with patch.object(_WEB_SHELL_SERVICE_MODULE, "_PUBLIC_WEB_MANIFEST_PATH", manifest_path):
                payload = _WEB_SHELL_SERVICE_MODULE._latest_public_web_refresh_status(project_root)

            self.assertIsNotNone(payload)
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["source"], "public-web-manifest")
            self.assertEqual(payload["scan_rows"], 972)
            self.assertEqual(payload["min_scan_rows"], 900)

    def test_get_autotrade_state_uses_refreshed_snapshot_when_state_cache_is_stale(self) -> None:
        now_kst = _WEB_SHELL_SERVICE_MODULE._now_kst()
        stale_scan = (now_kst - timedelta(days=1)).isoformat(timespec="seconds")
        fresh_scan = (now_kst - timedelta(minutes=1)).isoformat(timespec="seconds")
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "mode": "real",
                "engine_state": "STOPPED",
                "candidate_snapshot": {
                    "built_at": stale_scan,
                    "scanned_at": stale_scan,
                    "candidate_count": 1,
                    "candidates": [{"code": "042700"}],
                },
                "candidate_snapshot_scanned_at": stale_scan,
                "candidate_snapshot_count": 1,
                "last_live_sync_at": _WEB_SHELL_SERVICE_MODULE._now_iso(),
                "last_live_sync_status": "OK",
            }
        )
        service.position_service = _DummyPositionService()
        service.order_store = _DummyOrderStore()
        service.execution_service = _DummyExecutionService()
        service.get_account_auth_status = lambda: {
            "backend": "real",
            "connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000000000",
            "password_configured": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }
        service._buy_window_status = lambda: (True, "")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": fresh_scan,
            "scanned_at": fresh_scan,
            "candidate_count": 3,
            "candidates": [{"code": "037760"}, {"code": "015360"}, {"code": "020000"}],
        }

        state = WebShellService.get_autotrade_state(service)

        self.assertEqual(state["snapshot_scanned_at"], fresh_scan)
        self.assertEqual(state["candidate_snapshot_scanned_at"], fresh_scan)
        self.assertEqual(state["candidate_snapshot_count"], 3)
        self.assertTrue(state["real_scan_fresh"])
        self.assertEqual(state["candidate_count"], 3)
        self.assertNotIn("Candidate scan is older than 180 minutes.", state["real_readiness"]["live_blockers"])
        self.assertEqual(state["daily_buy_budget"]["regime_name"], "defensive")
        self.assertEqual(state["daily_buy_budget"]["target_krw"], 200_000.0)
        self.assertEqual(state["daily_buy_budget"]["cap_krw"], 300_000.0)
        self.assertFalse(state["daily_buy_budget"]["target_is_mandatory"])

    def test_get_autotrade_state_explains_dual_refresh_thresholds(self) -> None:
        now_kst = _WEB_SHELL_SERVICE_MODULE._now_kst()
        snapshot_scan = (now_kst - timedelta(minutes=20)).isoformat(timespec="seconds")
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore({"mode": "real", "engine_state": "STOPPED"})
        service.position_service = _DummyPositionService()
        service.order_store = _DummyOrderStore()
        service.execution_service = _DummyExecutionService()
        service._start_scan_refresh_lock = type("Lock", (), {"locked": lambda _self: False})()
        service.get_account_auth_status = lambda: {
            "backend": "real",
            "connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000000000",
            "password_configured": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }
        service._buy_window_status = lambda: (True, "")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": now_kst.isoformat(timespec="seconds"),
            "scanned_at": snapshot_scan,
            "candidate_count": 1,
            "candidates": [{"code": "042700"}],
        }

        state = WebShellService.get_autotrade_state(service)

        self.assertTrue(state["snapshot_refresh_due"])
        self.assertTrue(state["candidate_snapshot_cache_refresh_due"])
        self.assertTrue(state["real_scan_fresh"])
        self.assertEqual(state["candidate_snapshot_cache_refresh_minutes"], 15.0)
        self.assertEqual(state["real_scan_max_age_minutes"], 180.0)
        self.assertEqual(
            state["scan_freshness_note"],
            "candidate_snapshot_cache_older_than_refresh_window_but_real_scan_still_trade_fresh",
        )

    def test_get_autotrade_state_allows_premarket_reference_snapshot_for_start_only(self) -> None:
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "mode": "real",
                "engine_state": "STOPPED",
                "last_live_sync_at": "2026-05-27T08:20:00+09:00",
                "last_live_sync_status": "OK",
            }
        )
        service.position_service = _DummyPositionService()
        service.order_store = _DummyOrderStore()
        service.execution_service = _DummyExecutionService()
        service._start_scan_refresh_lock = type("Lock", (), {"locked": lambda _self: False})()
        service.get_account_auth_status = lambda: {
            "backend": "real",
            "connected": True,
            "primary_connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000000000",
            "password_configured": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }
        service._buy_window_status = lambda: (False, "New buys start at 09:15 KST.")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": "2026-05-26T18:05:00+09:00",
            "scanned_at": "2026-05-26T18:05:00+09:00",
            "candidate_count": 2,
            "candidates": [{"code": "037760"}, {"code": "015360"}],
        }

        with patch.object(
            _WEB_SHELL_SERVICE_MODULE,
            "_now_kst",
            return_value=_WEB_SHELL_SERVICE_MODULE.datetime(2026, 5, 27, 8, 45, tzinfo=_WEB_SHELL_SERVICE_MODULE._KST),
        ):
            state = WebShellService.get_autotrade_state(service)

        self.assertFalse(state["real_scan_fresh"])
        self.assertTrue(state["start_reference_snapshot_ready"])
        self.assertTrue(state["start_available"])
        self.assertFalse(state["live_trading_available"])


if __name__ == "__main__":
    unittest.main()
