import concurrent.futures
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from domains.execution.strategy_paper_engine import PaperStrategyAccount, PLANNING_CAPITAL
from domains.execution.strategy_instance_ledger import LEGACY, CHART
from domains.execution.broker_client_infra import OrderResult
from domains.recommendation.chart_live_strategy import KST


def legacy_candidate(code="005930"):
    return SimpleNamespace(code=code, name="synthetic", group_key="fixture",
        entry_min=995, entry_max=1005, stop_loss=950, target_1=1120, target_2=1200,
        risk_reward_1=2.4, trade_setup="pullback", total_score=70,
        suggested_position_pct=12, atr=2, vol_ratio=1)


def chart_row(code="000660"):
    return {"code": code, "name": "synthetic", "group_key": "fixture-chart", "total_score": 70,
        "atr": 2, "chart_signal": {"family": "breakout", "event_id": "fixture-breakout",
        "kind": "descending_triangle", "signal_date": "20261012", "known_at": "20261012",
        "stop": 950, "boundary": 980, "reference_close": 1000, "targets": [1120, 1200],
        "projected_target": 1200, "rank": 65, "turnover": 100000000}}


class PaperEngineTests(unittest.TestCase):
    def test_multiple_configured_instances_keep_owners_and_sell_after_buy_disable(self):
        import copy
        registry = {"enabled": True, "instances": [
            {"id": LEGACY, "new_buys": True}, {"id": CHART, "new_buys": True},
            {"id": "chart-strict", "kind": "chart_structure", "new_buys": True,
             "parameters": {"min_signal_rank": 60, "min_reward_risk": 1.5, "max_gap_pct": 2}},
            {"id": "pullback-trial", "kind": "existing_shortterm", "new_buys": True,
             "parameters": {"min_total_score": 65, "allowed_setups": ["pullback"]}},
        ]}
        self.account.close()
        account = PaperStrategyAccount(self.root, initial_cash=4_000_000, now=self.now, registry=registry)
        self.addCleanup(account.close)
        self.assertEqual(len(account.services), 4)
        source = chart_row("000660")
        original = copy.deepcopy(source)
        candidate, reason = account.chart_candidate(source, 1000, now=self.now, owner="chart-strict")
        self.assertIsNone(reason)
        first = account.evaluate("chart-strict", candidate, 1000, now=self.now, max_order_value=100_000)
        self.assertTrue(first["ok"], first)
        second = account.evaluate(LEGACY, legacy_candidate(), 1000, now=self.now, max_order_value=100_000)
        self.assertTrue(second["ok"], second)
        third_candidate = legacy_candidate("035420")
        third_candidate.group_key = "different-group"
        third = account.evaluate("pullback-trial", third_candidate, 1000, now=self.now, max_order_value=100_000)
        self.assertTrue(third["ok"], third)
        self.assertEqual(source, original)
        report = account.report()
        self.assertEqual({row["engine_id"] for row in report["holdings"]}, {LEGACY, "chart-strict", "pullback-trial"})
        self.assertLess(report["overview"]["orderable_cash"], 4_000_000)
        self.assertTrue(any(row["idempotency_key"].startswith("strategy/chart-strict/") for row in report["fills"]))
        # Exact same signal consumed by another strategy cannot take its holding.
        duplicate, _ = account.chart_candidate(source, 1000, now=self.now)
        blocked = account.evaluate(CHART, duplicate, 1000, now=self.now, max_order_value=100_000)
        self.assertEqual(blocked["reason"], "strategy_owner_conflict")
        account.close()
        registry["instances"][2]["new_buys"] = False
        restarted = PaperStrategyAccount(self.root, initial_cash=4_000_000, now=self.now, registry=registry)
        self.addCleanup(restarted.close)
        self.assertFalse(restarted.evaluate("chart-strict", candidate, 1000, now=self.now)["ok"])
        sells = restarted.monitor({"000660": 940}, now=self.now + timedelta(minutes=1))
        self.assertEqual(sells["chart-strict"][0]["reason"], "stop_loss")
        self.assertIsNone(restarted.positions.get_position("000660"))
        self.assertIsNotNone(restarted.positions.get_position("035420"))

    def test_registry_filters_are_isolated_and_reject_unknown_authority(self):
        from domains.execution.strategy_registry import resolve_instances
        registry = {"instances": [
            {"id": LEGACY, "new_buys": True},
            {"id": "strict", "kind": "existing_shortterm", "new_buys": True,
             "parameters": {"min_total_score": 80, "allowed_setups": ["pullback"]}},
        ]}
        base, strict = resolve_instances(registry)
        self.assertIsNone(base.entry_block(vars(legacy_candidate())))
        self.assertEqual(strict.entry_block(vars(legacy_candidate())), "strategy_minimum_score")
        registry["instances"][1]["parameters"]["allowed_setups"].append("breakout")
        self.assertEqual(strict.parameters["allowed_setups"], ("pullback",))
        for bad in ({"kind": "longterm"}, {"id": "longterm"}, {"parameters": {"account_cap": 999999999}},
                    {"parameters": {"min_total_score": float("nan")}}, {"id": "../elsewhere"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                resolve_instances({"instances": [registry["instances"][0], {**registry["instances"][1], **bad}]})

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "paper"
        self.now = datetime(2026, 10, 13, 9, 16, tzinfo=KST)
        self.account = PaperStrategyAccount(self.root, initial_cash=4_000_000, now=self.now)
        self.addCleanup(self.account.close)

    def candidate(self, code="000660"):
        candidate, reason = self.account.chart_candidate(chart_row(code), 1000, now=self.now)
        self.assertIsNone(reason)
        return candidate

    def test_both_use_real_execution_service_with_same_50m_basis(self):
        first = self.account.evaluate(LEGACY, legacy_candidate(), 1000, now=self.now, max_order_value=100_000)
        second = self.account.evaluate(CHART, self.candidate(), 1000, now=self.now, max_order_value=100_000)
        self.assertTrue(first["ok"], first)
        self.assertTrue(second["ok"], second)
        for result in [first, second]:
            self.assertEqual(result["preflight"]["strategy_capital_policy"]["strategy_planning_capital_krw"], PLANNING_CAPITAL)
        report = self.account.report()
        self.assertEqual({r["engine_id"] for r in report["holdings"]}, {LEGACY, CHART})
        self.assertLess(report["overview"]["orderable_cash"], 4_000_000)
        self.assertEqual(report["planning_capital_by_strategy"], {LEGACY: 50_000_000, CHART: 50_000_000})

    def test_other_strategy_cannot_buy_or_sell_owned_symbol(self):
        self.assertTrue(self.account.evaluate(LEGACY, legacy_candidate(), 1000, now=self.now, max_order_value=100_000)["ok"])
        blocked = self.account.evaluate(CHART, self.candidate("005930"), 1000, now=self.now, max_order_value=100_000)
        self.assertEqual(blocked["reason"], "strategy_owner_conflict")
        blocked_sell = self.account.services[CHART].broker.place_sell(code="005930", qty=1, price=1000)
        self.assertFalse(blocked_sell.ok)
        self.assertEqual(len(self.account.report()["fills"]), 1)

    def test_chart_pullback_keeps_structural_exit_without_fixed_profit_target(self):
        row = chart_row("000660")
        row["chart_signal"]["family"] = "trend_pullback"
        candidate, reason = self.account.chart_candidate(row, 1000, now=self.now)
        self.assertIsNone(reason)
        result = self.account.evaluate(CHART, candidate, 1000, now=self.now, max_order_value=100_000)
        self.assertTrue(result["ok"], result)
        position = self.account.positions.get_position("000660")
        self.assertIsNone(position["target_1"])
        self.assertIsNone(position["target_2"])
        qty = position["qty"]
        # Crossing the entry obstacle is not a fixed-target liquidation.
        self.account.monitor({"000660": 1200}, now=self.now + timedelta(minutes=1))
        self.assertEqual(self.account.positions.get_position("000660")["qty"], qty)
        frame = {"date": "20261013", "close": 1200,
                 "confirmedLow": {"knownAt": "20261013", "price": 1100}}
        result = self.account.monitor({"000660": 1090}, now=self.now + timedelta(days=1),
                                      frames={"000660": frame})
        self.assertEqual(result[CHART][0]["reason"], "stop_loss")
        self.assertIsNone(self.account.positions.get_position("000660"))
        self.assertEqual(self.account.report()["fills"][-1]["price"], 1090)

    def test_chart_execution_rechecks_window_and_geometry_before_broker(self):
        candidate = self.candidate()
        late = self.account.evaluate(CHART, candidate, 1000, now=self.now + timedelta(minutes=4))
        self.assertEqual(late["reason"], "chart_opening_window_closed")
        candidate.stop_loss = 990
        changed = self.account.evaluate(CHART, candidate, 1000, now=self.now)
        self.assertEqual(changed["reason"], "chart_candidate_geometry_mismatch")
        self.assertEqual(self.account.report()["fills"], [])

    def test_chart_holding_never_inherits_legacy_minimum_notional_top_up(self):
        candidate = self.candidate()
        self.assertTrue(self.account.evaluate(CHART, candidate, 1000, now=self.now, max_order_value=100_000)["ok"])
        prior = self.account.positions.get_position(candidate.code)
        service = self.account.services[CHART]
        with mock.patch.object(service, "_existing_position_top_up_context",
                               side_effect=AssertionError("chart must not enter legacy top-up path")):
            result = service.evaluate_and_buy(candidate=candidate, current_price=1000,
                available_cash=3000000, account_equity=PLANNING_CAPITAL,
                current_group_count=1, minimum_order_notional=300000, now=self.now)
        self.assertEqual(result["reason"], "Position already exists for this symbol.")
        self.assertEqual(self.account.positions.get_position(candidate.code), prior)

    def test_real_chart_quote_is_rechecked_after_risk_work_before_transport(self):
        candidate = self.candidate()
        candidate.quote_at = self.now.isoformat()
        service = self.account.services[CHART]
        # Only a synthetic broker is present. Any attempted transport fails the test.
        with mock.patch.object(service.broker, "mode", "real"), \
             mock.patch.object(service, "_clock", return_value=self.now + timedelta(minutes=3)), \
             mock.patch.object(service.broker, "place_buy", side_effect=AssertionError("transport forbidden")):
            result = service.evaluate_and_buy(candidate=candidate, current_price=1000,
                available_cash=4000000, account_equity=PLANNING_CAPITAL,
                current_group_count=0, snapshot_age_minutes=0, now=self.now,
                strategy_planning_capital=PLANNING_CAPITAL, strategy_deployed_capital=0,
                strategy_remaining_capital=PLANNING_CAPITAL, strategy_remaining_stop_floor=0)
        self.assertEqual(result["reason"], "chart_live_quote_stale_or_missing")
        self.assertEqual(self.account.report()["fills"], [])

    def test_chart_partial_and_exit_do_not_sell_legacy(self):
        self.account.evaluate(LEGACY, legacy_candidate(), 1000, now=self.now, max_order_value=100_000)
        self.account.evaluate(CHART, self.candidate(), 1000, now=self.now, max_order_value=100_000)
        chart_qty = next(r["qty"] for r in self.account.report()["holdings"] if r["code"]=="000660")
        self.account.monitor({"005930": 1000, "000660": 1125}, now=self.now)
        holdings = {r["code"]: r for r in self.account.report()["holdings"]}
        self.assertEqual(holdings["000660"]["qty"], chart_qty-chart_qty//2)
        self.assertEqual(holdings["000660"]["stop_loss"], 950)
        self.account.monitor({"005930": 1000, "000660": 1210}, now=self.now+timedelta(minutes=1))
        self.assertEqual([r["code"] for r in self.account.report()["holdings"]], ["005930"])
        sells = [r for r in self.account.report()["fills"] if r["side"]=="sell"]
        self.assertTrue(all(r["engine_id"]==CHART for r in sells))

    def test_restart_restores_cash_ownership_and_rebuilds_missing_projection(self):
        self.account.evaluate(CHART, self.candidate(), 1000, now=self.now, max_order_value=100_000)
        prior = self.account.report()
        self.account.close()
        (self.root/"positions.json").write_text('{"positions": {}}')
        (self.root/"orders.json").write_text('{"orders": []}')
        restarted = PaperStrategyAccount(self.root, initial_cash=50_000_000, now=self.now)
        self.addCleanup(restarted.close)
        self.assertEqual(restarted.report(), prior)
        self.assertEqual(restarted.positions.get_position("000660")["engine_id"], CHART)
        self.assertEqual(len(restarted.orders.list_recent(100)), 1)

    def test_confirmed_partial_keeps_same_day_stop_then_uses_completed_structure(self):
        self.account.evaluate(CHART, self.candidate(), 1000, now=self.now, max_order_value=100_000)
        self.account.monitor({"000660": 1125}, now=self.now)
        pos = self.account.positions.get_position("000660")
        self.assertTrue(pos["partial_taken"])
        self.assertEqual(pos["chart_partial_session"], "20261013")
        self.assertEqual(pos["stop_loss"], 950)
        self.account.monitor({"000660": 990}, now=self.now + timedelta(minutes=1))
        self.assertIsNotNone(self.account.positions.get_position("000660"))
        self.account.close()
        restarted = PaperStrategyAccount(self.root, initial_cash=50_000_000, now=self.now)
        self.addCleanup(restarted.close)
        frame = {"date": "20261013", "close": 1100,
                 "confirmedLow": {"knownAt": "20261013", "price": 1050}}
        result = restarted.monitor({"000660": 1040}, now=self.now + timedelta(days=1),
                                   frames={"000660": frame})
        self.assertEqual(result[CHART][0]["reason"], "trailing_stop")
        self.assertIsNone(restarted.positions.get_position("000660"))
        self.assertEqual(restarted.report()["fills"][-1]["engine_id"], CHART)

    def test_failed_chart_frame_provider_does_not_suppress_existing_stop(self):
        self.account.evaluate(CHART, self.candidate(), 1000, now=self.now, max_order_value=100_000)
        self.account.services[CHART]._chart_frame_provider = mock.Mock(side_effect=OSError("unavailable"))
        with self.assertLogs("domains.execution.execution_service_application", level="WARNING"):
            result = self.account.monitor({"000660": 940}, now=self.now)
        self.assertEqual(result[CHART][0]["reason"], "stop_loss")
        self.assertIsNone(self.account.positions.get_position("000660"))

    def test_sell_keys_preserve_owner_and_distinguish_decisions_and_repricing(self):
        self.account.evaluate(CHART, self.candidate(), 1000, now=self.now, max_order_value=100_000)
        service = self.account.services[CHART]
        pos = service.position_service.get_position("000660")
        rejected = OrderResult(False, "", 0, 0, reason="synthetic local rejection", status="BLOCKED")
        with mock.patch.object(service.broker, "place_sell", return_value=rejected) as sell:
            for stamp, reprice in [(self.now, None), (self.now, None),
                                   (self.now + timedelta(seconds=1), None), (self.now, "123")]:
                service._handle_sell_action(actions=[], pos={**pos, "exit_reprice_original_order_no": reprice},
                    code="000660", qty=1, current_price=1000, reason="stop_loss", label="SELL_ALL",
                    decision_at=stamp)
            keys = [call.kwargs["idempotency_key"] for call in sell.call_args_list]
            self.assertEqual(keys[0], keys[1])
            self.assertEqual(len(set(keys)), 3)
            self.assertTrue(all(key.startswith(f"strategy/{CHART}/sell-") for key in keys))
            service._handle_sell_action(actions=[], pos={**pos, "engine_id": LEGACY},
                code="000660", qty=1, current_price=1000, reason="stop_loss", label="SELL_ALL",
                decision_at=self.now)
            self.assertEqual(sell.call_count, 4)

    def test_scoped_cancel_skips_foreign_or_conflicting_orders(self):
        service = self.account.services[CHART]
        base = {"action": "SELL", "code": "000660", "qty": 2, "remaining_qty": 2,
                "status": "SUBMITTED", "fill_pending": True, "broker_mode": "real",
                "account_no": "1234567890", "order_date": "20261014"}
        rows = [
            {**base, "order_no": "101", "engine_id": CHART,
             "metadata": {"idempotency_key": f"strategy/{CHART}/original"}},
            {**base, "order_no": "102", "engine_id": LEGACY,
             "metadata": {"idempotency_key": "legacy-original"}},
            {**base, "order_no": "103", "engine_id": CHART,
             "metadata": {"idempotency_key": "legacy-conflict"}},
        ]
        for row in rows:
            self.account.orders.add(row)
        rejected = OrderResult(False, "", 0, 0, reason="synthetic local rejection", status="BLOCKED")
        with mock.patch.object(service.broker, "cancel_order", return_value=rejected) as cancel:
            service.cancel_working_live_orders()
            cancel.assert_called_once()
            self.assertEqual(cancel.call_args.kwargs["order_no"], "101")
            self.assertTrue(cancel.call_args.kwargs["idempotency_key"].startswith(f"strategy/{CHART}/cancel_sell-"))
            # Reprice cancellation must apply the same owner check before contacting the broker.
            actions = []
            self.assertFalse(service._request_stale_sell_reprice_cancel(actions=actions,
                pos={"code": "000660", "engine_id": CHART}, row=rows[1],
                current_price=1000, now=self.now))
            self.assertEqual(actions[0]["reason"], "strategy_owner_conflict")
            self.assertEqual(cancel.call_count, 1)
        # A later decision can retry a definitely unsent cancellation; the journal
        # still prevents transport when an earlier submission is unresolved.
        first = service._strategy_cancel_kwargs(rows[0], decision_at=self.now)
        retry = service._strategy_cancel_kwargs(rows[0], decision_at=self.now + timedelta(seconds=1))
        self.assertNotEqual(first, retry)

    def test_cannot_enable_real_mode_or_share_production_directory(self):
        with self.assertRaisesRegex(ValueError, "no real-order"):
            self.account.services[CHART].set_mode("real")
        with self.assertRaisesRegex(RuntimeError, "owns this host lock"):
            PaperStrategyAccount(self.root, initial_cash=1, now=self.now)
        other = Path(self.temp.name)/"production"
        other.mkdir()
        (other/"positions.json").write_text('{"existing": true}')
        with self.assertRaisesRegex(ValueError, "non-paper"):
            PaperStrategyAccount(other, initial_cash=1, now=self.now)
        self.assertEqual(json.loads((other/"positions.json").read_text()), {"existing": True})

    def test_shared_cash_and_duplicate_events_are_atomic(self):
        def buy(owner, code):
            return self.account.fill(owner,"buy",code,3000,1000,f"strategy/{owner}/race",vars(legacy_candidate(code)))
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results=list(pool.map(lambda pair:buy(*pair),[(LEGACY,"005930"),(CHART,"000660")]))
        self.assertEqual(sum(r.ok for r in results), 1)
        self.assertEqual(self.account.report()["overview"]["orderable_cash"], 1_000_000)
        winner = self.account.report()["fills"][0]
        self.assertFalse(buy(winner["engine_id"],winner["code"]).ok)

    def test_fill_crash_rolls_back_cash_owner_and_journal(self):
        with mock.patch("domains.execution.strategy_paper_engine.json.dumps", side_effect=ValueError("crash")):
            result=self.account.fill(CHART,"buy","000660",1,1000,"strategy/chart-no-symmetric-v1/crash",{})
        self.assertFalse(result.ok)
        self.assertEqual(self.account.report()["fills"], [])
        self.assertEqual(self.account.report()["overview"]["orderable_cash"], 4_000_000)
        result=self.account.fill(CHART,"buy","000660",1,1000,"strategy/chart-no-symmetric-v1/crash",{})
        self.assertTrue(result.ok)

    def test_twenty_sessions_uses_exchange_calendar(self):
        pos={"opened_at":"2026-10-09T09:16:00+09:00"}
        # Oct 9 holiday and the weekend must not count as holding sessions.
        self.assertEqual(self.account.completed_holding_sessions(pos,self.now),1)

    def test_clock_normalizes_to_kst_and_rejects_naive_time(self):
        utc = self.now.astimezone(timezone.utc)
        self.account.evaluate(CHART, self.candidate(), 1000, now=utc, max_order_value=100_000)
        self.assertEqual(self.account.report()["fills"][0]["at"], self.now.isoformat())
        with self.assertRaisesRegex(ValueError, "timezone"):
            self.account.monitor({}, now=self.now.replace(tzinfo=None))
        self.assertEqual(self.account.completed_holding_sessions(
            {"opened_at": "2026-10-12T23:50:00+00:00"}, self.now), 0)

    def test_stop_loss_precedes_twenty_session_exit(self):
        self.account.evaluate(CHART, self.candidate(), 1000, now=self.now, max_order_value=100_000)
        with mock.patch("domains.recommendation.chart_live_strategy.completed_holding_sessions", return_value=20):
            self.account.monitor({"000660": 940}, now=self.now)
        self.assertEqual(self.account.report()["fills"][-1]["reason"], "stop_loss")
        self.assertEqual(len(self.account.report()["fills"]), 2)

    def test_invalid_sell_price_cannot_destroy_inventory(self):
        self.account.evaluate(CHART, self.candidate(), 1000, now=self.now, max_order_value=100_000)
        prior = self.account.report()
        for price in (0, -100, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                self.account.fill(CHART, "sell", "000660", 1, price, f"strategy/{CHART}/bad", {})
        self.assertEqual(self.account.report(), prior)

    def test_above_stop_at_twenty_sessions_exits_only_chart(self):
        self.account.evaluate(LEGACY, legacy_candidate(), 1000, now=self.now, max_order_value=100_000)
        self.account.evaluate(CHART, self.candidate(), 1000, now=self.now, max_order_value=100_000)
        with mock.patch("domains.recommendation.chart_live_strategy.completed_holding_sessions", return_value=20):
            self.account.monitor({"005930": 1000, "000660": 1010}, now=self.now)
        self.assertEqual(self.account.report()["fills"][-1]["reason"], "chart_20_session_exit")
        self.assertEqual([p["engine_id"] for p in self.account.report()["holdings"]], [LEGACY])


if __name__ == "__main__":
    unittest.main()
