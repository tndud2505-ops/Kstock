from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import threading
import time
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


class _Frame:
    def __init__(self, rows: list[dict[str, object]] | None = None, columns: list[str] | None = None) -> None:
        source_rows = list(rows or [])
        self._rows = [dict(row) for row in source_rows]
        self.columns = list(columns if columns is not None else (source_rows[0].keys() if source_rows else []))

    @property
    def empty(self) -> bool:
        return not self._rows

    def __len__(self) -> int:
        return len(self._rows)

    def iterrows(self):
        for index, row in enumerate(self._rows):
            yield index, row


try:
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        import pandas  # noqa: F401
except Exception:
    pandas_stub = types.ModuleType("pandas")
    pandas_stub.DataFrame = _Frame
    sys.modules["pandas"] = pandas_stub

from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.account_service_application import AccountService
from domains.execution.broker_client_infra import OrderResult
from domains.execution.execution_service_application import EngineConfig, ExecutionService
from domains.execution.order_store_infra import OrderStore
from domains.position.position_service_application import PositionService
from domains.position.position_store_infra import PositionStore
from domains.risk.risk_service_application import RiskService
from kiwoom_client import KiwoomClient


_KST = timezone(timedelta(hours=9))
_WEB_SHELL_PATH = Path(__file__).resolve().parents[1] / "platform" / "api" / "web_shell_service.py"
_WEB_SHELL_SPEC = spec_from_file_location("account_safety_web_shell_service", _WEB_SHELL_PATH)
if _WEB_SHELL_SPEC is None or _WEB_SHELL_SPEC.loader is None:
    raise RuntimeError(f"Unable to load WebShellService from {_WEB_SHELL_PATH}")
_WEB_SHELL_MODULE = module_from_spec(_WEB_SHELL_SPEC)
_WEB_SHELL_SPEC.loader.exec_module(_WEB_SHELL_MODULE)
WebShellService = _WEB_SHELL_MODULE.WebShellService


class _RecordingBroker:
    mode = "paper"

    def __init__(self) -> None:
        self.sell_calls: list[dict[str, object]] = []

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def place_sell(self, **payload: object) -> OrderResult:
        self.sell_calls.append(dict(payload))
        return OrderResult(
            ok=True,
            order_id="SELL-1",
            fill_price=float(payload.get("price") or 0.0),
            filled_qty=int(payload.get("qty") or 0),
        )


def _openapi_client_with_frame(frame: _Frame | None) -> KiwoomClient:
    client = KiwoomClient.__new__(KiwoomClient)
    client.ensure_login = lambda: None  # type: ignore[method-assign]
    client._block_request_df = lambda *_args, **_kwargs: frame  # type: ignore[method-assign]
    client._df_preview = lambda *_args, **_kwargs: {}  # type: ignore[method-assign]
    return client


def _execution_service(root: Path, position_payload: dict[str, object]) -> tuple[ExecutionService, _RecordingBroker]:
    position_store = PositionStore(root / "positions.json")
    position_store.save({"positions": {str(position_payload["code"]): dict(position_payload)}})
    broker = _RecordingBroker()
    service = ExecutionService(
        position_service=PositionService(position_store),
        risk_service=RiskService(),
        broker_client=broker,
        order_store=OrderStore(root / "orders.json"),
        state_store=AutoTradeStateStore(root / "autotrade_state.json"),
    )
    return service, broker


class OpenApiHoldingContractTests(unittest.TestCase):
    def test_verified_empty_holdings_remain_an_empty_list(self) -> None:
        client = _openapi_client_with_frame(
            _Frame([], columns=["종목번호", "보유수량", "매매가능수량"])
        )

        self.assertEqual(client.get_account_holdings(account_no="0000009999"), [])

    def test_empty_holdings_without_required_schema_fail_closed(self) -> None:
        client = _openapi_client_with_frame(_Frame([]))

        with self.assertRaisesRegex(RuntimeError, "missing required columns"):
            client.get_account_holdings(account_no="0000009999")

    def test_unavailable_holdings_payload_fails_closed(self) -> None:
        client = _openapi_client_with_frame(None)

        with self.assertRaisesRegex(RuntimeError, "holdings response is unavailable"):
            client.get_account_holdings(account_no="0000009999")

    def test_non_dataframe_transport_payload_is_not_treated_as_verified_empty(self) -> None:
        client = KiwoomClient.__new__(KiwoomClient)
        client.ensure_login = lambda: None  # type: ignore[method-assign]
        client._throttle = lambda: None  # type: ignore[method-assign]
        client._api = lambda: type(  # type: ignore[method-assign]
            "Api",
            (),
            {"block_request": lambda _self, *_args, **_kwargs: None},
        )()
        client._df_preview = lambda *_args, **_kwargs: {}  # type: ignore[method-assign]

        with self.assertRaisesRegex(RuntimeError, "response is unavailable"):
            client.get_account_holdings(account_no="0000009999")

    def test_missing_required_holdings_columns_fail_closed(self) -> None:
        client = _openapi_client_with_frame(
            _Frame([{"종목번호": "A005930", "보유수량": "10"}])
        )

        with self.assertRaisesRegex(RuntimeError, "missing required columns"):
            client.get_account_holdings(account_no="0000009999")

    def test_schema_failure_propagates_before_existing_positions_can_be_replaced(self) -> None:
        client = _openapi_client_with_frame(_Frame([]))
        client.get_account_numbers = lambda: ["0000009999"]  # type: ignore[method-assign]
        with tempfile.TemporaryDirectory() as temp_dir:
            positions = PositionService(PositionStore(Path(temp_dir) / "positions.json"))
            positions.upsert_buy(
                code="005930",
                name="Samsung Electronics",
                group_key="semiconductor",
                qty=10,
                price=70_000.0,
                stop_loss=None,
                target_1=None,
                target_2=None,
            )

            with self.assertRaisesRegex(RuntimeError, "missing required columns"):
                rows = AccountService(client, account_no="0000009999").get_holdings()
                positions.replace_positions_from_account(rows)

            preserved = positions.get_position("005930")

        self.assertIsNotNone(preserved)
        self.assertEqual(preserved["qty"], 10)

    def test_explicit_zero_sellable_quantity_is_preserved(self) -> None:
        client = _openapi_client_with_frame(
            _Frame(
                [
                    {
                        "종목번호": "A005930",
                        "종목명": "삼성전자",
                        "보유수량": "10",
                        "매매가능수량": "0",
                    }
                ]
            )
        )

        rows = client.get_account_holdings(account_no="0000009999")

        self.assertTrue(client.strict_account_query_errors)
        self.assertEqual(rows[0]["sellable_qty"], 0)


class OpenApiOrderEvidenceContractTests(unittest.TestCase):
    def test_verified_empty_open_orders_remain_an_empty_list(self) -> None:
        client = _openapi_client_with_frame(
            _Frame(
                [],
                columns=["주문번호", "종목코드", "주문구분", "주문수량", "미체결수량"],
            )
        )

        self.assertEqual(client.get_open_orders(account_no="0000009999"), [])

    def test_unavailable_open_orders_payload_fails_closed(self) -> None:
        client = _openapi_client_with_frame(None)

        with self.assertRaisesRegex(RuntimeError, "open-orders response is unavailable"):
            client.get_open_orders(account_no="0000009999")

    def test_empty_open_orders_without_required_schema_fail_closed(self) -> None:
        client = _openapi_client_with_frame(_Frame([]))

        with self.assertRaisesRegex(RuntimeError, "open-orders response is missing required columns"):
            client.get_open_orders(account_no="0000009999")

    def test_open_orders_reject_mixed_valid_and_blank_identity_rows(self) -> None:
        client = _openapi_client_with_frame(
            _Frame(
                [
                    {
                        "주문번호": "1001",
                        "종목코드": "A005930",
                        "주문구분": "+매수",
                        "주문수량": "1",
                        "미체결수량": "1",
                    },
                    {
                        "주문번호": "",
                        "종목코드": "A000660",
                        "주문구분": "+매수",
                        "주문수량": "1",
                        "미체결수량": "1",
                    },
                ]
            )
        )

        with self.assertRaisesRegex(RuntimeError, "open-orders response has a row with invalid identity"):
            client.get_open_orders(account_no="0000009999")

    def test_account_open_orders_reject_blank_symbol_identity(self) -> None:
        client = _openapi_client_with_frame(
            _Frame(
                [
                    {
                        "주문번호": "1001",
                        "종목코드": "",
                        "주문구분": "+매수",
                        "주문수량": "1",
                        "미체결수량": "1",
                    }
                ]
            )
        )

        with self.assertRaisesRegex(RuntimeError, "account-open-orders response has a row with invalid identity"):
            client.get_account_open_orders(account_no="0000009999")

    def test_verified_empty_recent_history_remains_an_empty_list(self) -> None:
        client = _openapi_client_with_frame(
            _Frame(
                [],
                columns=[
                    "주문번호",
                    "종목코드",
                    "종목번호",
                    "주문구분",
                    "주문수량",
                    "체결량",
                    "체결수량",
                    "미체결수량",
                    "주문잔량",
                ],
            )
        )

        self.assertEqual(
            client.get_recent_order_history(account_no="0000009999", order_date="20260905"),
            [],
        )

    def test_unavailable_recent_history_payload_fails_closed(self) -> None:
        client = _openapi_client_with_frame(None)

        with self.assertRaisesRegex(RuntimeError, "recent-order-history response is unavailable"):
            client.get_recent_order_history(account_no="0000009999", order_date="20260905")

    def test_empty_recent_history_without_required_schema_fails_closed(self) -> None:
        client = _openapi_client_with_frame(_Frame([]))

        with self.assertRaisesRegex(RuntimeError, "recent-order-history response is missing required columns"):
            client.get_recent_order_history(account_no="0000009999", order_date="20260905")

    def test_recent_execution_history_rejects_blank_order_identity(self) -> None:
        client = _openapi_client_with_frame(None)
        exec_frame = _Frame(
            [
                {
                    "주문번호": "",
                    "종목코드": "A005930",
                    "주문구분": "+매수",
                    "주문수량": "1",
                    "체결량": "1",
                    "미체결수량": "0",
                }
            ]
        )
        detail_frame = _Frame(
            [],
            columns=["주문번호", "종목번호", "주문구분", "주문수량", "체결수량", "주문잔량"],
        )
        client._block_request_df = (  # type: ignore[method-assign]
            lambda trcode, *_args, **_kwargs: exec_frame if trcode == "opt10076" else detail_frame
        )

        with self.assertRaisesRegex(RuntimeError, "opt10076 row has invalid identity"):
            client.get_recent_order_history(account_no="0000009999", order_date="20260905")

    def test_recent_account_history_rejects_mixed_valid_and_blank_identity_rows(self) -> None:
        client = _openapi_client_with_frame(None)
        exec_frame = _Frame(
            [],
            columns=["주문번호", "종목코드", "주문구분", "주문수량", "체결량", "미체결수량"],
        )
        detail_frame = _Frame(
            [
                {
                    "주문번호": "1001",
                    "종목번호": "A005930",
                    "주문구분": "+매수",
                    "주문수량": "1",
                    "체결수량": "1",
                    "주문잔량": "0",
                },
                {
                    "주문번호": "1002",
                    "종목번호": "",
                    "주문구분": "+매수",
                    "주문수량": "1",
                    "체결수량": "1",
                    "주문잔량": "0",
                },
            ]
        )
        client._block_request_df = (  # type: ignore[method-assign]
            lambda trcode, *_args, **_kwargs: exec_frame if trcode == "opt10076" else detail_frame
        )

        with self.assertRaisesRegex(RuntimeError, "opw00007 row has invalid identity"):
            client.get_recent_order_history(account_no="0000009999", order_date="20260905")


class StrictAccountPasswordFallbackContractTests(unittest.TestCase):
    class _AlwaysFailingClient:
        strict_account_query_errors = True

        def __init__(self) -> None:
            self.overview_passwords: list[str] = []
            self.holdings_passwords: list[str] = []
            self.history_passwords: list[str] = []

        def get_account_numbers(self) -> list[str]:
            return ["0000009999"]

        def get_account_overview(self, *, account_no: str, password: str = "") -> dict[str, object]:
            self.overview_passwords.append(password)
            raise RuntimeError(f"overview failed for password length {len(password)}")

        def get_account_holdings(self, *, account_no: str, password: str = "") -> list[dict[str, object]]:
            self.holdings_passwords.append(password)
            raise RuntimeError(f"holdings failed for password length {len(password)}")

        def get_recent_order_history(
            self,
            *,
            account_no: str,
            password: str = "",
            order_date: str | None = None,
        ) -> list[dict[str, object]]:
            self.history_passwords.append(password)
            raise RuntimeError(f"history failed for password length {len(password)}")

    def test_strict_snapshot_tries_all_password_candidates_before_raising(self) -> None:
        client = self._AlwaysFailingClient()

        with self.assertRaisesRegex(RuntimeError, "overview failed"):
            AccountService(client, account_no="0000009999", password="1234").get_snapshot()

        self.assertEqual(client.overview_passwords, ["1234", ""])

    def test_strict_holdings_try_all_password_candidates_before_raising(self) -> None:
        client = self._AlwaysFailingClient()

        with self.assertRaisesRegex(RuntimeError, "holdings failed"):
            AccountService(client, account_no="0000009999", password="1234").get_holdings()

        self.assertEqual(client.holdings_passwords, ["1234", ""])

    def test_strict_history_tries_all_password_candidates_before_raising(self) -> None:
        client = self._AlwaysFailingClient()

        with self.assertRaisesRegex(RuntimeError, "history failed"):
            AccountService(client, account_no="0000009999", password="1234").get_recent_order_history()

        self.assertEqual(client.history_passwords, ["1234", ""])


class AccountOverviewErrorContractTests(unittest.TestCase):
    def test_openapi_overview_does_not_hide_actual_query_errors(self) -> None:
        client = KiwoomClient.__new__(KiwoomClient)
        client._backend = "real"
        client._block_request_df = lambda *_args, **_kwargs: (_ for _ in ()).throw(  # type: ignore[method-assign]
            RuntimeError("actual overview transport failure")
        )

        with self.assertRaisesRegex(RuntimeError, "actual overview transport failure"):
            client.get_account_overview(account_no="0000009999", password="1234")


class LiveAccountEvidenceBoundaryTests(unittest.TestCase):
    def test_malformed_open_order_rows_never_expire_local_pending_orders(self) -> None:
        client = _openapi_client_with_frame(None)
        client.get_account_numbers = lambda: ["0000009999"]  # type: ignore[method-assign]
        client.drain_chejan_events = lambda **_kwargs: []  # type: ignore[method-assign]
        verified_empty = _Frame(
            [],
            columns=[
                "종목번호",
                "종목코드",
                "보유수량",
                "매매가능수량",
                "주문번호",
                "주문구분",
                "주문수량",
                "체결량",
                "체결수량",
                "미체결수량",
                "주문잔량",
            ],
        )
        malformed_open_orders = _Frame(
            [
                {
                    "주문번호": "1001",
                    "종목코드": "A005930",
                    "주문구분": "+매수",
                    "주문수량": "1",
                    "미체결수량": "1",
                },
                {
                    "주문번호": "",
                    "종목코드": "A000660",
                    "주문구분": "+매수",
                    "주문수량": "1",
                    "미체결수량": "1",
                },
            ]
        )
        client._block_request_df = (  # type: ignore[method-assign]
            lambda trcode, *_args, **_kwargs: malformed_open_orders if trcode == "opt10075" else verified_empty
        )
        expire_calls: list[list[str]] = []

        class _OrderStoreProbe:
            def apply_chejan_events(self, _events: list[dict[str, object]]) -> None:
                pass

            def apply_open_orders(self, _rows: list[dict[str, object]]) -> None:
                pass

            def apply_order_history(self, _rows: list[dict[str, object]]) -> None:
                pass

            def expire_missing_live_open_orders(self, *, live_order_nos: list[str], as_of: str) -> None:
                expire_calls.append(list(live_order_nos))
                raise RuntimeError("stop after unsafe expiry probe")

        service = object.__new__(WebShellService)
        service.client = client
        service.order_store = _OrderStoreProbe()
        service._load_account_credentials = lambda: ("0000009999", "1234", "runtime")
        service._cached_account_payload = lambda: {"resolved_account_no": "0000009999"}
        service._save_state_patch = lambda **_updates: None

        result = WebShellService._sync_positions_from_live_account(service)

        self.assertFalse(result["ok"])
        self.assertIn("open-orders response has a row with invalid identity", str(result.get("error") or ""))
        self.assertEqual(expire_calls, [])


class SellableQuantityContractTests(unittest.TestCase):
    def test_position_sync_and_reduction_preserve_explicit_zero(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            service = PositionService(PositionStore(Path(temp_dir) / "positions.json"))
            service.replace_positions_from_account(
                [{"code": "005930", "qty": 10, "sellable_qty": 0, "avg_price": 70_000.0}]
            )

            synced = service.get_position("005930")
            service.reduce_or_close(code="005930", qty=1, price=69_000.0, reason="TEST")
            reduced = service.get_position("005930")

        self.assertEqual(synced["sellable_qty"], 0)
        self.assertEqual(reduced["sellable_qty"], 0)

    def test_stale_sell_reprice_does_not_cancel_when_sellable_quantity_is_zero(self) -> None:
        service = ExecutionService.__new__(ExecutionService)
        service.config = EngineConfig()
        now = datetime.now(_KST)

        candidate = service._stale_sell_reprice_candidate(
            row={
                "reason": "stop_loss",
                "order_no": "12345",
                "submitted_price": 70_000.0,
                "remaining_qty": 10,
                "ts": (now - timedelta(minutes=4)).isoformat(timespec="seconds"),
            },
            pos={"code": "005930", "qty": 10, "sellable_qty": 0},
            current_price=69_000.0,
            now=now,
        )

        self.assertIsNone(candidate)

    def test_cancelled_sell_reprice_is_skipped_when_sellable_quantity_is_zero(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            service, broker = _execution_service(
                Path(temp_dir),
                {
                    "code": "005930",
                    "qty": 10,
                    "sellable_qty": 0,
                    "avg_price": 70_000.0,
                    "current_price": 69_000.0,
                    "status": "OPEN",
                    "exit_reprice_pending_after_cancel": True,
                    "exit_reprice_qty": 10,
                    "exit_reprice_reason": "stop_loss",
                },
            )

            actions = service.monitor_and_sell(current_price_by_code={"005930": 69_000.0})

        self.assertEqual(actions[0]["reason"], "exit_reprice_not_sellable")
        self.assertEqual(broker.sell_calls, [])

    def test_partial_fill_cleanup_is_skipped_when_sellable_quantity_is_zero(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            service, broker = _execution_service(
                Path(temp_dir),
                {
                    "code": "005930",
                    "qty": 10,
                    "sellable_qty": 0,
                    "avg_price": 70_000.0,
                    "current_price": 69_000.0,
                    "status": "OPEN",
                    "partial_fill_cleanup_required": True,
                },
            )

            actions = service.monitor_and_sell(current_price_by_code={"005930": 69_000.0})

        self.assertEqual(actions[0]["reason"], "under_minimum_partial_fill_not_sellable")
        self.assertEqual(broker.sell_calls, [])

    def test_normal_stop_sell_is_skipped_when_sellable_quantity_is_zero(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            service, broker = _execution_service(
                Path(temp_dir),
                {
                    "code": "005930",
                    "qty": 10,
                    "sellable_qty": 0,
                    "avg_price": 70_000.0,
                    "current_price": 69_000.0,
                    "stop_loss": 69_500.0,
                    "status": "OPEN",
                },
            )

            actions = service.monitor_and_sell(current_price_by_code={"005930": 69_000.0})

        self.assertEqual(actions[0]["reason"], "position_not_sellable")
        self.assertEqual(broker.sell_calls, [])


class PositionMutationConcurrencyContractTests(unittest.TestCase):
    def test_two_position_services_serialize_the_full_read_modify_write(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "positions.json"
            counter_lock = threading.Lock()
            start = threading.Barrier(2)
            active_saves = 0
            max_active_saves = 0

            class _ObservedPositionStore(PositionStore):
                def save(self, data: dict[str, object]) -> None:
                    nonlocal active_saves, max_active_saves
                    with counter_lock:
                        active_saves += 1
                        max_active_saves = max(max_active_saves, active_saves)
                    try:
                        time.sleep(0.03)
                        super().save(data)
                    finally:
                        with counter_lock:
                            active_saves -= 1

            def upsert(code: str) -> None:
                service = PositionService(_ObservedPositionStore(path))
                start.wait()
                service.upsert_buy(
                    code=code,
                    name=code,
                    group_key="test",
                    qty=1,
                    price=10_000.0,
                    stop_loss=None,
                    target_1=None,
                    target_2=None,
                )

            with ThreadPoolExecutor(max_workers=2) as executor:
                futures = [executor.submit(upsert, "000001"), executor.submit(upsert, "000002")]
                for future in futures:
                    future.result()

            stored_codes = {row["code"] for row in PositionService(PositionStore(path)).list_positions()}

        self.assertEqual(max_active_saves, 1)
        self.assertEqual(stored_codes, {"000001", "000002"})


if __name__ == "__main__":
    unittest.main()
