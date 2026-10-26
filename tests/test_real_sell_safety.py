import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.broker_client_infra import BrokerClient, OrderResult
from domains.execution.kiwoom_rest_execution_adapter import KiwoomRestOrderIntent
from domains.execution.execution_service_application import ExecutionService
from domains.execution.order_store_infra import OrderStore
from domains.position.position_service_application import PositionService
from domains.position.position_store_infra import PositionStore
from domains.risk.risk_service_application import RiskService
from domains.execution.strategy_instance_ledger import CHART

_KST = timezone(timedelta(hours=9))
_WEB_SHELL_SERVICE_PATH = ROOT / "platform" / "api" / "web_shell_service.py"
_WEB_SHELL_SERVICE_SPEC = spec_from_file_location("kiwom_web_shell_service_sell_safety", _WEB_SHELL_SERVICE_PATH)
if _WEB_SHELL_SERVICE_SPEC is None or _WEB_SHELL_SERVICE_SPEC.loader is None:
    raise RuntimeError(f"Unable to load WebShellService from {_WEB_SHELL_SERVICE_PATH}")
_WEB_SHELL_SERVICE_MODULE = module_from_spec(_WEB_SHELL_SERVICE_SPEC)
_WEB_SHELL_SERVICE_SPEC.loader.exec_module(_WEB_SHELL_SERVICE_MODULE)
WebShellService = _WEB_SHELL_SERVICE_MODULE.WebShellService


class _StateStore:
    def __init__(self, payload):
        self._payload = payload

    def load(self):
        return dict(self._payload)


class _AcceptedClient:
    def __init__(self):
        self.calls = []

    def submit_stock_order(self, **payload):
        self.calls.append(payload)
        return {
            "accepted": True,
            "ret_code": 0,
            "request_name": f"WEB_{payload['side'].upper()}_{payload['code']}",
        }


class _SubmittedSellBroker:
    mode = "real"

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def place_sell(self, *, code: str, qty: int, price: float) -> OrderResult:
        return OrderResult(
            ok=True,
            order_id=f"WEB_SELL_{code}",
            fill_price=0.0,
            filled_qty=0,
            reason="real_order_submitted",
            status="SUBMITTED",
            submitted_price=price,
            fill_pending=True,
        )


class _FilledSellBroker:
    mode = "paper"

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def place_sell(self, *, code: str, qty: int, price: float) -> OrderResult:
        return OrderResult(
            ok=True,
            order_id=f"SELL-{code}",
            fill_price=price,
            filled_qty=qty,
            reason="paper_fill",
            status="FILLED",
            submitted_price=price,
            fill_pending=False,
        )


class _RejectedSellBroker:
    mode = "real"

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def place_sell(self, *, code: str, qty: int, price: float) -> OrderResult:
        return OrderResult(
            ok=False,
            order_id="reject-sell-1",
            fill_price=0.0,
            filled_qty=0,
            reason="simulated broker rejection",
            status="REJECTED",
            submitted_price=price,
            fill_pending=False,
        )


class _ActiveIntentBlockedSellBroker:
    mode = "real"

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def place_sell(self, *, code: str, qty: int, price: float) -> OrderResult:
        return OrderResult(
            ok=False,
            order_id="blocked-sell-1",
            fill_price=0.0,
            filled_qty=0,
            reason="active gateway order intent already exists",
            status="LIVE_SUBMIT_BLOCKED",
            submitted_price=price,
            fill_pending=False,
            metadata={
                "status": "LIVE_SUBMIT_BLOCKED",
                "blockers": ["active gateway order intent already exists"],
                "active_idempotency_key": "sell-intent-1",
                "active_status": "ACCEPTED",
                "request_id": "request-1",
            },
        )


class _CancelThenMarketSellBroker:
    mode = "real"

    def __init__(self) -> None:
        self.cancel_calls = []
        self.sell_calls = []

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def cancel_order(self, *, code: str, qty: int, side: str, order_no: str) -> OrderResult:
        self.cancel_calls.append({"code": code, "qty": qty, "side": side, "order_no": order_no})
        return OrderResult(
            ok=True,
            order_id=f"WEB_CANCEL_{side.upper()}_{code}",
            fill_price=0.0,
            filled_qty=0,
            reason="real_cancel_submitted",
            status="CANCEL_SUBMITTED",
            metadata={"order_no": order_no},
        )

    def place_sell(self, *, code: str, qty: int, price: float, hoga: str | None = None) -> OrderResult:
        self.sell_calls.append({"code": code, "qty": qty, "price": price, "hoga": hoga})
        return OrderResult(
            ok=True,
            order_id=f"WEB_SELL_{code}",
            fill_price=0.0,
            filled_qty=0,
            reason="real_order_submitted",
            status="SUBMITTED",
            submitted_price=0.0 if hoga == "03" else price,
            fill_pending=True,
            metadata={"hoga": hoga or "00"},
        )


class _FilledMarketSellBroker:
    mode = "real"

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def place_sell(self, *, code: str, qty: int, price: float, hoga: str | None = None) -> OrderResult:
        return OrderResult(
            ok=True,
            order_id=f"SELL-{code}",
            fill_price=price,
            filled_qty=qty,
            reason="immediate_fill",
            status="FILLED",
            submitted_price=price,
            fill_pending=False,
        )


class RealSellSafetyTests(unittest.TestCase):
    def test_web_cycle_composes_scoped_exits_without_replacing_buy_or_state_owner(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            now = datetime(2026, 10, 14, 10, 0, tzinfo=_KST)
            client = type("Client", (), {"_strategy_registry": {
                "enabled": True, "instances": [{"id": "legacy", "new_buys": True}, {"id": CHART, "new_buys": False}],
            }, "project_root": root})()
            positions = PositionService(PositionStore(root / "positions.json"))
            orders = OrderStore(root / "orders.json")
            state = AutoTradeStateStore(root / "state.json")
            state.save({"mode": "real", "engine_state": "STOPPED"})
            broker = _SubmittedSellBroker()
            broker.default_hoga = "00"
            broker.place_sell = mock.Mock(side_effect=lambda **kw: _SubmittedSellBroker.place_sell(
                broker, code=kw["code"], qty=kw["qty"], price=kw["price"]))
            shell = WebShellService(client=client, watchlist_store=mock.Mock(),
                position_service=positions, order_store=orders, state_store=state, broker_client=broker)
            self.assertIsNone(shell.execution_service.strategy_instance_id)
            self.assertIsNotNone(shell._chart_decision_worker)
            # Disabled chart BUYs still compose the input producer for exits.
            with mock.patch.object(shell._chart_decision_worker, "ensure_running") as worker:
                self.assertFalse(shell.run_autotrade_cycle()["ran"])
                worker.assert_not_called()
            self.assertEqual([s.strategy_instance_id for s in shell._strategy_sell_services], ["legacy", CHART])
            for scoped in shell._strategy_sell_services:
                self.assertIs(scoped.config, shell.execution_service.config)
                self.assertIs(scoped.broker, broker)
                self.assertIs(scoped.position_service, positions)
                self.assertIs(scoped.order_store, orders)
            shell.execution_service.set_engine_state("RUNNING")
            with mock.patch.object(shell._chart_decision_worker, "ensure_running",
                                   return_value={"status": "running", "pid": 123}) as worker, \
                 mock.patch.object(shell, "_apply_pending_candidate_weights_at_cycle_boundary",
                                   side_effect=RuntimeError("test stops before account or order IO")):
                with self.assertRaisesRegex(RuntimeError, "test stops before account or order IO"):
                    shell.run_autotrade_cycle()
                worker.assert_called_once()
                self.assertEqual(state.load()["chart_decision_worker"]["pid"], 123)
            state.update({"new_buys_paused": True, "new_buys_paused_updated_by": "stale_sell_reprice",
                          "last_live_sync_status": "OK", "last_live_sync_at": now.isoformat()})
            options = dict(current_price_by_code={}, price_source_by_code={},
                require_live_prices=True, enforce_live_sell_window=True, now=now)
            self.assertEqual(shell._monitor_cycle_sells(**options), [])
            self.assertEqual(state.load()["engine_state"], "RUNNING")
            self.assertFalse(state.load()["new_buys_paused"])
            for code, owner in (("005930", "legacy"), ("000660", CHART)):
                positions.upsert_buy(code=code, name=code, group_key="", qty=10, price=1000,
                    stop_loss=950, target_1=1120, target_2=1200, engine_id=owner, scenario_id=owner)
            options.update(current_price_by_code={"005930": 940, "000660": 940},
                           price_source_by_code={"005930": "live", "000660": "live"})
            with mock.patch.object(_WEB_SHELL_SERVICE_MODULE.chart_live_strategy, "load_signals",
                                   return_value=({"frames": {}}, "worker input unavailable")) as loader:
                actions = shell._monitor_cycle_sells(**options)
                self.assertEqual(loader.call_count, 1)
                self.assertFalse(loader.call_args.kwargs["require_enabled"])
            self.assertEqual([r["code"] for r in actions], ["005930", "000660"])
            self.assertEqual(broker.place_sell.call_count, 2)
            self.assertTrue(broker.place_sell.call_args_list[0].kwargs["idempotency_key"].startswith("strategy/legacy/sell-"))
            self.assertTrue(broker.place_sell.call_args_list[1].kwargs["idempotency_key"].startswith(f"strategy/{CHART}/sell-"))
            self.assertTrue(all(r["fill_pending"] for r in actions))
            self.assertTrue(any(_WEB_SHELL_SERVICE_MODULE._sell_action_blocks_new_buys(r) for r in actions))
            self.assertEqual([p["qty"] for p in positions.list_positions()], [10, 10])
            self.assertEqual(state.load()["engine_state"], "RUNNING")

    def test_chart_time_exit_uses_shared_sell_guards_and_pending_accounting(self) -> None:
        # Fake transport only: even an accepted order must retain the position
        # until a broker fill is reconciled. The common service owns all gates.
        cases = (
            ("ready", {}),
            ("not_yet_due", {"sessions": 19}),
            ("unknown_age", {"sessions": None}),
            ("missing_stop", {"stop": None}),
            ("stale_quote", {"source": "snapshot"}),
            ("outside_window", {"hour": 16}),
            ("pending", {"pending": True}),
            ("unsellable", {"sellable": 0}),
            ("foreign_owner", {"owner": "legacy"}),
            ("stop_first", {"price": 940}),
        )
        for name, options in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                position_store = PositionStore(root / "positions.json")
                positions = PositionService(position_store)
                positions.upsert_buy(code="000660", name="fixture", group_key="fixture", qty=10,
                                     price=1000, stop_loss=options.get("stop", 950), target_1=1120, target_2=1200,
                                     engine_id=options.get("owner", CHART), scenario_id="position-cycle")
                state = position_store.load()
                state["positions"]["000660"]["sellable_qty"] = options.get("sellable", 4)
                position_store.save(state)
                broker = _SubmittedSellBroker()
                broker.default_hoga = "00"
                # Capture strategy identity without making any HTTP call.
                submit = mock.Mock(side_effect=lambda **kw: _SubmittedSellBroker.place_sell(
                    broker, code=kw["code"], qty=kw["qty"], price=kw["price"]))
                broker.place_sell = submit
                orders = OrderStore(root / "orders.json")
                service = ExecutionService(position_service=positions, risk_service=RiskService(),
                                           broker_client=broker, order_store=orders,
                                           state_store=AutoTradeStateStore(root / "state.json"),
                                           strategy_instance_id=CHART)
                service.start("real")
                now = datetime(2026, 10, 13, options.get("hour", 10), 0, tzinfo=_KST)
                pending = {"code": "000660"} if options.get("pending") else None
                with mock.patch("domains.recommendation.chart_live_strategy.completed_holding_sessions",
                                return_value=options.get("sessions", 20)), \
                     mock.patch.object(service, "_working_order_for_code_action", return_value=pending), \
                     mock.patch.object(service, "_request_stale_sell_reprice_cancel"):
                    actions = service.monitor_and_sell(
                        current_price_by_code={"000660": options.get("price", 1010)},
                        price_source_by_code={"000660": options.get("source", "live")},
                        require_live_prices=True, enforce_live_sell_window=True, now=now)
                self.assertEqual(positions.get_position("000660")["qty"], 10)
                if name in {"ready", "stop_first"}:
                    submit.assert_called_once()
                    self.assertEqual(submit.call_args.kwargs["qty"], 4)
                    self.assertTrue(submit.call_args.kwargs["idempotency_key"].startswith(f"strategy/{CHART}/sell-"))
                    self.assertEqual(actions[0]["reason"], "stop_loss" if name == "stop_first" else "chart_20_session_exit")
                    self.assertTrue(actions[0]["fill_pending"])
                    self.assertEqual(actions[0]["cash_delta"], 0)
                    recorded = orders.list_recent(1)[0]
                    self.assertEqual(recorded["scenario_id"], "position-cycle")
                    self.assertEqual(recorded["position_opened_at"], positions.get_position("000660")["opened_at"])
                    self.assertNotIn("broker_fill_observed_at", recorded)
                else:
                    submit.assert_not_called()

    def test_real_sell_monitor_does_not_submit_outside_regular_safety_window(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="008060",
                name="Daeduck",
                group_key="semiconductor",
                qty=2,
                price=20_000.0,
                stop_loss=19_000.0,
                target_1=21_000.0,
                target_2=22_000.0,
            )
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=_SubmittedSellBroker(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            actions = service.monitor_and_sell(
                current_price_by_code={"008060": 18_500.0},
                price_source_by_code={"008060": "live"},
                require_live_prices=True,
                enforce_live_sell_window=True,
                now=datetime(2026, 7, 23, 16, 30, tzinfo=_KST),
            )

            self.assertEqual(actions, [])
            self.assertEqual(order_store.list_all(), [])
            self.assertIsNotNone(position_service.get_position("008060"))

    def test_stale_scan_blocks_real_buys_but_not_real_sells(self) -> None:
        old_scan = (datetime.now(_KST) - timedelta(hours=8)).isoformat(timespec="seconds")
        fresh_sync = datetime.now(_KST).isoformat(timespec="seconds")
        service = object.__new__(WebShellService)
        service.state_store = _StateStore(
            {
                "mode": "real",
                "candidate_snapshot": {"scanned_at": old_scan},
                "last_live_sync_status": "OK",
                "last_live_sync_at": fresh_sync,
            }
        )
        account = {
            "backend": "real",
            "connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000009999",
            "password_configured": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }

        buy_readiness = WebShellService._build_autotrade_readiness(
            service,
            target_mode="real",
            account_payload=account,
            order_side="buy",
            candidate_snapshot={"scanned_at": old_scan},
        )
        sell_readiness = WebShellService._build_autotrade_readiness(
            service,
            target_mode="real",
            account_payload=account,
            order_side="sell",
        )

        self.assertFalse(buy_readiness["live_ready"])
        self.assertIn("Candidate scan is older than 30 minutes.", buy_readiness["live_blockers"])
        self.assertTrue(sell_readiness["live_ready"])
        self.assertNotIn("Candidate scan is older than 180 minutes.", sell_readiness["live_blockers"])

    def test_broker_passes_order_side_to_readiness_context(self) -> None:
        seen_sides = []

        def context_provider(*, side: str):
            seen_sides.append(side)
            return {
                "account_no": "0000009999",
                "live_ready": side == "sell",
                "reason": "Candidate scan is older than 180 minutes.",
            }

        client = _AcceptedClient()
        broker = BrokerClient(mode="real", client=client, account_context_provider=context_provider)

        buy = broker.place_buy(code="008060", qty=1, price=18_550.0)
        sell = broker.place_sell(code="008060", qty=1, price=20_500.0)

        self.assertFalse(buy.ok)
        self.assertTrue(sell.ok)
        self.assertEqual(seen_sides, ["buy", "sell"])
        self.assertEqual(client.calls[0]["side"], "sell")

    def test_longterm_proof_clears_only_scan_age_and_broker_passes_typed_intent(self) -> None:
        from unittest.mock import patch
        old_scan = (datetime.now(_KST) - timedelta(hours=8)).isoformat(timespec="seconds")
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({"mode": "real", "last_live_sync_status": "OK",
            "last_live_sync_at": datetime.now(_KST).isoformat(timespec="seconds")})
        account = {"backend": "real", "connected": True, "server_mode": "real",
            "resolved_account_no": "0000009999", "password_configured": True,
            "auth_status": "ready", "financial_snapshot_ready": True}
        seen = []
        client = _AcceptedClient()
        client.kiwoom_rest_execution_adapter = True
        client.longterm_buy_readiness_matches = lambda intent, profile_id: seen.append((intent, profile_id)) or True
        service.client = client
        service.get_gateway_status = lambda: {"connected": True, "capabilities": {"order_submit": True}}
        service._runtime_parameter_consumers_current = lambda state: True
        intent = KiwoomRestOrderIntent(account_no="", code="008060", side="buy", qty=1,
            price=18_550, hoga="00", order_no="", idempotency_key="lta-exact")
        with patch.object(_WEB_SHELL_SERVICE_MODULE, "_load_current_runtime_parameter_profile",
                          return_value={"lanes": {"longterm": {"profile": {"profile_id": "current-profile"}}}}):
            ready = service._build_autotrade_readiness(target_mode="real", account_payload=account,
                order_side="buy", candidate_snapshot={"scanned_at": old_scan}, order_intent=intent)
            self.assertNotIn("Candidate scan is older than 30 minutes.", ready["live_blockers"])
            self.assertEqual(seen[0][0].account_no, "0000009999")
            self.assertEqual(seen[0][1], "current-profile")
            blocked = service._build_autotrade_readiness(target_mode="real",
                account_payload={**account, "financial_snapshot_ready": False}, order_side="buy",
                candidate_snapshot={"scanned_at": old_scan}, order_intent=intent)
            self.assertFalse(blocked["live_ready"])
        passed = []
        def provider(*, side, order_intent=None):
            passed.append((side, order_intent))
            return {"account_no": "0000009999", "live_ready": True}
        broker = BrokerClient(mode="real", client=client, account_context_provider=provider)
        broker.place_buy(code="008060", qty=1, price=18_550, idempotency_key="lta-exact")
        broker.place_sell(code="008060", qty=1, price=20_500)
        self.assertEqual(passed[0], ("buy", intent))
        self.assertEqual(passed[1], ("sell", None))

    def test_live_sell_submission_records_position_cost_basis(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="008060",
                name="Daeduck",
                group_key="semiconductor",
                qty=39,
                price=18_550.0,
                stop_loss=18_238.87,
                target_1=20_230.69,
                target_2=21_027.42,
                strategy_scope="shortterm",
            )
            position_service.update_mark_price("008060", 21_000.0)
            position_service.update_mark_price("008060", 18_000.0)
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=_SubmittedSellBroker(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            actions = service.monitor_and_sell(
                current_price_by_code={"008060": 20_500.0},
                price_source_by_code={"008060": "live"},
                require_live_prices=True,
            )
            rows = order_store.list_recent(10)

        self.assertEqual(actions[0]["reason"], "target_1")
        self.assertEqual(rows[0]["action"], "SELL")
        self.assertEqual(rows[0]["position_avg_price"], 18_550.0)
        self.assertEqual(rows[0]["cost_basis_price"], 18_550.0)
        self.assertEqual(rows[0]["strategy_scope"], "shortterm")
        self.assertGreater(rows[0]["max_favorable_excursion_pct"], 0.0)
        self.assertLess(rows[0]["max_adverse_excursion_pct"], 0.0)

    def test_live_target_one_fill_sets_partial_taken_after_holdings_sync(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="017480",
                name="Samhyun Steel",
                group_key="steel",
                qty=48,
                price=5_000.0,
                stop_loss=4_900.0,
                target_1=5_300.0,
                target_2=5_600.0,
            )
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=_SubmittedSellBroker(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            first = service.monitor_and_sell(
                current_price_by_code={"017480": 5_350.0},
                price_source_by_code={"017480": "live"},
                require_live_prices=True,
            )
            order_store.upsert_live_order(
                {
                    "source": "opt10076",
                    "code": "017480",
                    "action": "SELL",
                    "order_no": "1111111",
                    "order_qty": 24,
                    "filled_qty_total": 24,
                    "remaining_qty": 0,
                    "fill_price": 5_350.0,
                    "order_status": "체결",
                }
            )
            position_service.replace_positions_from_account(
                [
                    {
                        "code": "017480",
                        "name": "Samhyun Steel",
                        "qty": 24,
                        "sellable_qty": 24,
                        "avg_price": 5_000.0,
                        "current_price": 5_350.0,
                    }
                ]
            )

            synced = position_service.get_position("017480")
            second = service.monitor_and_sell(
                current_price_by_code={"017480": 5_350.0},
                price_source_by_code={"017480": "live"},
                require_live_prices=True,
            )
            sell_rows = [row for row in order_store.list_recent(10) if row.get("action") == "SELL"]

        self.assertEqual(first[0]["reason"], "target_1")
        self.assertIsNotNone(synced)
        self.assertTrue(synced["partial_taken"])
        self.assertEqual(second, [])
        self.assertEqual(len(sell_rows), 1)
        self.assertNotIn("strategy_scope", sell_rows[0])

    def test_under_minimum_partial_fill_position_is_cleaned_up_before_targets(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.replace_positions_from_account(
                [
                    {
                        "code": "032640",
                        "name": "LG유플러스",
                        "group_key": "telecom",
                        "qty": 1,
                        "sellable_qty": 1,
                        "avg_price": 15710.0,
                        "current_price": 15710.0,
                        "stop_loss": 15000.0,
                        "target_1": 15800.0,
                        "target_2": 16500.0,
                        "partial_fill_below_minimum_notional": True,
                        "partial_fill_cleanup_required": True,
                        "partial_fill_guard_reason": "under_minimum_partial_fill",
                    }
                ]
            )
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=_SubmittedSellBroker(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            actions = service.monitor_and_sell(
                current_price_by_code={"032640": 15710.0},
                price_source_by_code={"032640": "live"},
                require_live_prices=True,
            )
            rows = order_store.list_recent(10)

        self.assertEqual(actions[0]["action"], "SELL_ALL")
        self.assertEqual(actions[0]["reason"], "under_minimum_partial_fill_cleanup")
        self.assertTrue(actions[0]["fill_pending"])
        self.assertEqual(rows[0]["action"], "SELL")
        self.assertEqual(rows[0]["qty"], 1)
        self.assertEqual(rows[0]["reason"], "under_minimum_partial_fill_cleanup")

    def test_under_minimum_cleanup_skips_when_buy_order_is_still_working(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.replace_positions_from_account(
                [
                    {
                        "code": "033560",
                        "name": "Bluecom",
                        "group_key": "consumer",
                        "qty": 26,
                        "sellable_qty": 26,
                        "avg_price": 3440.0,
                        "current_price": 3440.0,
                        "stop_loss": 3338.0,
                        "target_1": 3607.0,
                        "target_2": 3715.0,
                        "partial_fill_below_minimum_notional": True,
                        "partial_fill_cleanup_required": True,
                        "partial_fill_guard_reason": "under_minimum_partial_fill",
                    }
                ]
            )
            order_store.add(
                {
                    "action": "BUY",
                    "code": "033560",
                    "qty": 88,
                    "order_qty": 88,
                    "filled_qty": 26,
                    "remaining_qty": 62,
                    "price": 3440.0,
                    "submitted_price": 3440.0,
                    "reason": "rule_engine_buy",
                    "status": "PARTIAL",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "order_no": "0493647",
                }
            )
            broker = _SubmittedSellBroker()
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=broker,
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            actions = service.monitor_and_sell(
                current_price_by_code={"033560": 3440.0},
                price_source_by_code={"033560": "live"},
                require_live_prices=True,
            )
            sell_rows = [row for row in order_store.list_recent(10) if row.get("action") == "SELL"]

        self.assertEqual(actions[0]["action"], "SELL_SKIPPED")
        self.assertEqual(actions[0]["reason"], "under_minimum_partial_fill_buy_still_working")
        self.assertEqual(sell_rows, [])

    def test_missing_current_price_records_sell_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="008060",
                name="Daeduck",
                group_key="semiconductor",
                qty=39,
                price=18_550.0,
                stop_loss=18_238.87,
                target_1=20_230.69,
                target_2=21_027.42,
            )
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=_SubmittedSellBroker(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            actions = service.monitor_and_sell(
                current_price_by_code={},
                price_source_by_code={},
                require_live_prices=True,
            )

        self.assertEqual(actions[0]["action"], "SELL_SKIPPED")
        self.assertEqual(actions[0]["reason"], "current_price_unavailable")

    def test_target_two_gap_exit_takes_precedence_over_target_one_partial(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="008060",
                name="Daeduck",
                group_key="semiconductor",
                qty=39,
                price=18_550.0,
                stop_loss=18_238.87,
                target_1=20_230.69,
                target_2=21_027.42,
            )
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=_FilledSellBroker(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("paper")

            actions = service.monitor_and_sell(
                current_price_by_code={"008060": 21_500.0},
                price_source_by_code={"008060": "live"},
                require_live_prices=False,
            )
            rows = order_store.list_recent(10)

        self.assertEqual(actions[0]["action"], "SELL_ALL")
        self.assertEqual(actions[0]["reason"], "target_2")
        self.assertEqual(actions[0]["qty"], 39)
        self.assertIsNone(position_service.get_position("008060"))
        self.assertEqual(rows[0]["reason"], "target_2")

    def test_immediate_target_one_fill_sets_partial_state_and_cannot_repeat(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="005930",
                name="Samsung Electronics",
                group_key="semiconductor",
                qty=4,
                price=100.0,
                stop_loss=95.0,
                target_1=110.0,
                target_2=120.0,
                strategy_scope="shortterm",
            )
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=_FilledSellBroker(),
                order_store=OrderStore(root / "orders.json"),
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("paper")

            first = service.monitor_and_sell(current_price_by_code={"005930": 111.0})
            after_first = position_service.get_position("005930")
            second = service.monitor_and_sell(current_price_by_code={"005930": 111.0})

        self.assertEqual(first[0]["action"], "SELL_PART")
        self.assertEqual(first[0]["qty"], 2)
        self.assertIsNotNone(after_first)
        self.assertEqual(after_first["qty"], 2)
        self.assertTrue(after_first["partial_taken"])
        self.assertEqual(after_first["stop_loss"], 100.0)
        self.assertEqual(second, [])

    def test_rejected_sell_is_recorded_and_position_stays_open(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="008060",
                name="Daeduck",
                group_key="semiconductor",
                qty=39,
                price=18_550.0,
                stop_loss=18_238.87,
                target_1=20_230.69,
                target_2=21_027.42,
            )
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=_RejectedSellBroker(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            actions = service.monitor_and_sell(
                current_price_by_code={"008060": 18_000.0},
                price_source_by_code={"008060": "live"},
                require_live_prices=True,
            )
            rows = order_store.list_recent(10)
            remaining_position = position_service.get_position("008060")

        self.assertEqual(actions[0]["action"], "SELL_REJECTED")
        self.assertEqual(actions[0]["reason"], "stop_loss")
        self.assertIsNotNone(remaining_position)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["action"], "SELL")
        self.assertEqual(rows[0]["status"], "REJECTED")
        self.assertFalse(rows[0]["fill_pending"])

    def test_pending_sell_order_suppresses_duplicate_sell_signal(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="008060",
                name="Daeduck",
                group_key="semiconductor",
                qty=39,
                price=18_550.0,
                stop_loss=18_238.87,
                target_1=20_230.69,
                target_2=21_027.42,
            )
            order_store.add(
                {
                    "action": "SELL",
                    "code": "008060",
                    "qty": 39,
                    "price": 18_000.0,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "reason": "stop_loss",
                }
            )
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=_FilledSellBroker(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            actions = service.monitor_and_sell(
                current_price_by_code={"008060": 18_000.0},
                price_source_by_code={"008060": "live"},
                require_live_prices=True,
            )
            rows = order_store.list_recent(10)

        self.assertEqual(actions, [])
        self.assertEqual(len(rows), 1)

    def test_active_gateway_sell_intent_block_is_visible_and_suppresses_immediate_retry(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="008060",
                name="Daeduck",
                group_key="semiconductor",
                qty=39,
                price=18_550.0,
                stop_loss=18_238.87,
                target_1=20_230.69,
                target_2=21_027.42,
            )
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=_ActiveIntentBlockedSellBroker(),
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            first = service.monitor_and_sell(
                current_price_by_code={"008060": 18_000.0},
                price_source_by_code={"008060": "live"},
                require_live_prices=True,
            )
            second = service.monitor_and_sell(
                current_price_by_code={"008060": 17_950.0},
                price_source_by_code={"008060": "live"},
                require_live_prices=True,
            )
            rows = order_store.list_recent(10)

        self.assertEqual(first[0]["action"], "SELL_BLOCKED_ACTIVE_INTENT")
        self.assertEqual(first[0]["active_gateway_intent"]["active_status"], "ACCEPTED")
        self.assertEqual(second[0]["action"], "SELL_SKIPPED")
        self.assertEqual(second[0]["reason"], "active_gateway_intent_pending")
        self.assertEqual(len(rows), 1)

    def test_stale_stop_sell_cancels_first_without_duplicate_market_sell(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 9, 10, 10, 0, tzinfo=_KST)
            stale_ts = (now - timedelta(minutes=4)).isoformat(timespec="seconds")
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="032640",
                name="LG Uplus",
                group_key="software",
                qty=47,
                price=15_710.0,
                stop_loss=15_250.0,
                target_1=16_665.0,
                target_2=17_231.0,
            )
            order_store.add(
                {
                    "action": "SELL",
                    "code": "032640",
                    "qty": 47,
                    "order_qty": 47,
                    "remaining_qty": 47,
                    "price": 15_250.0,
                    "submitted_price": 15_250.0,
                    "reason": "stop_loss",
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "order_no": "0207618",
                    "ts": stale_ts,
                }
            )
            broker = _CancelThenMarketSellBroker()
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=broker,
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            actions = service.monitor_and_sell(
                current_price_by_code={"032640": 15_160.0},
                price_source_by_code={"032640": "live"},
                require_live_prices=True,
                now=now,
            )
            row = order_store.list_recent(1)[0]
            position = position_service.get_position("032640")

        self.assertEqual(actions[0]["action"], "SELL_REPRICE_CANCEL_SUBMITTED")
        self.assertEqual(actions[0]["reason"], "stale_stop_loss_sell_reprice")
        self.assertEqual(len(broker.cancel_calls), 1)
        self.assertEqual(broker.sell_calls, [])
        self.assertTrue(row["cancel_requested"])
        self.assertTrue(position["exit_reprice_pending_after_cancel"])
        self.assertEqual(position["exit_reprice_attempt_count"], 1)

    def test_stale_sell_is_not_cancelled_at_or_after_reprice_cutoff(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 9, 10, 15, 15, tzinfo=_KST)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="032640",
                name="LG Uplus",
                group_key="software",
                qty=47,
                price=15_710.0,
                stop_loss=15_250.0,
                target_1=16_665.0,
                target_2=17_231.0,
                strategy_scope="shortterm",
            )
            order_store.add(
                {
                    "action": "SELL",
                    "code": "032640",
                    "qty": 47,
                    "order_qty": 47,
                    "remaining_qty": 47,
                    "submitted_price": 15_250.0,
                    "reason": "stop_loss",
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "order_no": "0207618",
                    "ts": "2026-09-10T15:13:00+09:00",
                }
            )
            broker = _CancelThenMarketSellBroker()
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=broker,
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            actions = service.monitor_and_sell(
                current_price_by_code={"032640": 15_160.0},
                price_source_by_code={"032640": "live"},
                require_live_prices=True,
                now=now,
            )
            pending_row = order_store.list_recent(1)[0]

        self.assertEqual(actions, [])
        self.assertEqual(broker.cancel_calls, [])
        self.assertTrue(pending_row["fill_pending"])

    def test_under_minimum_cleanup_reprice_does_not_pause_all_new_buys(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 9, 10, 10, 0, tzinfo=_KST)
            stale_ts = (now - timedelta(minutes=4)).isoformat(timespec="seconds")
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            state_store = AutoTradeStateStore(root / "autotrade_state.json")
            position_service.replace_positions_from_account(
                [
                    {
                        "code": "483570",
                        "name": "KCGI US ETF",
                        "group_key": "etf",
                        "qty": 19,
                        "sellable_qty": 19,
                        "avg_price": 17_515.0,
                        "current_price": 17_505.0,
                        "partial_fill_below_minimum_notional": True,
                        "partial_fill_cleanup_required": True,
                        "partial_fill_guard_reason": "under_minimum_partial_fill",
                    }
                ]
            )
            order_store.add(
                {
                    "action": "SELL",
                    "code": "483570",
                    "qty": 19,
                    "order_qty": 19,
                    "remaining_qty": 19,
                    "price": 17_515.0,
                    "submitted_price": 17_515.0,
                    "reason": "under_minimum_partial_fill_cleanup",
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "order_no": "0207668",
                    "ts": stale_ts,
                }
            )
            broker = _CancelThenMarketSellBroker()
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=broker,
                order_store=order_store,
                state_store=state_store,
            )
            service.start("real")

            actions = service.monitor_and_sell(
                current_price_by_code={"483570": 17_445.0},
                price_source_by_code={"483570": "live"},
                require_live_prices=True,
                now=now,
            )
            state = state_store.load()

        self.assertEqual(actions[0]["action"], "SELL_REPRICE_CANCEL_SUBMITTED")
        self.assertEqual(actions[0]["trigger_reason"], "under_minimum_partial_fill_cleanup")
        self.assertNotEqual(state.get("new_buys_paused"), True)
        self.assertNotEqual(state.get("sell_only"), True)

    def test_cancelled_stale_stop_sell_reissues_market_sell_on_next_cycle(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="032640",
                name="LG Uplus",
                group_key="software",
                qty=47,
                price=15_710.0,
                stop_loss=15_250.0,
                target_1=16_665.0,
                target_2=17_231.0,
            )
            position_service.mark_exit_reprice_pending(
                code="032640",
                reason="stop_loss",
                qty=47,
                original_order_no="0207618",
                attempt_count=1,
            )
            order_store.add(
                {
                    "action": "SELL",
                    "code": "032640",
                    "qty": 47,
                    "order_qty": 47,
                    "remaining_qty": 0,
                    "price": 15_250.0,
                    "submitted_price": 15_250.0,
                    "reason": "stop_loss",
                    "status": "CANCELLED",
                    "fill_pending": False,
                    "broker_mode": "real",
                    "order_no": "0207618",
                }
            )
            broker = _CancelThenMarketSellBroker()
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=broker,
                order_store=order_store,
                state_store=AutoTradeStateStore(root / "autotrade_state.json"),
            )
            service.start("real")

            actions = service.monitor_and_sell(
                current_price_by_code={"032640": 15_120.0},
                price_source_by_code={"032640": "live"},
                require_live_prices=True,
            )
            row = order_store.list_recent(1)[0]
            position = position_service.get_position("032640")

        self.assertEqual(actions[0]["action"], "SELL_ALL")
        self.assertEqual(actions[0]["reason"], "stop_loss")
        self.assertEqual(actions[0]["reprice_mode"], "market_after_cancel")
        self.assertEqual(broker.sell_calls[0]["hoga"], "03")
        self.assertEqual(row["reason"], "stop_loss")
        self.assertEqual(row["exit_reprice_mode"], "market_after_cancel")
        self.assertFalse(position.get("exit_reprice_pending_after_cancel", False))

    def test_stale_reprice_pause_releases_only_after_fresh_terminal_sync(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 9, 10, 10, 0, tzinfo=_KST)
            state_store = AutoTradeStateStore(root / "autotrade_state.json")
            state_store.save(
                {
                    "mode": "real",
                    "new_buys_paused": True,
                    "sell_only": True,
                    "new_buys_paused_reason": "working_sell_orders_pending_reprice",
                    "sell_only_reason": "working_sell_orders_pending_reprice",
                    "new_buys_paused_updated_by": "stale_sell_reprice",
                    "last_live_sync_status": "OK",
                    "last_live_sync_at": now.isoformat(timespec="seconds"),
                }
            )
            order_store = OrderStore(root / "orders.json")
            position_service = PositionService(PositionStore(root / "positions.json"))
            position_service.upsert_buy(
                code="032640",
                name="LG Uplus",
                group_key="software",
                qty=2,
                price=15_710.0,
                stop_loss=15_250.0,
                target_1=16_665.0,
                target_2=17_231.0,
                strategy_scope="shortterm",
            )
            position_service.mark_exit_reprice_pending(
                code="032640",
                reason="stop_loss",
                qty=2,
                original_order_no="0207618",
                attempt_count=1,
            )
            service = ExecutionService(
                position_service=position_service,
                risk_service=RiskService(),
                broker_client=_FilledMarketSellBroker(),
                order_store=order_store,
                state_store=state_store,
            )
            service.start("real")

            actions = service.monitor_and_sell(
                current_price_by_code={"032640": 15_120.0},
                price_source_by_code={"032640": "live"},
                require_live_prices=True,
                now=now,
            )
            state = state_store.load()

        self.assertEqual(actions[0]["action"], "SELL_ALL")
        self.assertFalse(state["new_buys_paused"])
        self.assertFalse(state["sell_only"])

    def test_sell_skipped_is_informational_but_working_sell_blocks_new_buys(self) -> None:
        classify = _WEB_SHELL_SERVICE_MODULE._sell_action_blocks_new_buys

        self.assertFalse(
            classify(
                {
                    "action": "SELL_SKIPPED",
                    "reason": "current_price_unavailable",
                    "ok": False,
                }
            )
        )
        self.assertTrue(
            classify(
                {
                    "action": "SELL_ALL",
                    "reason": "stop_loss",
                    "fill_pending": True,
                }
            )
        )
        self.assertTrue(
            classify(
                {
                    "action": "SELL_REPRICE_CANCEL_SUBMITTED",
                    "reason": "stale_stop_loss_sell_reprice",
                }
            )
        )
    def test_live_sell_fill_reconciles_realized_pnl_from_cost_basis(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            order_store = OrderStore(root / "orders.json")
            order_store.add(
                {
                    "action": "SELL",
                    "code": "020000",
                    "qty": 8,
                    "order_qty": 8,
                    "price": 26_100.0,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                    "position_avg_price": 26_900.0,
                    "cost_basis_price": 26_900.0,
                    "realized_pnl": 0.0,
                }
            )

            row = order_store.upsert_live_order(
                {
                    "source": "opt10076",
                    "code": "020000",
                    "action": "SELL",
                    "order_qty": 8,
                    "filled_qty_total": 8,
                    "remaining_qty": 0,
                    "fill_price": 26_100.0,
                    "order_status": "FILLED",
                }
            )
            realized_pnl_today = order_store.realized_pnl_today()

        self.assertEqual(row["status"], "FILLED")
        self.assertEqual(row["realized_pnl"], -6_400.0)
        self.assertEqual(realized_pnl_today, -6_400.0)


if __name__ == "__main__":
    unittest.main()
