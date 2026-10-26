import unittest
import threading
import tempfile
from unittest import mock
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from domains.execution.account_service_application import AccountService
from domains.execution.order_store_infra import OrderStore
from domains.execution.strategy_instance_ledger import CHART, LEGACY
from domains.position.position_service_application import PositionService
from domains.position.position_store_infra import PositionStore

_WEB_SHELL_SERVICE_PATH = Path(__file__).resolve().parents[1] / "platform" / "api" / "web_shell_service.py"
_WEB_SHELL_SERVICE_SPEC = spec_from_file_location("kiwom_web_shell_service", _WEB_SHELL_SERVICE_PATH)
if _WEB_SHELL_SERVICE_SPEC is None or _WEB_SHELL_SERVICE_SPEC.loader is None:
    raise RuntimeError(f"Unable to load WebShellService from {_WEB_SHELL_SERVICE_PATH}")
_WEB_SHELL_SERVICE_MODULE = module_from_spec(_WEB_SHELL_SERVICE_SPEC)
_WEB_SHELL_SERVICE_SPEC.loader.exec_module(_WEB_SHELL_SERVICE_MODULE)
WebShellService = _WEB_SHELL_SERVICE_MODULE.WebShellService


class _NoAccountsClient:
    def get_account_numbers(self) -> list[str]:
        return []


class _ConnectedPrimaryClient:
    def backend_status(self) -> dict:
        return {"backend": "real", "connected": True}

    def get_account_numbers(self) -> list[str]:
        return ["0000009999"]

    def is_connected(self) -> bool:
        return True

    def get_server_gubun(self) -> str:
        return "0"


class _UninitializedPrimaryClient:
    kiwoom = None

    def backend_status(self) -> dict:
        raise AssertionError("primary backend probe should not run before ActiveX initialization")

    def is_connected(self) -> bool:
        raise AssertionError("primary connection probe should not run before ActiveX initialization")

    def login(self, timeout_sec: float = 60.0) -> None:
        raise AssertionError("primary login should stay deferred until a live helper session exists")


class _PrimedDisconnectedPrimaryClient:
    kiwoom = object()

    def is_connected(self) -> bool:
        return False

    def login(self, timeout_sec: float = 60.0) -> None:
        raise AssertionError("primary login should stay deferred until a live helper session exists")


class _OverviewPasswordFallbackClient:
    def __init__(self) -> None:
        self.passwords: list[str] = []

    def get_account_numbers(self) -> list[str]:
        return ["0000009999"]

    def get_account_overview(self, *, account_no: str, password: str = "") -> dict:
        self.passwords.append(password)
        if password == "":
            return {
                "deposit": 1000.0,
                "orderable_cash": 900.0,
                "withdrawable_cash": 800.0,
                "d2_estimated_cash": 700.0,
                "total_eval_amount": 300.0,
                "total_buy_amount": 250.0,
                "total_pnl_amount": 50.0,
                "total_return_pct": 20.0,
            }
        return {
            "deposit": None,
            "orderable_cash": None,
            "withdrawable_cash": None,
            "d2_estimated_cash": None,
            "total_eval_amount": None,
            "total_buy_amount": None,
            "total_pnl_amount": None,
            "total_return_pct": None,
        }


class _HoldingOnlyAccountService:
    holdings: list[dict] = []
    open_orders: list[dict] = []

    def __init__(self, *_args, **_kwargs) -> None:
        pass

    def get_open_orders(self) -> list[dict]:
        return list(self.open_orders)

    def get_recent_order_history(self, order_date=None) -> list[dict]:
        return []

    def get_holdings(self) -> list[dict]:
        return list(self.holdings)


class LiveHoldingsSyncTests(unittest.TestCase):
    def test_custom_partial_recovery_requires_exact_owner_account_and_entry(self):
        owner, code, account = "pullback-trial", "005930", "0000009999"
        entry = f"strategy/{owner}/entry"
        with tempfile.TemporaryDirectory() as directory:
            positions = PositionService(PositionStore(Path(directory) / "positions.json"))
            positions.configure_strategy_instances({"instances": [
                {"id": LEGACY, "new_buys": True},
                {"id": owner, "kind": "existing_shortterm", "new_buys": False}]})
            positions.replace_positions_from_account([{"code": code, "account_no": account,
                "engine_id": owner, "position_entry_key": entry, "qty": 8,
                "avg_price": 1000, "stop_loss": 900, "target_1": 1120}])
            order = {"code": code, "account_no": account, "engine_id": owner,
                "position_entry_key": entry, "action": "SELL", "reason": "target_1",
                "metadata": {"idempotency_key": f"strategy/{owner}/sell-1"},
                "broker_mode": "real", "status": "PARTIAL", "filled_qty": 2,
                "broker_confirmed_filled_qty": 2, "order_qty": 5, "order_no": "101",
                "order_date": "20261014", "broker_fill_observed_at": "2026-10-14T10:00:00+09:00"}
            for bad in ({"engine_id": CHART}, {"position_entry_key": entry + "-old"},
                        {"account_no": "0000008888"}, {"broker_confirmed_filled_qty": 0}):
                self.assertEqual(positions.apply_confirmed_chart_partials([{**order, **bad}], account_no=account), [])
            self.assertEqual(positions.apply_confirmed_chart_partials([order], account_no=account), [code])
            restored = positions.get_position(code)
            self.assertTrue(restored["partial_taken"])
            self.assertEqual(restored["stop_loss"], 1000)

    def test_custom_shortterm_restart_recovers_exact_risk_context_without_chart_scenario(self):
        owner, account, code = "pullback-trial", "0000009999", "005930"
        entry = f"strategy/{owner}/entry"
        with tempfile.TemporaryDirectory() as directory:
            service = object.__new__(WebShellService)
            service.client = object()
            service.position_service = PositionService(PositionStore(Path(directory) / "positions.json"))
            service.position_service.configure_strategy_instances({"instances": [
                {"id": LEGACY, "new_buys": True},
                {"id": owner, "kind": "existing_shortterm", "new_buys": False}]})
            service.order_store = OrderStore(Path(directory) / "orders.json")
            service.order_store.add({"ts": "2026-10-14T09:16:00+09:00", "order_date": "20261014",
                "account_no": account, "order_no": "100", "code": code, "action": "BUY",
                "engine_id": owner, "scenario_id": "", "metadata": {"idempotency_key": entry},
                "broker_mode": "real", "status": "FILLED", "qty": 10, "filled_qty": 10,
                "broker_confirmed_filled_qty": 10, "fill_pending": False,
                "stop_loss": 900, "target_1": 1120, "target_2": 1200, "trade_setup": "pullback"})
            service._load_account_credentials = lambda: ("9999", "", "runtime")
            service._cached_account_payload = lambda: {"resolved_account_no": account}
            service._save_state_patch = lambda **kw: None
            service.state_store = type("State", (), {"load": lambda self: {}})()
            class Account(_HoldingOnlyAccountService):
                account_no = account
                holdings = [{"code": code, "engine_id": owner, "position_entry_key": entry,
                             "qty": 10, "avg_price": 1000, "current_price": 1100}]
                def get_recent_order_history(self, order_date=None):
                    return []
            with mock.patch.object(_WEB_SHELL_SERVICE_MODULE, "AccountService", Account):
                result = service._sync_positions_from_live_account()
            self.assertTrue(result["ok"], result)
            position = service.position_service.get_position(code)
            self.assertEqual((position["engine_id"], position["stop_loss"], position["target_2"]), (owner, 900, 1200))
            self.assertEqual(position["position_entry_key"], entry)

    def test_restart_sync_recovers_only_current_chart_entry_and_dated_fill(self) -> None:
        from datetime import datetime, timezone, timedelta
        with tempfile.TemporaryDirectory() as directory:
            service = object.__new__(WebShellService)
            service.client = object()
            service.position_service = PositionService(PositionStore(Path(directory) / "positions.json"))
            service.position_service._store.save({"positions": {"005930": {
                "code": "005930", "qty": 10, "avg_price": 1000, "engine_id": CHART,
                "account_no": "0000009999", "scenario_id": "stale-unanchored", "stop_loss": 777,
                "opened_at": "2026-09-01T09:16:00+09:00", "chart_entry_session": "20260901",
                "chart_partial_session": "20260902", "partial_taken": True}}})
            service.order_store = OrderStore(Path(directory) / "orders.json")
            service._load_account_credentials = lambda: ("9999", "", "runtime")
            service._cached_account_payload = lambda: {"resolved_account_no": "0000009999"}
            service._save_state_patch = lambda **kw: None
            service.state_store = type("State", (), {"load": lambda self: {}})()
            entry_key = f"strategy/{CHART}/current-entry"
            order = {"ts": "2026-10-14T09:16:00+09:00", "order_date": "20261014",
                "account_no": "0000009999", "order_no": "100", "code": "005930", "action": "BUY",
                "engine_id": CHART, "scenario_id": "current", "metadata": {"idempotency_key": entry_key},
                "broker_mode": "real", "status": "CANCELLED", "qty": 10, "order_qty": 10, "filled_qty": 0,
                "fill_pending": False, "stop_loss": 900, "target_1": None, "target_2": None}
            service.order_store.add(order)
            service.order_store.add({**order, "order_no": "101", "scenario_id": "other",
                "stop_loss": 777, "metadata": {"idempotency_key": f"strategy/{CHART}/other-entry"}})
            calls = []
            class Account(_HoldingOnlyAccountService):
                account_no = "0000009999"
                holdings = [{"code": "005930", "engine_id": CHART, "position_entry_key": entry_key,
                             "qty": 10, "avg_price": 1000, "current_price": 1100}]
                def get_recent_order_history(self, order_date=None):
                    calls.append(order_date)
                    return [{**order, "source": "kt00007", "exchange": "KRX", "filled_qty_total": 10,
                             "remaining_qty": 0, "fill_price": 1000}] if order_date == "20261014" else []
            now = datetime(2026, 10, 15, 9, tzinfo=timezone(timedelta(hours=9)))
            with mock.patch.object(_WEB_SHELL_SERVICE_MODULE, "AccountService", Account), \
                 mock.patch.object(_WEB_SHELL_SERVICE_MODULE, "_now_kst", return_value=now), \
                 mock.patch("domains.execution.order_store_infra._now_iso", return_value=now.isoformat()):
                result = service._sync_positions_from_live_account()
            self.assertTrue(result["ok"], result)
            self.assertEqual(calls, ["20261015", "20261014"])
            position = service.position_service.get_position("005930")
            self.assertEqual(position["scenario_id"], "current")
            self.assertEqual(position["stop_loss"], 900)
            self.assertEqual(position["chart_entry_session"], "20261014")
            confirmed = next(row for row in service.order_store.list_all() if row.get("order_no") == "100")
            self.assertEqual(confirmed["filled_qty"], 10)
            self.assertEqual(confirmed["status"], "CANCELLED")
            self.assertFalse(confirmed["fill_pending"])
            self.assertEqual(position["opened_at"], "")
            self.assertFalse(position["partial_taken"])
            self.assertNotIn("chart_partial_session", position)
            service._restore_cached_position_strategy_context({})
            self.assertEqual(service.position_service.get_position("005930")["stop_loss"], 900)

    def test_chart_sessions_recover_from_exact_dated_krx_orders_after_restart(self) -> None:
        from domains.recommendation.chart_live_strategy import completed_holding_sessions, structural_exit_stop
        from datetime import datetime, timezone, timedelta
        account, code = "0000009999", "005930"
        entry = f"strategy/{CHART}/entry-one"
        sell = f"strategy/{CHART}/sell-one"
        with tempfile.TemporaryDirectory() as directory:
            store = PositionStore(Path(directory) / "positions.json")
            positions = PositionService(store)
            orders = OrderStore(Path(directory) / "orders.json")
            base = {"code": code, "account_no": account, "engine_id": CHART,
                    "scenario_id": "scenario-one", "position_entry_key": entry,
                    "qty": 8, "avg_price": 1000, "stop_loss": 900, "opened_at": ""}
            positions.replace_positions_from_account([base])
            for side, key, qty, filled, number in (("BUY", entry, 10, 10, "100"), ("SELL", sell, 5, 2, "101")):
                local = {"ts": "2026-10-14T09:16:00+09:00", "order_date": "20261014",
                         "account_no": account, "code": code, "engine_id": CHART,
                         "scenario_id": "scenario-one", "position_entry_key": entry,
                         "metadata": {"idempotency_key": key}, "order_no": number,
                         "action": side, "reason": "target_1" if side == "SELL" else "rule_engine_buy",
                         "broker_mode": "real", "status": "SUBMITTED", "fill_pending": True,
                         "qty": qty, "order_qty": qty}
                orders.add(local)
                with mock.patch("domains.execution.order_store_infra._now_iso", return_value="2026-10-15T09:00:00+09:00"):
                    proof = orders.apply_order_history([{**local, "source": "kt00007", "exchange": "KRX",
                        "filled_qty_total": filled, "remaining_qty": qty-filled, "fill_price": 1100}])[0]
                self.assertEqual(proof["broker_fill_session"], "20261014")
            positions = PositionService(PositionStore(store._path))
            self.assertEqual(positions.apply_confirmed_chart_partials(orders.list_all(), account_no=account), [code])
            recovered = positions.get_position(code)
            self.assertEqual(recovered["chart_entry_session"], "20261014")
            self.assertEqual(recovered["chart_partial_session"], "20261014")
            self.assertEqual(recovered["opened_at"], "")
            self.assertEqual(recovered["stop_loss"], 900)
            now = datetime(2026, 10, 15, 9, tzinfo=timezone(timedelta(hours=9)))
            self.assertEqual(completed_holding_sessions(recovered, now), 1)
            self.assertEqual(structural_exit_stop(recovered, None, now), 1000)
            self.assertEqual(structural_exit_stop(recovered, None, now-timedelta(days=1)), 900)
            positions.replace_positions_from_account([{**base, "position_entry_key": f"strategy/{CHART}/entry-two"}])
            self.assertEqual(positions.apply_confirmed_chart_partials(orders.list_all(), account_no=account), [])
            self.assertNotIn("chart_entry_session", positions.get_position(code))
            self.assertFalse(positions.get_position(code)["partial_taken"])
            positions.replace_positions_from_account([{**base, "position_entry_key": ""}])
            unknown = positions.get_position(code)
            self.assertNotIn("position_entry_key", unknown)
            self.assertNotIn("chart_entry_session", unknown)
            self.assertEqual(positions.apply_confirmed_chart_partials(orders.list_all(), account_no=account), [])

    def test_chart_partial_restore_uses_broker_fill_and_exact_position_cycle(self) -> None:
        account = "0000009999"
        opened = "2026-10-14T09:01:00+09:00"
        pending = {"account_no": account, "order_date": "20261014", "order_no": "12345",
                   "code": "005930", "action": "SELL", "engine_id": CHART,
                   "scenario_id": "entry-cycle", "position_opened_at": opened,
                   "reason": "target_1", "broker_mode": "real", "status": "SUBMITTED",
                   "qty": 5, "order_qty": 5, "fill_pending": True}
        with tempfile.TemporaryDirectory() as directory:
            store = PositionStore(Path(directory) / "positions.json")
            positions = PositionService(store)
            orders = OrderStore(Path(directory) / "orders.json")
            base = {"code": "005930", "account_no": account, "engine_id": CHART,
                    "scenario_id": "entry-cycle", "opened_at": opened,
                    "qty": 8, "avg_price": 1000, "stop_loss": 900, "partial_taken": False}
            store.save({"positions": {"005930": base}})
            orders.add(pending)
            self.assertEqual(positions.apply_confirmed_chart_partials(orders.list_all(), account_no=account), [])
            fill = {**pending, "source": "ka10076", "order_status": "PARTIAL",
                    "filled_qty_total": 2, "remaining_qty": 3, "fill_price": 1125}
            with mock.patch("domains.execution.order_store_infra._now_iso", return_value="2026-10-14T10:00:00+09:00"):
                confirmed = orders.apply_order_history([fill])[0]
            self.assertEqual(confirmed["broker_confirmed_filled_qty"], 2)
            for changes in ({"account_no": "0000008888"}, {"engine_id": LEGACY},
                            {"scenario_id": "old-cycle"}, {"position_opened_at": "2026-10-13T09:01:00+09:00"},
                            {"reason": "stop_loss"}, {"broker_confirmed_filled_qty": 0},
                            {"broker_fill_observed_at": ""}):
                with self.subTest(changes=changes):
                    self.assertEqual(positions.apply_confirmed_chart_partials(
                        [{**confirmed, **changes}], account_no=account), [])
            self.assertEqual(positions.apply_confirmed_chart_partials([confirmed], account_no=account), ["005930"])
            pos = positions.get_position("005930")
            self.assertTrue(pos["partial_taken"])
            self.assertEqual(pos["stop_loss"], 900)
            self.assertNotIn("chart_partial_session", pos)
            self.assertEqual(positions.apply_confirmed_chart_partials([confirmed], account_no=account), [])
            with mock.patch("domains.execution.order_store_infra._now_iso", return_value="2026-10-14T10:02:00+09:00"):
                terminal = orders.apply_order_history([{**fill, "filled_qty_total": 5, "remaining_qty": 0,
                                                       "order_status": "FILLED"}])[0]
            self.assertEqual(terminal["broker_fill_observed_at"], confirmed["broker_fill_observed_at"])
            self.assertEqual(terminal["broker_confirmed_filled_qty"], 5)
            store.save({"positions": {"005930": {**base, "opened_at": "2026-10-14T11:00:00+09:00"}}})
            self.assertEqual(positions.apply_confirmed_chart_partials([terminal], account_no=account), [])
            with self.assertRaisesRegex(ValueError, "account conflict"):
                positions.replace_positions_from_account([{**base, "account_no": "0000008888"}])
            unbound = {k: v for k, v in base.items() if k != "account_no"}
            store.save({"positions": {"005930": unbound}})
            positions.replace_positions_from_account([base])
            self.assertNotIn("account_no", positions.get_position("005930"))
            self.assertEqual(positions.apply_confirmed_chart_partials([confirmed], account_no=account), [])

    def test_live_sync_applies_confirmed_chart_partial_without_inventing_fill_date(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = PositionStore(Path(directory) / "positions.json")
            positions = PositionService(store)
            opened = "2026-10-14T09:01:00+09:00"
            store.save({"positions": {"005930": {"code": "005930", "qty": 10, "avg_price": 1000,
                "stop_loss": 900, "engine_id": CHART, "scenario_id": "entry", "opened_at": opened,
                "account_no": "0000009999"}}})
            orders = OrderStore(Path(directory) / "orders.json")
            pending = {"account_no": "0000009999", "order_date": "20261014", "order_no": "12345",
                "code": "005930", "action": "SELL", "engine_id": CHART, "scenario_id": "entry",
                "position_opened_at": opened, "reason": "target_1", "broker_mode": "real",
                "status": "SUBMITTED", "qty": 5, "order_qty": 5, "fill_pending": True}
            orders.add(pending)
            class Account(_HoldingOnlyAccountService):
                holdings = [{"code": "005930", "qty": 5, "avg_price": 1000, "current_price": 1100}]
                def get_recent_order_history(self, order_date=None):
                    return [{**pending, "source": "ka10076", "order_status": "FILLED",
                             "filled_qty_total": 5, "remaining_qty": 0, "fill_price": 1125}]
            service = object.__new__(WebShellService)
            service.client = object()
            service.position_service, service.order_store = positions, orders
            service._load_account_credentials = lambda: ("9999", "", "runtime")
            service._cached_account_payload = lambda: {"resolved_account_no": "0000009999"}
            service._save_state_patch = lambda **kwargs: None
            service.state_store = type("State", (), {"load": lambda self: {}})()
            with mock.patch.object(_WEB_SHELL_SERVICE_MODULE, "AccountService", Account):
                result = service._sync_positions_from_live_account()
            self.assertTrue(result["ok"], result)
            self.assertTrue(positions.get_position("005930")["partial_taken"])
            self.assertNotIn("chart_partial_session", positions.get_position("005930"))

    def test_chart_sync_preserves_confirmed_partial_but_does_not_infer_it(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = PositionStore(Path(temp_dir) / "positions.json")
            service = PositionService(store)
            entered = "2026-10-12T09:01:00+09:00"
            base = {"code": "005930", "qty": 10, "peak_qty": 10,
                    "avg_price": 1000, "engine_id": CHART, "opened_at": entered,
                    "partial_taken": False, "stop_loss": 900}
            store.save({"positions": {"005930": base}})
            row = {"code": "005930", "qty": 5, "avg_price": 1000,
                   "engine_id": CHART, "partial_taken": True,
                   "chart_partial_session": "20261013"}
            service.replace_positions_from_account([row])
            pos = service.get_position("005930")
            self.assertFalse(pos["partial_taken"])
            self.assertNotIn("chart_partial_session", pos)
            self.assertEqual(pos["opened_at"], entered)
            service.merge_strategy_contexts({"005930": {"partial_taken": True}})
            self.assertFalse(service.get_position("005930")["partial_taken"])

            pos.update(partial_taken=True, chart_partial_session="20261014")
            store.save({"positions": {"005930": pos}})
            service.replace_positions_from_account([row])
            service.merge_strategy_contexts({"005930": {"partial_taken": False}})
            restarted = PositionService(PositionStore(store._path)).get_position("005930")
            self.assertTrue(restarted["partial_taken"])
            self.assertEqual(restarted["chart_partial_session"], "20261014")
            self.assertEqual(restarted["stop_loss"], 900)

            # An observed flat snapshot ends this position cycle.
            service.replace_positions_from_account([])
            service.replace_positions_from_account([row])
            reopened = service.get_position("005930")
            self.assertFalse(reopened["partial_taken"])
            self.assertNotIn("chart_partial_session", reopened)
            self.assertEqual(reopened["opened_at"], "")
            service.replace_positions_from_account([{**row, "opened_at": entered}])
            self.assertEqual(service.get_position("005930")["opened_at"], entered)

            store.save({"positions": {"005930": {**base, "engine_id": LEGACY}}})
            service.replace_positions_from_account([{**row, "engine_id": LEGACY}])
            self.assertTrue(service.get_position("005930")["partial_taken"])

    def test_account_snapshot_falls_back_to_account_window_auto_password(self) -> None:
        client = _OverviewPasswordFallbackClient()
        service = AccountService(client, account_no="9999", password="1234")

        snapshot = service.get_snapshot()

        self.assertIsNotNone(snapshot)
        assert snapshot is not None
        self.assertEqual(snapshot.account_no, "0000009999")
        self.assertEqual(snapshot.orderable_cash, 900.0)
        self.assertEqual(client.passwords, ["1234", ""])
        self.assertIsNone(service.last_snapshot_error)

    def test_live_holdings_sync_restores_trade_plan_from_candidate_snapshot(self) -> None:
        original_account_service = _WEB_SHELL_SERVICE_MODULE.AccountService

        with tempfile.TemporaryDirectory() as temp_dir:
            positions_path = Path(temp_dir) / "positions.json"
            orders_path = Path(temp_dir) / "orders.json"
            position_service = PositionService(PositionStore(positions_path))
            order_store = OrderStore(orders_path)
            order_store.add(
                {
                    "action": "BUY",
                    "code": "108320",
                    "qty": 1,
                    "price": 61200.0,
                    "reason": "rule_engine_buy",
                    "status": "SUBMITTED",
                    "broker_mode": "real",
                    "fill_pending": True,
                    "name": "LX세미콘",
                }
            )

            service = object.__new__(WebShellService)
            service.client = object()
            service.position_service = position_service
            service.order_store = order_store
            service._load_account_credentials = lambda: ("9999", "1234", "runtime")
            service._cached_account_payload = lambda: {"resolved_account_no": "0000009999"}
            service._save_state_patch = lambda **_kwargs: None
            service.state_store = type(
                "StateStore",
                (),
                {
                    "load": lambda _self: {
                        "candidate_snapshot": {
                            "candidates": [
                                {
                                    "code": "108320",
                                    "name": "LX세미콘",
                                    "group_key": "semiconductor",
                                    "trade_plan": {
                                        "stop_loss": 59306.4,
                                        "target_1": 66401.68,
                                        "target_2": 69239.79,
                                    },
                                }
                            ]
                        }
                    }
                },
            )()

            _HoldingOnlyAccountService.holdings = [
                {
                    "code": "108320",
                    "name": "LX세미콘",
                    "qty": 1,
                    "sellable_qty": 1,
                    "avg_price": 61200.0,
                    "current_price": 61100.0,
                }
            ]
            _WEB_SHELL_SERVICE_MODULE.AccountService = _HoldingOnlyAccountService
            try:
                result = WebShellService._sync_positions_from_live_account(service)
                synced = position_service.get_position("108320")
            finally:
                _WEB_SHELL_SERVICE_MODULE.AccountService = original_account_service

        self.assertTrue(result["ok"])
        self.assertIsNotNone(synced)
        self.assertEqual(synced["group_key"], "semiconductor")
        self.assertEqual(synced["stop_loss"], 59306.4)
        self.assertEqual(synced["target_1"], 66401.68)
        self.assertEqual(synced["target_2"], 69239.79)

    def test_live_holdings_sync_restores_trade_plan_from_recent_buy_order(self) -> None:
        original_account_service = _WEB_SHELL_SERVICE_MODULE.AccountService

        with tempfile.TemporaryDirectory() as temp_dir:
            positions_path = Path(temp_dir) / "positions.json"
            orders_path = Path(temp_dir) / "orders.json"
            position_service = PositionService(PositionStore(positions_path))
            order_store = OrderStore(orders_path)
            order_store.add(
                {
                    "action": "BUY",
                    "code": "005850",
                    "qty": 1,
                    "price": 64998.11,
                    "reason": "rule_engine_buy",
                    "status": "SUBMITTED",
                    "broker_mode": "real",
                    "fill_pending": True,
                    "name": "에스엘",
                    "group_key": "auto",
                    "stop_loss": 62977.39,
                    "target_1": 70555.11,
                    "target_2": 73586.2,
                }
            )

            service = object.__new__(WebShellService)
            service.client = object()
            service.position_service = position_service
            service.order_store = order_store
            service._load_account_credentials = lambda: ("9999", "1234", "runtime")
            service._cached_account_payload = lambda: {"resolved_account_no": "0000009999"}
            service._save_state_patch = lambda **_kwargs: None
            service.state_store = type("StateStore", (), {"load": lambda _self: {}})()

            _HoldingOnlyAccountService.holdings = [
                {
                    "code": "005850",
                    "name": "에스엘",
                    "qty": 1,
                    "sellable_qty": 1,
                    "avg_price": 64998.11,
                    "current_price": 64998.11,
                }
            ]
            _WEB_SHELL_SERVICE_MODULE.AccountService = _HoldingOnlyAccountService
            try:
                result = WebShellService._sync_positions_from_live_account(service)
                synced = position_service.get_position("005850")
            finally:
                _WEB_SHELL_SERVICE_MODULE.AccountService = original_account_service

        self.assertTrue(result["ok"])
        self.assertIsNotNone(synced)
        self.assertEqual(synced["group_key"], "auto")
        self.assertEqual(synced["stop_loss"], 62977.39)
        self.assertEqual(synced["target_1"], 70555.11)
        self.assertEqual(synced["target_2"], 73586.2)

    def test_live_holdings_sync_backfills_shortterm_scope_for_legacy_auto_managed_position(self) -> None:
        original_account_service = _WEB_SHELL_SERVICE_MODULE.AccountService

        with tempfile.TemporaryDirectory() as temp_dir:
            positions_path = Path(temp_dir) / "positions.json"
            orders_path = Path(temp_dir) / "orders.json"
            position_service = PositionService(PositionStore(positions_path))
            order_store = OrderStore(orders_path)
            position_service.replace_positions_from_account(
                [
                    {
                        "code": "037760",
                        "name": "쎄니트",
                        "group_key": "steel",
                        "qty": 229,
                        "sellable_qty": 229,
                        "avg_price": 2365.0,
                        "current_price": 2220.0,
                        "stop_loss": 2200.2,
                        "target_1": 2686.5,
                        "target_2": 2881.02,
                        "strategy_scope": "",
                    }
                ]
            )
            order_store.add(
                {
                    "action": "BUY",
                    "code": "037760",
                    "qty": 229,
                    "price": 2365.0,
                    "reason": "rule_engine_buy",
                    "status": "FILLED",
                    "broker_mode": "real",
                    "fill_pending": False,
                    "name": "쎄니트",
                    "group_key": "steel",
                }
            )

            service = object.__new__(WebShellService)
            service.client = object()
            service.position_service = position_service
            service.order_store = order_store
            service._load_account_credentials = lambda: ("9999", "1234", "runtime")
            service._cached_account_payload = lambda: {"resolved_account_no": "0000009999"}
            service._save_state_patch = lambda **_kwargs: None
            service.state_store = type(
                "StateStore",
                (),
                {
                    "load": lambda _self: {
                        "candidate_snapshot": {
                            "candidates": [
                                {
                                    "code": "037760",
                                    "name": "쎄니트",
                                    "group_key": "steel",
                                    "trade_setup": "breakout",
                                    "trade_plan": {
                                        "trade_setup": "breakout",
                                        "stop_loss": 2200.2,
                                        "target_1": 2686.5,
                                        "target_2": 2881.02,
                                    },
                                }
                            ]
                        }
                    }
                },
            )()

            _HoldingOnlyAccountService.holdings = [
                {
                    "code": "037760",
                    "name": "쎄니트",
                    "qty": 229,
                    "sellable_qty": 229,
                    "avg_price": 2365.0,
                    "current_price": 2220.0,
                }
            ]
            _WEB_SHELL_SERVICE_MODULE.AccountService = _HoldingOnlyAccountService
            try:
                result = WebShellService._sync_positions_from_live_account(service)
                synced = position_service.get_position("037760")
            finally:
                _WEB_SHELL_SERVICE_MODULE.AccountService = original_account_service

        self.assertTrue(result["ok"])
        self.assertIsNotNone(synced)
        self.assertEqual(synced["strategy_scope"], "shortterm")

    def test_live_holdings_sync_backfills_shortterm_scope_from_historical_buy_outside_recent_limit(self) -> None:
        original_account_service = _WEB_SHELL_SERVICE_MODULE.AccountService

        with tempfile.TemporaryDirectory() as temp_dir:
            positions_path = Path(temp_dir) / "positions.json"
            orders_path = Path(temp_dir) / "orders.json"
            position_service = PositionService(PositionStore(positions_path))
            order_store = OrderStore(orders_path)
            position_service.replace_positions_from_account(
                [
                    {
                        "code": "037760",
                        "name": "쎄니트",
                        "group_key": "steel",
                        "qty": 229,
                        "sellable_qty": 229,
                        "avg_price": 2365.0,
                        "current_price": 2220.0,
                        "stop_loss": 2200.2,
                        "target_1": 2686.5,
                        "target_2": 2881.02,
                        "strategy_scope": "",
                    }
                ]
            )
            order_store.add(
                {
                    "action": "BUY",
                    "code": "037760",
                    "qty": 229,
                    "price": 2365.0,
                    "reason": "rule_engine_buy",
                    "status": "FILLED",
                    "broker_mode": "real",
                    "fill_pending": False,
                    "name": "쎄니트",
                    "group_key": "steel",
                }
            )
            for index in range(600):
                order_store.add(
                    {
                        "action": "BUY",
                        "code": f"{900000 + index:06d}",
                        "qty": 1,
                        "price": 1000.0 + index,
                        "reason": "noise",
                        "status": "FILLED",
                        "broker_mode": "real",
                        "fill_pending": False,
                        "name": f"Noise{index}",
                    }
                )

            service = object.__new__(WebShellService)
            service.client = object()
            service.position_service = position_service
            service.order_store = order_store
            service._load_account_credentials = lambda: ("9999", "1234", "runtime")
            service._cached_account_payload = lambda: {"resolved_account_no": "0000009999"}
            service._save_state_patch = lambda **_kwargs: None
            service.state_store = type("StateStore", (), {"load": lambda _self: {"candidate_snapshot": {"candidates": []}}})()

            class _HoldingOnlyAccountServiceRecentWindow(_HoldingOnlyAccountService):
                holdings = [
                    {
                        "code": "037760",
                        "name": "쎄니트",
                        "qty": 229,
                        "sellable_qty": 229,
                        "avg_price": 2365.0,
                        "current_price": 2215.0,
                    }
                ]

                def get_recent_order_history(self, order_date=None) -> list[dict]:
                    return []

            _WEB_SHELL_SERVICE_MODULE.AccountService = _HoldingOnlyAccountServiceRecentWindow
            try:
                result = WebShellService._sync_positions_from_live_account(service)
                synced = position_service.get_position("037760")
            finally:
                _WEB_SHELL_SERVICE_MODULE.AccountService = original_account_service

        self.assertTrue(result["ok"])
        self.assertIsNotNone(synced)
        self.assertEqual(synced["strategy_scope"], "shortterm")

    def test_live_holdings_sync_does_not_cleanup_working_under_minimum_partial_buy(self) -> None:
        original_account_service = _WEB_SHELL_SERVICE_MODULE.AccountService

        class _PartialFillAccountService(_HoldingOnlyAccountService):
            def get_recent_order_history(self, order_date=None) -> list[dict]:
                return [
                    {
                        "source": "opt10075",
                        "account_no": "0000009999",
                        "order_date": order_date,
                        "code": "032640",
                        "name": "LG유플러스",
                        "action": "BUY",
                        "order_no": "0611378",
                        "order_status": "체결",
                        "order_qty": 47,
                        "remaining_qty": 46,
                        "filled_qty_total": 1,
                        "submitted_price": 15710.0,
                        "fill_price": 15710.0,
                    }
                ]

        with tempfile.TemporaryDirectory() as temp_dir:
            positions_path = Path(temp_dir) / "positions.json"
            orders_path = Path(temp_dir) / "orders.json"
            position_service = PositionService(PositionStore(positions_path))
            order_store = OrderStore(orders_path)
            order_store.add(
                {
                    "action": "BUY",
                    "code": "032640",
                    "qty": 47,
                    "order_qty": 47,
                    "price": 15710.0,
                    "submitted_price": 15710.0,
                    "reason": "rule_engine_buy",
                    "status": "SUBMITTED",
                    "broker_mode": "real",
                    "account_no": "0000009999",
                    "fill_pending": True,
                    "name": "LG유플러스",
                }
            )

            service = object.__new__(WebShellService)
            service.client = object()
            service.position_service = position_service
            service.order_store = order_store
            service._load_account_credentials = lambda: ("9999", "1234", "runtime")
            service._cached_account_payload = lambda: {"resolved_account_no": "0000009999"}
            service._save_state_patch = lambda **_kwargs: None
            service.state_store = type(
                "StateStore",
                (),
                {
                    "load": lambda _self: {
                        "minimum_order_notional_krw": 300_000.0,
                        "candidate_snapshot": {"candidates": []},
                    }
                },
            )()

            _PartialFillAccountService.holdings = [
                {
                    "code": "032640",
                    "name": "LG유플러스",
                    "qty": 1,
                    "sellable_qty": 1,
                    "avg_price": 15710.0,
                    "current_price": 15710.0,
                }
            ]
            _WEB_SHELL_SERVICE_MODULE.AccountService = _PartialFillAccountService
            try:
                result = WebShellService._sync_positions_from_live_account(service)
                synced = position_service.get_position("032640")
                pending = order_store.list_pending(10)
            finally:
                _WEB_SHELL_SERVICE_MODULE.AccountService = original_account_service

        self.assertTrue(result["ok"])
        self.assertIsNotNone(synced)
        self.assertFalse(bool(synced.get("partial_fill_below_minimum_notional")))
        self.assertFalse(bool(synced.get("partial_fill_cleanup_required")))
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["status"], "PARTIAL")

    def test_live_holdings_sync_marks_terminal_under_minimum_partial_buy_for_cleanup(self) -> None:
        original_account_service = _WEB_SHELL_SERVICE_MODULE.AccountService

        class _TerminalPartialFillAccountService(_HoldingOnlyAccountService):
            def get_recent_order_history(self, order_date=None) -> list[dict]:
                return [
                    {
                        "source": "opt10075",
                        "account_no": "0000009999",
                        "order_date": order_date,
                        "code": "032640",
                        "name": "LG유플러스",
                        "action": "BUY",
                        "order_no": "0611378",
                        "order_status": "체결",
                        "order_qty": 47,
                        "remaining_qty": 0,
                        "filled_qty_total": 1,
                        "submitted_price": 15710.0,
                        "fill_price": 15710.0,
                    }
                ]

        with tempfile.TemporaryDirectory() as temp_dir:
            positions_path = Path(temp_dir) / "positions.json"
            orders_path = Path(temp_dir) / "orders.json"
            position_service = PositionService(PositionStore(positions_path))
            order_store = OrderStore(orders_path)
            order_store.add(
                {
                    "action": "BUY",
                    "code": "032640",
                    "qty": 47,
                    "order_qty": 47,
                    "price": 15710.0,
                    "submitted_price": 15710.0,
                    "reason": "rule_engine_buy",
                    "status": "SUBMITTED",
                    "broker_mode": "real",
                    "account_no": "0000009999",
                    "fill_pending": True,
                    "name": "LG유플러스",
                }
            )

            service = object.__new__(WebShellService)
            service.client = object()
            service.position_service = position_service
            service.order_store = order_store
            service._load_account_credentials = lambda: ("9999", "1234", "runtime")
            service._cached_account_payload = lambda: {"resolved_account_no": "0000009999"}
            service._save_state_patch = lambda **_kwargs: None
            service.state_store = type(
                "StateStore",
                (),
                {
                    "load": lambda _self: {
                        "minimum_order_notional_krw": 300_000.0,
                        "candidate_snapshot": {"candidates": []},
                    }
                },
            )()

            _TerminalPartialFillAccountService.holdings = [
                {
                    "code": "032640",
                    "name": "LG유플러스",
                    "qty": 1,
                    "sellable_qty": 1,
                    "avg_price": 15710.0,
                    "current_price": 15710.0,
                }
            ]
            _WEB_SHELL_SERVICE_MODULE.AccountService = _TerminalPartialFillAccountService
            try:
                result = WebShellService._sync_positions_from_live_account(service)
                synced = position_service.get_position("032640")
            finally:
                _WEB_SHELL_SERVICE_MODULE.AccountService = original_account_service

        self.assertTrue(result["ok"])
        self.assertIsNotNone(synced)
        self.assertTrue(synced["partial_fill_below_minimum_notional"])
        self.assertTrue(synced["partial_fill_cleanup_required"])
        self.assertEqual(synced["filled_buy_notional"], 15710.0)

    def test_live_holdings_sync_counts_only_working_open_orders_in_state(self) -> None:
        original_account_service = _WEB_SHELL_SERVICE_MODULE.AccountService

        with tempfile.TemporaryDirectory() as temp_dir:
            positions_path = Path(temp_dir) / "positions.json"
            orders_path = Path(temp_dir) / "orders.json"
            position_service = PositionService(PositionStore(positions_path))
            order_store = OrderStore(orders_path)
            state_updates: list[dict] = []

            service = object.__new__(WebShellService)
            service.client = object()
            service.position_service = position_service
            service.order_store = order_store
            service._load_account_credentials = lambda: ("9999", "1234", "runtime")
            service._cached_account_payload = lambda: {"resolved_account_no": "0000009999"}
            service._save_state_patch = lambda **kwargs: state_updates.append(dict(kwargs))
            service.state_store = type(
                "StateStore",
                (),
                {
                    "load": lambda _self: {
                        "candidate_snapshot": {
                            "candidates": []
                        }
                    }
                },
            )()

            _HoldingOnlyAccountService.holdings = [
                {
                    "code": "005930",
                    "name": "삼성전자",
                    "qty": 1,
                    "sellable_qty": 1,
                    "avg_price": 70000.0,
                    "current_price": 70100.0,
                }
            ]
            _HoldingOnlyAccountService.open_orders = [
                {
                    "code": "005930",
                    "order_no": "100001",
                    "order_status": "체결",
                    "remaining_qty": 0,
                },
                {
                    "code": "000660",
                    "order_no": "100002",
                    "order_status": "체결",
                    "order_qty": 95,
                    "filled_qty_total": 93,
                    "remaining_qty": 2,
                },
            ]
            _WEB_SHELL_SERVICE_MODULE.AccountService = _HoldingOnlyAccountService
            try:
                result = WebShellService._sync_positions_from_live_account(service)
            finally:
                _WEB_SHELL_SERVICE_MODULE.AccountService = original_account_service
                _HoldingOnlyAccountService.open_orders = []

        self.assertTrue(result["ok"])
        self.assertEqual(result["open_orders"], 1)
        self.assertTrue(state_updates)
        self.assertEqual(state_updates[-1]["live_open_orders_count"], 1)

    def test_live_holdings_sync_expires_previous_day_partial_buy_missing_from_live_open_orders(self) -> None:
        original_account_service = _WEB_SHELL_SERVICE_MODULE.AccountService

        with tempfile.TemporaryDirectory() as temp_dir:
            positions_path = Path(temp_dir) / "positions.json"
            orders_path = Path(temp_dir) / "orders.json"
            position_service = PositionService(PositionStore(positions_path))
            order_store = OrderStore(orders_path)
            state_updates: list[dict] = []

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
                    "name": "KIWOOM 글로벌AI반도체",
                    "order_no": "0604546",
                    "ts": "2026-06-10T14:43:56+09:00",
                }
            )

            service = object.__new__(WebShellService)
            service.client = object()
            service.position_service = position_service
            service.order_store = order_store
            service._load_account_credentials = lambda: ("9999", "1234", "runtime")
            service._cached_account_payload = lambda: {"resolved_account_no": "0000009999"}
            service._save_state_patch = lambda **kwargs: state_updates.append(dict(kwargs))
            service.state_store = type(
                "StateStore",
                (),
                {
                    "load": lambda _self: {
                        "candidate_snapshot": {"candidates": []},
                        "minimum_order_notional_krw": 300_000.0,
                    }
                },
            )()

            _HoldingOnlyAccountService.holdings = [
                {
                    "code": "473490",
                    "name": "KIWOOM 글로벌AI반도체",
                    "qty": 10,
                    "sellable_qty": 10,
                    "avg_price": 33520.0,
                    "current_price": 32915.0,
                }
            ]
            _HoldingOnlyAccountService.open_orders = []
            _WEB_SHELL_SERVICE_MODULE.AccountService = _HoldingOnlyAccountService
            try:
                result = WebShellService._sync_positions_from_live_account(service)
                pending = order_store.list_pending(10)
                recent = order_store.list_recent(10)[-1]
            finally:
                _WEB_SHELL_SERVICE_MODULE.AccountService = original_account_service

        self.assertTrue(result["ok"])
        self.assertEqual(pending, [])
        self.assertEqual(recent["status"], "EXPIRED")
        self.assertFalse(bool(recent["fill_pending"]))


    def test_live_holdings_sync_tolerates_order_history_cache_date_mismatch(self) -> None:
        original_account_service = _WEB_SHELL_SERVICE_MODULE.AccountService

        class _MismatchedOrderHistoryAccountService(_HoldingOnlyAccountService):
            def get_recent_order_history(self, order_date=None) -> list[dict]:
                raise RuntimeError(
                    "gateway_snapshot_unavailable: Cached gateway snapshot order history belongs to a different order_date; refresh the requested order date first. (requested_order_date=20260529)"
                )

        with tempfile.TemporaryDirectory() as temp_dir:
            positions_path = Path(temp_dir) / "positions.json"
            orders_path = Path(temp_dir) / "orders.json"
            position_service = PositionService(PositionStore(positions_path))
            order_store = OrderStore(orders_path)
            state_updates: list[dict] = []

            service = object.__new__(WebShellService)
            service.client = object()
            service.position_service = position_service
            service.order_store = order_store
            service._load_account_credentials = lambda: ("9999", "1234", "runtime")
            service._cached_account_payload = lambda: {"resolved_account_no": "0000009999"}
            service._save_state_patch = lambda **kwargs: state_updates.append(dict(kwargs))
            service.state_store = type(
                "StateStore",
                (),
                {
                    "load": lambda _self: {
                        "candidate_snapshot": {"candidates": []},
                        "last_live_order_history_sync_at": "2026-05-28T22:56:54+09:00",
                        "live_order_history_count": 9,
                    }
                },
            )()

            _MismatchedOrderHistoryAccountService.holdings = [
                {
                    "code": "005930",
                    "name": "????",
                    "qty": 1,
                    "sellable_qty": 1,
                    "avg_price": 70000.0,
                    "current_price": 70100.0,
                }
            ]
            _WEB_SHELL_SERVICE_MODULE.AccountService = _MismatchedOrderHistoryAccountService
            try:
                result = WebShellService._sync_positions_from_live_account(service)
                synced = position_service.get_position("005930")
            finally:
                _WEB_SHELL_SERVICE_MODULE.AccountService = original_account_service

        self.assertTrue(result["ok"])
        self.assertEqual(result["order_history"], 0)
        self.assertIsNotNone(synced)
        self.assertEqual(synced["code"], "005930")
        self.assertTrue(state_updates)
        self.assertIsNone(state_updates[-1]["last_holdings_sync_error"])
        self.assertNotIn("last_live_order_history_sync_at", state_updates[-1])
        self.assertNotIn("live_order_history_count", state_updates[-1])

    def test_account_service_uses_explicit_full_account_when_account_list_is_temporarily_empty(self) -> None:
        service = AccountService(_NoAccountsClient(), account_no="0000009999", password="1234")

        resolved = service.resolve_account_no()

        self.assertEqual(resolved, "0000009999")

    def test_account_service_does_not_treat_partial_hint_as_resolved_account(self) -> None:
        service = AccountService(_NoAccountsClient(), account_no="9999", password="1234")

        resolved = service.resolve_account_no()

        self.assertIsNone(resolved)

    def test_autotrade_summary_keeps_cached_positions_in_real_mode(self) -> None:
        service = object.__new__(WebShellService)
        refresh_flags: list[bool] = []

        service.get_autotrade_state = lambda: {"mode": "real"}
        service.list_autotrade_candidates = lambda limit, allow_live_prices: []
        service.list_orders = lambda limit: []

        def _list_positions(*, refresh_live: bool = False) -> list[dict]:
            refresh_flags.append(refresh_live)
            return [{"code": "217270", "qty": 1}]

        service.list_positions = _list_positions

        summary = WebShellService.get_autotrade_summary(service, limit=5)

        self.assertEqual(refresh_flags, [False])
        self.assertEqual(summary["positions"], [{"code": "217270", "qty": 1}])

    def test_autotrade_summary_keeps_cached_positions_in_paper_mode(self) -> None:
        service = object.__new__(WebShellService)
        refresh_flags: list[bool] = []

        service.get_autotrade_state = lambda: {"mode": "paper"}
        service.list_autotrade_candidates = lambda limit, allow_live_prices: []
        service.list_orders = lambda limit: []

        def _list_positions(*, refresh_live: bool = False) -> list[dict]:
            refresh_flags.append(refresh_live)
            return [{"code": "005930", "qty": 2}]

        service.list_positions = _list_positions

        summary = WebShellService.get_autotrade_summary(service, limit=5)

        self.assertEqual(refresh_flags, [False])
        self.assertEqual(summary["positions"], [{"code": "005930", "qty": 2}])

    def test_autotrade_summary_reuses_cached_payload_within_ttl(self) -> None:
        service = object.__new__(WebShellService)
        counts = {"state": 0, "candidates": 0, "positions": 0, "orders": 0}

        def _state():
            counts["state"] += 1
            return {"mode": "real", "is_engine_active": False, "pending_orders_count": 0}

        def _candidates(limit, allow_live_prices):
            counts["candidates"] += 1
            return [{"code": "005930", "watch_level": "FAST", "preflight_ready": True, "execution_status": "now"}]

        def _positions(*, refresh_live: bool = False):
            counts["positions"] += 1
            return [{"code": "005930", "qty": 1}]

        def _orders(limit):
            counts["orders"] += 1
            return []

        service.get_autotrade_state = _state
        service.list_autotrade_candidates = _candidates
        service.list_positions = _positions
        service.list_orders = _orders
        service._autotrade_summary_cache_payload = None
        service._autotrade_summary_cache_limit = None
        service._autotrade_summary_cache_expires_at = 0.0

        first = WebShellService.get_autotrade_summary(service, limit=5)
        second = WebShellService.get_autotrade_summary(service, limit=5)

        self.assertEqual(first["positions"], second["positions"])
        self.assertEqual(counts, {"state": 1, "candidates": 1, "positions": 1, "orders": 2})

    def test_save_state_patch_invalidates_autotrade_summary_cache(self) -> None:
        service = object.__new__(WebShellService)
        service.state_store = type(
            "StateStore",
            (),
            {
                "__init__": lambda self: setattr(self, "payload", {"engine_state": "STOPPED"}),
                "load": lambda self: dict(self.payload),
                "save": lambda self, payload: setattr(self, "payload", dict(payload)),
            },
        )()
        service._autotrade_summary_cache_payload = {"state": {"mode": "real"}}
        service._autotrade_summary_cache_limit = 30
        service._autotrade_summary_cache_expires_at = 999999.0

        WebShellService._save_state_patch(service, engine_state="RUNNING")

        self.assertIsNone(service._autotrade_summary_cache_payload)
        self.assertIsNone(service._autotrade_summary_cache_limit)
        self.assertEqual(service._autotrade_summary_cache_expires_at, 0.0)

    def test_account_connect_does_not_open_account_window_automatically(self) -> None:
        service = object.__new__(WebShellService)
        actions: list[str] = []

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service._is_simulation_account_payload = lambda payload: False
        service._openapi_login_automation_enabled = lambda: True
        service._stop_account_bundle_service = lambda: None
        service._build_payload_from_bundle = lambda bundle, last_error=None: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "needs_password",
            "password_configured": False,
            "accounts_total": 3,
            "resolved_account_no": None,
        }

        def _request_action(action: str, **kwargs):
            actions.append(action)
            return {"ok": True}

        service._request_account_bundle_action = _request_action

        payload = WebShellService.connect_account_api(service)

        self.assertEqual(actions, ["connect"])
        self.assertFalse(payload["account_window_opened"])
        self.assertTrue(payload["account_window_required"])

    def test_account_prepare_does_not_open_login_window_when_automation_is_disabled(self) -> None:
        service = object.__new__(WebShellService)
        actions: list[str] = []

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service._openapi_login_automation_enabled = lambda: False
        service._build_account_overview_payload = lambda **kwargs: {
            "connected": False,
            "server_mode": "unknown",
            "auth_status": "disconnected",
            "password_configured": True,
        }
        service._request_account_bundle_action = lambda action, **kwargs: actions.append(action) or {"ok": True}

        payload = WebShellService.connect_account_api(service, request_login_if_manual=False)

        self.assertEqual(actions, [])
        self.assertFalse(payload["login_requested"])
        self.assertFalse(payload["login_automation_enabled"])
        self.assertIn("automation is disabled", payload["next_step"])

    def test_manual_account_connect_requests_login_without_blocking_connect(self) -> None:
        service = object.__new__(WebShellService)
        actions: list[str] = []

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service._openapi_login_automation_enabled = lambda: False
        service._build_payload_from_bundle = lambda bundle, last_error=None: {
            "connected": False,
            "server_mode": "unknown",
            "auth_status": "disconnected",
            "password_configured": True,
        }
        service._build_account_overview_payload = lambda **kwargs: {
            "connected": False,
            "server_mode": "unknown",
            "auth_status": "disconnected",
            "password_configured": True,
        }

        def _request_action(action: str, **kwargs):
            actions.append(action)
            return {"ok": True}

        service._request_account_bundle_action = _request_action

        payload = WebShellService.connect_account_api(service)

        self.assertEqual(actions, ["request_login"])
        self.assertTrue(payload["login_requested"])
        self.assertFalse(payload["login_completed"])

    def test_prepare_does_not_auto_open_account_window_after_refresh_failure(self) -> None:
        service = object.__new__(WebShellService)
        account_window_calls: list[bool] = []

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service.get_account_auth_status = lambda: {"connected": False, "auth_status": "disconnected"}
        service.connect_account_api = lambda open_account_window=False, request_login_if_manual=True: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "connected",
            "password_configured": True,
            "accounts_total": 1,
            "resolved_account_no": "9999",
            "financial_snapshot_ready": False,
        }

        service.show_account_window = lambda: account_window_calls.append(True) or {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "accounts_total": 1,
            "resolved_account_no": "9999",
            "financial_snapshot_ready": True,
            "account_window_opened": True,
            "account_window_automation_success": True,
        }
        service._needs_account_window = lambda payload: not bool(payload.get("financial_snapshot_ready"))
        service._is_simulation_account_payload = lambda payload: False
        service._last_account_overview = None
        service._account_auth_cache_payload = None
        service.state_store = type("StateStore", (), {"load": lambda _self: {}})()
        service._cached_runtime_account_context = lambda: {}
        service.refresh_account_overview = lambda: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "connected",
            "password_configured": True,
            "accounts_total": 1,
            "resolved_account_no": "9999",
            "financial_snapshot_ready": False,
            "next_step": "Account refresh failed; open the account password window if this keeps failing.",
        }

        payload = WebShellService.prepare_account_session(service)

        self.assertEqual(payload["prepare_steps"][:2], ["connect", "refresh"])
        self.assertEqual(account_window_calls, [])
        self.assertFalse(payload["account_window_opened"])
        self.assertTrue(payload["account_window_required"])
        self.assertTrue(payload["account_window_auto_open_suppressed"])
        self.assertFalse(payload["prepare_completed"])

    def test_prepare_requests_login_when_disconnected(self) -> None:
        service = object.__new__(WebShellService)
        connect_calls: list[tuple[bool, bool]] = []

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service.get_account_auth_status = lambda: {
            "connected": False,
            "auth_status": "disconnected",
            "server_mode": "unknown",
        }
        service._cached_runtime_account_context = lambda: {}
        service._has_live_connected_account_context = lambda payload: False
        service.connect_account_api = lambda open_account_window=False, request_login_if_manual=True: (
            connect_calls.append((open_account_window, request_login_if_manual))
            or {
                "connected": False,
                "server_mode": "unknown",
                "auth_status": "disconnected",
                "financial_snapshot_ready": False,
                "next_step": "Complete the Kiwoom login window and run prepare again.",
            }
        )
        service._is_simulation_account_payload = lambda payload: False
        service._needs_account_window = lambda payload: False

        payload = WebShellService.prepare_account_session(service)

        self.assertEqual(connect_calls, [(False, True)])
        self.assertEqual(payload["prepare_steps"], ["connect"])
        self.assertFalse(payload["prepare_completed"])

    def test_account_session_reset_stops_helper_and_clears_account_cache(self) -> None:
        service = object.__new__(WebShellService)
        stopped: list[bool] = []
        patches: list[dict] = []

        service._account_refresh_lock = threading.Lock()
        service._account_refresh_worker = object()
        service._account_refresh_started_at = "started"
        service._account_refresh_result_payload = {"ok": True}
        service._last_account_overview = {"connected": True}
        service._last_account_error = "old error"
        service._stop_account_bundle_service = lambda: stopped.append(True)
        service._invalidate_account_auth_cache = lambda: setattr(service, "_account_auth_cache_payload", None)
        service._save_state_patch = lambda **kwargs: patches.append(kwargs)

        payload = WebShellService.reset_account_session(service)

        self.assertEqual(stopped, [True])
        self.assertIsNone(service._account_refresh_worker)
        self.assertIsNone(service._last_account_overview)
        self.assertIsNone(service._last_account_error)
        self.assertTrue(payload["session_reset"])
        self.assertEqual(patches[-1]["last_live_sync_status"], "RESET")

    def test_account_logout_clears_runtime_credentials_and_cached_state(self) -> None:
        service = object.__new__(WebShellService)
        stopped: list[bool] = []
        patches: list[dict] = []

        service._account_refresh_lock = threading.Lock()
        service._account_refresh_worker = object()
        service._account_refresh_started_at = "started"
        service._account_refresh_result_payload = {"ok": True}
        service._last_account_overview = {"connected": True, "resolved_account_no": "0000009999"}
        service._last_account_error = "old error"
        service._runtime_account_hint = "9999"
        service._runtime_account_password = "1234"
        service._runtime_credentials_updated_at = "2026-05-28T09:00:00+09:00"
        service.account_service = type("AccountServiceStub", (), {"account_no": "9999", "password": "1234"})()
        service._stop_account_bundle_service = lambda: stopped.append(True)
        service._invalidate_account_auth_cache = lambda: setattr(service, "_account_auth_cache_payload", None)
        service._save_state_patch = lambda **kwargs: patches.append(kwargs)
        service._uses_external_session_gateway = lambda: False

        payload = WebShellService.logout_account_session(service)

        self.assertEqual(stopped, [True])
        self.assertEqual(service._runtime_account_hint, "")
        self.assertEqual(service._runtime_account_password, "")
        self.assertIsNone(service._runtime_credentials_updated_at)
        self.assertEqual(service.account_service.account_no, "")
        self.assertEqual(service.account_service.password, "")
        self.assertIsNone(service._account_refresh_worker)
        self.assertIsNone(service._last_account_overview)
        self.assertIsNone(service._last_account_error)
        self.assertTrue(payload["credentials_cleared"])
        self.assertTrue(payload["session_reset"])
        self.assertIsNone(patches[-1]["runtime_account_hint"])
        self.assertIsNone(patches[-1]["runtime_account_password"])
        self.assertIsNone(patches[-1]["account_snapshot"])

    def test_live_account_bundle_stops_helper_after_snapshot_request(self) -> None:
        service = object.__new__(WebShellService)
        stopped: list[bool] = []

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._account_bundle_service_stderr_lines = []
        service._request_account_bundle_service = lambda request_payload, timeout_sec: {
            "connected": True,
            "server_mode": "real",
            "accounts": ["0000009999"],
            "resolved_account_no": "0000009999",
            "snapshot": {"account_no": "0000009999", "deposit": 1000},
            "errors": {},
        }
        service._stop_account_bundle_service = lambda: stopped.append(True)

        bundle = WebShellService._load_live_account_bundle(service, include_holdings=False, include_open_orders=False)

        self.assertEqual(bundle["resolved_account_no"], "0000009999")
        self.assertEqual(stopped, [True])

    def test_prepare_skips_refresh_when_account_is_already_ready(self) -> None:
        service = object.__new__(WebShellService)
        refresh_calls: list[bool] = []

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service.get_account_auth_status = lambda: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "0000009999",
            "financial_snapshot_ready": True,
        }
        service._is_simulation_account_payload = lambda payload: False
        service.refresh_account_overview = lambda: refresh_calls.append(True) or {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "0000009999",
        }
        service._ensure_primary_ready_payload = lambda payload: {
            **payload,
            "primary_connected": True,
        }

        payload = WebShellService.prepare_account_session(service)

        self.assertEqual(refresh_calls, [])
        self.assertEqual(payload["prepare_steps"], [])
        self.assertTrue(payload["prepare_completed"])

    def test_prepare_restores_primary_client_before_trusting_cached_ready_context(self) -> None:
        service = object.__new__(WebShellService)
        primary_logins: list[float] = []

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service.get_account_auth_status = lambda: {
            "connected": False,
            "auth_status": "disconnected",
            "server_mode": "unknown",
        }
        service._cached_runtime_account_context = lambda: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "0000009999",
            "financial_snapshot_ready": True,
            "deposit": 1000,
            "orderable_cash": 900,
        }
        service._ensure_primary_client_login = lambda timeout_sec=90.0: primary_logins.append(timeout_sec) or {
            "attempted": True,
            "connected": True,
        }
        service._build_account_overview_payload = lambda **kwargs: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "0000009999",
            "financial_snapshot_ready": False,
        }
        service._merge_current_auth_with_snapshot = lambda auth, snap: {
            **auth,
            "financial_snapshot_ready": True,
            "auth_status": "ready",
            "deposit": snap.get("deposit"),
            "orderable_cash": snap.get("orderable_cash"),
        }
        service._is_simulation_account_payload = lambda payload: False

        payload = WebShellService.prepare_account_session(service)

        self.assertEqual(primary_logins, [90.0])
        self.assertTrue(payload["prepare_completed"])
        self.assertTrue(payload["primary_connected"])
        self.assertTrue(payload["login_requested"])

    def test_restore_cached_position_strategy_context_from_candidate_snapshot(self) -> None:
        service = object.__new__(WebShellService)
        positions = [
            {
                "code": "108320",
                "group_key": "",
                "stop_loss": None,
                "target_1": None,
                "target_2": None,
                "partial_taken": False,
            }
        ]
        updates: list[dict[str, dict[str, object]]] = []

        service.position_service = type(
            "PositionServiceStub",
            (),
            {
                "list_positions": lambda _self: positions,
                "merge_strategy_contexts": lambda _self, payload: updates.append(payload) or list(payload.keys()),
            },
        )()
        service.order_store = type("OrderStoreStub", (), {"list_recent": lambda _self, _limit: []})()

        payload = WebShellService._restore_cached_position_strategy_context(
            service,
            {
                "candidates": [
                    {
                        "code": "108320",
                        "group_key": "semiconductor",
                        "stop_loss": 59306.4,
                        "target_1": 66401.68,
                        "target_2": 69239.79,
                    }
                ]
            },
        )

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["updated"], 1)
        self.assertEqual(updates[0]["108320"]["stop_loss"], 59306.4)
        self.assertEqual(updates[0]["108320"]["group_key"], "semiconductor")

    def test_restore_cached_position_strategy_context_ignores_partial_taken_only(self) -> None:
        service = object.__new__(WebShellService)
        positions = [
            {
                "code": "108320",
                "group_key": "",
                "stop_loss": None,
                "target_1": None,
                "target_2": None,
                "partial_taken": False,
            }
        ]
        updates: list[dict[str, dict[str, object]]] = []

        service.position_service = type(
            "PositionServiceStub",
            (),
            {
                "list_positions": lambda _self: positions,
                "merge_strategy_contexts": lambda _self, payload: updates.append(payload) or list(payload.keys()),
            },
        )()
        service.order_store = type("OrderStoreStub", (), {"list_recent": lambda _self, _limit: []})()

        payload = WebShellService._restore_cached_position_strategy_context(
            service,
            {"candidates": [{"code": "108320", "partial_taken": False}]},
        )

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["updated"], 0)
        self.assertEqual(updates, [])

    def test_restore_cached_position_strategy_context_backfills_missing_scope_only(self) -> None:
        service = object.__new__(WebShellService)
        positions = [
            {
                "code": "037760",
                "group_key": "steel",
                "stop_loss": 2200.2,
                "target_1": 2686.5,
                "target_2": 2881.02,
                "partial_taken": False,
                "strategy_scope": "",
            }
        ]
        updates: list[dict[str, dict[str, object]]] = []

        service.position_service = type(
            "PositionServiceStub",
            (),
            {
                "list_positions": lambda _self: positions,
                "merge_strategy_contexts": lambda _self, payload: updates.append(payload) or list(payload.keys()),
            },
        )()
        service.order_store = type(
            "OrderStoreStub",
            (),
            {
                "list_recent": lambda _self, _limit: [
                    {
                        "action": "BUY",
                        "code": "037760",
                        "reason": "rule_engine_buy",
                        "group_key": "steel",
                    }
                ]
            },
        )()

        payload = WebShellService._restore_cached_position_strategy_context(
            service,
            {"candidates": []},
        )

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["updated"], 1)
        self.assertEqual(updates[0]["037760"]["strategy_scope"], "shortterm")

    def test_restore_cached_position_strategy_context_uses_historical_buy_outside_recent_limit(self) -> None:
        service = object.__new__(WebShellService)
        positions = [
            {
                "code": "037760",
                "group_key": "steel",
                "stop_loss": 2200.2,
                "target_1": 2686.5,
                "target_2": 2881.02,
                "partial_taken": False,
                "strategy_scope": "",
            }
        ]
        updates: list[dict[str, dict[str, object]]] = []
        filler = [
            {
                "action": "BUY",
                "code": f"{900000 + index:06d}",
                "reason": "noise",
            }
            for index in range(600)
        ]

        service.position_service = type(
            "PositionServiceStub",
            (),
            {
                "list_positions": lambda _self: positions,
                "merge_strategy_contexts": lambda _self, payload: updates.append(payload) or list(payload.keys()),
            },
        )()
        service.order_store = type(
            "OrderStoreStub",
            (),
            {
                "list_recent": lambda _self, limit: filler[-max(1, int(limit)):],
                "list_all": lambda _self: [
                    {
                        "action": "BUY",
                        "code": "037760",
                        "reason": "rule_engine_buy",
                        "group_key": "steel",
                    },
                    *filler,
                ],
            },
        )()

        payload = WebShellService._restore_cached_position_strategy_context(
            service,
            {"candidates": []},
        )

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["updated"], 1)
        self.assertEqual(updates[0]["037760"]["strategy_scope"], "shortterm")

    def test_account_overview_prefers_connected_primary_client_over_helper_status(self) -> None:
        service = object.__new__(WebShellService)

        service.client = _ConnectedPrimaryClient()
        service._runtime_credentials_updated_at = None
        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._get_account_bundle_status = lambda: {
            "backend": "real",
            "connected": False,
            "server_mode": "unknown",
            "auth_status": "disconnected",
            "accounts": [],
            "account_options": [],
        }

        payload = WebShellService._build_account_overview_payload(
            service,
            allow_live_probe=True,
            persist=False,
        )

        self.assertTrue(payload["connected"])
        self.assertEqual(payload["resolved_account_no"], "0000009999")
        self.assertNotEqual(payload["auth_status"], "disconnected")

    def test_account_overview_uses_helper_status_when_primary_client_is_not_initialized(self) -> None:
        service = object.__new__(WebShellService)

        service.client = _UninitializedPrimaryClient()
        service._runtime_credentials_updated_at = None
        service._last_account_overview = None
        service._last_account_error = None
        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._get_account_bundle_status = lambda: {
            "backend": "real",
            "connected": False,
            "server_mode": "unknown",
            "accounts": [],
            "resolved_account_no": None,
            "password_configured": True,
        }
        service._invalidate_account_auth_cache = lambda: None
        service._save_state_patch = lambda **_kwargs: None

        payload = WebShellService._build_account_overview_payload(
            service,
            allow_live_probe=True,
            persist=False,
        )

        self.assertFalse(payload["connected"])
        self.assertEqual(payload["auth_status"], "disconnected")
        self.assertTrue(payload["primary_probe_deferred"])

    def test_primary_login_defers_when_primary_client_is_not_initialized(self) -> None:
        service = object.__new__(WebShellService)
        service.client = _UninitializedPrimaryClient()
        service._get_account_bundle_status = lambda: {"connected": False}

        payload = WebShellService._ensure_primary_client_login(service)

        self.assertFalse(payload["attempted"])
        self.assertFalse(payload["connected"])
        self.assertTrue(payload["deferred"])

    def test_primary_login_defers_when_helper_session_is_not_connected(self) -> None:
        service = object.__new__(WebShellService)
        service.client = _PrimedDisconnectedPrimaryClient()
        service._openapi_login_automation_enabled = lambda: False
        service._get_account_bundle_status = lambda: {"connected": False}

        payload = WebShellService._ensure_primary_client_login(service)

        self.assertFalse(payload["attempted"])
        self.assertFalse(payload["connected"])
        self.assertTrue(payload["deferred"])

    def test_account_auth_status_restores_primary_from_cached_ready_context(self) -> None:
        service = object.__new__(WebShellService)

        service._consume_account_refresh_result = lambda: None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0.0
        service._account_refresh_active = lambda: False
        service._live_sync_lock = type("LockStub", (), {"locked": lambda _self: False})()
        service._last_account_error = None
        service._cached_account_payload = lambda: {
            "backend": "real",
            "connected": True,
            "server_mode": "real",
            "account_hint": "7602",
            "resolved_account_no": "0000000000",
            "password_configured": True,
            "credential_source": "runtime",
            "runtime_credentials_active": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
            "account_no": "0000000000",
            "deposit": 3884407.0,
            "orderable_cash": 3884407.0,
            "withdrawable_cash": 3884407.0,
            "d2_estimated_cash": 0.0,
            "total_eval_amount": 1140465.0,
            "total_buy_amount": 1116610.0,
            "total_pnl_amount": 21288.0,
            "total_return_pct": 191.0,
        }
        service._cached_runtime_account_context = lambda: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "0000000000",
            "financial_snapshot_ready": True,
        }
        overview_calls = iter(
            [
                {
                    "backend": "real",
                    "connected": False,
                    "server_mode": "unknown",
                    "account_hint": "7602",
                    "resolved_account_no": None,
                    "password_configured": True,
                    "credential_source": "runtime",
                    "runtime_credentials_active": True,
                    "auth_status": "disconnected",
                    "financial_snapshot_ready": False,
                },
                {
                    "backend": "real",
                    "connected": True,
                    "server_mode": "real",
                    "account_hint": "7602",
                    "resolved_account_no": "0000000000",
                    "password_configured": True,
                    "credential_source": "runtime",
                    "runtime_credentials_active": True,
                    "auth_status": "connected",
                    "financial_snapshot_ready": False,
                },
            ]
        )
        service._build_account_overview_payload = lambda **kwargs: dict(next(overview_calls))
        service._has_live_connected_account_context = WebShellService._has_live_connected_account_context.__get__(service, WebShellService)
        service._ensure_primary_client_login = lambda timeout_sec=90.0: {
            "attempted": True,
            "connected": True,
        }
        service._merge_current_auth_with_snapshot = WebShellService._merge_current_auth_with_snapshot.__get__(service, WebShellService)

        payload = WebShellService.get_account_auth_status(service)

        self.assertTrue(payload["connected"])
        self.assertEqual(payload["auth_status"], "ready")
        self.assertTrue(payload["financial_snapshot_ready"])
        self.assertTrue(payload["primary_connected"])

    def test_account_auth_status_keeps_ready_snapshot_when_primary_probe_disconnects(self) -> None:
        service = object.__new__(WebShellService)
        service._account_snapshot_matches_auth = WebShellService._account_snapshot_matches_auth.__get__(service, WebShellService)

        live_auth = {
            "backend": "real",
            "connected": False,
            "server_mode": "unknown",
            "account_hint": "7602",
            "resolved_account_no": None,
            "password_configured": True,
            "credential_source": "runtime",
            "runtime_credentials_active": True,
            "auth_status": "disconnected",
            "financial_snapshot_ready": False,
        }
        cached_snapshot = {
            "backend": "real",
            "connected": True,
            "server_mode": "real",
            "account_hint": "7602",
            "resolved_account_no": "0000000000",
            "accounts_total": 3,
            "account_options": [{"value": "0000000000", "selected": True}],
            "password_configured": True,
            "credential_source": "runtime",
            "runtime_credentials_active": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
            "account_no": "0000000000",
            "deposit": 3884407.0,
            "orderable_cash": 3884407.0,
            "withdrawable_cash": 3884407.0,
            "d2_estimated_cash": 0.0,
            "total_eval_amount": 1140465.0,
            "total_buy_amount": 1116610.0,
            "total_pnl_amount": 21288.0,
            "total_return_pct": 191.0,
        }

        payload = WebShellService._merge_current_auth_with_snapshot(service, live_auth, cached_snapshot)

        self.assertTrue(payload["connected"])
        self.assertEqual(payload["server_mode"], "real")
        self.assertEqual(payload["resolved_account_no"], "0000000000")
        self.assertEqual(payload["auth_status"], "ready")
        self.assertTrue(payload["financial_snapshot_ready"])
        self.assertEqual(payload["deposit"], 3884407.0)
        self.assertFalse(payload["primary_connected"])
        self.assertTrue(payload["primary_connection_required"])

    def test_account_auth_status_clears_stale_primary_reconnect_next_step(self) -> None:
        service = object.__new__(WebShellService)
        service._account_snapshot_matches_auth = WebShellService._account_snapshot_matches_auth.__get__(service, WebShellService)

        live_auth = {
            "backend": "real",
            "connected": True,
            "server_mode": "real",
            "account_hint": "7602",
            "resolved_account_no": "0000000000",
            "password_configured": True,
            "credential_source": "runtime",
            "runtime_credentials_active": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
            "primary_connected": True,
        }
        cached_snapshot = {
            **live_auth,
            "primary_connection_required": True,
            "account_no": "0000000000",
            "deposit": 3884407.0,
            "orderable_cash": 3884407.0,
            "withdrawable_cash": 3884407.0,
            "d2_estimated_cash": 0.0,
            "total_eval_amount": 1140465.0,
            "total_buy_amount": 1116610.0,
            "total_pnl_amount": 21288.0,
            "total_return_pct": 191.0,
            "next_step": (
                "Account/deposit inquiry is available from the helper session; "
                "reconnect the primary Kiwoom session before live autotrade."
            ),
        }

        payload = WebShellService._merge_current_auth_with_snapshot(service, live_auth, cached_snapshot)

        self.assertTrue(payload["primary_connected"])
        self.assertFalse(payload["primary_connection_required"])
        self.assertEqual(payload["next_step"], "Account session is ready.")

    def test_account_auth_status_does_not_inherit_stale_primary_connected(self) -> None:
        service = object.__new__(WebShellService)
        service._account_snapshot_matches_auth = WebShellService._account_snapshot_matches_auth.__get__(service, WebShellService)

        live_auth = {
            "backend": "real",
            "connected": True,
            "server_mode": "real",
            "account_hint": "7602",
            "resolved_account_no": "0000000000",
            "password_configured": True,
            "credential_source": "runtime",
            "runtime_credentials_active": True,
            "auth_status": "ready",
            "financial_snapshot_ready": False,
        }
        cached_snapshot = {
            **live_auth,
            "financial_snapshot_ready": True,
            "primary_connected": True,
            "primary_connection_required": False,
            "account_no": "0000000000",
            "deposit": 3884407.0,
            "orderable_cash": 3884407.0,
            "withdrawable_cash": 3884407.0,
            "d2_estimated_cash": 0.0,
            "total_eval_amount": 1140465.0,
            "total_buy_amount": 1116610.0,
            "total_pnl_amount": 21288.0,
            "total_return_pct": 191.0,
        }

        payload = WebShellService._merge_current_auth_with_snapshot(service, live_auth, cached_snapshot)

        self.assertFalse(payload["primary_connected"])
        self.assertTrue(payload["primary_connection_required"])
        self.assertIn("primary Kiwoom session", payload["next_step"])

    def test_primary_client_login_trusts_existing_connection_before_deferred_probe(self) -> None:
        service = object.__new__(WebShellService)

        class ConnectedClient:
            kiwoom = None

            def is_connected(self) -> bool:
                return True

        service.client = ConnectedClient()

        payload = WebShellService._ensure_primary_client_login(service)

        self.assertFalse(payload["attempted"])
        self.assertTrue(payload["connected"])

    def test_primary_client_login_uses_openapi_automation_without_helper_session(self) -> None:
        service = object.__new__(WebShellService)
        login_calls: list[float] = []

        class LoginClient:
            kiwoom = object()

            def __init__(self) -> None:
                self.connected = False

            def is_connected(self) -> bool:
                return self.connected

            def login(self, timeout_sec: float = 60.0) -> None:
                login_calls.append(timeout_sec)
                self.connected = True

        service.client = LoginClient()
        service._openapi_login_automation_enabled = lambda: True
        service._get_account_bundle_status = lambda: {
            "connected": False,
        }

        payload = WebShellService._ensure_primary_client_login(service, timeout_sec=12.0)

        self.assertEqual(login_calls, [12.0])
        self.assertTrue(payload["attempted"])
        self.assertTrue(payload["connected"])

    def test_primary_ready_payload_keeps_successful_inquiry_when_primary_login_fails(self) -> None:
        service = object.__new__(WebShellService)
        service._ensure_primary_client_login = lambda timeout_sec=90.0: {
            "attempted": True,
            "connected": False,
            "error": "No connected Kiwoom helper session is available for primary restore yet.",
        }

        payload = WebShellService._ensure_primary_ready_payload(
            service,
            {
                "backend": "real",
                "connected": True,
                "server_mode": "real",
                "account_hint": "7602",
                "resolved_account_no": "0000000000",
                "password_configured": True,
                "credential_source": "runtime",
                "runtime_credentials_active": True,
                "auth_status": "ready",
                "financial_snapshot_ready": True,
                "account_no": "0000000000",
                "deposit": 3884407.0,
                "orderable_cash": 3884407.0,
                "withdrawable_cash": 3884407.0,
                "d2_estimated_cash": 0.0,
                "total_eval_amount": 1140465.0,
                "total_buy_amount": 1116610.0,
                "total_pnl_amount": 21288.0,
                "total_return_pct": 191.0,
            },
        )

        self.assertTrue(payload["connected"])
        self.assertEqual(payload["auth_status"], "ready")
        self.assertTrue(payload["financial_snapshot_ready"])
        self.assertEqual(payload["orderable_cash"], 3884407.0)
        self.assertFalse(payload["primary_connected"])
        self.assertTrue(payload["primary_connection_required"])

    def test_real_readiness_blocks_when_primary_session_is_missing_even_if_account_query_succeeded(self) -> None:
        service = object.__new__(WebShellService)
        service.state_store = type(
            "StateStore",
            (),
            {
                "load": lambda _self: {
                    "mode": "real",
                    "last_live_sync_status": "OK",
                    "last_live_sync_at": _WEB_SHELL_SERVICE_MODULE._now_iso(),
                }
            },
        )()

        readiness = WebShellService._build_autotrade_readiness(
            service,
            target_mode="real",
            order_side="sell",
            account_payload={
                "backend": "real",
                "connected": True,
                "primary_connected": False,
                "server_mode": "real",
                "resolved_account_no": "0000000000",
                "password_configured": True,
                "auth_status": "ready",
                "financial_snapshot_ready": True,
            },
        )

        self.assertFalse(readiness["live_ready"])
        self.assertIn("Kiwoom primary order/API session is not connected.", readiness["live_blockers"])

    def test_real_readiness_allows_connected_primary_even_if_required_flag_was_stale(self) -> None:
        service = object.__new__(WebShellService)
        service.state_store = type(
            "StateStore",
            (),
            {
                "load": lambda _self: {
                    "mode": "real",
                    "last_live_sync_status": "OK",
                    "last_live_sync_at": _WEB_SHELL_SERVICE_MODULE._now_iso(),
                }
            },
        )()

        readiness = WebShellService._build_autotrade_readiness(
            service,
            target_mode="real",
            order_side="sell",
            account_payload={
                "backend": "real",
                "connected": True,
                "primary_connected": True,
                "primary_connection_required": True,
                "server_mode": "real",
                "resolved_account_no": "0000000000",
                "password_configured": True,
                "auth_status": "ready",
                "financial_snapshot_ready": True,
            },
        )

        self.assertTrue(readiness["live_ready"])
        self.assertNotIn("Kiwoom primary order/API session is not connected.", readiness["live_blockers"])

    def test_account_connect_logs_primary_client_after_helper_ready(self) -> None:
        service = object.__new__(WebShellService)
        primary_logins: list[bool] = []

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service._openapi_login_automation_enabled = lambda: True
        service._request_account_bundle_action = lambda action, **kwargs: {"ok": True}
        service._load_live_account_bundle = lambda **kwargs: {
            "connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000009999",
            "snapshot": {"account_no": "0000009999", "deposit": 1000, "orderable_cash": 1000},
            "password_configured": True,
            "accounts": ["0000009999"],
        }
        service._build_payload_from_bundle = lambda bundle, last_error=None: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "0000009999",
            "financial_snapshot_ready": True,
        }
        service._needs_account_window = lambda payload: False
        service._stop_account_bundle_service = lambda: None
        service._ensure_primary_client_login = lambda timeout_sec=90.0: primary_logins.append(True) or {
            "attempted": True,
            "connected": True,
        }
        service._build_account_overview_payload = lambda allow_live_probe=True, persist=False: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "0000009999",
            "financial_snapshot_ready": True,
        }

        payload = WebShellService.connect_account_api(service)

        self.assertEqual(primary_logins, [True])
        self.assertTrue(payload["primary_connected"])
        self.assertTrue(payload["login_completed"])

    def test_account_connect_starts_primary_session_after_successful_helper_refresh(self) -> None:
        service = object.__new__(WebShellService)
        primary_logins: list[float] = []

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service._openapi_login_automation_enabled = lambda: True
        service._ensure_primary_client_login = lambda timeout_sec=90.0: primary_logins.append(timeout_sec) or {
            "attempted": True,
            "connected": True,
        }
        service._build_account_overview_payload = lambda **kwargs: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "0000009999",
            "financial_snapshot_ready": False,
        }
        service._request_account_bundle_action = lambda action, **kwargs: {
            "connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000009999",
            "snapshot": {"account_no": "0000009999", "deposit": 1000, "orderable_cash": 1000},
            "password_configured": True,
            "accounts": ["0000009999"],
        }
        service._is_simulation_account_payload = lambda payload: False
        service._needs_account_window = lambda payload: False
        service._load_live_account_bundle = lambda **kwargs: {
            "connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000009999",
            "snapshot": {"account_no": "0000009999", "deposit": 1000, "orderable_cash": 1000},
            "password_configured": True,
            "accounts": ["0000009999"],
        }
        service._build_payload_from_bundle = lambda bundle, last_error=None: {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "password_configured": True,
            "resolved_account_no": "0000009999",
            "financial_snapshot_ready": True,
        }
        service._stop_account_bundle_service = lambda: None

        payload = WebShellService.connect_account_api(service)

        self.assertEqual(primary_logins, [90.0])
        self.assertTrue(payload["primary_connected"])
        self.assertTrue(payload["login_completed"])

    def test_account_connect_uses_status_probe_when_blocking_login_is_disabled(self) -> None:
        service = object.__new__(WebShellService)
        actions: list[str] = []

        service._load_account_credentials = lambda: ("9999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service._openapi_login_automation_enabled = lambda: True
        service._request_account_bundle_action = lambda action, **kwargs: actions.append(action) or {
            "backend": "real",
            "connected": False,
            "server_mode": "unknown",
            "accounts": [],
            "resolved_account_no": None,
            "password_configured": True,
        }
        service._build_payload_from_bundle = lambda bundle, last_error=None: {
            "connected": False,
            "server_mode": "unknown",
            "auth_status": "disconnected",
            "password_configured": True,
        }
        service._stop_account_bundle_service = lambda: None

        payload = WebShellService.connect_account_api(service, request_login_if_manual=False)

        self.assertEqual(actions, ["status"])
        self.assertFalse(payload["login_requested"])
        self.assertFalse(payload["login_completed"])
        self.assertIn("login is required", payload["next_step"].lower())

    def test_cached_account_payload_prefers_ready_state_snapshot_over_incomplete_memory(self) -> None:
        service = object.__new__(WebShellService)

        service._last_account_overview = {
            "connected": True,
            "auth_status": "connected",
            "financial_snapshot_ready": False,
            "resolved_account_no": "0000009999",
        }
        service.state_store = type(
            "StateStore",
            (),
            {
                "load": lambda _self: {
                    "account_snapshot": {
                        "connected": True,
                        "auth_status": "ready",
                        "financial_snapshot_ready": True,
                        "resolved_account_no": "0000009999",
                        "deposit": 1000,
                        "orderable_cash": 1000,
                        "withdrawable_cash": 1000,
                        "d2_estimated_cash": 0,
                        "total_eval_amount": 0,
                        "total_buy_amount": 0,
                        "total_pnl_amount": 0,
                    }
                }
            },
        )()

        payload = WebShellService._cached_account_payload(service)

        self.assertEqual(payload["auth_status"], "ready")
        self.assertTrue(payload["financial_snapshot_ready"])

    def test_build_payload_from_bundle_preserves_matching_ready_snapshot(self) -> None:
        service = object.__new__(WebShellService)
        patches: list[dict[str, object]] = []

        service._runtime_credentials_updated_at = "2026-05-20T21:47:32+09:00"
        service._last_account_overview = None
        service._last_account_error = None
        service._load_account_credentials = lambda: ("7602", "5252", "runtime")
        service._snapshot_from_bundle = lambda bundle: None
        service._build_account_options = WebShellService._build_account_options.__get__(service, WebShellService)
        service._is_simulation_account_payload = lambda payload: False
        service._merge_current_auth_with_snapshot = WebShellService._merge_current_auth_with_snapshot.__get__(service, WebShellService)
        service._cached_account_payload = lambda: {
            "backend": "real",
            "connected": True,
            "server_mode": "real",
            "account_hint": "7602",
            "resolved_account_no": "0000000000",
            "password_configured": True,
            "credential_source": "runtime",
            "runtime_credentials_active": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
            "account_no": "0000000000",
            "deposit": 3884407.0,
            "orderable_cash": 3884407.0,
            "withdrawable_cash": 3884407.0,
            "d2_estimated_cash": 0.0,
            "total_eval_amount": 1140465.0,
            "total_buy_amount": 1116610.0,
            "total_pnl_amount": 21288.0,
            "total_return_pct": 191.0,
        }
        service._invalidate_account_auth_cache = lambda: None
        service._save_state_patch = lambda **kwargs: patches.append(kwargs)

        payload = WebShellService._build_payload_from_bundle(
            service,
            {
                "backend": "real",
                "connected": True,
                "server_mode": "real",
                "accounts": ["0000000000", "5364760372"],
                "resolved_account_no": "0000000000",
                "password_configured": True,
            },
        )

        self.assertEqual(payload["auth_status"], "ready")
        self.assertTrue(payload["financial_snapshot_ready"])
        self.assertEqual(payload["deposit"], 3884407.0)
        self.assertEqual(patches[-1]["account_snapshot"]["auth_status"], "ready")

    def test_build_payload_from_clean_bundle_does_not_restore_stale_error(self) -> None:
        service = object.__new__(WebShellService)
        patches: list[dict[str, object]] = []

        service._runtime_credentials_updated_at = "2026-07-27T14:45:05+09:00"
        service._last_account_overview = None
        service._last_account_error = "Kiwoom REST network request failed: timed out"
        service._load_account_credentials = lambda: ("7602", "5252", "runtime")
        service._build_account_options = WebShellService._build_account_options.__get__(service, WebShellService)
        service._is_simulation_account_payload = lambda payload: False
        service._merge_current_auth_with_snapshot = WebShellService._merge_current_auth_with_snapshot.__get__(
            service,
            WebShellService,
        )
        service._cached_account_payload = lambda: {
            "backend": "real",
            "connected": True,
            "server_mode": "real",
            "account_hint": "7602",
            "resolved_account_no": "1111222233",
            "password_configured": True,
            "credential_source": "runtime",
            "runtime_credentials_active": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
            "account_no": "1111222233",
            "deposit": 1000.0,
            "orderable_cash": 1000.0,
            "withdrawable_cash": 1000.0,
            "d2_estimated_cash": 0.0,
            "total_eval_amount": 1000.0,
            "total_buy_amount": 0.0,
            "total_pnl_amount": 0.0,
            "total_return_pct": 0.0,
            "last_error": "Kiwoom REST network request failed: timed out",
        }
        service._invalidate_account_auth_cache = lambda: None
        service._save_state_patch = lambda **kwargs: patches.append(kwargs)

        payload = WebShellService._build_payload_from_bundle(
            service,
            {
                "backend": "real",
                "connected": True,
                "server_mode": "real",
                "accounts": ["1111222233"],
                "account_hint": "7602",
                "resolved_account_no": "1111222233",
                "password_configured": True,
                "credential_source": "runtime",
                "include_snapshot": True,
                "include_holdings": True,
                "include_open_orders": True,
                "include_order_history": True,
                "snapshot": {
                    "account_no": "1111222233",
                    "deposit": 1000.0,
                    "orderable_cash": 1000.0,
                    "withdrawable_cash": 1000.0,
                    "d2_estimated_cash": 0.0,
                    "total_eval_amount": 1000.0,
                    "total_buy_amount": 0.0,
                    "total_pnl_amount": 0.0,
                    "total_return_pct": 0.0,
                },
                "holdings": [],
                "open_orders": [],
                "order_history": [],
                "errors": {},
            },
        )

        self.assertEqual(payload["auth_status"], "ready")
        self.assertTrue(payload["financial_snapshot_ready"])
        self.assertIsNone(payload["last_error"])
        self.assertNotIn("sync_errors", payload)
        self.assertIsNone(service._last_account_error)
        self.assertIsNone(patches[-1]["last_account_sync_error"])

    def test_build_payload_from_bundle_surfaces_empty_cash_snapshot_with_holdings_loaded(self) -> None:
        service = object.__new__(WebShellService)
        patches: list[dict[str, object]] = []

        service._runtime_credentials_updated_at = "2026-05-20T23:48:36+09:00"
        service._last_account_overview = None
        service._last_account_error = None
        service._load_account_credentials = lambda: ("7602", "1234", "runtime")
        service._build_account_options = WebShellService._build_account_options.__get__(service, WebShellService)
        service._is_simulation_account_payload = lambda payload: False
        service._merge_current_auth_with_snapshot = WebShellService._merge_current_auth_with_snapshot.__get__(service, WebShellService)
        service._cached_account_payload = lambda: None
        service._invalidate_account_auth_cache = lambda: None
        service._save_state_patch = lambda **kwargs: patches.append(kwargs)

        payload = WebShellService._build_payload_from_bundle(
            service,
            {
                "backend": "real",
                "connected": True,
                "server_mode": "real",
                "accounts": ["0000000000"],
                "account_hint": "7602",
                "resolved_account_no": "0000000000",
                "password_configured": True,
                "credential_source": "runtime",
                "include_snapshot": True,
                "include_holdings": True,
                "include_open_orders": True,
                "snapshot": None,
                "holdings": [{"code": "004150", "qty": 49}],
                "open_orders": [{"code": "004150", "order_no": "777"}],
                "errors": {"snapshot": "Account overview returned empty financial fields."},
            },
        )

        self.assertEqual(payload["auth_status"], "error")
        self.assertFalse(payload["financial_snapshot_ready"])
        self.assertEqual(payload["account_pipeline"]["cash_query"]["status"], "empty")
        self.assertEqual(payload["account_pipeline"]["holdings_query"]["status"], "ok")
        self.assertEqual(payload["account_pipeline"]["holdings_query"]["count"], 1)
        self.assertEqual(payload["holdings"][0]["code"], "004150")
        self.assertEqual(payload["holdings_count"], 1)
        self.assertEqual(payload["open_orders"][0]["order_no"], "777")
        self.assertEqual(payload["open_orders_count"], 1)
        self.assertIn("보유종목 조회는 성공", payload["next_step"])
        self.assertEqual(patches[-1]["account_snapshot"]["account_pipeline"]["cash_query"]["status"], "empty")
        self.assertEqual(patches[-1]["account_snapshot"]["holdings_count"], 1)
        self.assertEqual(patches[-1]["account_snapshot"]["open_orders_count"], 1)


if __name__ == "__main__":
    unittest.main()
