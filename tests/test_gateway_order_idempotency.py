import json
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest import mock

from common import json_store_utils
from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.order_intent_journal import OrderIntentJournal
from domains.execution.order_store_infra import OrderStore

KST = timezone(timedelta(hours=9))

ROOT = Path(__file__).resolve().parents[1]
_GATEWAY_PATH = ROOT / "platform" / "api" / "kiwoom_session_gateway.py"
_GATEWAY_SPEC = spec_from_file_location("kiwom_session_gateway_idempotency", _GATEWAY_PATH)
if _GATEWAY_SPEC is None or _GATEWAY_SPEC.loader is None:
    raise RuntimeError(f"Unable to load KiwoomSessionGateway from {_GATEWAY_PATH}")
_GATEWAY_MODULE = module_from_spec(_GATEWAY_SPEC)
_GATEWAY_SPEC.loader.exec_module(_GATEWAY_MODULE)
KiwoomSessionGateway = _GATEWAY_MODULE.KiwoomSessionGateway


class SubmittingFakeKiwoomClient:
    def __init__(self, *, timeout_after_submit: bool = False) -> None:
        self.submit_call_count = 0
        self.timeout_after_submit = timeout_after_submit

    def is_connected(self) -> bool:
        return True

    def backend_status(self) -> dict:
        return {"backend": "fake", "connected": True, "server_mode": "real"}

    def get_account_numbers(self) -> list[str]:
        return ["0000009999"]

    def get_account_overview(self, *, account_no: str, password: str = "") -> dict:
        return {
            "account_no": account_no,
            "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
            "financial_snapshot_ready": True,
            "orderable_cash": 1000000,
        }

    def get_account_holdings(self, *, account_no: str, password: str = "") -> list[dict]:
        return [{"code": "005930", "qty": 10, "sellable_qty": 10}]

    def get_open_orders(self, *, account_no: str) -> list[dict]:
        return []

    def get_recent_order_history(self, *, account_no: str, password: str = "", order_date: str | None = None) -> list[dict]:
        return []

    def submit_stock_order(self, **payload):
        self.submit_call_count += 1
        if self.timeout_after_submit:
            raise TimeoutError("broker response timed out after submit")
        return {"accepted": True, "ret_code": 0, "request_name": "WEB_BUY_005930", "broker_order_no": "12345"}


class RejectingFakeKiwoomClient(SubmittingFakeKiwoomClient):
    def submit_stock_order(self, **payload):
        self.submit_call_count += 1
        return {"accepted": False, "ret_code": -308, "request_name": "WEB_BUY_005930"}


class AmbiguousFailureFakeKiwoomClient(SubmittingFakeKiwoomClient):
    def submit_stock_order(self, **payload):
        self.submit_call_count += 1
        raise RuntimeError("transport failed after dispatch boundary")


def order(idempotency_key: str = "key-1", *, session_id: str = "session-1", confirm_live: bool = True) -> dict:
    return {
        "account_no": "0000009999",
        "gateway_session_id": session_id,
        "confirm_live": confirm_live,
        "code": "005930",
        "side": "BUY",
        "qty": 1,
        "price_type": "limit",
        "limit_price": 71000,
        "idempotency_key": idempotency_key,
    }


def cancel_order(idempotency_key: str = "cancel-1", *, side: str = "BUY") -> dict:
    return {
        "action": "order_cancel",
        "account_no": "0000009999",
        "gateway_session_id": "session-1",
        "confirm_live": True,
        "code": "005930",
        "side": side,
        "remaining_qty": 1,
        "order_no": "12345",
        "idempotency_key": idempotency_key,
    }


class GatewayOrderIdempotencyTests(unittest.TestCase):
    def _gateway(
        self,
        client,
        path: Path | None = None,
        *,
        order_store: OrderStore | None = None,
    ) -> KiwoomSessionGateway:
        kwargs = {
            "client": client,
            "session_id": "session-1",
            "live_orders_enabled": True,
            "max_order_qty": 10,
            "max_order_value": 1_000_000,
        }
        if path is not None:
            kwargs["intent_journal"] = OrderIntentJournal(path)
        if order_store is not None:
            kwargs["order_store"] = order_store
        return KiwoomSessionGateway(**kwargs)

    def test_live_submit_requires_confirm_live_and_matching_gateway_session(self) -> None:
        client = SubmittingFakeKiwoomClient()
        gateway = self._gateway(client)

        missing_confirm = gateway.submit_order(order("missing-confirm", confirm_live=False))
        wrong_session = gateway.submit_order(order("wrong-session", session_id="other-session"))

        self.assertFalse(missing_confirm["accepted"])
        self.assertEqual(missing_confirm["status"], "LIVE_SUBMIT_BLOCKED")
        self.assertIn("confirm_live=true is required before live gateway submit", missing_confirm["blockers"])
        self.assertFalse(wrong_session["accepted"])
        self.assertIn("gateway_session_id must match the active Gateway session", wrong_session["blockers"])
        self.assertEqual(client.submit_call_count, 0)

    def test_replaying_same_idempotency_key_does_not_call_submit_twice(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = SubmittingFakeKiwoomClient()
            gateway = self._gateway(client, Path(tmp) / "journal.json")
            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})

            first = gateway.submit_order(order("k1"))
            second = gateway.submit_order(order("k1"))

        self.assertTrue(first["accepted"])
        self.assertEqual(first["request_id"], second["request_id"])
        self.assertEqual(second["status"], "ACCEPTED")
        self.assertTrue(second["submitted"])
        self.assertEqual(client.submit_call_count, 1)

    def test_prepared_intent_restarts_and_submits_once_after_crash_window(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            journal_path = Path(tmp) / "journal.json"
            first_client = SubmittingFakeKiwoomClient()
            first_gateway = self._gateway(first_client, journal_path)
            first_gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})
            prepared_entry = first_gateway.intent_journal.prepare(
                idempotency_key="prepared-restart",
                request=order("prepared-restart"),
            )

            restarted_client = SubmittingFakeKiwoomClient()
            restarted_gateway = self._gateway(restarted_client, journal_path)
            restarted_gateway.handle_request(
                {"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"}
            )

            first = restarted_gateway.submit_order(order("prepared-restart"))
            replay = restarted_gateway.submit_order(order("prepared-restart"))

        self.assertEqual(first["request_id"], prepared_entry["request_id"])
        self.assertTrue(first["accepted"])
        self.assertEqual(first["status"], "ACCEPTED")
        self.assertTrue(first["submitted"])
        self.assertEqual(replay["request_id"], prepared_entry["request_id"])
        self.assertTrue(replay["accepted"])
        self.assertEqual(replay["status"], "ACCEPTED")
        self.assertTrue(replay["submitted"])
        self.assertEqual(first_client.submit_call_count, 0)
        self.assertEqual(restarted_client.submit_call_count, 1)

    def test_timeout_after_submit_requires_reconciliation_before_retry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = SubmittingFakeKiwoomClient(timeout_after_submit=True)
            gateway = self._gateway(client, Path(tmp) / "journal.json")
            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})

            result = gateway.submit_order(order("k2"))
            replay = gateway.submit_order(order("k2"))

            self.assertFalse(result["accepted"])
            self.assertEqual(result["status"], "RECONCILIATION_REQUIRED")
            self.assertFalse(replay["accepted"])
            self.assertEqual(replay["status"], "RECONCILIATION_REQUIRED")
            self.assertTrue(replay["submitted"])
            self.assertFalse(gateway.retry_allowed("k2"))
            self.assertEqual(client.submit_call_count, 1)

    def test_non_timeout_exception_after_submitting_requires_reconciliation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = AmbiguousFailureFakeKiwoomClient()
            gateway = self._gateway(client, Path(tmp) / "journal.json")
            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})

            result = gateway.submit_order(order("ambiguous-1"))
            second = gateway.submit_order(order("ambiguous-2"))

        self.assertEqual(result["status"], "RECONCILIATION_REQUIRED")
        self.assertTrue(result["submitted"])
        self.assertEqual(second["status"], "LIVE_SUBMIT_BLOCKED")
        self.assertFalse(second["submitted"])
        self.assertEqual(client.submit_call_count, 1)

    def test_non_timeout_exception_after_cancel_submitting_requires_reconciliation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = AmbiguousFailureFakeKiwoomClient()
            gateway = self._gateway(client, Path(tmp) / "journal.json")

            result = gateway.cancel_order(cancel_order("ambiguous-cancel"))
            replay = gateway.cancel_order(cancel_order("ambiguous-cancel"))

        self.assertEqual(result["status"], "RECONCILIATION_REQUIRED")
        self.assertTrue(result["submitted"])
        self.assertEqual(replay["status"], "RECONCILIATION_REQUIRED")
        self.assertTrue(replay["submitted"])
        self.assertEqual(client.submit_call_count, 1)

    def test_unrecoverable_corrupt_journal_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "journal.json"
            path.write_text("{bad json", encoding="utf-8")
            journal = OrderIntentJournal(path)

            with self.assertRaises(json_store_utils.JsonStoreUnavailableError):
                journal.load()

            self.assertEqual(path.read_text(encoding="utf-8"), "{bad json")

    def test_corrupt_journal_does_not_trust_a_stale_prepared_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "journal.json"
            journal = OrderIntentJournal(path)
            journal.prepare(idempotency_key="backup-stale", request=order("backup-stale"))
            backup_path = path.with_name(f"{path.stem}.bak{path.suffix}")
            stale_prepared_backup = backup_path.read_text(encoding="utf-8")
            journal.mark_submitting("backup-stale")
            backup_path.write_text(stale_prepared_backup, encoding="utf-8")
            path.write_text("{bad json", encoding="utf-8")
            client = SubmittingFakeKiwoomClient()
            restarted_gateway = self._gateway(client, path)
            restarted_gateway.handle_request(
                {"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"}
            )

            with self.assertRaises(json_store_utils.JsonStoreUnavailableError):
                restarted_gateway.submit_order(order("backup-stale"))

        self.assertEqual(client.submit_call_count, 0)

    def test_deleted_primary_after_journal_use_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "journal.json"
            journal = OrderIntentJournal(path)
            journal.prepare(idempotency_key="deleted-primary", request=order("deleted-primary"))
            journal.mark_submitting("deleted-primary")
            path.unlink()
            client = SubmittingFakeKiwoomClient()
            restarted_gateway = self._gateway(client, path)
            restarted_gateway.handle_request(
                {"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"}
            )

            with self.assertRaises(json_store_utils.JsonStoreUnavailableError):
                restarted_gateway.submit_order(order("deleted-primary"))

        self.assertEqual(client.submit_call_count, 0)

    def test_backup_write_failure_remains_fail_closed_after_restart(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "journal.json"
            journal = OrderIntentJournal(path)
            journal.prepare(idempotency_key="backup-write-failed", request=order("backup-write-failed"))

            with mock.patch.object(
                json_store_utils.shutil,
                "copyfile",
                side_effect=OSError("simulated journal backup failure"),
            ):
                with self.assertRaises(json_store_utils.JsonStoreUnavailableError):
                    journal.mark_submitting("backup-write-failed")

            with self.assertRaises(json_store_utils.JsonStoreUnavailableError):
                OrderIntentJournal(path).load()

    def test_never_created_journal_can_initialize_and_submit_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "journal.json"
            client = SubmittingFakeKiwoomClient()
            gateway = self._gateway(client, path)
            gateway.handle_request(
                {"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"}
            )

            first = gateway.submit_order(order("brand-new-journal"))
            replay = gateway.submit_order(order("brand-new-journal"))

        self.assertEqual(first["status"], "ACCEPTED")
        self.assertEqual(replay["request_id"], first["request_id"])
        self.assertEqual(client.submit_call_count, 1)

    def test_valid_legacy_primary_is_migrated_to_a_verified_pair(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "journal.json"
            legacy_entry = {
                "idempotency_key": "legacy-key",
                "request_id": "legacy-request",
                "status": "ACCEPTED",
                "request": order("legacy-key"),
            }
            path.write_text(json.dumps({"legacy-key": legacy_entry}), encoding="utf-8")
            journal = OrderIntentJournal(path)

            loaded = journal.load()
            backup_path = path.with_name(f"{path.stem}.bak{path.suffix}")
            marker_path = path.with_name(f".{path.name}.initialized")

            self.assertEqual(loaded["legacy-key"], legacy_entry)
            self.assertTrue(backup_path.exists())
            self.assertTrue(marker_path.exists())

    def test_json_store_atomic_updates_preserve_concurrent_patches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            json_store_utils.save_json_dict(path, {"base": True}, module_name="test_json_store")
            start = threading.Barrier(8)

            def apply_patch(index: int) -> None:
                start.wait()

                def mutate(state: dict) -> dict:
                    time.sleep(0.005)
                    state[f"worker_{index}"] = index
                    return state

                json_store_utils.update_json_dict(
                    path,
                    default={},
                    module_name="test_json_store",
                    update=mutate,
                )

            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(apply_patch, range(8)))

            payload = json_store_utils.load_json_dict(path, default={}, module_name="test_json_store")

        self.assertTrue(payload["base"])
        self.assertEqual({payload[f"worker_{index}"] for index in range(8)}, set(range(8)))

    def test_autotrade_state_patch_preserves_existing_authority_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = AutoTradeStateStore(Path(tmp) / "state.json")
            store.save({"engine_state": "RUNNING", "mode": "real", "new_buys_paused": True})

            updated = store.update({"last_cycle_status": "OK"})

        self.assertEqual(updated["engine_state"], "RUNNING")
        self.assertEqual(updated["mode"], "real")
        self.assertTrue(updated["new_buys_paused"])
        self.assertEqual(updated["last_cycle_status"], "OK")
        self.assertIsNotNone(updated["last_updated_at"])

    def test_order_store_serializes_concurrent_writers_for_one_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "orders.json"
            start = threading.Barrier(8)

            def add_order(index: int) -> None:
                start.wait()
                OrderStore(path).add(
                    {
                        "code": f"{index:06d}",
                        "action": "BUY",
                        "status": "FILLED",
                        "order_no": str(index + 1),
                    }
                )

            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(add_order, range(8)))

            rows = OrderStore(path).list_all()

        self.assertEqual(len(rows), 8)
        self.assertEqual({row["code"] for row in rows}, {f"{index:06d}" for index in range(8)})

    def test_reconciliation_required_intent_blocks_new_key_for_same_symbol_side(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = SubmittingFakeKiwoomClient(timeout_after_submit=True)
            gateway = self._gateway(client, Path(tmp) / "journal.json")
            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})

            first = gateway.submit_order(order("k3"))
            second = gateway.submit_order(order("k4"))

        self.assertEqual(first["status"], "RECONCILIATION_REQUIRED")
        self.assertFalse(second["accepted"])
        self.assertFalse(second["submitted"])
        self.assertEqual(second["status"], "LIVE_SUBMIT_BLOCKED")
        self.assertIn("active gateway order intent already exists", second["blockers"])
        self.assertEqual(client.submit_call_count, 1)

    def test_live_submit_is_blocked_when_gateway_hard_caps_are_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = SubmittingFakeKiwoomClient()
            gateway = KiwoomSessionGateway(
                client,
                session_id="session-1",
                intent_journal=OrderIntentJournal(Path(tmp) / "journal.json"),
                live_orders_enabled=True,
            )
            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})

            result = gateway.submit_order(order("missing-caps"))

        self.assertFalse(result["accepted"])
        self.assertFalse(result["submitted"])
        self.assertEqual(result["status"], "LIVE_SUBMIT_BLOCKED")
        self.assertIn("gateway max order quantity/value caps are required before live submit", result["blockers"])
        self.assertEqual(client.submit_call_count, 0)

    def test_synchronous_kiwoom_rejection_is_not_reported_as_submitted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = RejectingFakeKiwoomClient()
            gateway = self._gateway(client, Path(tmp) / "journal.json")
            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})

            result = gateway.submit_order(order("rejected-by-kiwoom"))
            replay = gateway.submit_order(order("rejected-by-kiwoom"))

        self.assertFalse(result["accepted"])
        self.assertFalse(result["submitted"])
        self.assertEqual(result["status"], "REJECTED")
        self.assertFalse(replay["submitted"])
        self.assertEqual(client.submit_call_count, 1)

    def test_existing_submit_intent_replays_filled_after_order_store_reconciliation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = SubmittingFakeKiwoomClient()
            journal_path = Path(tmp) / "journal.json"
            order_store = OrderStore(Path(tmp) / "orders.json")
            gateway = self._gateway(client, journal_path, order_store=order_store)
            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})

            first = gateway.submit_order(order("filled-replay"))
            order_store.add(
                {
                    "ts": datetime.now(KST).isoformat(timespec="seconds"),
                    "action": "BUY",
                    "code": "005930",
                    "qty": 1,
                    "status": "FILLED",
                    "fill_pending": False,
                    "order_no": "12345",
                    "metadata": {"idempotency_key": "filled-replay"},
                }
            )
            replay = gateway.submit_order(order("filled-replay"))

        self.assertTrue(first["accepted"])
        self.assertEqual(replay["status"], "FILLED")
        self.assertEqual(replay["reconciliation_source"], "order_store")
        self.assertFalse(replay["submitted"])
        self.assertEqual(client.submit_call_count, 1)

    def test_terminal_order_store_row_unblocks_new_key_for_same_symbol_side(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = SubmittingFakeKiwoomClient()
            journal_path = Path(tmp) / "journal.json"
            order_store = OrderStore(Path(tmp) / "orders.json")
            gateway = self._gateway(client, journal_path, order_store=order_store)
            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})

            first = gateway.submit_order(order("stale-key-1"))
            order_store.add(
                {
                    "ts": datetime.now(KST).isoformat(timespec="seconds"),
                    "action": "BUY",
                    "code": "005930",
                    "qty": 1,
                    "status": "FILLED",
                    "fill_pending": False,
                    "order_no": "12345",
                    "metadata": {"idempotency_key": "stale-key-1"},
                }
            )
            second = gateway.submit_order(order("stale-key-2"))

        self.assertTrue(first["accepted"])
        self.assertTrue(second["accepted"])
        self.assertEqual(second["status"], "ACCEPTED")
        self.assertEqual(client.submit_call_count, 2)

    def test_prepared_idempotency_key_cannot_be_reused_for_different_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = SubmittingFakeKiwoomClient()
            journal_path = Path(tmp) / "journal.json"
            gateway = self._gateway(client, journal_path)
            gateway.handle_request({"action": "account_snapshot_refresh", "account_no": "0000009999", "password": "4321"})
            gateway.intent_journal.prepare(idempotency_key="prepared-key", request=order("prepared-key"))
            changed_order = order("prepared-key")
            changed_order["code"] = "000660"

            result = gateway.submit_order(changed_order)

        self.assertFalse(result["accepted"])
        self.assertFalse(result["submitted"])
        self.assertEqual(result["status"], "IDEMPOTENCY_KEY_CONFLICT")
        self.assertEqual(client.submit_call_count, 0)

    def test_cancel_requires_original_order_number_and_remaining_qty(self) -> None:
        gateway = self._gateway(SubmittingFakeKiwoomClient())

        missing_order_no = gateway.cancel_order({"account_no": "0000009999", "code": "005930", "remaining_qty": 1})
        missing_qty = gateway.cancel_order({"account_no": "0000009999", "code": "005930", "order_no": "12345"})

        self.assertFalse(missing_order_no["accepted"])
        self.assertIn("original order number is required", missing_order_no["blockers"])
        self.assertFalse(missing_qty["accepted"])
        self.assertIn("remaining quantity is required", missing_qty["blockers"])

    def test_cancel_intent_stays_active_until_order_history_shows_terminal_fill(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            journal = OrderIntentJournal(Path(tmp) / "journal.json")
            request = cancel_order("cancel-fill-race")
            journal.prepare(idempotency_key="cancel-fill-race", request=request)
            journal.mark_accepted(
                "cancel-fill-race",
                broker_response={"accepted": True, "ret_code": 0, "broker_order_no": "12345"},
            )

            active = journal.reconcile_cancel_intent(
                "cancel-fill-race",
                open_orders=[
                    {
                        "account_no": "0000009999",
                        "code": "005930",
                        "side": "BUY",
                        "order_no": "12345",
                        "remaining_qty": 1,
                    }
                ],
                order_history=[],
                chejan_events=[],
            )
            still_blocked = journal.retry_allowed("cancel-fill-race")
            reconciled = journal.reconcile_cancel_intent(
                "cancel-fill-race",
                open_orders=[],
                order_history=[
                    {
                        "account_no": "0000009999",
                        "code": "005930",
                        "side": "BUY",
                        "order_no": "12345",
                        "status": "FILLED",
                        "remaining_qty": 0,
                    }
                ],
                chejan_events=[],
            )

        self.assertEqual(active["status"], "ACCEPTED")
        self.assertFalse(still_blocked)
        self.assertEqual(reconciled["status"], "FILLED")
        self.assertEqual(reconciled["reconciliation_source"], "order_history")
        self.assertTrue(journal.retry_allowed("cancel-fill-race"))

    def test_cancel_intent_reconciles_when_chejan_confirms_cancellation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            journal = OrderIntentJournal(Path(tmp) / "journal.json")
            request = cancel_order("cancel-chejan-race", side="SELL")
            journal.prepare(idempotency_key="cancel-chejan-race", request=request)
            journal.mark_accepted(
                "cancel-chejan-race",
                broker_response={"accepted": True, "ret_code": 0, "broker_order_no": "12345"},
            )

            reconciled = journal.reconcile_cancel_intent(
                "cancel-chejan-race",
                open_orders=[],
                order_history=[],
                chejan_events=[
                    {
                        "account_no": "0000009999",
                        "code": "005930",
                        "side": "SELL",
                        "order_no": "12345",
                        "status": "CANCELLED",
                        "remaining_qty": 0,
                    }
                ],
            )

        self.assertEqual(reconciled["status"], "CANCELLED")
        self.assertEqual(reconciled["reconciliation_source"], "chejan_events")
        self.assertTrue(journal.retry_allowed("cancel-chejan-race"))


if __name__ == "__main__":
    unittest.main()
