import os
import sys
import unittest
from datetime import timedelta
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.recommendation.recommendation_service_application import RecommendationService
from domains.risk.risk_service_application import RiskService
from shared.models.scan import MainRowData
from shared.analysis.chart_factors import SCORE_MODEL_VERSION, scoring_identity

_WEB_SHELL_SERVICE_PATH = ROOT / "platform" / "api" / "web_shell_service.py"
_WEB_SHELL_SERVICE_SPEC = spec_from_file_location("kiwom_web_shell_service_context_contract", _WEB_SHELL_SERVICE_PATH)
if _WEB_SHELL_SERVICE_SPEC is None or _WEB_SHELL_SERVICE_SPEC.loader is None:
    raise RuntimeError(f"Unable to load WebShellService from {_WEB_SHELL_SERVICE_PATH}")
_WEB_SHELL_SERVICE_MODULE = module_from_spec(_WEB_SHELL_SERVICE_SPEC)
_WEB_SHELL_SERVICE_SPEC.loader.exec_module(_WEB_SHELL_SERVICE_MODULE)
WebShellService = _WEB_SHELL_SERVICE_MODULE.WebShellService
_autotrade_candidate_to_dict = _WEB_SHELL_SERVICE_MODULE._autotrade_candidate_to_dict
_operator_runtime_warning = _WEB_SHELL_SERVICE_MODULE._operator_runtime_warning
_summarize_autotrade_candidate_blockers = _WEB_SHELL_SERVICE_MODULE._summarize_autotrade_candidate_blockers
_capital_deployment_trace = _WEB_SHELL_SERVICE_MODULE._capital_deployment_trace
_reserve_strategy_capital_for_cycle = (
    _WEB_SHELL_SERVICE_MODULE._reserve_strategy_capital_for_cycle
)
_strategy_capital_policy_trace = (
    _WEB_SHELL_SERVICE_MODULE._strategy_capital_policy_trace
)
_mask_order_account_numbers = _WEB_SHELL_SERVICE_MODULE._mask_order_account_numbers


class _DummyWatchlistStore:
    def get_watchlist(self, user_id: str) -> list[object]:
        return []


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

    def get_position(self, _code: str) -> dict | None:
        return None


class _DummyOrderStore:
    def __init__(self, *, recent_orders: list[dict] | None = None, pending_orders: list[dict] | None = None) -> None:
        self._recent_orders = list(recent_orders or [])
        self._pending_orders = list(pending_orders or [])

    def list_pending(self, _limit: int) -> list[dict]:
        return list(self._pending_orders)

    def list_recent(self, _limit: int) -> list[dict]:
        return list(self._recent_orders)

    def realized_pnl_today(self) -> float:
        return 0.0


class _SequentialGatewayOrderStore:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    def list_pending(self, _limit: int) -> list[dict]:
        return [dict(row) for row in self.rows if bool(row.get("fill_pending"))]

    def list_recent(self, _limit: int) -> list[dict]:
        return [dict(row) for row in self.rows]

    def add(self, payload: dict) -> None:
        self.rows.append(dict(payload))


class _FailingGatewayOrderStore(_SequentialGatewayOrderStore):
    def add(self, payload: dict) -> None:
        raise RuntimeError("reservation store unavailable")


class _SequentialGatewayClient:
    external_session_gateway = True

    def __init__(self) -> None:
        self.requests: list[dict] = []

    def request(self, payload: dict) -> dict:
        self.requests.append(dict(payload))
        return {
            "accepted": True,
            "submitted": True,
            "status": "SUBMITTED",
            "account_no": payload["account_no"],
            "order_qty": payload["qty"],
            "order_no": "0000123",
            "request_id": f"request-{len(self.requests)}",
        }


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


class _ConnectedClient:
    def is_connected(self) -> bool:
        return True


class _BlockingRiskService:
    def build_buy_preflight(self, **_kwargs) -> dict:
        return {"ok": False, "blockers": ["New buys stop at 15:20 KST."]}


class AutoTradeContextContractTests(unittest.TestCase):
    def test_isolated_loss_preflight_receives_current_entry_evidence(self) -> None:
        service = object.__new__(WebShellService)
        service.risk_service = RiskService()
        service.order_store = _DummyOrderStore()
        service.position_service = _DummyPositionService()
        service.execution_service = _DummyExecutionService()
        service._apply_live_group_overlay = lambda item, **_: item
        now = _WEB_SHELL_SERVICE_MODULE._now_kst().replace(hour=10, minute=0)
        base = dict(code="111111", group_key="chemical", trade_setup="pullback",
                    execution_status="now", entry_min=99, entry_max=101,
                    stop_loss=95, target_1=112, risk_reward_1=1.8,
                    suggested_position_pct=10, total_score=68, block_reason=None,
                    market_risk_off_score=20, group_breadth_weakness_score=20,
                    context_weakening_score=10, snapshot_scanned_at=now.isoformat())
        loss_limit = service.risk_service.build_capital_profile(
            account_equity=2_000_000, available_cash=2_000_000,
            current_price=100).daily_loss_limit
        context = dict(consecutive_stop_losses=0,
                       stop_loss_summary=dict(daily_stop_loss_count=0,
                           recent_stop_loss_count=0, stop_loss_symbol_count=1,
                           stop_loss_group_count=1), daily_unrealized_pnl=-loss_limit * .36)
        cases = (
            ({}, "live", "idiosyncratic_failure_rerank", True),
            ({"trade_setup": "rebound"}, "live", "reversal_candidate_needs_confirmation", False),
            ({"block_reason": "score below threshold", "total_score": 54}, "live", "unknown_wait", False),
            ({"execution_status": "chase_forbidden"}, "live", "unknown_wait", False),
            ({"market_risk_off_score": 80, "group_breadth_weakness_score": 80}, "live", "market_or_sector_breakdown", False),
            ({"risk_reward_1": .5}, "live", "idiosyncratic_failure_rerank", False),
            ({}, "snapshot", "idiosyncratic_failure_rerank", False),
            ({"snapshot_scanned_at": (now - timedelta(hours=2)).isoformat()}, "live", "idiosyncratic_failure_rerank", False),
        )
        for change, source, classification, ready in cases:
            with self.subTest(change=change, source=source), patch.object(_WEB_SHELL_SERVICE_MODULE, "_now_kst", return_value=now):
                result = service._decorate_candidate_for_runtime({**base, **change}, mode="real",
                    available_cash=2_000_000, account_equity=2_000_000,
                    price_map={"111111": 100}, source_by_code={"111111": source},
                    buy_window_open=True, buy_gate_reason=None,
                    snapshot_built_at=now.isoformat(), snapshot_scanned_at=now.isoformat(),
                    context_watch_set={"categories": {}}, context_feed={"status": "LIVE"},
                    live_group_context={}, context_brake_enabled=True, runtime_context=context)
                self.assertEqual(result["loss_reassessment"]["classification"], classification)
                self.assertEqual(result["preflight_ready"], ready, result["preflight_blockers"])
                if ready:
                    self.assertEqual(result["loss_reassessment"]["position_scale"], .5)

    def test_live_buy_uses_actual_row_age_even_when_partial_scan_is_fresh(self) -> None:
        service = object.__new__(WebShellService)
        # Isolate freshness: a separate always-failing risk check would hide a
        # regression that allowed a stale row behind a fresh aggregate time.
        service.risk_service = SimpleNamespace(build_buy_preflight=lambda **_: {"ok": True, "blockers": []})
        service.order_store = _DummyOrderStore()
        service.position_service = _DummyPositionService()
        service.execution_service = _DummyExecutionService()
        now = _WEB_SHELL_SERVICE_MODULE._now_kst()
        for row_stamp, expected_fresh in ((now.isoformat(), True),
                ((now - timedelta(hours=2)).isoformat(), False), (None, False),
                ((now + timedelta(minutes=5)).isoformat(), False)):
            with self.subTest(row_stamp=row_stamp):
                candidate = _autotrade_candidate_to_dict(SimpleNamespace(code="111111", scanned_at=row_stamp),
                    snapshot_scanned_at=now.isoformat())
                self.assertEqual(candidate["snapshot_scanned_at"], row_stamp)
                candidate.update(trade_setup="pullback", entry_min=99, entry_max=101, stop_loss=95,
                                 target_1=110, risk_reward_1=1.8, suggested_position_pct=10,
                                 block_reason=None)
                result = service._decorate_candidate_for_runtime(candidate, mode="real",
                    available_cash=2_000_000, account_equity=2_000_000,
                    price_map={"111111": 100}, source_by_code={"111111": "live"},
                    buy_window_open=True, buy_gate_reason=None,
                    snapshot_built_at=now.isoformat(), snapshot_scanned_at=now.isoformat(),
                    context_watch_set={"categories": {}}, context_feed={"status": "OFF"},
                    live_group_context={}, context_brake_enabled=True)
                self.assertEqual(result["real_scan_fresh"], expected_fresh)
                self.assertEqual(result["preflight_ready"], expected_fresh,
                    (result.get("block_reason"), result.get("preflight_blockers")))

    def test_runtime_consumer_preserves_funded_capacity_with_hard_ceiling(self) -> None:
        bounded = _WEB_SHELL_SERVICE_MODULE._bounded_runtime_shortterm_profile
        self.assertEqual(bounded({"maximum_positions": 24})["maximum_positions"], 24)
        self.assertEqual(bounded({"maximum_positions": 999})["maximum_positions"], 24)
        self.assertEqual(bounded({})["maximum_positions"], 12)

    def test_expanded_watch_set_keeps_all_funded_positions_and_pending_orders(self) -> None:
        service = object.__new__(WebShellService)
        positions = [{"code": f"{index:06d}"} for index in range(1, 41)]
        pending = [{"code": f"{index:06d}"} for index in range(41, 46)]
        codes = service._live_price_watch_codes(positions=positions, pending_orders=pending)
        self.assertTrue({row["code"] for row in positions + pending}.issubset(codes))
        self.assertLessEqual(len(codes), 48)

    def test_capital_receipt_separates_lanes_and_reserves_short_cycle_once(self) -> None:
        trace = _strategy_capital_policy_trace(
            mode="real", broker_orderable_cash_krw=20_000_000,
            positions=[
                {"code": "005930", "qty": 140, "avg_price": 100_000, "strategy_scope": "shortterm"},
                {"code": "000660", "qty": 160, "avg_price": 100_000, "strategy_scope": "longterm"},
            ], pending_orders=[],
        )
        self.assertTrue(trace["ready"], trace)
        self.assertEqual(trace["strategy_deployed_capital_krw"], 30_000_000)
        self.assertEqual(trace["shortterm_deployed_capital_krw"], 14_000_000)
        reserved = _reserve_strategy_capital_for_cycle(trace, reserved_notional_krw=1_000_000)
        self.assertEqual(reserved["strategy_deployed_capital_krw"], 31_000_000)
        self.assertEqual(reserved["shortterm_deployed_capital_krw"], 15_000_000)
        self.assertEqual(trace["shortterm_deployed_capital_krw"], 14_000_000)

    def test_longterm_buy_submit_uses_account_wide_fixed_capital_gate(self) -> None:
        service = object.__new__(WebShellService)
        service.current_strategy_capital_policy = lambda **_: {
            "new_buys_allowed": True,
            "executable_cash_krw": 100_000.0,
            "strategy_planning_capital_krw": 50_000_000.0,
            "strategy_deployed_capital_krw": 49_400_000.0,
            "working_buy_reservations_krw": 200_000.0,
        }
        service.client = SimpleNamespace(external_session_gateway=True)

        result = service.submit_gateway_order(
            side="BUY",
            code="005930",
            qty=2,
            price_type="limit",
            limit_price=60_000.0,
            idempotency_key="longterm-test-buy",
            strategy_ref="longterm:test",
            confirm_live=True,
        )

        self.assertFalse(result["accepted"])
        self.assertFalse(result["submitted"])
        self.assertIn("strategy_or_broker_executable_cash_exceeded", result["blockers"])

    def test_sell_submit_does_not_use_fixed_capital_buy_gate(self) -> None:
        service = object.__new__(WebShellService)
        service.current_strategy_capital_policy = lambda **_: (_ for _ in ()).throw(
            AssertionError("SELL must not evaluate the BUY capital policy")
        )
        service.client = SimpleNamespace(
            external_session_gateway=True,
            request=lambda payload: {
                "accepted": True,
                "submitted": True,
                "status": "ACCEPTED",
                "request": payload,
            },
        )

        result = service.submit_gateway_order(
            side="SELL",
            code="005930",
            qty=1,
            price_type="market",
            idempotency_key="longterm-test-sell",
            strategy_ref="longterm:test",
            confirm_live=True,
        )

        self.assertTrue(result["accepted"])
        self.assertTrue(result["submitted"])

    def test_order_api_projection_masks_nested_account_numbers(self) -> None:
        raw = {
            "account_no": "0000000000",
            "metadata": {
                "account_no": "0000000000",
                "gateway_payload": {
                    "resolved_account_no": "0000000000",
                    "safe": "keep",
                },
            },
        }

        masked = _mask_order_account_numbers(raw)

        self.assertEqual(masked["account_no"], "******0210")
        self.assertEqual(masked["metadata"]["account_no"], "******0210")
        self.assertEqual(
            masked["metadata"]["gateway_payload"]["resolved_account_no"],
            "******0210",
        )
        self.assertEqual(masked["metadata"]["gateway_payload"]["safe"], "keep")
        self.assertEqual(raw["account_no"], "0000000000")

    def test_order_api_projection_masks_readiness_account_lists_hints_and_options(self) -> None:
        raw = {
            "readiness": {
                "account": {
                    "accounts": ["0000000000", "1111222233"],
                    "account_hint": "0000000000",
                    "account_options": [
                        {
                            "value": "0000000000",
                            "label": "주계좌 0000-000010",
                            "masked": "5364****0210",
                            "rank": 7,
                        }
                    ],
                    "orderable_cash": 12_345_678,
                }
            },
            "qty": 123456789,
            "masked": "keep-this-non-account-field",
        }

        masked = _mask_order_account_numbers(raw)
        account = masked["readiness"]["account"]

        self.assertEqual(account["accounts"], ["******0210", "******2233"])
        self.assertEqual(account["account_hint"], "******0210")
        self.assertEqual(account["account_options"][0]["value"], "******0210")
        self.assertEqual(account["account_options"][0]["label"], "주계좌 ******0210")
        self.assertEqual(account["account_options"][0]["masked"], "****0210")
        self.assertEqual(account["account_options"][0]["rank"], 7)
        self.assertEqual(account["orderable_cash"], 12_345_678)
        self.assertEqual(masked["qty"], 123456789)
        self.assertEqual(masked["masked"], "keep-this-non-account-field")

    def test_sequential_gateway_buys_reserve_locally_and_dedupe_fresh_broker_rows(self) -> None:
        account_no = "0000000000"
        client = _SequentialGatewayClient()
        order_store = _SequentialGatewayOrderStore()
        local_holding = {
            "account_no": account_no,
            "code": "005930",
            "qty": 494,
            "avg_price": 100_000,
        }
        service = object.__new__(WebShellService)
        service.client = client
        service.order_store = order_store
        service.position_service = SimpleNamespace(
            list_positions=lambda: [dict(local_holding)]
        )
        service._gateway_buy_reservation_error = None

        def refreshed_account(*, force: bool = False) -> dict:
            open_orders = []
            if client.requests:
                open_orders = [
                    {
                        "account_no": account_no,
                        "code": "000660",
                        "side": "BUY",
                        "status": "SUBMITTED",
                        "order_no": "123",
                        "remaining_qty": 1,
                        "order_price": 100_000,
                    }
                ]
            return {
                "resolved_account_no": account_no,
                "orderable_cash": 1_000_000,
                "holdings": [dict(local_holding)],
                "open_orders": open_orders,
            }

        service._refresh_account_for_loop = refreshed_account

        first = service.submit_gateway_order(
            side="BUY",
            code="000660",
            qty=1,
            price_type="limit",
            limit_price=100_000,
            idempotency_key="sequential-buy-1",
            strategy_ref="longterm:test",
            confirm_live=True,
            account_no=account_no,
        )
        after_first = service.current_strategy_capital_policy(
            force_account_refresh=True
        )
        second = service.submit_gateway_order(
            side="BUY",
            code="035420",
            qty=1,
            price_type="limit",
            limit_price=100_000,
            idempotency_key="sequential-buy-2",
            strategy_ref="longterm:test",
            confirm_live=True,
            account_no=account_no,
        )

        self.assertTrue(first["accepted"])
        self.assertTrue(first["local_reservation_persisted"])
        self.assertEqual(len(order_store.rows), 1)
        self.assertTrue(order_store.rows[0]["fill_pending"])
        self.assertEqual(order_store.rows[0]["filled_qty"], 0)
        self.assertEqual(after_first["strategy_holdings_cost_krw"], 49_400_000.0)
        self.assertEqual(after_first["working_buy_reservations_krw"], 100_000.0)
        self.assertEqual(after_first["working_buy_count"], 1)
        self.assertFalse(second["accepted"])
        self.assertEqual(second["status"], "PREVIEW_BLOCKED")
        self.assertIn(
            "strategy_remaining_capital_at_or_below_stop_floor",
            second["blockers"],
        )
        self.assertEqual(len(client.requests), 1)

    def test_broker_local_capital_snapshot_conflict_fails_closed(self) -> None:
        account_no = "0000000000"
        service = object.__new__(WebShellService)
        service._gateway_buy_reservation_error = None
        service._refresh_account_for_loop = lambda force=False: {
            "resolved_account_no": account_no,
            "orderable_cash": 10_000_000,
            "holdings": [
                {
                    "account_no": account_no,
                    "code": "005930",
                    "qty": 10,
                    "avg_price": 70_000,
                }
            ],
            "open_orders": [],
        }
        service.position_service = SimpleNamespace(
            list_positions=lambda: [
                {
                    "account_no": account_no,
                    "code": "005930",
                    "qty": 9,
                    "avg_price": 70_000,
                }
            ]
        )
        service.order_store = _SequentialGatewayOrderStore()

        trace = service.current_strategy_capital_policy(force_account_refresh=True)

        self.assertFalse(trace["ready"])
        self.assertFalse(trace["new_buys_allowed"])
        self.assertEqual(trace["executable_cash_krw"], 0.0)
        self.assertTrue(
            any("position identity conflicts" in error for error in trace["errors"])
        )

    def test_gateway_buy_reservation_store_failure_blocks_followup_buy(self) -> None:
        account_no = "0000000000"
        client = _SequentialGatewayClient()
        service = object.__new__(WebShellService)
        service.client = client
        service.order_store = _FailingGatewayOrderStore()
        service.position_service = SimpleNamespace(list_positions=lambda: [])
        service._gateway_buy_reservation_error = None
        service._refresh_account_for_loop = lambda force=False: {
            "resolved_account_no": account_no,
            "orderable_cash": 1_000_000,
            "holdings": [],
            "open_orders": [],
        }

        first = service.submit_gateway_order(
            side="BUY",
            code="000660",
            qty=1,
            price_type="limit",
            limit_price=100_000,
            idempotency_key="store-failure-1",
            confirm_live=True,
            account_no=account_no,
        )
        second = service.submit_gateway_order(
            side="BUY",
            code="035420",
            qty=1,
            price_type="limit",
            limit_price=100_000,
            idempotency_key="store-failure-2",
            confirm_live=True,
            account_no=account_no,
        )

        self.assertFalse(first["accepted"])
        self.assertTrue(first["submitted"])
        self.assertEqual(first["status"], "RECONCILIATION_REQUIRED")
        self.assertIn("local reservation failed", first["reason"])
        self.assertFalse(second["accepted"])
        self.assertEqual(second["status"], "PREVIEW_BLOCKED")
        self.assertEqual(len(client.requests), 1)

    def test_gateway_buy_broker_identity_conflict_is_reserved_and_fails_closed(self) -> None:
        account_no = "0000000000"
        order_store = _SequentialGatewayOrderStore()
        client = _SequentialGatewayClient()

        def conflicting_request(payload: dict) -> dict:
            client.requests.append(dict(payload))
            return {
                "accepted": True,
                "submitted": True,
                "status": "SUBMITTED",
                "account_no": "1111222233",
                "order_qty": payload["qty"],
                "order_no": "0000123",
            }

        client.request = conflicting_request
        service = object.__new__(WebShellService)
        service.client = client
        service.order_store = order_store
        service.position_service = SimpleNamespace(list_positions=lambda: [])
        service._gateway_buy_reservation_error = None
        service._refresh_account_for_loop = lambda force=False: {
            "resolved_account_no": account_no,
            "orderable_cash": 1_000_000,
            "holdings": [],
            "open_orders": [],
        }

        result = service.submit_gateway_order(
            side="BUY",
            code="000660",
            qty=1,
            price_type="limit",
            limit_price=100_000,
            idempotency_key="identity-conflict-1",
            confirm_live=True,
            account_no=account_no,
        )

        self.assertFalse(result["accepted"])
        self.assertTrue(result["submitted"])
        self.assertEqual(result["status"], "RECONCILIATION_REQUIRED")
        self.assertEqual(len(order_store.rows), 1)
        self.assertEqual(order_store.rows[0]["account_no"], account_no)
        self.assertEqual(order_store.rows[0]["remaining_qty"], 1)
        self.assertTrue(order_store.rows[0]["fill_pending"])

    def test_gateway_buy_exact_idempotent_replay_succeeds_without_duplicate_reservation(self) -> None:
        account_no = "0000000000"
        order_store = _SequentialGatewayOrderStore()
        service = object.__new__(WebShellService)
        service.order_store = order_store
        service._gateway_buy_reservation_error = None
        response = {
            "accepted": True,
            "submitted": True,
            "status": "SUBMITTED",
            "account_no": account_no,
            "order_qty": 1,
            "order_no": "0000123",
        }

        first = service._persist_gateway_buy_reservation(
            payload=response,
            account_no=account_no,
            code="000660",
            qty=1,
            limit_price=100_000,
            idempotency_key="exact-replay-1",
            strategy_ref="longterm:test",
        )
        replay = service._persist_gateway_buy_reservation(
            payload={**response, "order_no": "123"},
            account_no=account_no,
            code="000660",
            qty=1,
            limit_price=100_000,
            idempotency_key="exact-replay-1",
            strategy_ref="longterm:test",
        )

        self.assertTrue(first["accepted"])
        self.assertTrue(replay["accepted"])
        self.assertTrue(replay["local_reservation_persisted"])
        self.assertEqual(len(order_store.rows), 1)
        self.assertIsNone(service._gateway_buy_reservation_error)

    def test_gateway_buy_conflicting_idempotent_replay_is_sticky_reconciliation_required(self) -> None:
        account_no = "0000000000"
        cases = (
            ("broker_account", {"account_no": "1111222233"}, {}),
            ("broker_qty", {"order_qty": 2}, {}),
            ("broker_order_no", {"order_no": "124"}, {}),
            ("local_qty", {}, {"qty": 2}),
        )
        for label, response_patch, call_patch in cases:
            with self.subTest(label=label):
                order_store = _SequentialGatewayOrderStore()
                service = object.__new__(WebShellService)
                service.order_store = order_store
                service._gateway_buy_reservation_error = None
                response = {
                    "accepted": True,
                    "submitted": True,
                    "status": "SUBMITTED",
                    "account_no": account_no,
                    "order_qty": 1,
                    "order_no": "0000123",
                }
                service._persist_gateway_buy_reservation(
                    payload=response,
                    account_no=account_no,
                    code="000660",
                    qty=1,
                    limit_price=100_000,
                    idempotency_key="conflicting-replay-1",
                    strategy_ref="longterm:test",
                )

                replay = service._persist_gateway_buy_reservation(
                    payload={**response, **response_patch},
                    account_no=account_no,
                    code="000660",
                    qty=int(call_patch.get("qty", 1)),
                    limit_price=100_000,
                    idempotency_key="conflicting-replay-1",
                    strategy_ref="longterm:test",
                )

                self.assertFalse(replay["accepted"])
                self.assertTrue(replay["submitted"])
                self.assertEqual(replay["status"], "RECONCILIATION_REQUIRED")
                self.assertTrue(service._gateway_buy_reservation_error)
                self.assertEqual(len(order_store.rows), 1)

    def test_malformed_broker_holdings_rows_fail_closed_for_buy_capital(self) -> None:
        account_no = "0000000000"
        cases = (
            ("bad_qty", [{"code": "005930", "qty": "bad", "avg_price": 70_000}]),
            ("non_dict", ["malformed-holding-row"]),
            ("missing_cost", [{"code": "005930", "qty": 1}]),
            ("mixed", [{"code": "005930", "qty": 0}, {"code": "000660", "qty": "bad"}]),
        )
        for label, holdings in cases:
            with self.subTest(label=label):
                service = object.__new__(WebShellService)
                service._gateway_buy_reservation_error = None
                service._refresh_account_for_loop = lambda force=False, rows=holdings: {
                    "resolved_account_no": account_no,
                    "orderable_cash": 10_000_000,
                    "holdings": rows,
                    "open_orders": [],
                }
                service.position_service = SimpleNamespace(list_positions=lambda: [])
                service.order_store = _SequentialGatewayOrderStore()

                trace = service.current_strategy_capital_policy(
                    force_account_refresh=True
                )

                self.assertFalse(trace["ready"])
                self.assertFalse(trace["new_buys_allowed"])
                self.assertEqual(trace["executable_cash_krw"], 0.0)

    def test_explicit_zero_broker_holding_row_is_valid(self) -> None:
        account_no = "0000000000"
        service = object.__new__(WebShellService)
        service._gateway_buy_reservation_error = None
        service._refresh_account_for_loop = lambda force=False: {
            "resolved_account_no": account_no,
            "orderable_cash": 10_000_000,
            "holdings": [{"account_no": account_no, "code": "005930", "qty": 0}],
            "open_orders": [],
        }
        service.position_service = SimpleNamespace(list_positions=lambda: [])
        service.order_store = _SequentialGatewayOrderStore()

        trace = service.current_strategy_capital_policy(force_account_refresh=True)

        self.assertTrue(trace["ready"])
        self.assertTrue(trace["new_buys_allowed"])
        self.assertEqual(trace["strategy_holdings_cost_krw"], 0.0)

    def test_malformed_working_broker_order_quantity_fails_closed_for_buy(self) -> None:
        account_no = "0000000000"
        cases = (
            (
                "missing",
                {
                    "account_no": account_no,
                    "code": "000660",
                    "action": "BUY",
                    "status": "SUBMITTED",
                    "order_qty": 1,
                    "submitted_price": 100_000,
                },
            ),
            (
                "bad_remaining",
                {
                    "account_no": account_no,
                    "code": "000660",
                    "action": "BUY",
                    "status": "SUBMITTED",
                    "order_qty": 1,
                    "remaining_qty": "bad",
                    "submitted_price": 100_000,
                },
            ),
            (
                "bad_order_qty",
                {
                    "account_no": account_no,
                    "code": "000660",
                    "action": "BUY",
                    "status": "SUBMITTED",
                    "order_qty": "bad",
                    "submitted_price": 100_000,
                },
            ),
        )
        for label, broker_order in cases:
            with self.subTest(label=label):
                service = object.__new__(WebShellService)
                service._gateway_buy_reservation_error = None
                service._refresh_account_for_loop = (
                    lambda force=False, row=broker_order: {
                        "resolved_account_no": account_no,
                        "orderable_cash": 10_000_000,
                        "holdings": [],
                        "open_orders": [row],
                    }
                )
                service.position_service = SimpleNamespace(list_positions=lambda: [])
                service.order_store = _SequentialGatewayOrderStore()

                trace = service.current_strategy_capital_policy(
                    force_account_refresh=True
                )

                self.assertFalse(trace["ready"])
                self.assertFalse(trace["new_buys_allowed"])
                self.assertEqual(trace["executable_cash_krw"], 0.0)
                self.assertTrue(
                    any(
                        "broker working-order row 0 has invalid quantity" in error
                        for error in trace["errors"]
                    )
                )

    def test_terminal_zero_broker_order_is_safely_excluded_from_buy_reservations(self) -> None:
        account_no = "0000000000"
        service = object.__new__(WebShellService)
        service._gateway_buy_reservation_error = None
        service._refresh_account_for_loop = lambda force=False: {
            "resolved_account_no": account_no,
            "orderable_cash": 10_000_000,
            "holdings": [],
            "open_orders": [
                {
                    "account_no": account_no,
                    "code": "000660",
                    "action": "BUY",
                    "status": "FILLED",
                    "order_qty": 1,
                    "remaining_qty": 0,
                    "submitted_price": 100_000,
                }
            ],
        }
        service.position_service = SimpleNamespace(list_positions=lambda: [])
        service.order_store = _SequentialGatewayOrderStore()

        trace = service.current_strategy_capital_policy(force_account_refresh=True)

        self.assertTrue(trace["ready"])
        self.assertTrue(trace["new_buys_allowed"])
        self.assertEqual(trace["working_buy_reservations_krw"], 0.0)
        self.assertEqual(trace["working_buy_count"], 0)

    def test_korean_fill_status_reserves_only_explicit_remainder_and_dedupes_local_order(self) -> None:
        account_no = "0000000000"
        for status, remainder, ready, count in (
            ("체결", 1, True, 1), ("체결", 0, True, 0),
            ("체결", "bad", False, 0), ("체결", None, False, 0),
            ("취소", 1, True, 0), ("거부", 1, True, 0), ("FILLED", 0, True, 0),
        ):
            with self.subTest(status=status, remainder=remainder):
                row = {"account_no": account_no, "code": "228850", "action": "BUY",
                       "order_no": "100001", "status": status, "order_qty": 95,
                       "filled_qty_total": 94, "remaining_qty": remainder, "submitted_price": 8350}
                service = object.__new__(WebShellService)
                service._gateway_buy_reservation_error = None
                service._refresh_account_for_loop = lambda force=False: {
                    "resolved_account_no": account_no, "orderable_cash": 10_000_000,
                    "holdings": [], "open_orders": [row]}
                service.position_service = SimpleNamespace(list_positions=lambda: [])
                service.order_store = _DummyOrderStore(pending_orders=[
                    {**row, "status": "PARTIAL", "fill_pending": True}
                ] if count else [])
                trace = service.current_strategy_capital_policy(force_account_refresh=True)
                self.assertEqual(trace["ready"], ready)
                if ready:
                    self.assertEqual(trace["working_buy_count"], count)
                    self.assertEqual(trace["working_buy_reservations_krw"], 8350 * count)
                else:
                    self.assertFalse(trace["new_buys_allowed"])
                    self.assertTrue(any("invalid quantity" in error for error in trace["errors"]))

    def test_fixed_strategy_capital_combines_short_and_long_holdings_and_buy_reservations(self) -> None:
        with patch.dict(
            os.environ,
            {
                "KIWOM_STRATEGY_PLANNING_CAPITAL_KRW": "50000000",
                "KIWOM_STRATEGY_REMAINING_CAPITAL_STOP_KRW": "500000",
            },
        ):
            trace = _strategy_capital_policy_trace(
                mode="real",
                positions=[
                    {
                        "code": "005930",
                        "qty": 20,
                        "avg_price": 1_000_000,
                        "strategy_scope": "shortterm",
                    },
                    {
                        "code": "000660",
                        "qty": 29,
                        "avg_price": 1_000_000,
                        "strategy_scope": "longterm",
                    },
                ],
                pending_orders=[
                    {
                        "code": "035420",
                        "action": "BUY",
                        "status": "PARTIAL",
                        "remaining_qty": 2,
                        "submitted_price": 100_000,
                        "strategy_scope": "shortterm",
                    },
                    {
                        "code": "035720",
                        "action": "BUY",
                        "status": "SUBMITTED",
                        "remaining_qty": 2,
                        "submitted_price": 100_000,
                        "strategy_scope": "longterm",
                    },
                ],
                broker_orderable_cash_krw=5_000_000,
            )

        self.assertTrue(trace["ready"])
        self.assertEqual(trace["strategy_planning_capital_krw"], 50_000_000.0)
        self.assertEqual(trace["strategy_holdings_cost_krw"], 49_000_000.0)
        self.assertEqual(trace["working_buy_reservations_krw"], 400_000.0)
        self.assertEqual(trace["strategy_remaining_capital_krw"], 600_000.0)
        self.assertEqual(trace["executable_cash_krw"], 600_000.0)
        self.assertTrue(trace["new_buys_allowed"])

    def test_fixed_strategy_capital_stops_only_at_or_below_500k(self) -> None:
        with patch.dict(
            os.environ,
            {
                "KIWOM_STRATEGY_PLANNING_CAPITAL_KRW": "50000000",
                "KIWOM_STRATEGY_REMAINING_CAPITAL_STOP_KRW": "500000",
            },
        ):
            trace = _strategy_capital_policy_trace(
                mode="real",
                positions=[{"code": "005930", "qty": 99, "avg_price": 500_000}],
                pending_orders=[],
                broker_orderable_cash_krw=20_000_000,
            )

        self.assertEqual(trace["strategy_remaining_capital_krw"], 500_000.0)
        self.assertEqual(trace["executable_cash_krw"], 500_000.0)
        self.assertFalse(trace["new_buys_allowed"])
        self.assertEqual(
            trace["block_reason"],
            "strategy_remaining_capital_at_or_below_stop_floor",
        )

    def test_fixed_strategy_capital_keeps_broker_cash_as_hard_ceiling(self) -> None:
        with patch.dict(
            os.environ,
            {
                "KIWOM_STRATEGY_PLANNING_CAPITAL_KRW": "50000000",
                "KIWOM_STRATEGY_REMAINING_CAPITAL_STOP_KRW": "500000",
            },
        ):
            trace = _strategy_capital_policy_trace(
                mode="real",
                positions=[{"code": "005930", "qty": 10, "avg_price": 1_000_000}],
                pending_orders=[],
                broker_orderable_cash_krw=300_000,
            )

        self.assertEqual(trace["strategy_remaining_capital_krw"], 40_000_000.0)
        self.assertEqual(trace["executable_cash_krw"], 300_000.0)

    def test_invalid_fixed_strategy_capital_env_fails_closed(self) -> None:
        with patch.dict(
            os.environ,
            {
                "KIWOM_STRATEGY_PLANNING_CAPITAL_KRW": "not-a-number",
                "KIWOM_STRATEGY_REMAINING_CAPITAL_STOP_KRW": "500000",
            },
        ):
            trace = _strategy_capital_policy_trace(
                mode="real",
                positions=[],
                pending_orders=[],
                broker_orderable_cash_krw=10_000_000,
            )

        self.assertFalse(trace["ready"])
        self.assertFalse(trace["new_buys_allowed"])
        self.assertEqual(trace["executable_cash_krw"], 0.0)
        self.assertEqual(trace["block_reason"], "strategy_capital_policy_invalid")

    def test_working_buy_without_exact_limit_price_fails_closed(self) -> None:
        with patch.dict(
            os.environ,
            {
                "KIWOM_STRATEGY_PLANNING_CAPITAL_KRW": "50000000",
                "KIWOM_STRATEGY_REMAINING_CAPITAL_STOP_KRW": "500000",
            },
        ):
            trace = _strategy_capital_policy_trace(
                mode="real",
                positions=[],
                pending_orders=[
                    {
                        "code": "000660",
                        "action": "BUY",
                        "status": "SUBMITTED",
                        "remaining_qty": 3,
                    }
                ],
                broker_orderable_cash_krw=10_000_000,
            )

        self.assertFalse(trace["ready"])
        self.assertEqual(trace["executable_cash_krw"], 0.0)
        self.assertTrue(
            any("no exact remaining quantity and limit price" in error for error in trace["errors"])
        )

    def test_cycle_reservation_decreases_strategy_and_broker_executable_cash(self) -> None:
        trace = {
            "enabled": True,
            "ready": True,
            "strategy_planning_capital_krw": 50_000_000.0,
            "strategy_deployed_capital_krw": 49_400_000.0,
            "strategy_remaining_capital_krw": 600_000.0,
            "stop_new_buys_at_or_below_krw": 500_000.0,
            "broker_orderable_cash_krw": 5_000_000.0,
            "executable_cash_krw": 600_000.0,
        }

        updated = _reserve_strategy_capital_for_cycle(
            trace,
            reserved_notional_krw=200_000.0,
        )

        self.assertEqual(updated["strategy_remaining_capital_krw"], 400_000.0)
        self.assertEqual(updated["broker_orderable_cash_krw"], 4_800_000.0)
        self.assertEqual(updated["executable_cash_krw"], 400_000.0)
        self.assertFalse(updated["new_buys_allowed"])

    def test_paper_capital_behavior_is_not_rebased_to_fixed_strategy_capital(self) -> None:
        trace = _strategy_capital_policy_trace(
            mode="paper",
            positions=[],
            pending_orders=[],
            broker_orderable_cash_krw=1_234_567.0,
        )

        self.assertFalse(trace["enabled"])
        self.assertTrue(trace["new_buys_allowed"])
        self.assertEqual(trace["executable_cash_krw"], 1_234_567.0)
        self.assertIsNone(trace["strategy_planning_capital_krw"])

    def test_fast_overlay_trace_marks_seed_30m_applied(self) -> None:
        trace = _capital_deployment_trace(
            capital_profile=SimpleNamespace(
                name="seed_30m",
                capital_base=20_648_910.0,
            ),
            capital_deployment_profile="seed_15m_fast",
            actionable_count=3,
            actionable_top_score=65.0,
            market_regime=SimpleNamespace(
                name="neutral",
                target_investment_ratio=0.5,
                target_position_count=9,
                max_new_buys_per_cycle=2,
                allow_new_buys=True,
                reason="test",
            ),
            cycle_buy_cap=2,
            current_investment_ratio=0.1,
        )

        self.assertTrue(trace["fast_overlay_requested"])
        self.assertTrue(trace["fast_overlay_applied"])
        self.assertIsNone(trace["fast_overlay_blocked_reason"])

    def test_web_shell_candidate_snapshot_preserves_optional_box_status(self) -> None:
        for status in (None, "BOX_TOP_NEAR", "INSIDE_BOX"):
            with self.subTest(box_status=status):
                row = SimpleNamespace(
                    code="042700",
                    name="Hanmi Semiconductor",
                    group_key="semiconductor",
                    signal_state="BULLISH_CANDIDATE",
                    pattern_name="UP_CHANNEL",
                    total_score=75.0,
                    box_upper=103.0,
                    box_lower=96.0,
                    box_status=status,
                    trade_plan=SimpleNamespace(
                        trade_setup="pullback", execution_status="wait",
                        entry_min=99.0, entry_max=101.0, stop_loss=97.0,
                        risk_reward_1=2.0,
                    ),
                )
                payload = _autotrade_candidate_to_dict(row)
                self.assertEqual(payload["box_status"], status)
                self.assertEqual(payload["box_upper"], 103.0)
                self.assertEqual(payload["box_lower"], 96.0)
                self.assertEqual(payload["total_score"], 75.0)
                self.assertEqual(payload["execution_status"], "wait")
                self.assertIsNone(payload["block_reason"])

                del row.box_status
                self.assertIsNone(_autotrade_candidate_to_dict(row)["box_status"])

    def test_web_shell_candidate_snapshot_preserves_context_scores(self) -> None:
        row = MainRowData(
            code="042700",
            name="Hanmi Semiconductor",
            group_key="semiconductor",
            signal_state="BULLISH_CANDIDATE",
            ma_status="BULLISH",
            pattern_name="UP_CHANNEL",
            pattern_score=67.0,
            bullish_score=70.0,
            bearish_score=22.0,
            breakdown_score=8.0,
            rs_score=72.0,
            rs_scoring_version="industry-lead-lag-daily-role-max-v1",
            ma20=100.0,
            gap20=1.0,
            atr=2.0,
            pullback20=5.0,
            rebound20=5.5,
            vol_ratio=1.2,
            box_upper=103.0,
            box_lower=96.0,
            breakout_proximity_pct=1.8,
            chart_type_score=60.0,
            trend_structure_score=65.0,
            score_model_version=SCORE_MODEL_VERSION,
            chart_factor_evidence={
                "status": "ok", "calculation_id": scoring_identity(),
                "input_id": "context-contract-fixture", "asOf": "20261008",
                "chartScore": 60.0, "trendScore": 65.0,
            },
            context_weakening_score=72.0,
            group_leader_weakness_score=86.0,
            group_breadth_weakness_score=64.0,
            market_risk_off_score=51.0,
        )
        rec = RecommendationService(watchlist_store=_DummyWatchlistStore()).build_recommendations([row])[0]

        payload = _autotrade_candidate_to_dict(rec)

        self.assertEqual(payload["context_weakening_score"], 72.0)
        self.assertEqual(payload["group_leader_weakness_score"], 86.0)
        self.assertEqual(payload["group_breadth_weakness_score"], 64.0)
        self.assertEqual(payload["market_risk_off_score"], 51.0)
        self.assertLess(payload["preclose_entry_score"], payload["total_score"])

    def test_context_weakening_wait_is_not_promoted_to_runtime_now(self) -> None:
        service = object.__new__(WebShellService)
        payload = {
            "execution_status": "wait",
            "trade_setup": "pullback",
            "effective_current_price": 100.0,
            "entry_min": 99.0,
            "entry_max": 101.0,
            "context_weakening_score": 72.0,
            "market_risk_off_score": 51.0,
        }

        runtime_status = WebShellService._runtime_execution_status(service, payload)
        watch_level, watch_reason = WebShellService._watch_level_for_candidate(
            service,
            {
                **payload,
                "runtime_execution_status": runtime_status,
                "preflight_ready": True,
                "block_reason": None,
                "preflight_blockers": [],
            },
        )

        self.assertEqual(runtime_status, "wait")
        self.assertEqual(watch_level, "WATCH_EXIT")
        self.assertIn("weakness", watch_reason.lower())

    def test_mid_context_weakening_can_promote_runtime_now(self) -> None:
        service = object.__new__(WebShellService)
        payload = {
            "execution_status": "wait",
            "trade_setup": "breakout",
            "effective_current_price": 100.0,
            "entry_min": 99.0,
            "entry_max": 101.0,
            "context_weakening_score": 55.0,
            "market_risk_off_score": 51.0,
        }

        runtime_status = WebShellService._runtime_execution_status(service, payload)
        watch_level, watch_reason = WebShellService._watch_level_for_candidate(
            service,
            {
                **payload,
                "runtime_execution_status": runtime_status,
                "preflight_ready": True,
                "block_reason": None,
                "preflight_blockers": [],
            },
        )

        self.assertEqual(runtime_status, "now")
        self.assertEqual(watch_level, "FAST")
        self.assertIn("Entry conditions", watch_reason)

    def test_disabled_context_brake_does_not_force_runtime_wait(self) -> None:
        service = object.__new__(WebShellService)
        payload = {
            "execution_status": "wait",
            "trade_setup": "pullback",
            "effective_current_price": 100.0,
            "entry_min": 99.0,
            "entry_max": 101.0,
            "context_weakening_score": 72.0,
            "context_brake_enabled": False,
        }

        runtime_status = WebShellService._runtime_execution_status(service, payload)
        watch_level, watch_reason = WebShellService._watch_level_for_candidate(
            service,
            {
                **payload,
                "runtime_execution_status": runtime_status,
                "preflight_ready": True,
                "block_reason": None,
                "preflight_blockers": [],
            },
        )

        self.assertEqual(runtime_status, "now")
        self.assertEqual(watch_level, "FAST")
        self.assertIn("Entry conditions", watch_reason)

    def test_watch_reason_does_not_use_preopen_message_during_live_buy_window(self) -> None:
        service = object.__new__(WebShellService)

        watch_level, watch_reason = WebShellService._watch_level_for_candidate(
            service,
            {
                "runtime_execution_status": "wait",
                "preflight_ready": True,
                "buy_window_open": True,
                "block_reason": None,
                "preflight_blockers": [],
            },
        )

        self.assertEqual(watch_level, "MEDIUM")
        self.assertNotIn("live entry window yet", watch_reason.lower())

    def test_watch_reason_prioritizes_blockers_over_stale_preflight_ready_flag(self) -> None:
        service = object.__new__(WebShellService)

        watch_level, watch_reason = WebShellService._watch_level_for_candidate(
            service,
            {
                "runtime_execution_status": "now",
                "preflight_ready": True,
                "effective_current_price": 100.0,
                "block_reason": None,
                "preflight_blockers": ["Live quote is required for real trading."],
            },
        )

        self.assertEqual(watch_level, "SLOW")
        self.assertEqual(watch_reason, "Live quote is required for real trading.")

    def test_context_brake_disable_requires_confirmation_and_stopped_engine(self) -> None:
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore({"engine_state": "STOPPED", "mode": "real"})
        service.get_autotrade_state = lambda: service.state_store.load()

        with self.assertRaises(PermissionError):
            WebShellService.set_context_brake_enabled(service, enabled=False)

        result = WebShellService.set_context_brake_enabled(
            service,
            enabled=False,
            confirm_disable=True,
            source="test",
        )
        self.assertFalse(result["context_brake_enabled"])
        self.assertEqual(result["context_brake_updated_by"], "test")

        service.state_store = _MemoryStateStore({"engine_state": "RUNNING", "mode": "real"})
        with self.assertRaises(RuntimeError):
            WebShellService.set_context_brake_enabled(
                service,
                enabled=False,
                confirm_disable=True,
                source="test",
            )

    def test_cached_candidate_snapshot_without_context_scores_is_rebuilt(self) -> None:
        scanned_at = "2026-05-19T09:00:00+09:00"
        cached = {
            "built_at": _WEB_SHELL_SERVICE_MODULE._now_iso(),
            "scanned_at": scanned_at,
            "candidate_count": 1,
            "candidates": [{"code": "042700", "name": "Hanmi Semiconductor"}],
        }
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore({"candidate_snapshot": cached})
        service.risk_service = RiskService()

        original_get_snapshot_meta = _WEB_SHELL_SERVICE_MODULE.get_snapshot_meta
        original_get_top_recommendations = _WEB_SHELL_SERVICE_MODULE.get_top_recommendations
        try:
            _WEB_SHELL_SERVICE_MODULE.get_snapshot_meta = lambda path=_WEB_SHELL_SERVICE_MODULE.DEFAULT_SNAPSHOT_PATH: {"scanned_at": scanned_at}
            _WEB_SHELL_SERVICE_MODULE.get_top_recommendations = (
                lambda n, signal_filter, path=_WEB_SHELL_SERVICE_MODULE.DEFAULT_SNAPSHOT_PATH: []
            )

            rebuilt = WebShellService._load_candidate_snapshot(service, limit=10, force=False)
        finally:
            _WEB_SHELL_SERVICE_MODULE.get_snapshot_meta = original_get_snapshot_meta
            _WEB_SHELL_SERVICE_MODULE.get_top_recommendations = original_get_top_recommendations

        self.assertEqual(rebuilt["candidate_count"], 0)
        self.assertEqual(rebuilt["candidates"], [])

    def test_autotrade_state_uses_refreshed_candidate_snapshot_when_state_cache_is_stale(self) -> None:
        stale_scan = "2026-05-19T09:00:00+09:00"
        fresh_scan = _WEB_SHELL_SERVICE_MODULE._now_iso()
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "mode": "real",
                "engine_state": "STOPPED",
                "candidate_snapshot": {
                    "built_at": "2026-05-19T09:01:00+09:00",
                    "scanned_at": stale_scan,
                    "candidate_count": 1,
                    "candidates": [{"code": "042700"}],
                },
                "last_live_sync_at": _WEB_SHELL_SERVICE_MODULE._now_iso(),
                "last_live_sync_status": "OK",
            }
        )
        service.position_service = _DummyPositionService()
        service.order_store = _DummyOrderStore()
        service.execution_service = _DummyExecutionService()
        service._buy_window_status = lambda: (True, "")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": _WEB_SHELL_SERVICE_MODULE._now_iso(),
            "scanned_at": fresh_scan,
            "candidate_count": 3,
            "candidates": [{"code": "037760"}, {"code": "015360"}, {"code": "020000"}],
        }
        service.get_account_auth_status = lambda: {
            "backend": "real",
            "connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000000000",
            "password_configured": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }

        state = WebShellService.get_autotrade_state(service)

        self.assertEqual(state["snapshot_scanned_at"], fresh_scan)
        self.assertTrue(state["real_scan_fresh"])
        self.assertEqual(state["candidate_count"], 3)
        self.assertEqual(state["real_readiness"]["live_blockers"], [])

    def test_autotrade_state_exposes_real_only_operator_mode_contract(self) -> None:
        fresh_scan = _WEB_SHELL_SERVICE_MODULE._now_iso()
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "mode": "real",
                "engine_state": "STOPPED",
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

        self.assertEqual(state["mode"], "real")
        self.assertEqual(state["available_modes"], ["real"])
        self.assertEqual(state["mode_options"], ["real"])
        self.assertFalse(state["paper_mode_available"])
        self.assertIsNone(state["paper_mode_reason"])
        self.assertNotIn("paper", state["controls"]["modes"])

    def test_autotrade_state_keeps_start_available_when_live_sync_can_be_refreshed(self) -> None:
        fresh_scan = _WEB_SHELL_SERVICE_MODULE._now_iso()
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "mode": "real",
                "engine_state": "STOPPED",
                "candidate_snapshot": {
                    "built_at": fresh_scan,
                    "scanned_at": fresh_scan,
                    "candidate_count": 1,
                    "candidates": [{"code": "042700"}],
                },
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

        self.assertFalse(state["readiness"]["live_ready"])
        self.assertEqual(
            state["readiness"]["live_blockers"],
            ["A successful live account sync is required before real trading."],
        )
        self.assertTrue(state["start_available"])
        self.assertEqual(state["start_reason"], "Start will refresh stale scan/live sync before trading.")
        self.assertTrue(state["controls"]["start"]["enabled"])

    def test_autotrade_state_exposes_deployment_defaults_and_runtime_warning(self) -> None:
        stale_scan = "2026-05-19T09:01:00+09:00"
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
            }
        )
        service.position_service = _DummyPositionService()
        service.order_store = _DummyOrderStore()
        service.execution_service = _DummyExecutionService()
        service._start_scan_refresh_lock = type("Lock", (), {"locked": lambda _self: False})()
        service._buy_window_status = lambda: (True, "")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": stale_scan,
            "scanned_at": stale_scan,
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

        self.assertEqual(state["capital_deployment_profile"], "seed_15m_fast")
        self.assertEqual(state["minimum_order_notional_krw"], 300_000.0)
        self.assertEqual(state["capital_deployment"]["rollback_profile"], "current_safe")
        self.assertEqual(
            state["regime_deployment_policy_preview"]["policy_id"],
            "deployment-gpt-daily-applied-parameters-v4",
        )
        self.assertFalse(state["regime_deployment_policy_preview"]["shadow_only"])
        self.assertFalse(state["regime_deployment_policy_preview"]["live_applied"])
        self.assertNotIn(
            "separate approval",
            state["regime_deployment_policy_preview"]["reason"],
        )
        self.assertEqual(
            state["regime_deployment_policy_preview"]["parameters"]["exposure_ceiling_ratio"],
            0.20,
        )
        self.assertEqual(
            state["premarket_parameter_policy"]["active_regime_parameters"][
                "target_exposure_krw"
            ],
            7_500_000.0,
        )
        self.assertEqual(
            state["strategy_capital_policy"]["strategy_planning_capital_krw"],
            50_000_000.0,
        )
        self.assertEqual(
            state["premarket_parameter_policy"]["regimes"]["good"][
                "exposure_floor_krw"
            ],
            40_000_000.0,
        )
        self.assertEqual(
            state["premarket_parameter_policy_status"],
            "fallback_preview",
        )
        self.assertEqual(
            state["operator_runtime_warning"]["codes"],
            ["engine_stopped", "scan_stale", "live_sync_stale"],
        )

    def test_autotrade_state_recomputes_pending_order_counts_from_order_store(self) -> None:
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

    def test_set_autotrade_mode_rejects_paper_mode_contract(self) -> None:
        service = object.__new__(WebShellService)

        with self.assertRaisesRegex(ValueError, "Paper autotrade mode is disabled"):
            WebShellService.set_autotrade_mode(service, mode="paper")

    def test_autotrade_summary_exposes_premarket_count_contract(self) -> None:
        service = object.__new__(WebShellService)
        service.get_autotrade_state = lambda: {
            "mode": "paper",
            "candidate_count": 100,
            "pending_orders_count": 2,
        }
        service.list_autotrade_candidates = lambda limit, allow_live_prices: [
            {"code": "111111", "runtime_execution_status": "now", "preflight_ready": True},
            {"code": "222222", "runtime_execution_status": "wait", "preflight_ready": False},
        ]
        service.list_positions = lambda refresh_live=False: [{"code": "111111"}, {"code": "333333"}]
        service.list_orders = lambda limit=10: [{"code": "111111"}, {"code": "222222"}, {"code": "333333"}]

        summary = WebShellService.get_autotrade_summary(service, limit=10)

        self.assertEqual(summary["total_candidates"], 100)
        self.assertEqual(summary["actionable_count"], 1)
        self.assertEqual(summary["position_count"], 2)
        self.assertEqual(summary["pending_orders_count"], 2)

    def test_autotrade_summary_exposes_preclose_ready_counts(self) -> None:
        service = object.__new__(WebShellService)
        service.get_autotrade_state = lambda: {
            "mode": "real",
            "candidate_count": 4,
            "pending_orders_count": 0,
        }
        service.list_autotrade_candidates = lambda limit, allow_live_prices: [
            {
                "code": "111111",
                "runtime_execution_status": "now",
                "preflight_ready": True,
                "trade_setup": "pullback",
                "preclose_entry_ready": True,
            },
            {
                "code": "222222",
                "runtime_execution_status": "wait",
                "preflight_ready": True,
                "trade_setup": "pullback",
                "preclose_entry_ready": True,
            },
            {
                "code": "333333",
                "runtime_execution_status": "now",
                "preflight_ready": True,
                "trade_setup": "breakout",
                "preclose_entry_ready": False,
            },
            {
                "code": "444444",
                "runtime_execution_status": "wait",
                "preflight_ready": False,
                "trade_setup": "pullback",
                "preclose_entry_ready": False,
            },
        ]
        service.list_positions = lambda refresh_live=False: []
        service.list_orders = lambda limit=10: []

        summary = WebShellService.get_autotrade_summary(service, limit=10)

        self.assertEqual(summary["preclose_ready_count"], 2)
        self.assertEqual(summary["preclose_ready_pullback_count"], 2)
        self.assertEqual(summary["preclose_ready_actionable_count"], 1)

    def test_list_candidates_ignores_preview_blocked_orders_for_buy_limit_preflight(self) -> None:
        fresh_scan = _WEB_SHELL_SERVICE_MODULE._now_iso()
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore({"mode": "real"})
        service.position_service = _DummyPositionService()
        service.order_store = _DummyOrderStore(
            recent_orders=[
                {
                    "ts": fresh_scan,
                    "code": "111111",
                    "action": "BUY",
                    "status": "PREVIEW_BLOCKED",
                    "metadata": {"accepted": False, "submitted": False},
                }
            ]
        )
        service.execution_service = _DummyExecutionService()
        service.risk_service = RiskService()
        service.client = _ConnectedClient()
        service._context_live_price_history = {}
        service._last_account_overview = None
        service._load_candidate_snapshot = lambda **kwargs: {
            "built_at": fresh_scan,
            "scanned_at": fresh_scan,
            "candidates": [
                {
                    "code": "111111",
                    "name": "Preview Blocked Retry",
                    "group_key": "semiconductor",
                    "trade_setup": "pullback",
                    "execution_status": "wait",
                    "entry_min": 99.0,
                    "entry_max": 101.0,
                    "current_price": 100.0,
                    "stop_loss": 95.0,
                    "target_1": 110.0,
                    "risk_reward_1": 1.8,
                    "suggested_position_pct": 10.0,
                    "total_score": 72.0,
                    "rs_score": 70.0,
                    "quality_score": 68.0,
                }
            ],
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
            "orderable_cash": 2_000_000.0,
            "total_eval_amount": 2_000_000.0,
        }
        service._available_cash_from_account = lambda _payload: 2_000_000.0
        service._account_equity = lambda _payload, cash_balance=0.0: max(2_000_000.0, float(cash_balance or 0.0))
        service._buy_window_status = lambda: (True, None)
        service._build_context_live_watch_set = lambda **kwargs: {
            "codes": ["111111"],
            "categories": {"111111": "candidate"},
        }
        service._collect_current_prices = lambda **kwargs: ({"111111": 100.0}, {"111111": "live"}, [])
        service._record_context_live_prices = lambda **kwargs: None
        service._context_feed_status = lambda **kwargs: {"status": "OFF", "reason": ""}
        service._build_live_group_context = lambda **kwargs: {}

        candidates = WebShellService.list_autotrade_candidates(service, limit=10, allow_live_prices=False)

        self.assertEqual(len(candidates), 1)
        self.assertNotIn("Daily new-buy limit reached.", candidates[0]["preflight_blockers"])
        self.assertNotIn("Per-symbol daily buy limit reached.", candidates[0]["preflight_blockers"])

    def test_autotrade_summary_exposes_candidate_blocker_summary(self) -> None:
        service = object.__new__(WebShellService)
        service.get_autotrade_state = lambda: {
            "mode": "real",
            "candidate_count": 3,
            "pending_orders_count": 0,
        }
        service.list_autotrade_candidates = lambda limit, allow_live_prices: [
            {
                "code": "111111",
                "runtime_execution_status": "now",
                "preflight_ready": False,
                "preflight_blockers": ["Live quote is required for real trading."],
            },
            {
                "code": "222222",
                "runtime_execution_status": "now",
                "preflight_ready": False,
                "preflight_blockers": ["Position already exists for this symbol."],
            },
            {
                "code": "333333",
                "runtime_execution_status": "wait",
                "preflight_ready": False,
                "block_reason": "No live price.",
                "preflight_blockers": ["Live quote is required for real trading."],
            },
        ]
        service.list_positions = lambda refresh_live=False: []
        service.list_orders = lambda limit=10: []

        summary = WebShellService.get_autotrade_summary(service, limit=10)

        self.assertEqual(summary["candidate_blocker_summary"]["total_blocked"], 3)
        self.assertEqual(summary["candidate_blocker_summary"]["preflight_blockers"]["Live quote is required for real trading."], 2)
        self.assertEqual(summary["candidate_blocker_summary"]["preflight_blockers"]["Position already exists for this symbol."], 1)
        self.assertEqual(summary["candidate_blocker_summary"]["block_reasons"]["No live price."], 1)

    def test_operator_runtime_warning_marks_stopped_engine_and_stale_scan(self) -> None:
        warning = _operator_runtime_warning(
            engine_state="STOPPED",
            mode="real",
            real_scan_fresh=False,
            live_sync_stale=True,
        )

        self.assertTrue(warning["active"])
        self.assertEqual(warning["codes"], ["engine_stopped", "scan_stale", "live_sync_stale"])
        self.assertIn("engine_stopped", warning["messages_by_code"])

    def test_candidate_blocker_summary_helper_counts_top_reasons(self) -> None:
        summary = _summarize_autotrade_candidate_blockers(
            [
                {"preflight_ready": False, "preflight_blockers": ["A", "B"]},
                {"preflight_ready": False, "preflight_blockers": ["A"], "block_reason": "C"},
                {"preflight_ready": True, "runtime_execution_status": "now"},
            ]
        )

        self.assertEqual(summary["total_blocked"], 2)
        self.assertEqual(summary["preflight_blockers"]["A"], 2)
        self.assertEqual(summary["preflight_blockers"]["B"], 1)
        self.assertEqual(summary["block_reasons"]["C"], 1)

    def test_runtime_now_candidate_with_preflight_blocker_is_not_marked_actionable(self) -> None:
        service = object.__new__(WebShellService)
        service.risk_service = _BlockingRiskService()
        service.order_store = _DummyOrderStore()
        service.position_service = _DummyPositionService()
        service.execution_service = _DummyExecutionService()

        decorated = WebShellService._decorate_candidate_for_runtime(
            service,
            {
                "code": "111111",
                "name": "Priority Watch",
                "group_key": "semiconductor",
                "trade_setup": "pullback",
                "execution_status": "wait",
                "entry_min": 99.0,
                "entry_max": 101.0,
                "stop_loss": 95.0,
                "target_1": 110.0,
                "target_2": 116.0,
                "risk_reward_1": 1.8,
                "suggested_position_pct": 10.0,
            },
            mode="paper",
            available_cash=2_000_000.0,
            account_equity=2_000_000.0,
            price_map={"111111": 100.0},
            source_by_code={"111111": "snapshot"},
            buy_window_open=True,
            buy_gate_reason=None,
            snapshot_built_at=_WEB_SHELL_SERVICE_MODULE._now_iso(),
            snapshot_scanned_at=_WEB_SHELL_SERVICE_MODULE._now_iso(),
            context_watch_set={"categories": {}},
            context_feed={"status": "OFF", "reason": ""},
            live_group_context={},
            context_brake_enabled=True,
        )

        self.assertEqual(decorated["runtime_execution_status"], "now")
        self.assertFalse(decorated["preflight_ready"])
        self.assertFalse(decorated.get("actionable", True))
        self.assertEqual(decorated["candidate_tier"], "priority")

    def test_list_candidates_rebuilds_live_watch_set_from_current_snapshot(self) -> None:
        service = object.__new__(WebShellService)
        service.state_store = _MemoryStateStore(
            {
                "mode": "real",
                "live_watch_set": {
                    "codes": ["111111"],
                    "count": 1,
                    "categories": {"111111": "candidate"},
                },
            }
        )
        service.client = _ConnectedClient()
        service.position_service = _DummyPositionService()
        service.order_store = _DummyOrderStore()
        service.execution_service = _DummyExecutionService()
        service.risk_service = RiskService()
        service._context_live_price_history = {}
        service._last_account_overview = None
        service._load_candidate_snapshot = lambda **kwargs: {
            "built_at": "2026-05-28T09:20:00+09:00",
            "scanned_at": "2026-05-28T09:19:30+09:00",
            "candidates": [
                {
                    "code": "222222",
                    "name": "Fresh Leader",
                    "group_key": "semiconductor",
                    "total_score": 91.0,
                    "rs_score": 89.0,
                    "quality_score": 84.0,
                    "trade_setup": "pullback",
                    "execution_status": "wait",
                    "entry_min": 99.0,
                    "entry_max": 101.0,
                    "current_price": 100.0,
                    "trade_plan": {
                        "trade_setup": "pullback",
                        "execution_status": "wait",
                        "entry_min": 99.0,
                        "entry_max": 101.0,
                    },
                }
            ],
        }
        service.get_account_auth_status = lambda: {"auth_status": "ready"}
        service._available_cash_from_account = lambda _payload: 1_000_000.0
        service._buy_window_status = lambda: (True, None)
        service._context_brake_enabled_from_state = lambda state: True

        captured: dict[str, list[str]] = {}

        def _collect_current_prices(*, mode, candidates, allow_live_prices=True, live_price_codes=None):
            captured["codes"] = list(live_price_codes or [])
            price_map: dict[str, float] = {}
            price_sources: dict[str, str] = {}
            tracked = set(live_price_codes or [])
            for item in candidates:
                code = str(item.get("code") or "").upper()
                price_map[code] = 100.0
                price_sources[code] = "live" if code in tracked else "snapshot"
            return price_map, price_sources, []

        service._collect_current_prices = _collect_current_prices

        rows = WebShellService.list_autotrade_candidates(service, limit=1, allow_live_prices=True)

        self.assertIn("222222", captured["codes"])
        self.assertNotIn("111111", captured["codes"])
        self.assertEqual(rows[0]["code"], "222222")
        self.assertEqual(rows[0]["price_source"], "live")


if __name__ == "__main__":
    unittest.main()
