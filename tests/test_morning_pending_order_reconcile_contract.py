from __future__ import annotations

import sys
import tempfile
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.execution.order_store_infra import OrderStore


_WEB_SHELL_SERVICE_PATH = ROOT / "platform" / "api" / "web_shell_service.py"
_WEB_SHELL_SERVICE_SPEC = spec_from_file_location("kiwom_morning_pending_reconcile", _WEB_SHELL_SERVICE_PATH)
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
    max_buys_per_symbol_per_day = 1


class _DummyExecutionService:
    config = _DummyExecutionConfig()

    def _buy_count_today_total(self) -> int:
        return 0

    def _buy_count_today(self, *, code: str) -> int:
        return 0

    def _consecutive_stop_loss_count(self) -> int:
        return 0

    def _has_pending_order(self, *, code: str, action: str) -> bool:
        return False

    def _is_preclose_window(self, now) -> bool:
        return False


class MorningPendingOrderReconcileContractTests(unittest.TestCase):
    def test_autotrade_state_recomputes_pending_order_count_from_order_store(self) -> None:
        fresh_scan = _WEB_SHELL_SERVICE_MODULE._now_iso()
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "mode": "real",
                "engine_state": "RUNNING",
                "pending_orders_count": 1,
                "candidate_snapshot": {
                    "built_at": fresh_scan,
                    "scanned_at": fresh_scan,
                    "candidate_count": 1,
                    "candidates": [{"code": "042700"}],
                },
                "last_live_sync_at": fresh_scan,
                "last_live_sync_status": "OK",
            }
        )
        service.position_service = _DummyPositionService()
        service.order_store = _DummyOrderStore()
        service.execution_service = _DummyExecutionService()
        service._start_scan_refresh_lock = type("Lock", (), {"locked": lambda _self: False})()
        service._buy_window_status = lambda: (True, "")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": fresh_scan,
            "scanned_at": fresh_scan,
            "candidate_count": 1,
            "candidates": [{"code": "042700"}],
        }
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

        state = WebShellService.get_autotrade_state(service)

        self.assertEqual(state["pending_orders_count"], 0)
        self.assertEqual(state["working_live_orders_count"], 0)

    def test_previous_day_real_working_order_expires_when_missing_from_live_open_orders(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            order_store.add(
                {
                    "action": "BUY",
                    "code": "473490",
                    "qty": 43,
                    "order_qty": 43,
                    "filled_qty": 10,
                    "remaining_qty": 33,
                    "submitted_price": 33520.0,
                    "fill_price": 33520.0,
                    "reason": "rule_engine_buy",
                    "status": "PARTIAL",
                    "normalized_status": "PARTIAL",
                    "broker_mode": "real",
                    "fill_pending": True,
                    "name": "KIWOOM Global AI Semiconductor",
                    "order_no": "0604546",
                    "ts": "2026-06-10T14:43:56+09:00",
                }
            )

            updated = order_store.expire_missing_live_open_orders(
                live_order_nos=[],
                as_of="2026-06-11T11:30:00+09:00",
            )
            pending = order_store.list_pending(10)
            recent = order_store.list_recent(10)[-1]

        self.assertEqual(len(updated), 1)
        self.assertEqual(pending, [])
        self.assertEqual(recent["status"], "EXPIRED")
        self.assertEqual(recent["normalized_status"], "EXPIRED")
        self.assertFalse(bool(recent["fill_pending"]))
        self.assertEqual(recent["terminal_reconciled_reason"], "missing_from_live_open_orders")


if __name__ == "__main__":
    unittest.main()
