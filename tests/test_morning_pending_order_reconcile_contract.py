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
    def _add_same_day_pending_order(
        self,
        order_store: OrderStore,
        *,
        order_no: str = "0162599",
        account_no: str = "0000000000",
        ts: str | None = None,
    ) -> None:
        order_store.add(
            {
                "action": "BUY",
                "code": "025530",
                "qty": 10,
                "order_qty": 10,
                "filled_qty": 0,
                "remaining_qty": 10,
                "submitted_price": 3550.0,
                "status": "SUBMITTED",
                "normalized_status": "SUBMITTED",
                "broker_mode": "real",
                "fill_pending": True,
                "order_no": order_no,
                "account_no": account_no,
                "ts": ts or _WEB_SHELL_SERVICE_MODULE._now_iso(),
            }
        )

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

    def test_same_day_pending_order_is_not_expired_only_because_open_orders_is_empty(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            self._add_same_day_pending_order(order_store)

            updated = order_store.expire_missing_live_open_orders(
                live_order_nos=[],
                as_of=_WEB_SHELL_SERVICE_MODULE._now_iso(),
            )

            pending = order_store.list_pending(10)

        self.assertEqual(updated, [])
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["status"], "SUBMITTED")

    def test_same_day_order_history_terminal_evidence_reconciles_exact_status(self) -> None:
        today_compact = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10].replace("-", "")
        cases = (
            ("체결", 10, 0, "FILLED"),
            ("FILLED", 0, None, "FILLED"),
            ("취소", 3, 0, "CANCELLED"),
            ("거부", 0, 0, "REJECTED"),
            ("만료", 0, 0, "EXPIRED"),
        )
        for status_hint, filled_qty, remaining_qty, expected_status in cases:
            with self.subTest(status_hint=status_hint), tempfile.TemporaryDirectory() as temp_dir:
                order_store = OrderStore(Path(temp_dir) / "orders.json")
                self._add_same_day_pending_order(order_store)
                evidence = {
                    "source": "ka10076",
                    "account_no": "0000000000",
                    "order_no": "0162599",
                    "code": "025530",
                    "action": "BUY",
                    "order_status": status_hint,
                    "order_qty": 10,
                    "filled_qty_total": filled_qty,
                    "remaining_qty": remaining_qty,
                    "order_date": today_compact,
                }

                first = order_store.apply_order_history([evidence])
                second = order_store.apply_order_history([evidence])
                rows = order_store.list_all()

                self.assertEqual(first[0]["status"], expected_status)
                self.assertEqual(second[0]["status"], expected_status)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["normalized_status"], expected_status)
                self.assertFalse(rows[0]["fill_pending"])
                self.assertEqual(rows[0]["terminal_reconciled_reason"], "ka10076_terminal_evidence")

    def test_ambiguous_same_day_history_keeps_pending_order(self) -> None:
        today_compact = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10].replace("-", "")
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            self._add_same_day_pending_order(order_store)

            order_store.apply_order_history(
                [
                    {
                        "source": "ka10076",
                        "account_no": "0000000000",
                        "order_no": "0162599",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "접수",
                        "order_qty": 10,
                        "filled_qty_total": 0,
                        "remaining_qty": 0,
                        "order_date": today_compact,
                    }
                ]
            )

            pending = order_store.list_pending(10)

        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["status"], "SUBMITTED")
        self.assertTrue(pending[0]["fill_pending"])

    def test_chejan_terminal_evidence_reconciles_and_stale_working_row_cannot_reopen_it(self) -> None:
        event_at = _WEB_SHELL_SERVICE_MODULE._now_iso()
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            self._add_same_day_pending_order(order_store)

            order_store.apply_chejan_events(
                [
                    {
                        "event_type": "order",
                        "account_no": "0000000000",
                        "order_no": "0162599",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "거부",
                        "order_qty": 10,
                        "filled_qty_total": 0,
                        "unfilled_qty": 0,
                        "event_at": event_at,
                    }
                ]
            )
            order_store.apply_open_orders(
                [
                    {
                        "source": "ka10075",
                        "order_no": "0162599",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "접수",
                        "order_qty": 10,
                        "filled_qty_total": 0,
                        "remaining_qty": 10,
                    }
                ]
            )
            recent = order_store.list_all()[-1]

        self.assertEqual(recent["status"], "REJECTED")
        self.assertFalse(recent["fill_pending"])

    def test_terminal_evidence_with_different_order_number_does_not_touch_pending_order(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            self._add_same_day_pending_order(order_store, order_no="0162599")

            order_store.apply_order_history(
                [
                    {
                        "source": "ka10076",
                        "account_no": "0000000000",
                        "order_no": "9999999",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "거부",
                        "order_qty": 10,
                        "filled_qty_total": 0,
                        "remaining_qty": 0,
                        "order_date": "20260825",
                    }
                ]
            )

            pending = order_store.list_pending(10)
            rows = order_store.list_all()

        self.assertEqual(len(pending), 1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(pending[0]["order_no"], "0162599")
        self.assertEqual(pending[0]["status"], "SUBMITTED")

    def test_filled_terminal_state_is_not_downgraded_by_late_terminal_evidence(self) -> None:
        today_compact = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10].replace("-", "")
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            self._add_same_day_pending_order(order_store)
            order_store.apply_order_history(
                [
                    {
                        "source": "ka10076",
                        "account_no": "0000000000",
                        "order_no": "0162599",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "체결",
                        "order_qty": 10,
                        "filled_qty_total": 10,
                        "remaining_qty": 0,
                        "order_date": today_compact,
                    }
                ]
            )

            for late_status in ("거부", "취소", "만료"):
                order_store.apply_order_history(
                    [
                        {
                            "source": "ka10076",
                            "account_no": "0000000000",
                            "order_no": "0162599",
                            "code": "025530",
                            "action": "BUY",
                            "order_status": late_status,
                            "order_qty": 10,
                            "filled_qty_total": 0,
                            "remaining_qty": 0,
                            "order_date": today_compact,
                        }
                    ]
                )
            recent = order_store.list_all()[-1]

        self.assertEqual(recent["status"], "FILLED")
        self.assertEqual(recent["filled_qty"], 10)

    def test_open_orders_row_has_no_terminal_transition_authority(self) -> None:
        today_compact = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10].replace("-", "")
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            self._add_same_day_pending_order(order_store)

            order_store.apply_open_orders(
                [
                    {
                        "source": "ka10075",
                        "account_no": "0000000000",
                        "order_no": "0162599",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "거부",
                        "order_qty": 10,
                        "filled_qty_total": 0,
                        "remaining_qty": 0,
                        "order_date": today_compact,
                    }
                ]
            )
            recent = order_store.list_all()[-1]

        self.assertEqual(recent["status"], "SUBMITTED")
        self.assertTrue(recent["fill_pending"])

    def test_open_orders_terminal_row_without_local_match_is_ignored(self) -> None:
        today_compact = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10].replace("-", "")
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")

            result = order_store.apply_open_orders(
                [
                    {
                        "source": "ka10075",
                        "account_no": "0000000000",
                        "order_no": "0162599",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "거부",
                        "order_qty": 10,
                        "filled_qty_total": 0,
                        "remaining_qty": 0,
                        "order_date": today_compact,
                    }
                ]
            )

            rows = order_store.list_all()

        self.assertEqual(rows, [])
        self.assertTrue(result[0]["reconciliation_ignored"])

    def test_open_orders_nonterminal_row_without_local_match_is_ignored(self) -> None:
        today_compact = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10].replace("-", "")
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")

            result = order_store.apply_open_orders(
                [
                    {
                        "source": "ka10075",
                        "account_no": "0000000000",
                        "order_no": "0162599",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "접수",
                        "order_qty": 10,
                        "filled_qty_total": 0,
                        "remaining_qty": 10,
                        "order_date": today_compact,
                    }
                ]
            )

            rows = order_store.list_all()

        self.assertEqual(rows, [])
        self.assertTrue(result[0]["reconciliation_ignored"])

    def test_unmatched_terminal_chejan_does_not_append_phantom_row(self) -> None:
        event_at = _WEB_SHELL_SERVICE_MODULE._now_iso()
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")

            result = order_store.apply_chejan_events(
                [
                    {
                        "event_type": "order",
                        "account_no": "0000000000",
                        "order_no": "0162599",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "거부",
                        "order_qty": 10,
                        "filled_qty_total": 0,
                        "unfilled_qty": 0,
                        "event_at": event_at,
                    }
                ]
            )

            rows = order_store.list_all()

        self.assertEqual(rows, [])
        self.assertTrue(result[0]["reconciliation_ignored"])

    def test_order_numberless_evidence_requires_unique_account_session_code_action_qty_match(self) -> None:
        today_compact = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10].replace("-", "")
        evidence = {
            "source": "ka10076",
            "order_no": "",
            "code": "025530",
            "action": "BUY",
            "order_status": "거부",
            "order_qty": 10,
            "filled_qty_total": 0,
            "remaining_qty": 0,
            "order_date": today_compact,
        }
        cases = (
            ("0000000000", "0000000000", today_compact, False),
            ("0000000000", "1111111111", today_compact, True),
            ("0000000000", "0000000000", "19990101", True),
        )
        for local_account, evidence_account, evidence_date, should_remain_pending in cases:
            with self.subTest(
                evidence_account=evidence_account,
                evidence_date=evidence_date,
            ), tempfile.TemporaryDirectory() as temp_dir:
                order_store = OrderStore(Path(temp_dir) / "orders.json")
                self._add_same_day_pending_order(
                    order_store,
                    order_no="",
                    account_no=local_account,
                )
                payload = dict(evidence, account_no=evidence_account, order_date=evidence_date)

                order_store.apply_order_history([payload])
                pending = order_store.list_pending(10)
                rows = order_store.list_all()

                self.assertEqual(bool(pending), should_remain_pending)
                self.assertEqual(len(rows), 1)

    def test_order_numberless_evidence_does_not_reconcile_ambiguous_duplicate_match(self) -> None:
        today_compact = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10].replace("-", "")
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            self._add_same_day_pending_order(order_store, order_no="")
            self._add_same_day_pending_order(order_store, order_no="")

            order_store.apply_order_history(
                [
                    {
                        "source": "ka10076",
                        "account_no": "0000000000",
                        "order_no": "",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "거부",
                        "order_qty": 10,
                        "filled_qty_total": 0,
                        "remaining_qty": 0,
                        "order_date": today_compact,
                    }
                ]
            )

            pending = order_store.list_pending(10)
            rows = order_store.list_all()

        self.assertEqual(len(pending), 2)
        self.assertEqual(len(rows), 2)

    def test_exact_order_number_requires_every_sealed_identity_dimension(self) -> None:
        today_compact = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10].replace("-", "")
        valid = {
            "source": "ka10076",
            "account_no": "0000000000",
            "order_no": "0162599",
            "code": "025530",
            "action": "BUY",
            "order_status": "거부",
            "order_qty": 10,
            "filled_qty_total": 0,
            "remaining_qty": 0,
            "order_date": today_compact,
        }
        cases = (
            ("missing_account", {"account_no": ""}),
            ("wrong_account", {"account_no": "1111111111"}),
            ("missing_session", {"order_date": ""}),
            ("wrong_session", {"order_date": "19990101"}),
            ("missing_code", {"code": ""}),
            ("wrong_code", {"code": "005930"}),
            ("missing_action", {"action": ""}),
            ("wrong_action", {"action": "SELL"}),
            ("missing_qty", {"order_qty": 0}),
            ("wrong_qty", {"order_qty": 11}),
        )
        for label, patch in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as temp_dir:
                order_store = OrderStore(Path(temp_dir) / "orders.json")
                self._add_same_day_pending_order(order_store)
                evidence = dict(valid, **patch)

                result = order_store.apply_order_history([evidence])
                rows = order_store.list_all()

                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["status"], "SUBMITTED")
                self.assertTrue(result[0]["reconciliation_ignored"])

    def test_legacy_row_adopts_order_number_only_from_unique_sealed_identity(self) -> None:
        today_compact = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10].replace("-", "")
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            self._add_same_day_pending_order(order_store, order_no="")

            result = order_store.apply_order_history(
                [
                    {
                        "source": "ka10076",
                        "account_no": "0000000000",
                        "order_no": "0162599",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "거부",
                        "order_qty": 10,
                        "filled_qty_total": 0,
                        "remaining_qty": 0,
                        "order_date": today_compact,
                    }
                ]
            )
            rows = order_store.list_all()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["order_no"], "0162599")
        self.assertEqual(rows[0]["status"], "REJECTED")
        self.assertEqual(result[0]["order_no"], "0162599")

    def test_current_session_real_pending_order_id_adopts_exact_broker_order_number(self) -> None:
        today_iso = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10]
        today_compact = today_iso.replace("-", "")
        cases = (
            ("ka10075", "SUBMITTED", 0, 10, "SUBMITTED"),
            ("ka10076", "REJECTED", 0, 0, "REJECTED"),
        )
        for source, order_status, filled_qty, remaining_qty, expected_status in cases:
            with self.subTest(source=source), tempfile.TemporaryDirectory() as temp_dir:
                order_store = OrderStore(Path(temp_dir) / "orders.json")
                order_store.add(
                    {
                        "action": "BUY",
                        "code": "025530",
                        "qty": 10,
                        "order_qty": 10,
                        "filled_qty": 0,
                        "remaining_qty": 10,
                        "status": "SUBMITTED",
                        "normalized_status": "SUBMITTED",
                        "broker_mode": "real",
                        "fill_pending": True,
                        "order_id": "0162599",
                        "order_no": "",
                        "account_no": "0000000000",
                        "ts": f"{today_iso}T09:38:06+09:00",
                    }
                )
                order_store.add(
                    {
                        "action": "BUY",
                        "code": "025530",
                        "qty": 10,
                        "order_qty": 10,
                        "filled_qty": 0,
                        "remaining_qty": 10,
                        "status": "SUBMITTED",
                        "normalized_status": "SUBMITTED",
                        "broker_mode": "real",
                        "fill_pending": True,
                        "order_id": "9999999",
                        "order_no": "",
                        "account_no": "0000000000",
                        "ts": f"{today_iso}T09:38:07+09:00",
                    }
                )
                evidence = {
                    "source": source,
                    "account_no": "0000000000",
                    "order_no": "0162599",
                    "code": "025530",
                    "action": "BUY",
                    "order_status": order_status,
                    "order_qty": 10,
                    "filled_qty_total": filled_qty,
                    "remaining_qty": remaining_qty,
                    "order_date": today_compact,
                }
                if source == "ka10075":
                    evidence.pop("order_date")

                if source == "ka10075":
                    result = order_store.apply_open_orders([evidence])
                else:
                    result = order_store.apply_order_history([evidence])
                rows = order_store.list_all()

                self.assertEqual(len(rows), 2)
                self.assertNotIn("reconciliation_ignored", result[0])
                self.assertEqual(rows[0]["order_id"], "0162599")
                self.assertEqual(rows[0]["order_no"], "0162599")
                self.assertEqual(rows[0]["status"], expected_status)
                self.assertEqual(rows[1]["order_id"], "9999999")
                self.assertEqual(rows[1]["order_no"], "")
                self.assertEqual(rows[1]["status"], "SUBMITTED")

    def test_order_id_fallback_requires_real_working_exact_sealed_identity(self) -> None:
        today_iso = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10]
        today_compact = today_iso.replace("-", "")
        cases = (
            ("paper_mode", {"broker_mode": "paper"}, {}),
            ("terminal_local_row", {"status": "FILLED", "normalized_status": "FILLED", "fill_pending": True}, {}),
            ("wrong_account", {}, {"account_no": "1111111111"}),
            ("wrong_session", {}, {"order_date": "19990101"}),
            ("wrong_code", {}, {"code": "005930"}),
            ("wrong_action", {}, {"action": "SELL"}),
            ("wrong_qty", {}, {"order_qty": 11}),
            ("negative_local_qty", {"qty": -10, "order_qty": -10}, {}),
            ("fractional_local_qty", {"qty": 10.5, "order_qty": 10.5}, {}),
        )
        for label, local_patch, evidence_patch in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as temp_dir:
                order_store = OrderStore(Path(temp_dir) / "orders.json")
                local = {
                    "action": "BUY",
                    "code": "025530",
                    "qty": 10,
                    "order_qty": 10,
                    "filled_qty": 0,
                    "remaining_qty": 10,
                    "status": "SUBMITTED",
                    "normalized_status": "SUBMITTED",
                    "broker_mode": "real",
                    "fill_pending": True,
                    "order_id": "0162599",
                    "order_no": "",
                    "account_no": "0000000000",
                    "ts": f"{today_iso}T09:38:06+09:00",
                }
                local.update(local_patch)
                order_store.add(local)
                evidence = {
                    "source": "ka10076",
                    "account_no": "0000000000",
                    "order_no": "0162599",
                    "code": "025530",
                    "action": "BUY",
                    "order_status": "REJECTED",
                    "order_qty": 10,
                    "filled_qty_total": 0,
                    "remaining_qty": 0,
                    "order_date": today_compact,
                }
                evidence.update(evidence_patch)
                before = order_store.list_all()

                result = order_store.apply_order_history([evidence])

                self.assertEqual(order_store.list_all(), before)
                self.assertTrue(result[0]["reconciliation_ignored"])
                self.assertEqual(
                    result[0]["reconciliation_reason"],
                    "missing_or_ambiguous_broker_order_identity",
                )

    def test_order_id_fallback_rejects_duplicate_or_conflicting_canonical_identity(self) -> None:
        today_iso = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10]
        today_compact = today_iso.replace("-", "")
        evidence = {
            "source": "ka10075",
            "account_no": "0000000000",
            "order_no": "0162599",
            "code": "025530",
            "action": "BUY",
            "order_status": "SUBMITTED",
            "order_qty": 10,
            "filled_qty_total": 0,
            "remaining_qty": 10,
            "order_date": today_compact,
        }
        cases = (
            ("duplicate", ("", "")),
            ("conflicting_canonical_order_no", ("9999999",)),
        )
        for label, canonical_order_nos in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as temp_dir:
                order_store = OrderStore(Path(temp_dir) / "orders.json")
                for canonical_order_no in canonical_order_nos:
                    order_store.add(
                        {
                            "action": "BUY",
                            "code": "025530",
                            "qty": 10,
                            "order_qty": 10,
                            "filled_qty": 0,
                            "remaining_qty": 10,
                            "status": "SUBMITTED",
                            "normalized_status": "SUBMITTED",
                            "broker_mode": "real",
                            "fill_pending": True,
                            "order_id": "0162599",
                            "order_no": canonical_order_no,
                            "account_no": "0000000000",
                            "ts": f"{today_iso}T09:38:06+09:00",
                        }
                    )
                before = order_store.list_all()

                result = order_store.apply_open_orders([evidence])

                self.assertEqual(order_store.list_all(), before)
                self.assertTrue(result[0]["reconciliation_ignored"])
                self.assertEqual(
                    result[0]["reconciliation_reason"],
                    "missing_or_ambiguous_broker_order_identity",
                )

    def test_numeric_equivalent_order_number_matches_exact_current_session_identity(self) -> None:
        today_iso = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10]
        today_compact = today_iso.replace("-", "")
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            self._add_same_day_pending_order(
                order_store,
                order_no="0000123",
                ts=f"{today_iso}T09:38:06+09:00",
            )

            result = order_store.apply_order_history(
                [
                    {
                        "source": "ka10076",
                        "account_no": "0000000000",
                        "order_no": "123",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "FILLED",
                        "order_qty": 10,
                        "filled_qty_total": 10,
                        "remaining_qty": 0,
                        "order_date": today_compact,
                    }
                ]
            )
            stored = order_store.list_all()[0]

        self.assertNotIn("reconciliation_ignored", result[0])
        self.assertEqual(stored["status"], "FILLED")
        self.assertEqual(stored["order_no"], "0000123")
        self.assertEqual(stored["account_no"], "0000000000")

    def test_numeric_equivalent_order_number_still_requires_exact_account_session_and_number(self) -> None:
        today_iso = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10]
        today_compact = today_iso.replace("-", "")
        cases = (
            ("wrong_account", {"account_no": "1111111111"}),
            ("wrong_session", {"order_date": "19990101"}),
            ("different_number", {"order_no": "124"}),
        )
        for label, evidence_patch in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as temp_dir:
                order_store = OrderStore(Path(temp_dir) / "orders.json")
                self._add_same_day_pending_order(
                    order_store,
                    order_no="0000123",
                    ts=f"{today_iso}T09:38:06+09:00",
                )
                evidence = {
                    "source": "ka10076",
                    "account_no": "0000000000",
                    "order_no": "123",
                    "code": "025530",
                    "action": "BUY",
                    "order_status": "FILLED",
                    "order_qty": 10,
                    "filled_qty_total": 10,
                    "remaining_qty": 0,
                    "order_date": today_compact,
                }
                evidence.update(evidence_patch)
                before = order_store.list_all()

                result = order_store.apply_order_history([evidence])

                self.assertEqual(order_store.list_all(), before)
                self.assertTrue(result[0]["reconciliation_ignored"])
                self.assertEqual(
                    result[0]["reconciliation_reason"],
                    "missing_or_ambiguous_broker_order_identity",
                )

    def test_duplicate_numeric_equivalent_canonical_claims_fail_closed(self) -> None:
        today_iso = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10]
        today_compact = today_iso.replace("-", "")
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            for order_no in ("0000123", "123"):
                self._add_same_day_pending_order(
                    order_store,
                    order_no=order_no,
                    ts=f"{today_iso}T09:38:06+09:00",
                )
            before = order_store.list_all()

            result = order_store.apply_order_history(
                [
                    {
                        "source": "ka10076",
                        "account_no": "0000000000",
                        "order_no": "000123",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "FILLED",
                        "order_qty": 10,
                        "filled_qty_total": 10,
                        "remaining_qty": 0,
                        "order_date": today_compact,
                    }
                ]
            )
            after = order_store.list_all()

        self.assertEqual(after, before)
        self.assertTrue(result[0]["reconciliation_ignored"])
        self.assertEqual(
            result[0]["reconciliation_reason"],
            "missing_or_ambiguous_broker_order_identity",
        )

    def test_reused_broker_order_number_ignores_prior_session_claim(self) -> None:
        today_iso = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10]
        today_compact = today_iso.replace("-", "")
        prior_iso = "2026-08-25" if today_iso != "2026-08-25" else "2026-08-24"
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            order_store.add(
                {
                    "action": "BUY",
                    "code": "005930",
                    "qty": 3,
                    "order_qty": 3,
                    "status": "FILLED",
                    "normalized_status": "FILLED",
                    "broker_mode": "real",
                    "fill_pending": False,
                    "order_id": "0162599",
                    "order_no": "0162599",
                    "account_no": "0000000000",
                    "ts": f"{prior_iso}T09:20:00+09:00",
                }
            )
            order_store.add(
                {
                    "action": "BUY",
                    "code": "025530",
                    "qty": 10,
                    "order_qty": 10,
                    "filled_qty": 0,
                    "remaining_qty": 10,
                    "status": "SUBMITTED",
                    "normalized_status": "SUBMITTED",
                    "broker_mode": "real",
                    "fill_pending": True,
                    "order_id": "0162599",
                    "order_no": "",
                    "account_no": "0000000000",
                    "ts": f"{today_iso}T09:38:06+09:00",
                }
            )

            result = order_store.apply_order_history(
                [
                    {
                        "source": "ka10076",
                        "account_no": "0000000000",
                        "order_no": "0162599",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "FILLED",
                        "order_qty": 10,
                        "filled_qty_total": 10,
                        "remaining_qty": 0,
                        "order_date": today_compact,
                    }
                ]
            )
            rows = order_store.list_all()

        self.assertNotIn("reconciliation_ignored", result[0])
        self.assertEqual(rows[0]["code"], "005930")
        self.assertEqual(rows[0]["status"], "FILLED")
        self.assertEqual(rows[1]["code"], "025530")
        self.assertEqual(rows[1]["order_no"], "0162599")
        self.assertEqual(rows[1]["status"], "FILLED")

    def test_legacy_row_without_account_fails_closed_even_when_other_fields_are_unique(self) -> None:
        today_compact = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10].replace("-", "")
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            self._add_same_day_pending_order(order_store, order_no="", account_no="")

            result = order_store.apply_order_history(
                [
                    {
                        "source": "ka10076",
                        "account_no": "0000000000",
                        "order_no": "0162599",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "거부",
                        "order_qty": 10,
                        "filled_qty_total": 0,
                        "remaining_qty": 0,
                        "order_date": today_compact,
                    }
                ]
            )
            rows = order_store.list_all()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "SUBMITTED")
        self.assertTrue(result[0]["reconciliation_ignored"])

    def test_legacy_rest_submission_backfills_sealed_fields_from_exact_terminal_fill(self) -> None:
        today_iso = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10]
        today_compact = today_iso.replace("-", "")
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            order_store.add(
                {
                    "action": "buy",
                    "code": "A015890",
                    "qty": 104,
                    "status": "SUBMITTED",
                    "broker_mode": "real",
                    "fill_pending": True,
                    "order_id": "0229344",
                    "order_no": None,
                    "account_no": None,
                    "order_qty": None,
                    "ts": f"{today_iso}T09:37:40+09:00",
                    "reason": "rule_engine_buy",
                }
            )

            result = order_store.apply_order_history(
                [
                    {
                        "source": "ka10076",
                        "account_no": "0000000000",
                        "order_no": "229344",
                        "code": "015890",
                        "action": "BUY",
                        "order_status": "FILLED",
                        "order_qty": 104,
                        "filled_qty_total": 104,
                        "remaining_qty": 0,
                        "order_date": today_compact,
                    }
                ]
            )
            stored = order_store.list_all()[0]
            pending = order_store.list_pending(10)

        self.assertNotIn("reconciliation_ignored", result[0])
        self.assertEqual(pending, [])
        self.assertEqual(stored["status"], "FILLED")
        self.assertEqual(stored["normalized_status"], "FILLED")
        self.assertFalse(stored["fill_pending"])
        self.assertEqual(stored["account_no"], "0000000000")
        self.assertEqual(stored["order_qty"], 104)
        self.assertEqual(stored["order_id"], "0229344")
        self.assertEqual(stored["order_no"], "229344")
        self.assertEqual(stored["filled_qty"], 104)
        self.assertEqual(stored["remaining_qty"], 0)
        self.assertEqual(stored["reason"], "rule_engine_buy")
        self.assertEqual(stored["terminal_reconciled_reason"], "ka10076_terminal_evidence")

    def test_legacy_rest_submission_repair_requires_complete_exact_fill_identity(self) -> None:
        today_iso = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10]
        today_compact = today_iso.replace("-", "")
        valid_evidence = {
            "source": "ka10076",
            "account_no": "0000000000",
            "order_no": "0229344",
            "code": "015890",
            "action": "BUY",
            "order_status": "FILLED",
            "order_qty": 104,
            "filled_qty_total": 104,
            "remaining_qty": 0,
            "order_date": today_compact,
        }
        cases = (
            ("missing_account", {}, {"account_no": ""}),
            ("wrong_session", {}, {"order_date": "19990101"}),
            ("wrong_code", {}, {"code": "005930"}),
            ("wrong_side", {}, {"action": "SELL"}),
            ("wrong_quantity", {}, {"order_qty": 105, "filled_qty_total": 105}),
            ("partial_fill", {}, {"filled_qty_total": 103, "remaining_qty": 1}),
            ("non_fill_terminal", {}, {"order_status": "REJECTED", "filled_qty_total": 0}),
            ("wrong_order_number", {}, {"order_no": "9999999"}),
            ("nonnumeric_local_order_id", {"order_id": "request-0229344"}, {}),
            (
                "conflicting_local_order_identifiers",
                {"order_no": "0229344", "order_id": "9999999"},
                {},
            ),
            ("conflicting_local_account", {"account_no": "1111111111"}, {}),
            ("conflicting_local_order_qty", {"order_qty": 103}, {}),
        )
        for label, local_patch, evidence_patch in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as temp_dir:
                order_store = OrderStore(Path(temp_dir) / "orders.json")
                local = {
                    "action": "BUY",
                    "code": "015890",
                    "qty": 104,
                    "status": "SUBMITTED",
                    "broker_mode": "real",
                    "fill_pending": True,
                    "order_id": "0229344",
                    "order_no": None,
                    "account_no": None,
                    "order_qty": None,
                    "ts": f"{today_iso}T09:37:40+09:00",
                }
                local.update(local_patch)
                order_store.add(local)
                before = order_store.list_all()
                evidence = dict(valid_evidence, **evidence_patch)

                result = order_store.apply_order_history([evidence])

                self.assertEqual(order_store.list_all(), before)
                self.assertEqual(len(order_store.list_pending(10)), 1)
                self.assertTrue(result[0]["reconciliation_ignored"])

    def test_legacy_rest_submission_repair_rejects_ambiguous_local_order_claim(self) -> None:
        today_iso = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10]
        today_compact = today_iso.replace("-", "")
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            for second in (40, 41):
                order_store.add(
                    {
                        "action": "BUY",
                        "code": "015890",
                        "qty": 104,
                        "status": "SUBMITTED",
                        "broker_mode": "real",
                        "fill_pending": True,
                        "order_id": "0229344",
                        "order_no": None,
                        "account_no": None,
                        "order_qty": None,
                        "ts": f"{today_iso}T09:37:{second}+09:00",
                    }
                )
            before = order_store.list_all()

            result = order_store.apply_order_history(
                [
                    {
                        "source": "ka10076",
                        "account_no": "0000000000",
                        "order_no": "0229344",
                        "code": "015890",
                        "action": "BUY",
                        "order_status": "FILLED",
                        "order_qty": 104,
                        "filled_qty_total": 104,
                        "remaining_qty": 0,
                        "order_date": today_compact,
                    }
                ]
            )

            self.assertEqual(order_store.list_all(), before)
            self.assertEqual(len(order_store.list_pending(10)), 2)
            self.assertTrue(result[0]["reconciliation_ignored"])

    def test_filled_chejan_quantity_survives_late_terminal_event(self) -> None:
        event_at = _WEB_SHELL_SERVICE_MODULE._now_iso()
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            self._add_same_day_pending_order(order_store)
            sealed = {
                "event_type": "order",
                "account_no": "0000000000",
                "order_no": "0162599",
                "code": "025530",
                "action": "BUY",
                "order_qty": 10,
                "event_at": event_at,
            }

            order_store.apply_chejan_events(
                [dict(sealed, order_status="체결", filled_qty_total=10, unfilled_qty=0)]
            )
            order_store.apply_chejan_events(
                [dict(sealed, order_status="거부", filled_qty_total=0, unfilled_qty=0)]
            )
            rows = order_store.list_all()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "FILLED")
        self.assertEqual(rows[0]["filled_qty"], 10)

    def test_smaller_positive_terminal_fill_cannot_reduce_existing_partial_fill(self) -> None:
        today_compact = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10].replace("-", "")
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            self._add_same_day_pending_order(order_store)
            order_store.apply_order_history(
                [
                    {
                        "source": "ka10076",
                        "account_no": "0000000000",
                        "order_no": "0162599",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "PARTIAL",
                        "order_qty": 10,
                        "filled_qty_total": 5,
                        "remaining_qty": 5,
                        "order_date": today_compact,
                    }
                ]
            )

            terminal = order_store.apply_order_history(
                [
                    {
                        "source": "ka10076",
                        "account_no": "0000000000",
                        "order_no": "0162599",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "CANCELLED",
                        "order_qty": 10,
                        "filled_qty_total": 3,
                        "remaining_qty": 0,
                        "order_date": today_compact,
                    }
                ]
            )[0]

        self.assertEqual(terminal["status"], "CANCELLED")
        self.assertEqual(terminal["filled_qty"], 5)

    def test_terminal_blank_fill_fields_preserve_existing_partial_fill_details(self) -> None:
        today_compact = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10].replace("-", "")
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            self._add_same_day_pending_order(order_store)
            order_store.apply_order_history(
                [
                    {
                        "source": "ka10076",
                        "account_no": "0000000000",
                        "order_no": "0162599",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "PARTIAL",
                        "order_qty": 10,
                        "filled_qty_total": 5,
                        "remaining_qty": 5,
                        "fill_price": 3550.0,
                        "last_fill_qty": 5,
                        "order_date": today_compact,
                    }
                ]
            )

            terminal = order_store.apply_order_history(
                [
                    {
                        "source": "ka10076",
                        "account_no": "0000000000",
                        "order_no": "0162599",
                        "code": "025530",
                        "action": "BUY",
                        "order_status": "CANCELLED",
                        "order_qty": 10,
                        "filled_qty_total": 0,
                        "remaining_qty": 0,
                        "fill_price": None,
                        "last_fill_qty": "   ",
                        "order_date": today_compact,
                    }
                ]
            )[0]

        self.assertEqual(terminal["status"], "CANCELLED")
        self.assertEqual(terminal["filled_qty"], 5)
        self.assertEqual(terminal["fill_price"], 3550.0)
        self.assertEqual(terminal["last_fill_qty"], 5)

    def test_strict_chejan_rejects_impossible_fill_quantities_without_mutation(self) -> None:
        event_at = _WEB_SHELL_SERVICE_MODULE._now_iso()
        cases = (
            ("negative_filled", -1, 10),
            ("filled_exceeds_order", 11, 0),
            ("filled_plus_remaining_exceeds_order", 6, 5),
        )
        for label, filled_qty, remaining_qty in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as temp_dir:
                order_store = OrderStore(Path(temp_dir) / "orders.json")
                self._add_same_day_pending_order(order_store)
                before = order_store.list_all()

                result = order_store.apply_chejan_events(
                    [
                        {
                            "event_type": "order",
                            "account_no": "0000000000",
                            "order_no": "0162599",
                            "code": "025530",
                            "action": "BUY",
                            "order_status": "PARTIAL",
                            "order_qty": 10,
                            "filled_qty_total": filled_qty,
                            "unfilled_qty": remaining_qty,
                            "event_at": event_at,
                        }
                    ]
                )

                self.assertEqual(order_store.list_all(), before)
                self.assertTrue(result[0]["reconciliation_ignored"])
                self.assertEqual(
                    result[0]["reconciliation_reason"],
                    "impossible_broker_order_quantities",
                )

    def test_strict_history_rejects_impossible_fill_quantities_without_mutation(self) -> None:
        today_compact = _WEB_SHELL_SERVICE_MODULE._now_iso()[:10].replace("-", "")
        cases = (
            ("negative_filled", -1, 10),
            ("filled_exceeds_order", 11, 0),
            ("filled_plus_remaining_exceeds_order", 6, 5),
        )
        for label, filled_qty, remaining_qty in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as temp_dir:
                order_store = OrderStore(Path(temp_dir) / "orders.json")
                self._add_same_day_pending_order(order_store)
                before = order_store.list_all()

                result = order_store.apply_order_history(
                    [
                        {
                            "source": "ka10076",
                            "account_no": "0000000000",
                            "order_no": "0162599",
                            "code": "025530",
                            "action": "BUY",
                            "order_status": "PARTIAL",
                            "order_qty": 10,
                            "filled_qty_total": filled_qty,
                            "remaining_qty": remaining_qty,
                            "order_date": today_compact,
                        }
                    ]
                )

                self.assertEqual(order_store.list_all(), before)
                self.assertTrue(result[0]["reconciliation_ignored"])
                self.assertEqual(
                    result[0]["reconciliation_reason"],
                    "impossible_broker_order_quantities",
                )


if __name__ == "__main__":
    unittest.main()
