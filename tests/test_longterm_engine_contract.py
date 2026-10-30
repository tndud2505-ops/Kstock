from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.longterm.engine_service_application import (
    LongTermEngineService,
    _retryable_pre_submission_route_block,
)


class LongTermEngineContractTests(unittest.TestCase):
    def _state_sell_fixture(self, decision="trim_hold", qty=11):
        candidate = {"code": "005930", "close": 75_000, "trade_decision": decision,
                     "return_5d_pct": -2.0, "return_1m_pct": -3.0, "return_3m_pct": 1.0,
                     "price_as_of_date": "2026-06-30", "feature_as_of_date": "2026-06-30"}
        board = {"generated_at": "2026-06-30T18:05:00+09:00", "source_session_date": "2026-06-30",
                 "freshness_status": "fresh", "candidates": [candidate],
                 "scenario_review": {"scenarios": [{"scenario_id": "quality_core_monthly", "allocations": []}]}}
        position = {"code": "005930", "qty": qty, "current_price": 75_000,
                    "holding_sessions": 25, "opened_at": "2026-05-01T09:01:00+09:00", "strategy_scope": "longterm"}
        return board, candidate, position

    def test_daily_trim_keeps_original_target_across_partial_cancel_restart_and_new_plan(self):
        board, candidate, position = self._state_sell_fixture()
        orders, submitted = [], []
        service = self._build_service(board=board, positions=[position], live_execution_enabled=True,
            submitter=lambda a: submitted.append(dict(a)) or {"ok": True, "status": "SUBMITTED", "qty": a["qty"]})
        service._orders_provider = lambda: orders
        service.start()
        plan = service.run_close_cycle()["rebalance_plan"]
        self.assertEqual((plan["actions"][0]["qty"], plan["actions"][0]["target_qty"]), (6, 5))
        service.run_next_session_orders()
        action_id = submitted[0]["action_id"]
        orders.append({"code": "005930", "action": "SELL", "status": "체결", "remaining_qty": 4,
                       "filled_qty": 2, "qty": 6, "metadata": {"idempotency_key": action_id}})
        position["qty"] = 9
        board.update(generated_at="2026-07-01T18:05:00+09:00", source_session_date="2026-07-01")
        candidate.update(price_as_of_date="2026-07-01", feature_as_of_date="2026-07-01")
        service._now_provider = lambda: datetime(2026, 7, 1, 18, 5, tzinfo=timezone(timedelta(hours=9)))
        second = service.run_close_cycle()
        self.assertFalse(second["rebalance_plan"]["rebalance_due"])
        self.assertEqual(second["last_rebalance_session_date"], "2026-06-30")
        self.assertEqual(second["rebalance_plan"]["actions"][0]["qty"], 4)
        # Reconstruct the service using the persisted state, as on a restart.
        restarted = self._build_service(board=board, positions=[position], live_execution_enabled=True,
            now=datetime(2026, 7, 2, 9, 1, tzinfo=timezone(timedelta(hours=9))),
            submitter=lambda a: submitted.append(dict(a)) or {"ok": True, "status": "SUBMITTED", "qty": a["qty"]})
        restarted._state_path = service._state_path
        restarted._orders_provider = lambda: orders
        self.assertEqual(restarted.run_next_session_orders()["submitted_count"], 0)
        orders[0].update(status="CANCELLED", remaining_qty=0)
        position["qty"] = 11  # Broker fill not yet reflected in local holdings.
        self.assertEqual(restarted.run_next_session_orders()["submitted_count"], 0)
        position["qty"] = 9
        self.assertEqual(restarted.run_next_session_orders()["submitted_count"], 1)
        self.assertEqual(submitted[-1]["qty"], 4)
        position["qty"] = 5
        candidate.update(price_as_of_date="2026-07-02", feature_as_of_date="2026-07-02")
        board.update(generated_at="2026-07-02T18:05:00+09:00", source_session_date="2026-07-02")
        restarted._now_provider = lambda: datetime(2026, 7, 2, 18, 5, tzinfo=timezone(timedelta(hours=9)))
        final = restarted.run_close_cycle()
        self.assertEqual(final["rebalance_plan"]["actions"][0]["qty"], 0)
        self.assertEqual(final["sell_episodes"]["005930"]["target_qty"], 5)
        self.assertEqual(final["last_rebalance_session_date"], "2026-06-30")

    def test_fresh_state_exit_runs_before_minimum_holding_but_not_from_price_alone(self):
        board, candidate, position = self._state_sell_fixture("exit", qty=9)
        position["holding_sessions"] = 1
        service = self._build_service(board=board, positions=[position], live_execution_enabled=True)
        service.start()
        plan = service.run_close_cycle()["rebalance_plan"]
        self.assertEqual(plan["actions"][0]["qty"], 9)
        self.assertTrue(plan["actions"][0]["sell_guard"]["minimum_holding_exempt"])
        self.assertEqual(service.run_next_session_orders()["submitted_count"], 1)
        for decision in ("watch_only", "small_new_buy", "buy_or_add"):
            candidate["trade_decision"] = decision
            candidate["above_ma120"] = False
            # Rising recovery inputs must not create an immediate MA-based exit.
            if decision != "watch_only":
                candidate.update(return_5d_pct=2.0, return_1m_pct=3.0)
            result = service.run_close_cycle()["rebalance_plan"]
            self.assertFalse(any(row["action"] == "SELL" for row in result["actions"]))

    def test_sell_confirmation_rejects_stale_incomplete_and_nonfinite_features(self):
        from domains.longterm.state_cycle_domain import price_sell_confirmation
        board, candidate, _position = self._state_sell_fixture("exit")
        for field, value in (("feature_as_of_date", "2026-06-29"), ("price_as_of_date", "2026-06-29"),
                             ("return_3m_pct", None), ("return_1m_pct", float("nan")),
                             ("return_5d_pct", float("inf")), ("return_5d_pct", False)):
            with self.subTest(field=field, value=value):
                result = price_sell_confirmation({**candidate, field: value, "price_exit_confirmed": True},
                                                 source_session_date=board["source_session_date"])
                self.assertFalse(result["price_exit_confirmed"])
        for returns, expected in (((0, 0, 0), False), ((-1, 0, 1), False), ((-1, -1, 0), True), ((-1, -1, -1), True)):
            row = dict(candidate, **dict(zip(("return_5d_pct", "return_1m_pct", "return_3m_pct"), returns)))
            self.assertEqual(price_sell_confirmation(row, source_session_date=board["source_session_date"])["price_exit_confirmed"], expected)

    def test_trim_episode_survives_missing_evidence_and_resets_only_after_confirmed_recovery(self):
        board, candidate, position = self._state_sell_fixture()
        service = self._build_service(board=board, positions=[position])
        service.start()
        service.run_close_cycle()
        position["qty"] = 5
        candidate["feature_as_of_date"] = "2026-06-29"
        service.run_close_cycle()
        self.assertEqual(service._load_state()["sell_episodes"]["005930"]["target_qty"], 5)
        candidate.update(feature_as_of_date="2026-06-30", trade_decision="buy_or_add", return_5d_pct=2, return_1m_pct=3)
        service.run_close_cycle()
        self.assertEqual(service._load_state()["sell_episodes"], {})

    def test_sell_plan_seal_covers_evidence_and_original_target(self):
        board, candidate, position = self._state_sell_fixture()
        service = self._build_service(board=board, positions=[position], live_execution_enabled=True)
        service.start()
        service.run_close_cycle()
        state = service._load_state()
        state["last_rebalance_plan"]["actions"][0]["target_qty"] = 0
        service._save_state(state)
        self.assertEqual(service.run_next_session_orders()["reason"], "longterm_plan_identity_mismatch")

    def test_old_submitted_order_is_reconciled_by_exact_lookup_outside_recent_window(self):
        board, candidate, position = self._state_sell_fixture("exit")
        service = self._build_service(board=board, positions=[position], live_execution_enabled=True)
        service.start()
        state = service._load_state()
        state["action_execution_ledger"] = {"old-buy": {"code": "005930", "action": "BUY", "status": "SUBMITTED",
                                                       "current_qty": 0, "qty": 11, "position_reconciled": True}}
        service._save_state(state)
        looked_up = []
        service._order_lookup_provider = lambda key: looked_up.append(key) or {
            "code": "005930", "action": "BUY", "status": "FILLED", "qty": 11, "filled_qty": 11, "remaining_qty": 0,
            "metadata": {"idempotency_key": key}}
        service.run_close_cycle()
        self.assertEqual(service.run_next_session_orders()["submitted_count"], 1)
        self.assertEqual(looked_up, ["old-buy"])
        self.assertTrue(service._load_state()["action_execution_ledger"]["old-buy"]["position_reconciled"])

    def test_failed_unsubmitted_orders_do_not_block_but_ambiguous_or_partial_orders_do(self):
        from domains.longterm.engine_service_application import _has_outstanding_order, _unresolved_symbol_order
        for status in ("PREVIEW_BLOCKED", "ERROR", "FAILED"):
            self.assertFalse(_has_outstanding_order({"status": status, "qty": 4, "submitted": False}))
        self.assertFalse(_has_outstanding_order({"status": "CANCELED", "remaining_qty": 4}))
        for status in ("체결", "FILLED"):
            self.assertTrue(_has_outstanding_order({"status": status, "remaining_qty": 2}))
        ledger = {"old": {"code": "005930", "action": "SELL", "status": "RECONCILIATION_REQUIRED"}}
        self.assertTrue(_unresolved_symbol_order("005930", ledger, [], {"qty": 11}))

    def test_buy_reconciliation_requires_baseline_cumulative_fill_and_reflected_holdings(self):
        from domains.longterm.engine_service_application import _unresolved_symbol_order
        cases = [
            (0, "FILLED", 10, None, True),
            (0, "FILLED", 10, 10, False),
            (5, "FILLED", 10, 10, True),  # Add requires baseline + fill.
            (5, "FILLED", 10, 15, False),
            (5, "CANCELLED", 4, 5, True),
            (5, "CANCELLED", 4, 9, False),
            (5, "CANCELLED", 0, 5, False),
            (5, "CANCELLED", None, 5, True),
            (None, "FILLED", 10, 10, True),
            (0, "FILLED", None, 10, True),
            (0, "PARTIAL", 4, 4, True),
        ]
        for baseline, status, filled, held, blocked in cases:
            with self.subTest(baseline=baseline, status=status, filled=filled, held=held):
                entry = {"code": "005930", "action": "BUY", "qty": 10, "status": status,
                         "result": {"submitted": True}}
                if baseline is not None:
                    entry["current_qty"] = baseline
                order = {"code": "005930", "action": "BUY", "status": status, "qty": 10,
                         "remaining_qty": 6 if status == "PARTIAL" else 0,
                         "metadata": {"idempotency_key": "buy"}}
                if filled is not None:
                    order["filled_qty"] = filled
                self.assertEqual(_unresolved_symbol_order("005930", {"buy": entry}, [order],
                                 None if held is None else {"qty": held}), blocked)
                self.assertEqual(entry.get("position_reconciled", False), not blocked)
        # Repeated cumulative terminal snapshots count once, not 2 + 4 shares.
        entry = {"code": "005930", "action": "BUY", "qty": 10, "current_qty": 5, "status": "CANCELLED"}
        snapshots = [{"code": "005930", "action": "BUY", "status": "CANCELLED", "qty": 10,
                      "filled_qty": qty, "order_no": "123", "metadata": {"idempotency_key": "buy"}}
                     for qty in (2, 4)]
        self.assertFalse(_unresolved_symbol_order("005930", {"buy": entry}, snapshots, {"qty": 9}))
        entry.pop("position_reconciled")
        self.assertTrue(_unresolved_symbol_order("005930", {"buy": entry}, [], {"qty": 9}))

    def test_buy_reconciliation_survives_subsequent_add_trim_close_and_new_episode(self):
        from domains.longterm.engine_service_application import _unresolved_symbol_order
        def row(side, baseline, qty, day, episode=None):
            return {"code": "005930", "action": side, "current_qty": baseline, "qty": qty,
                    "status": "FILLED", "position_opened_at": episode,
                    "updated_at": f"2026-06-{day:02d}T09:01:00+09:00",
                    "result": {"status": "FILLED", "qty": qty, "filled_qty": qty}}
        episode = "2026-06-01T09:01:00+09:00"
        for held, later in ((12, row("BUY", 10, 2, 2, episode)),
                            (6, row("SELL", 10, 4, 2, episode)),
                            (0, row("SELL", 10, 10, 2, episode))):
            ledger = {"buy": row("BUY", 0, 10, 1), "later": later}
            self.assertFalse(_unresolved_symbol_order("005930", ledger, [], {"qty": held, "opened_at": episode}))
            self.assertTrue(ledger["buy"]["position_reconciled"])
        ledger = {"buy": row("BUY", 0, 10, 1), "close": row("SELL", 10, 10, 2, episode),
                  "future": row("BUY", 0, 2, 3)}
        ledger["buy"]["position_reconciled"] = True  # Old release boolean is migrated, not trusted.
        self.assertFalse(_unresolved_symbol_order("005930", ledger, [],
                         {"qty": 2, "opened_at": "2026-06-03T09:01:00+09:00"}))
        self.assertEqual(ledger["buy"]["buy_position_reconciled_version"], 1)
        ledger = {"buy": row("BUY", 0, 10, 1), "trim": row("SELL", 10, 4, 2, episode),
                  "add": row("BUY", 6, 2, 3, episode)}
        self.assertFalse(_unresolved_symbol_order("005930", ledger, [], {"qty": 8, "opened_at": episode}))
        # A known old add belongs to a completed, replaced holding episode.
        ledger = {"old-add": row("BUY", 10, 5, 2, episode)}
        self.assertFalse(_unresolved_symbol_order("005930", ledger, [],
                         {"qty": 2, "opened_at": "2026-06-03T09:01:00+09:00"}))
        # A different but older timestamp is not proof of a replacement.
        ledger["old-add"].pop("position_reconciled")
        self.assertTrue(_unresolved_symbol_order("005930", ledger, [],
                        {"qty": 2, "opened_at": "2026-05-01T09:01:00+09:00"}))

    def test_terminal_buy_holding_lag_preserves_sell_without_false_reconciliation(self):
        from domains.longterm.engine_service_application import _unresolved_symbol_order
        entry = {"code": "005930", "action": "BUY", "status": "FILLED", "qty": 4,
                 "current_qty": 10, "result": {"status": "FILLED", "qty": 4, "filled_qty": 4}}
        self.assertFalse(_unresolved_symbol_order("005930", {"buy": entry}, [], {"qty": 10}, action="SELL"))
        self.assertNotIn("position_reconciled", entry)
        self.assertTrue(_unresolved_symbol_order("005930", {"buy": entry}, [], {"qty": 10}))

    def test_legacy_buy_boolean_is_revalidated_and_broker_fill_is_authoritative(self):
        from domains.longterm.engine_service_application import _unresolved_symbol_order
        entry = {"code": "005930", "action": "BUY", "status": "FILLED", "qty": 10,
                 "current_qty": 0, "position_reconciled": True}
        order = {"code": "005930", "action": "BUY", "status": "FILLED", "qty": 10,
                 "broker_confirmed_filled_qty": 10, "filled_qty": 0,
                 "metadata": {"idempotency_key": "buy"}}
        self.assertTrue(_unresolved_symbol_order("005930", {"buy": entry}, [order], None))
        self.assertNotIn("position_reconciled", entry)
        self.assertFalse(_unresolved_symbol_order("005930", {"buy": entry}, [order], {"qty": 10}))
        self.assertEqual(entry["buy_position_reconciled_version"], 1)
        # Once the new proof exists, a later completed holding does not freeze
        # on an old order disappearing from the recent window.
        self.assertFalse(_unresolved_symbol_order("005930", {"buy": entry}, [], None))

    def test_source_change_requires_new_plan_before_any_buy_or_sell(self) -> None:
        submitted = []
        service = self._build_service(live_execution_enabled=True, submitter=lambda action: submitted.append(action))
        state = service._load_state()
        ledger = {"prior-action": {"status": "FILLED"}}
        service._save_state({**state, "is_active": True, "engine_state": "RUNNING",
            "action_execution_ledger": ledger,
            "last_rebalance_plan": {"runtime_commit": "old-source", "source_session_date": "2026-06-30",
                "actions": [{"code": "005930", "action": "SELL", "qty": 2}]}})
        result = service.run_next_session_orders()
        self.assertFalse(result["ran"])
        self.assertEqual(result["reason"], "longterm_source_changed_since_plan")
        self.assertTrue(result["last_profile_guard"]["new_close_plan_required"])
        self.assertEqual(service._load_state()["action_execution_ledger"], ledger)
        self.assertEqual(submitted, [])

    def test_generated_timestamp_cannot_replace_actual_price_session(self) -> None:
        self.assertIsNone(LongTermEngineService._source_session_date({"generated_at": "2026-10-12T18:05:00+09:00"}))
        board = {"generated_at": "2026-10-12T18:05:00+09:00", "freshness_status": "fresh",
                 "candidates": [{"code": "005930", "close": 80_000, "price_as_of_date": "2026-10-08"}],
                 "scenario_review": {"scenarios": [{"scenario_id": "quality_core_monthly", "allocations": [{"code": "005930", "paper_weight_pct": 10}]}]}}
        service = self._build_service(board=board, now=datetime(2026, 10, 12, 18, 5, tzinfo=timezone(timedelta(hours=9))))
        board.pop("source_session_date")  # Exercise real legacy price-date recovery.
        service.start()
        result = service.run_close_cycle()
        self.assertFalse(result["ran"])
        self.assertEqual(result["reason"], "source_session_not_latest_completed")
        self.assertEqual(result["close_cycle_guard"]["source_session_date"], "2026-10-08")

    def test_mixed_price_sessions_keep_only_current_session_actions(self) -> None:
        board = {"generated_at": "2026-10-12T18:05:00+09:00", "source_session_date": "2026-10-12", "freshness_status": "fresh",
                 "candidates": [{"code": "005930", "close": 80_000, "price_as_of_date": "2026-10-12"},
                                {"code": "000660", "close": 80_000, "price_as_of_date": "2026-10-08"}],
                 "scenario_review": {"scenarios": [{"scenario_id": "quality_core_monthly", "allocations": [
                     {"code": "005930", "paper_weight_pct": 10}, {"code": "000660", "paper_weight_pct": 10}]}]}}
        service = self._build_service(board=board, now=datetime(2026, 10, 12, 18, 5, tzinfo=timezone(timedelta(hours=9))))
        service.start()
        result = service.run_close_cycle()
        self.assertTrue(result["ran"])
        actions = {action["code"]: action for action in result["rebalance_plan"]["actions"]}
        self.assertEqual(actions["005930"]["action"], "BUY")
        self.assertGreater(actions["005930"]["qty"], 0)
        self.assertEqual(actions["000660"]["qty"], 0)
        self.assertEqual(actions["000660"]["reason"], "source_session_price_evidence_missing")
        guarded = service._identify_plan({"actions": [
            {"code": "000660", "action": "HOLD", "qty": 0, "current_qty": 2},
            {"code": "999999", "action": "SELL", "qty": 2, "current_qty": 2},
        ]}, board=board)["actions"]
        self.assertEqual(guarded[0]["action"], "HOLD_NO_ADD")
        self.assertEqual(guarded[1]["action"], "HOLD_NO_ADD")
        self.assertEqual(guarded[1]["qty"], 0)

    def test_next_session_rejects_holiday_and_expired_plan(self) -> None:
        service = self._build_service(now=datetime(2026, 10, 9, 9, 1, tzinfo=timezone(timedelta(hours=9))))
        plan = {"source_session_date": "2026-10-08"}
        self.assertFalse(service._next_session_reached(plan))
        service._now_provider = lambda: datetime(2026, 10, 12, 9, 1, tzinfo=timezone(timedelta(hours=9)))
        self.assertTrue(service._next_session_reached(plan))
        service._now_provider = lambda: datetime(2026, 10, 13, 9, 1, tzinfo=timezone(timedelta(hours=9)))
        self.assertFalse(service._next_session_reached(plan))

    def test_only_exact_legacy_route_block_shape_is_retryable(self) -> None:
        incident = {
            "status": "PREVIEW_BLOCKED",
            "code": "411080",
            "action": "BUY",
            "qty": 46,
            "updated_at": "2026-09-16T09:01:39+09:00",
            "result": {
                "ok": False,
                "status": "PREVIEW_BLOCKED",
                "reason": "",
                "code": "411080",
                "qty": 46,
                "strategy_scope": "longterm",
                "submitted": False,
            },
        }
        self.assertTrue(_retryable_pre_submission_route_block(incident))
        self.assertFalse(
            _retryable_pre_submission_route_block(
                {**incident, "updated_at": "2026-09-17T09:01:39+09:00"}
            )
        )

    def _build_service(
        self,
        *,
        board: dict | None = None,
        positions: list[dict] | None = None,
        orders: list[dict] | None = None,
        total_equity_krw: float = 10_000_000.0,
        available_cash_krw: float = 4_000_000.0,
        submitter=None,
        live_execution_enabled: bool = False,
        now: datetime | None = None,
        current_prices: dict[str, float] | None = None,
        allocation_parameters: dict | None = None,
        longterm_profile_id: str | None = None,
        allocation_policy_provider=None,
    ) -> LongTermEngineService:
        payload = board or {
            "generated_at": "2026-06-30T18:10:00+09:00",
            "freshness_status": "fresh",
            "candidates": [],
            "scenario_review": {"scenarios": []},
        }
        # Synthetic fixtures explicitly declare their bar session. Production
        # must never infer it from a board's regeneration timestamp.
        payload.setdefault("source_session_date", str(payload.get("generated_at") or "")[:10])
        for candidate in payload.get("candidates") or []:
            candidate.setdefault("price_as_of_date", payload["source_session_date"])
            candidate.setdefault("feature_as_of_date", payload["source_session_date"])
            candidate.setdefault("trade_decision", "buy_or_add")
            candidate.setdefault("portfolio_score_action", "add")
        submitted: list[dict] = []
        order_submitter = submitter or (lambda action: submitted.append(dict(action)) or {
            "ok": True,
            "action": action.get("action"),
            "code": action.get("code"),
            "qty": action.get("qty"),
            "status": "FILLED",
            "strategy_scope": action.get("strategy_scope"),
        })
        temp_dir = TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        inferred_prices = {
            str(row.get("code") or "").strip().upper(): float(row.get("close") or 0.0)
            for row in list(payload.get("candidates") or [])
            if isinstance(row, dict) and str(row.get("code") or "").strip() and float(row.get("close") or 0.0) > 0.0
        }
        price_map = dict(inferred_prices if current_prices is None else current_prices)
        active_allocation = allocation_parameters or {
            "market_strength": 100.0,
            "target_exposure_ratio": 0.70,
            "shortterm_share_ratio": 0.60,
            "longterm_share_ratio": 0.40,
            "daily_hard_buy_ratio": 0.04,
            "rolling_5_buy_ratio": 0.10,
            "rolling_20_buy_ratio": 0.16,
        }
        active_allocation.setdefault("orders_ready", True)
        active_allocation.setdefault("display_reference_only", False)
        default_allocation_policy = {
            "active_allocation_parameters": active_allocation,
            "longterm_profile_id": longterm_profile_id,
            "orders_ready": True,
            "live_applied": True,
        }
        return LongTermEngineService(
            board_loader=lambda force_refresh=False: payload,
            positions_provider=lambda: list(positions or []),
            orders_provider=lambda: list(orders or []),
            account_context_provider=lambda: {
                "total_equity_krw": total_equity_krw,
                "available_cash_krw": available_cash_krw,
            },
            order_submitter=order_submitter,
            state_path=Path(temp_dir.name) / "longterm_engine_state.json",
            runup_provider=lambda code, session: {
                "policy_version": "longterm-runup-63-30-21-20-loss-exit-15-v1",
                "state": "pass", "buy_allowed": True, "source_session_date": session,
                "return_21d_pct": 0.0, "return_63d_pct": 0.0,
                "reason": "synthetic_completed_daily_fixture"},
            live_execution_enabled=live_execution_enabled,
            runtime_commit_hash="test-runtime-commit",
            now_provider=lambda: now or datetime(2026, 7, 1, 9, 1, tzinfo=timezone(timedelta(hours=9))),
            current_price_provider=lambda codes: {
                code: price_map[code]
                for code in codes
                if code in price_map
            },
            allocation_policy_provider=(
                allocation_policy_provider
                or (lambda: default_allocation_policy)
            ),
        )

    def test_default_state_is_stopped_and_board_refresh_does_not_start_engine(self) -> None:
        service = self._build_service()

        state = service.get_state()

        self.assertEqual(state["engine_state"], "STOPPED")
        self.assertFalse(state["is_active"])
        self.assertEqual(state["strategy_scope"], "longterm")
        self.assertTrue(state["paper_only"])
        self.assertFalse(state["order_enabled"])
        self.assertFalse(state["live_trading_approved"])

    def test_close_cycle_builds_next_session_rebalance_plan_from_core_allocations(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [
                {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "sector": "semiconductor",
                    "review_bucket": "core_review",
                    "longterm_score": 82.0,
                    "data_quality": "daily_cache",
                    "risk_flags": [],
                    "close": 80_000,
                }
            ],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "label": "quality_core_monthly",
                        "rebalance_interval": "monthly_review_only",
                        "max_positions": 10,
                        "max_single_weight_pct": 10.0,
                        "max_sector_weight_pct": 30.0,
                        "allocations": [
                            {
                                "code": "005930",
                                "name": "Samsung Electronics",
                                "sector": "semiconductor",
                                "review_bucket": "core_review",
                                "paper_weight_pct": 10.0,
                                "risk_flags": [],
                                "data_quality": "daily_cache",
                            }
                        ],
                    }
                ]
            },
        }
        service = self._build_service(board=board, positions=[])
        service.start()

        result = service.run_close_cycle()

        self.assertEqual(result["engine_state"], "READY_FOR_NEXT_SESSION")
        self.assertEqual(result["rebalance_plan"]["actions"][0]["action"], "BUY")
        self.assertEqual(result["rebalance_plan"]["actions"][0]["strategy_scope"], "longterm")
        self.assertTrue(result["rebalance_plan"]["plan_id"])
        self.assertEqual(result["rebalance_plan"]["runtime_commit"], "test-runtime-commit")
        self.assertEqual(result["rebalance_plan"]["source_session_date"], "2026-06-30")

    def test_close_cycle_does_not_seal_same_session_board_before_market_close(self) -> None:
        board = {
            "generated_at": "2026-09-15T10:40:00+09:00",
            "freshness_status": "fresh",
            "candidates": [],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "label": "quality_core_monthly",
                        "allocations": [],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            now=datetime(
                2026,
                9,
                15,
                10,
                48,
                tzinfo=timezone(timedelta(hours=9)),
            ),
        )
        service.start()

        result = service.run_close_cycle()

        self.assertFalse(result["ran"])
        self.assertEqual(result["reason"], "source_session_not_complete")
        self.assertEqual(result["engine_state"], "SCHEDULED")
        self.assertIsNone(result["last_rebalance_plan"])
        self.assertFalse(result["close_cycle_guard"]["plan_created"])
        self.assertFalse(result["close_cycle_guard"]["orders_submitted"])

    def test_close_cycle_skips_buy_when_symbol_is_owned_by_other_strategy_scope(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [
                {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "sector": "semiconductor",
                    "review_bucket": "core_review",
                    "longterm_score": 82.0,
                    "data_quality": "daily_cache",
                    "risk_flags": [],
                    "close": 80_000,
                }
            ],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "label": "quality_core_monthly",
                        "rebalance_interval": "monthly_review_only",
                        "max_positions": 10,
                        "max_single_weight_pct": 10.0,
                        "max_sector_weight_pct": 30.0,
                        "allocations": [
                            {
                                "code": "005930",
                                "name": "Samsung Electronics",
                                "sector": "semiconductor",
                                "review_bucket": "core_review",
                                "paper_weight_pct": 10.0,
                                "risk_flags": [],
                                "data_quality": "daily_cache",
                            }
                        ],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            positions=[{"code": "005930", "qty": 3, "avg_price": 79000, "strategy_scope": "shortterm"}],
        )
        service.start()

        result = service.run_close_cycle()

        action = result["rebalance_plan"]["actions"][0]
        self.assertEqual(result["rebalance_plan"]["actionable_count"], 0)
        self.assertEqual(action["action"], "SKIP")
        self.assertEqual(action["reason"], "symbol_owned_by_other_strategy_scope")
        self.assertEqual(action["conflicting_strategy_scope"], "shortterm")

    def test_next_session_orders_only_submit_longterm_owned_delta(self) -> None:
        submitted: list[dict] = []
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [
                {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "sector": "semiconductor",
                    "review_bucket": "core_review",
                    "longterm_score": 82.0,
                    "data_quality": "daily_cache",
                    "risk_flags": [],
                    "close": 80_000,
                }
            ],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "label": "quality_core_monthly",
                        "rebalance_interval": "monthly_review_only",
                        "max_positions": 10,
                        "max_single_weight_pct": 10.0,
                        "max_sector_weight_pct": 30.0,
                        "allocations": [
                            {
                                "code": "005930",
                                "name": "Samsung Electronics",
                                "sector": "semiconductor",
                                "review_bucket": "core_review",
                                "paper_weight_pct": 10.0,
                                "risk_flags": [],
                                "data_quality": "daily_cache",
                            }
                        ],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            positions=[
                {"code": "000660", "qty": 15, "avg_price": 120000, "strategy_scope": "shortterm"},
                {"code": "005930", "qty": 2, "avg_price": 79000, "strategy_scope": "longterm"},
            ],
            total_equity_krw=12_000_000.0,
            available_cash_krw=6_000_000.0,
            live_execution_enabled=True,
            submitter=lambda action: submitted.append(dict(action)) or {
                "ok": True,
                "status": "FILLED",
                "code": action["code"],
                "qty": action["qty"],
                "action": action["action"],
                "strategy_scope": action["strategy_scope"],
            },
        )
        service.start()
        service.run_close_cycle()

        result = service.run_next_session_orders()

        self.assertEqual(result["submitted_count"], 1)
        self.assertEqual(submitted[0]["strategy_scope"], "longterm")
        self.assertEqual(submitted[0]["code"], "005930")

    def test_next_session_orders_skip_buy_when_symbol_becomes_owned_by_other_strategy_scope(self) -> None:
        submitted: list[dict] = []
        positions: list[dict] = []
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [
                {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "sector": "semiconductor",
                    "review_bucket": "core_review",
                    "longterm_score": 82.0,
                    "data_quality": "daily_cache",
                    "risk_flags": [],
                    "close": 80_000,
                }
            ],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "label": "quality_core_monthly",
                        "rebalance_interval": "monthly_review_only",
                        "max_positions": 10,
                        "max_single_weight_pct": 10.0,
                        "max_sector_weight_pct": 30.0,
                        "allocations": [
                            {
                                "code": "005930",
                                "name": "Samsung Electronics",
                                "sector": "semiconductor",
                                "review_bucket": "core_review",
                                "paper_weight_pct": 10.0,
                                "risk_flags": [],
                                "data_quality": "daily_cache",
                            }
                        ],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            positions=positions,
            total_equity_krw=12_000_000.0,
            available_cash_krw=6_000_000.0,
            live_execution_enabled=True,
            submitter=lambda action: submitted.append(dict(action)) or {
                "ok": True,
                "status": "FILLED",
                "code": action["code"],
                "qty": action["qty"],
                "action": action["action"],
                "strategy_scope": action["strategy_scope"],
            },
        )
        service.start()
        service.run_close_cycle()
        positions.append({"code": "005930", "qty": 2, "avg_price": 79000, "strategy_scope": "shortterm"})

        result = service.run_next_session_orders()

        self.assertEqual(submitted, [])
        self.assertEqual(result["submitted_count"], 0)
        self.assertEqual(result["skipped_count"], 1)
        self.assertEqual(result["skipped"][0]["reason"], "symbol_owned_by_other_strategy_scope")
        self.assertEqual(result["skipped"][0]["conflicting_strategy_scope"], "shortterm")

    def test_next_session_buys_use_account_proportional_longterm_lane_cap(self) -> None:
        submitted: list[dict] = []
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [
                {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "sector": "semiconductor",
                    "review_bucket": "core_review",
                    "longterm_score": 82.0,
                    "data_quality": "daily_cache",
                    "risk_flags": [],
                    "close": 80_000,
                },
                {
                    "code": "000660",
                    "name": "SK hynix",
                    "sector": "semiconductor",
                    "review_bucket": "core_review",
                    "longterm_score": 80.0,
                    "data_quality": "daily_cache",
                    "risk_flags": [],
                    "close": 60_000,
                },
            ],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "label": "quality_core_monthly",
                        "rebalance_interval": "monthly_review_only",
                        "max_positions": 10,
                        "max_single_weight_pct": 10.0,
                        "max_sector_weight_pct": 30.0,
                        "allocations": [
                            {
                                "code": "005930",
                                "name": "Samsung Electronics",
                                "sector": "semiconductor",
                                "review_bucket": "core_review",
                                "paper_weight_pct": 10.0,
                                "risk_flags": [],
                                "data_quality": "daily_cache",
                            },
                            {
                                "code": "000660",
                                "name": "SK hynix",
                                "sector": "semiconductor",
                                "review_bucket": "core_review",
                                "paper_weight_pct": 10.0,
                                "risk_flags": [],
                                "data_quality": "daily_cache",
                            },
                        ],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            total_equity_krw=10_000_000.0,
            available_cash_krw=4_000_000.0,
            current_prices={"005930": 80_000.0, "000660": 60_000.0},
            live_execution_enabled=True,
            submitter=lambda action: submitted.append(dict(action)) or {
                "ok": True,
                "status": "FILLED",
                "code": action["code"],
                "qty": action["qty"],
                "action": action["action"],
                "strategy_scope": action["strategy_scope"],
            },
        )
        service.start()
        service.run_close_cycle()

        result = service.run_next_session_orders()

        submitted_notional = sum(
            int(row["qty"]) * float(board["candidates"][0 if row["code"] == "005930" else 1]["close"])
            for row in submitted
        )
        self.assertLessEqual(submitted_notional, 160_000.0)
        self.assertEqual(result["daily_buy_budget"]["cap_krw"], 160_000.0)
        self.assertEqual(result["daily_buy_budget"]["committed_after_krw"], submitted_notional)

    def test_next_session_reloads_current_day_allocation_before_buy(self) -> None:
        submitted: list[dict] = []
        allocation = {
            "market_strength": 100.0,
            "target_exposure_ratio": 0.70,
            "shortterm_share_ratio": 0.60,
            "longterm_share_ratio": 0.40,
            "daily_hard_buy_ratio": 0.04,
            "rolling_5_buy_ratio": 0.10,
            "rolling_20_buy_ratio": 0.16,
        }
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 30_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "max_single_weight_pct": 10.0,
                        "allocations": [
                            {"code": "005930", "paper_weight_pct": 10.0}
                        ],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            allocation_parameters=allocation,
            current_prices={"005930": 30_000},
            live_execution_enabled=True,
            submitter=lambda action: submitted.append(dict(action)) or {
                "ok": True,
                "status": "FILLED",
                "code": action["code"],
                "qty": action["qty"],
            },
        )
        service.start()
        service.run_close_cycle()

        allocation.update(
            {
                "market_strength": 25.0,
                "target_exposure_ratio": 0.15,
                "shortterm_share_ratio": 0.35,
                "longterm_share_ratio": 0.65,
                "daily_hard_buy_ratio": 0.01,
                "rolling_5_buy_ratio": 0.02,
                "rolling_20_buy_ratio": 0.04,
            }
        )
        result = service.run_next_session_orders()

        self.assertEqual(result["submitted_count"], 1)
        self.assertEqual(submitted[0]["qty"], 2)
        self.assertEqual(result["daily_buy_budget"]["cap_krw"], 65_000.0)
        self.assertEqual(
            result["daily_buy_budget"]["allocation_profile"][
                "market_strength"
            ],
            25.0,
        )
        self.assertEqual(
            result["daily_buy_budget"]["planned_allocation_profile"][
                "market_strength"
            ],
            100.0,
        )

    def test_next_session_blocks_plan_from_superseded_longterm_profile(self) -> None:
        submitted: list[dict] = []
        allocation_policy = {
            "active_allocation_parameters": {
                "market_strength": 100.0,
                "target_exposure_ratio": 0.70,
                "shortterm_share_ratio": 0.60,
                "longterm_share_ratio": 0.40,
                "daily_hard_buy_ratio": 0.04,
                "rolling_5_buy_ratio": 0.10,
                "rolling_20_buy_ratio": 0.16,
                "orders_ready": True,
                "display_reference_only": False,
            },
            "longterm_profile_id": "longterm-profile-old",
            "orders_ready": True,
            "live_applied": True,
        }
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "runtime_parameter_profile": {
                "profile_id": "longterm-profile-old",
            },
            "candidates": [{"code": "005930", "close": 30_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "max_single_weight_pct": 10.0,
                        "allocations": [
                            {"code": "005930", "paper_weight_pct": 10.0}
                        ],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            allocation_policy_provider=lambda: allocation_policy,
            current_prices={"005930": 30_000},
            live_execution_enabled=True,
            submitter=lambda action: submitted.append(dict(action)) or {
                "ok": True,
                "status": "FILLED",
            },
        )
        service.start()
        close_result = service.run_close_cycle()
        allocation_policy["longterm_profile_id"] = "longterm-profile-new"

        result = service.run_next_session_orders()

        self.assertTrue(close_result["ran"])
        self.assertFalse(result["ran"])
        self.assertEqual(
            result["reason"],
            "longterm_profile_changed_since_plan",
        )
        self.assertEqual(
            result["profile_guard"]["planned_longterm_profile_id"],
            "longterm-profile-old",
        )
        self.assertEqual(
            result["profile_guard"]["current_longterm_profile_id"],
            "longterm-profile-new",
        )
        self.assertEqual(submitted, [])

    def test_profile_mismatch_forces_fresh_close_plan_before_normal_cadence(self) -> None:
        allocation_policy = {
            "active_allocation_parameters": {
                "market_strength": 100.0,
                "target_exposure_ratio": 0.70,
                "shortterm_share_ratio": 0.60,
                "longterm_share_ratio": 0.40,
                "daily_hard_buy_ratio": 0.04,
                "rolling_5_buy_ratio": 0.10,
                "rolling_20_buy_ratio": 0.16,
                "orders_ready": True,
                "display_reference_only": False,
            },
            "longterm_profile_id": "longterm-profile-old",
            "orders_ready": True,
            "live_applied": True,
        }
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "runtime_parameter_profile": {
                "profile_id": "longterm-profile-old",
            },
            "portfolio_parameters": {
                "rebalance_sessions": 20,
                "minimum_holding_sessions": 20,
            },
            "candidates": [{"code": "005930", "close": 30_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "max_single_weight_pct": 10.0,
                        "allocations": [
                            {"code": "005930", "paper_weight_pct": 10.0}
                        ],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            allocation_policy_provider=lambda: allocation_policy,
            current_prices={"005930": 30_000},
            live_execution_enabled=True,
            now=datetime(
                2026,
                6,
                30,
                18,
                30,
                tzinfo=timezone(timedelta(hours=9)),
            ),
        )
        service.start()
        first = service.run_close_cycle()
        service._now_provider = lambda: datetime(2026, 7, 1, 9, 1, tzinfo=timezone(timedelta(hours=9)))
        allocation_policy["longterm_profile_id"] = "longterm-profile-new"
        mismatch = service.run_next_session_orders()

        self.assertTrue(first["ran"])
        self.assertEqual(
            mismatch["reason"],
            "longterm_profile_changed_since_plan",
        )
        self.assertTrue(
            mismatch["last_profile_guard"]["new_close_plan_required"]
        )

        stale_board = service.run_close_cycle()
        self.assertFalse(stale_board["ran"])
        self.assertEqual(
            stale_board["reason"],
            "longterm_board_profile_not_current",
        )

        board["generated_at"] = "2026-07-01T18:20:00+09:00"
        board["source_session_date"] = "2026-07-01"
        board["candidates"][0]["price_as_of_date"] = "2026-07-01"
        service._now_provider = lambda: datetime(2026, 7, 1, 18, 30, tzinfo=timezone(timedelta(hours=9)))
        board["runtime_parameter_profile"] = {
            "profile_id": "longterm-profile-new",
        }
        replanned = service.run_close_cycle()

        self.assertTrue(replanned["ran"])
        self.assertTrue(
            replanned["rebalance_cadence"]["profile_change_replan_required"]
        )
        self.assertEqual(
            replanned["rebalance_cadence"]["cadence_basis"],
            "runtime_profile_change_requires_new_close_plan",
        )
        self.assertEqual(
            replanned["rebalance_plan"]["runtime_parameter_profile"]["profile_id"],
            "longterm-profile-new",
        )
        self.assertFalse(
            replanned["last_profile_guard"]["new_close_plan_required"]
        )

    def test_combined_target_exposure_blocks_only_new_longterm_buy(self) -> None:
        submitted: list[dict] = []
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 30_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "max_single_weight_pct": 10.0,
                        "allocations": [
                            {"code": "005930", "paper_weight_pct": 10.0}
                        ],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            positions=[
                {
                    "code": "111111",
                    "qty": 15,
                    "current_price": 100_000,
                    "strategy_scope": "shortterm",
                }
            ],
            allocation_parameters={
                "market_strength": 25.0,
                "target_exposure_ratio": 0.15,
                "shortterm_share_ratio": 0.35,
                "longterm_share_ratio": 0.65,
                "daily_hard_buy_ratio": 0.01,
                "rolling_5_buy_ratio": 0.02,
                "rolling_20_buy_ratio": 0.04,
            },
            current_prices={"005930": 30_000},
            live_execution_enabled=True,
            submitter=lambda action: submitted.append(dict(action)) or {
                "ok": True,
                "status": "FILLED",
            },
        )
        service.start()
        service.run_close_cycle()

        result = service.run_next_session_orders()

        self.assertEqual(result["submitted_count"], 0)
        self.assertEqual(
            result["skipped"][0]["reason"],
            "longterm_or_combined_target_exposure_reached",
        )
        self.assertEqual(submitted, [])
        self.assertFalse(
            result["daily_buy_budget"]["limits"][
                "target_excess_forced_sell"
            ]
        )

    def test_longterm_budget_uses_minimum_shared_and_lane_rolling_remaining(self) -> None:
        submitted: list[dict] = []
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 30_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "max_single_weight_pct": 10.0,
                        "allocations": [
                            {
                                "code": "005930",
                                "paper_weight_pct": 10.0,
                            }
                        ],
                    }
                ]
            },
        }
        orders = [
            {
                "ts": "2026-07-01T09:00:00+09:00",
                "code": "111111",
                "action": "BUY",
                "qty": 1,
                "filled_qty": 1,
                "fill_price": 80_000,
                "status": "FILLED",
                "strategy_scope": "shortterm",
            },
            {
                "ts": "2026-07-01T09:00:00+09:00",
                "code": "222222",
                "action": "BUY",
                "qty": 1,
                "filled_qty": 1,
                "fill_price": 60_000,
                "status": "FILLED",
                "strategy_scope": "longterm",
            },
        ]
        service = self._build_service(
            board=board,
            orders=orders,
            current_prices={"005930": 30_000},
            live_execution_enabled=True,
            allocation_parameters={
                "target_exposure_ratio": 0.70,
                "longterm_share_ratio": 0.50,
                "daily_hard_buy_ratio": 0.10,
                "rolling_5_buy_ratio": 0.02,
                "rolling_20_buy_ratio": 0.05,
            },
            submitter=lambda action: submitted.append(dict(action)) or {
                "ok": True,
                "status": "FILLED",
                "code": action["code"],
                "qty": action["qty"],
            },
        )
        service.start()
        service.run_close_cycle()

        result = service.run_next_session_orders()

        limits = result["daily_buy_budget"]["limits"]
        assert limits["periods"]["rolling_5_session"][
            "total_remaining_krw"
        ] == 60_000.0
        assert limits["periods"]["rolling_5_session"][
            "lane_remaining_krw"
        ] == 40_000.0
        assert limits["effective_remaining_krw"] == 40_000.0
        assert submitted[0]["qty"] == 1

    def test_rebalance_sessions_defer_plan_replacement_until_cadence(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "portfolio_parameters": {
                "rebalance_sessions": 2,
                "minimum_holding_sessions": 20,
            },
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "rebalance_sessions": 2,
                        "allocations": [
                            {"code": "005930", "paper_weight_pct": 10.0}
                        ],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            now=datetime(
                2026,
                6,
                30,
                18,
                10,
                tzinfo=timezone(timedelta(hours=9)),
            ),
        )
        service.start()
        first = service.run_close_cycle()
        first_plan_id = first["rebalance_plan"]["plan_id"]

        board["generated_at"] = "2026-07-01T18:20:00+09:00"
        board["source_session_date"] = "2026-07-01"
        board["candidates"][0]["price_as_of_date"] = "2026-07-01"
        service._now_provider = lambda: datetime(2026, 7, 1, 18, 30, tzinfo=timezone(timedelta(hours=9)))
        deferred = service.run_close_cycle()

        self.assertTrue(deferred["ran"])
        self.assertFalse(deferred["rebalance_plan"]["rebalance_due"])
        self.assertEqual(deferred["last_rebalance_session_date"], "2026-06-30")
        self.assertEqual(
            deferred["rebalance_cadence"]["sessions_since_rebalance"],
            1,
        )
        self.assertFalse(deferred["rebalance_cadence"]["rebalance_due"])
        self.assertTrue(
            deferred["rebalance_cadence"]["cadence_evidence_ready"]
        )
        self.assertNotEqual(
            deferred["last_rebalance_plan"]["plan_id"],
            first_plan_id,
        )

        board["generated_at"] = "2026-07-02T18:20:00+09:00"
        board["source_session_date"] = "2026-07-02"
        board["candidates"][0]["price_as_of_date"] = "2026-07-02"
        service._now_provider = lambda: datetime(2026, 7, 2, 18, 30, tzinfo=timezone(timedelta(hours=9)))
        due = service.run_close_cycle()

        self.assertTrue(due["ran"])
        self.assertTrue(due["rebalance_cadence"]["rebalance_due"])
        self.assertEqual(
            due["rebalance_cadence"]["sessions_since_rebalance"],
            2,
        )
        self.assertNotEqual(due["rebalance_plan"]["plan_id"], first_plan_id)
        self.assertEqual(due["last_rebalance_session_date"], "2026-07-02")

    def test_sell_execution_rechecks_longterm_ownership_and_holding_period(self) -> None:
        position = {
            "code": "005930",
            "qty": 10,
            "sellable_qty": 10,
            "avg_price": 80_000,
            "current_price": 75_000,
            "holding_sessions": 25,
            "strategy_scope": "longterm",
        }
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "portfolio_parameters": {
                "rebalance_sessions": 20,
                "minimum_holding_sessions": 20,
            },
            "candidates": [
                {
                    "code": "005930",
                    "close": 75_000,
                    "trade_decision": "trim_hold",
                    "price_trim_confirmed": True,
                    "return_5d_pct": -2.0, "return_1m_pct": -3.0, "return_3m_pct": 1.0,
                    "price_as_of_date": "2026-06-30", "feature_as_of_date": "2026-06-30",
                }
            ],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "minimum_holding_sessions": 20,
                        "allocations": [],
                    }
                ]
            },
        }
        submitted: list[dict] = []
        service = self._build_service(
            board=board,
            positions=[position],
            live_execution_enabled=True,
            current_prices={"005930": 74_000},
            submitter=lambda action: submitted.append(dict(action)) or {
                "ok": True,
                "status": "FILLED",
                "code": action["code"],
                "qty": action["qty"],
            },
        )
        service.start()
        close_result = service.run_close_cycle()
        self.assertEqual(
            close_result["rebalance_plan"]["actions"][0]["action"],
            "SELL",
        )

        position["holding_sessions"] = 5
        too_new = service.run_next_session_orders()
        self.assertEqual(too_new["submitted_count"], 0)
        self.assertEqual(
            too_new["skipped"][0]["reason"],
            "sell_minimum_holding_period_not_met",
        )
        self.assertEqual(submitted, [])

        position["holding_sessions"] = 25
        position["strategy_scope"] = "shortterm"
        wrong_owner = service.run_next_session_orders()
        self.assertEqual(wrong_owner["submitted_count"], 0)
        self.assertEqual(
            wrong_owner["skipped"][0]["reason"],
            "sell_position_not_longterm_owned",
        )
        self.assertEqual(submitted, [])

    def test_missing_stale_or_blocked_allocation_policy_blocks_only_buy(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [
                            {
                                "code": "005930",
                                "paper_weight_pct": 10.0,
                            }
                        ],
                    }
                ]
            },
        }
        ready_active = {
            "market_strength": 70.0,
            "target_exposure_ratio": 0.60,
            "longterm_share_ratio": 0.40,
            "daily_hard_buy_ratio": 0.04,
            "rolling_5_buy_ratio": 0.10,
            "rolling_20_buy_ratio": 0.16,
            "orders_ready": True,
            "display_reference_only": False,
        }
        ready_policy = {
            "active_allocation_parameters": ready_active,
            "orders_ready": True,
            "live_applied": True,
        }
        invalid_policies = {
            "missing": None,
            "stale": {
                "active_allocation_parameters": ready_active,
                "orders_ready": False,
                "live_applied": False,
                "source": "stale_premarket_policy",
            },
            "readiness_blocked": {
                "active_allocation_parameters": {
                    **ready_active,
                    "orders_ready": False,
                },
                "orders_ready": False,
                "live_applied": True,
                "source": "blocked_premarket_policy",
            },
        }

        for label, invalid_policy in invalid_policies.items():
            with self.subTest(label=label):
                submitted: list[dict] = []
                policy_holder = {"value": ready_policy}
                service = self._build_service(
                    board=board,
                    live_execution_enabled=True,
                    current_prices={"005930": 80_000},
                    allocation_policy_provider=(
                        lambda holder=policy_holder: holder["value"]
                    ),
                    submitter=lambda action: submitted.append(
                        dict(action)
                    )
                    or {
                        "ok": True,
                        "status": "FILLED",
                        "code": action["code"],
                        "qty": action["qty"],
                    },
                )
                service.start()
                close_result = service.run_close_cycle()
                self.assertEqual(
                    close_result["rebalance_plan"]["actions"][0][
                        "action"
                    ],
                    "BUY",
                )

                policy_holder["value"] = invalid_policy
                result = service.run_next_session_orders()

                self.assertEqual(result["submitted_count"], 0)
                self.assertEqual(submitted, [])
                self.assertEqual(
                    result["skipped"][0]["reason"],
                    "premarket_allocation_policy_not_ready",
                )
                allocation = result["daily_buy_budget"][
                    "allocation_profile"
                ]
                self.assertFalse(allocation["orders_ready"])
                self.assertEqual(allocation["longterm_target_krw"], 0.0)
                self.assertEqual(allocation["shared_daily_cap_krw"], 0.0)
                self.assertEqual(
                    allocation["shared_rolling_5_cap_krw"],
                    0.0,
                )
                self.assertEqual(
                    allocation["shared_rolling_20_cap_krw"],
                    0.0,
                )

    def test_current_ready_allocation_policy_allows_longterm_buy(self) -> None:
        submitted: list[dict] = []
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [
                            {
                                "code": "005930",
                                "paper_weight_pct": 10.0,
                            }
                        ],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            live_execution_enabled=True,
            current_prices={"005930": 80_000},
            submitter=lambda action: submitted.append(dict(action))
            or {
                "ok": True,
                "status": "FILLED",
                "code": action["code"],
                "qty": action["qty"],
            },
        )
        service.start()
        service.run_close_cycle()

        result = service.run_next_session_orders()

        self.assertEqual(result["submitted_count"], 1)
        self.assertEqual(len(submitted), 1)
        self.assertTrue(
            result["daily_buy_budget"]["allocation_profile"][
                "orders_ready"
            ]
        )

    def test_next_session_recovers_buy_quantity_when_close_allocation_was_not_ready(self) -> None:
        submitted: list[dict] = []
        ready_active = {
            "market_strength": 70.0,
            "target_exposure_ratio": 0.60,
            "longterm_share_ratio": 0.40,
            "daily_hard_buy_ratio": 0.04,
            "rolling_5_buy_ratio": 0.10,
            "rolling_20_buy_ratio": 0.16,
            "orders_ready": True,
            "display_reference_only": False,
        }
        ready_policy = {
            "active_allocation_parameters": ready_active,
            "orders_ready": True,
            "live_applied": True,
            "policy_id": "ready-next-session-policy",
        }
        policy_holder: dict[str, dict | None] = {"value": None}
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [
                {
                    "code": "005930",
                    "close": 80_000,
                    "trade_decision": "buy_or_hold",
                }
            ],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [
                            {
                                "code": "005930",
                                "paper_weight_pct": 10.0,
                                "trade_decision": "buy_or_hold",
                            }
                        ],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            total_equity_krw=10_000_000.0,
            available_cash_krw=4_000_000.0,
            live_execution_enabled=True,
            current_prices={"005930": 80_000},
            allocation_policy_provider=lambda: policy_holder["value"],
            submitter=lambda action: submitted.append(dict(action))
            or {
                "ok": True,
                "status": "FILLED",
                "code": action["code"],
                "qty": action["qty"],
            },
        )
        service.start()
        close_result = service.run_close_cycle()
        self.assertEqual(
            close_result["rebalance_plan"]["actions"][0]["action"],
            "HOLD",
        )
        self.assertEqual(
            close_result["rebalance_plan"]["actions"][0]["target_qty"],
            0,
        )

        policy_holder["value"] = ready_policy
        result = service.run_next_session_orders()

        self.assertEqual(result["submitted_count"], 1)
        self.assertEqual(submitted[0]["action"], "BUY")
        self.assertEqual(submitted[0]["qty"], 2)
        self.assertTrue(
            submitted[0]["allocation_recovered_at_next_session"]
        )
        self.assertEqual(
            submitted[0]["reason"],
            "next_session_allocation_recovered",
        )
        self.assertEqual(
            result["allocation_recovery"]["recovered_codes"],
            ["005930"],
        )
        proof = submitted[0]["deferred_allocation_proof"]
        self.assertEqual(proof["source_action_id"], close_result["rebalance_plan"]["actions"][0]["action_id"])
        self.assertEqual(proof["policy_id"], "ready-next-session-policy")
        self.assertEqual(proof["budget_krw"], 2_400_000.0)
        self.assertEqual(proof["total_equity_krw"], 10_000_000.0)
        self.assertEqual(
            result["action_execution_ledger"][submitted[0]["action_id"]]["deferred_allocation_proof"], proof
        )

        repeated = service.run_next_session_orders()

        self.assertEqual(repeated["submitted_count"], 0)
        self.assertEqual(len(submitted), 1)
        self.assertEqual(
            repeated["skipped"][0]["reason"],
            "action_already_processed",
        )

    def test_sell_management_remains_available_when_allocation_not_ready(self) -> None:
        submitted: list[dict] = []
        policy_holder: dict[str, dict | None] = {"value": None}
        position = {
            "code": "005930",
            "qty": 10,
            "sellable_qty": 10,
            "avg_price": 80_000,
            "current_price": 75_000,
            "holding_sessions": 25,
            "strategy_scope": "longterm",
        }
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "portfolio_parameters": {
                "minimum_holding_sessions": 20,
            },
            "candidates": [
                {
                    "code": "005930",
                    "close": 75_000,
                    "trade_decision": "exit",
                    "price_exit_confirmed": True,
                    "return_5d_pct": -2.0, "return_1m_pct": -3.0, "return_3m_pct": 1.0,
                    "price_as_of_date": "2026-06-30", "feature_as_of_date": "2026-06-30",
                }
            ],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "minimum_holding_sessions": 20,
                        "allocations": [],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            positions=[position],
            live_execution_enabled=True,
            current_prices={"005930": 74_000},
            allocation_policy_provider=lambda: policy_holder["value"],
            submitter=lambda action: submitted.append(dict(action))
            or {
                "ok": True,
                "status": "FILLED",
                "code": action["code"],
                "qty": action["qty"],
            },
        )
        service.start()
        close_result = service.run_close_cycle()
        self.assertEqual(
            close_result["rebalance_plan"]["actions"][0]["action"],
            "SELL",
        )

        result = service.run_next_session_orders()

        self.assertEqual(result["submitted_count"], 1)
        self.assertEqual(len(submitted), 1)
        self.assertEqual(submitted[0]["action"], "SELL")
        self.assertTrue(
            submitted[0]["sell_guard_rechecked"][
                "plan_price_trigger_confirmed"
            ]
        )

    def test_next_session_orders_fail_closed_without_explicit_live_execution_enablement(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [{"code": "005930", "paper_weight_pct": 10.0}],
                    }
                ]
            },
        }
        submitted: list[dict] = []
        service = self._build_service(
            board=board,
            submitter=lambda action: submitted.append(dict(action)) or {"ok": True, "status": "FILLED"},
        )
        service.start()
        service.run_close_cycle()

        result = service.run_next_session_orders()

        self.assertFalse(result["ran"])
        self.assertEqual(result["reason"], "longterm_live_execution_not_approved")
        self.assertEqual(submitted, [])

    def test_next_session_orders_are_idempotent_for_same_plan_action(self) -> None:
        submitted: list[dict] = []
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [{"code": "005930", "paper_weight_pct": 10.0}],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            live_execution_enabled=True,
            submitter=lambda action: submitted.append(dict(action)) or {
                "ok": True,
                "status": "SUBMITTED",
                "order_no": "A-1",
            },
        )
        service.start()
        service.run_close_cycle()

        first = service.run_next_session_orders()
        second = service.run_next_session_orders()

        self.assertEqual(first["submitted_count"], 1)
        self.assertEqual(second["submitted_count"], 0)
        self.assertEqual(second["skipped"][0]["reason"], "action_already_processed")
        self.assertEqual(len(submitted), 1)

    def test_next_session_orders_block_when_same_symbol_side_is_working(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [{"code": "005930", "paper_weight_pct": 10.0}],
                    }
                ]
            },
        }
        submitted: list[dict] = []
        service = self._build_service(
            board=board,
            orders=[
                {
                    "code": "005930",
                    "action": "BUY",
                    "status": "SUBMITTED",
                    "strategy_scope": "longterm",
                }
            ],
            live_execution_enabled=True,
            submitter=lambda action: submitted.append(dict(action)) or {"ok": True, "status": "SUBMITTED"},
        )
        service.start()
        service.run_close_cycle()

        result = service.run_next_session_orders()

        self.assertEqual(result["submitted_count"], 0)
        self.assertEqual(result["skipped"][0]["reason"], "working_order_exists")
        self.assertEqual(submitted, [])

    def test_same_session_order_execution_is_blocked(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [{"code": "005930", "paper_weight_pct": 10.0}],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            live_execution_enabled=True,
            now=datetime(2026, 6, 30, 18, 30, tzinfo=timezone(timedelta(hours=9))),
        )
        service.start()
        service.run_close_cycle()

        result = service.run_next_session_orders()

        self.assertFalse(result["ran"])
        self.assertEqual(result["reason"], "next_session_not_reached")

    def test_rejected_order_is_not_counted_as_submitted_and_is_not_retried(self) -> None:
        calls: list[dict] = []
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [{"code": "005930", "paper_weight_pct": 10.0}],
                    }
                ]
            },
        }
        service = self._build_service(
            board=board,
            live_execution_enabled=True,
            submitter=lambda action: calls.append(dict(action)) or {
                "ok": False,
                "status": "REJECTED",
                "reason": "price_guard",
            },
        )
        service.start()
        service.run_close_cycle()

        first = service.run_next_session_orders()
        second = service.run_next_session_orders()

        self.assertEqual(first["submitted_count"], 0)
        self.assertEqual(first["rejected_count"], 1)
        self.assertEqual(second["submitted_count"], 0)
        self.assertEqual(second["skipped"][0]["reason"], "action_already_processed")
        self.assertEqual(len(calls), 1)

    def test_operator_liquidation_route_block_is_retried_once_through_fixed_path(self) -> None:
        calls: list[dict] = []
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [
                            {"code": "005930", "paper_weight_pct": 10.0}
                        ],
                    }
                ]
            },
        }

        def submitter(action: dict) -> dict:
            calls.append(dict(action))
            if len(calls) == 1:
                return {
                    "ok": False,
                    "submitted": False,
                    "status": "PREVIEW_BLOCKED",
                    "source": "kiwoom_rest_operator_liquidation",
                    "blockers": [
                        "REST operator order submission permits full-position SELL only"
                    ],
                }
            return {
                "ok": True,
                "submitted": True,
                "status": "SUBMITTED",
                "code": action["code"],
                "qty": action["qty"],
            }

        service = self._build_service(
            board=board,
            live_execution_enabled=True,
            submitter=submitter,
        )
        service.start()
        service.run_close_cycle()

        blocked = service.run_next_session_orders()
        recovered = service.run_next_session_orders()
        repeated = service.run_next_session_orders()

        self.assertEqual(blocked["rejected_count"], 1)
        self.assertEqual(recovered["submitted_count"], 1)
        self.assertEqual(repeated["submitted_count"], 0)
        self.assertEqual(repeated["skipped"][0]["reason"], "action_already_processed")
        self.assertEqual(len(calls), 2)

    def test_next_session_buy_requires_a_current_price(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [{"code": "005930", "paper_weight_pct": 10.0}],
                    }
                ]
            },
        }
        submitted: list[dict] = []
        service = self._build_service(
            board=board,
            live_execution_enabled=True,
            current_prices={},
            submitter=lambda action: submitted.append(dict(action)) or {"ok": True, "status": "FILLED"},
        )
        service.start()
        service.run_close_cycle()

        result = service.run_next_session_orders()

        self.assertEqual(result["submitted_count"], 0)
        self.assertEqual(result["skipped"][0]["reason"], "current_price_unavailable")
        self.assertEqual(submitted, [])

    def test_next_session_buy_blocks_price_more_than_three_pct_above_close_reference(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [{"code": "005930", "paper_weight_pct": 10.0}],
                    }
                ]
            },
        }
        submitted: list[dict] = []
        service = self._build_service(
            board=board,
            live_execution_enabled=True,
            current_prices={"005930": 82_500},
            submitter=lambda action: submitted.append(dict(action)) or {"ok": True, "status": "FILLED"},
        )
        service.start()
        service.run_close_cycle()

        result = service.run_next_session_orders()

        self.assertEqual(result["submitted_count"], 0)
        self.assertEqual(result["skipped"][0]["reason"], "price_above_next_session_guard")
        self.assertEqual(submitted, [])

    def test_next_session_buy_carries_current_and_max_price_to_order_submitter(self) -> None:
        board = {
            "generated_at": "2026-06-30T18:20:00+09:00",
            "freshness_status": "fresh",
            "candidates": [{"code": "005930", "close": 80_000}],
            "scenario_review": {
                "scenarios": [
                    {
                        "scenario_id": "quality_core_monthly",
                        "allocations": [{"code": "005930", "paper_weight_pct": 10.0}],
                    }
                ]
            },
        }
        submitted: list[dict] = []
        service = self._build_service(
            board=board,
            live_execution_enabled=True,
            current_prices={"005930": 81_000},
            submitter=lambda action: submitted.append(dict(action)) or {"ok": True, "status": "FILLED"},
        )
        service.start()
        service.run_close_cycle()

        result = service.run_next_session_orders()

        self.assertEqual(result["submitted_count"], 1)
        self.assertEqual(submitted[0]["current_price"], 81_000)
        self.assertEqual(submitted[0]["max_buy_price"], 82_400)


if __name__ == "__main__":
    unittest.main()
