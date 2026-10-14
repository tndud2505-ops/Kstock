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
        with mock.patch.object(self.account, "completed_holding_sessions", return_value=20):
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
        with mock.patch.object(self.account, "completed_holding_sessions", return_value=20):
            self.account.monitor({"005930": 1000, "000660": 1010}, now=self.now)
        self.assertEqual(self.account.report()["fills"][-1]["reason"], "chart_20_session_exit")
        self.assertEqual([p["engine_id"] for p in self.account.report()["holdings"]], [LEGACY])


if __name__ == "__main__":
    unittest.main()
