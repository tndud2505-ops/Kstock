"""Financial/causality invariants for the isolated research simulator."""
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("chart_regime", Path(__file__).parents[1] / "scripts/simulate_chart_regime.py")
m = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = m
spec.loader.exec_module(m)


def bar(date="20260713", o=100, h=120, l=96, c=110):
    return dict(date=date, open=o, high=h, low=l, close=c, volume=1000000)


def signal(family="breakout"):
    return dict(stop=90, boundary=95, targets=[120, 140], projected_target=140,
                reference_close=100, family=family, event_id="a", kind="triangle",
                signal_date="20260710", known_at="20260710", rank=10, turnover=1e9)


def position(policy="uniform", fee=0, slip=0, family="breakout"):
    return m.create_position("A", signal(family), {"atr": 2}, bar(), policy, fee, slip, 10)


class FinancialInvariants(unittest.TestCase):
    def test_same_day_sales_cannot_fund_or_enable_entries(self):
        sa, sb = signal(), signal()
        sb["signal_date"] = sb["known_at"] = "20260713"
        bars = {"A": {"20260713": bar(h=101, c=100), "20260714": bar("20260714", o=130, h=131, l=120, c=125)},
                "B": {"20260714": bar("20260714")}}
        frame = {"atr": 2}
        prepared = (bars, {"A": {}, "B": {}}, ["20260713", "20260714"],
                    {"20260713": [("A", sa, frame)], "20260714": [("B", sb, frame)]})
        with patch.dict(m.CONFIG, initial_cash=1000, equity_risk_fraction=1, max_notional=1000, max_positions=2):
            run = m.simulate(prepared, "uniform", 0, 0, "low_first")
            self.assertEqual(run["trades"], 1)
            self.assertEqual(run["rejections"]["cash_or_whole_share"], 1)
        with patch.dict(m.CONFIG, initial_cash=2000, equity_risk_fraction=1, max_notional=1000, max_positions=1):
            run = m.simulate(prepared, "uniform", 0, 0, "low_first")
            self.assertEqual(run["trades"], 1)
            self.assertEqual(run["rejections"]["position_capacity"], 1)

    def test_daily_path_ambiguity(self):
        low, high = position(), position()
        b = bar(h=116, l=89)
        m.advance(low, b, {}, "low_first")
        m.advance(high, b, {}, "high_first")
        self.assertEqual(low.receipts, 900)
        self.assertEqual(high.receipts, 5 * 115 + 5 * 90)

    def test_promoted_stop_is_next_session(self):
        p = position()
        m.advance(p, bar(h=116, l=95, c=110), {}, "high_first")
        self.assertEqual(p.qty, 5)  # Today's low does not hit tomorrow's breakeven.
        self.assertGreater(p.stop, 100)
        m.advance(p, bar("20260714", o=99, h=100, l=96, c=98), {}, "low_first")
        self.assertEqual(p.fills[-1]["price"], 99)
        self.assertEqual(p.fills[-1]["reason"], "gap_stop")

    def test_cost_and_partial_cash_conservation(self):
        p = position(fee=.001, slip=.001)
        m.advance(p, bar(h=117, l=96, c=112), {}, "low_first")
        rec = m.record(p, 112)
        self.assertEqual(p.qty, 5)
        self.assertAlmostEqual(p.cost, 10 * 100 * 1.001 * 1.001)
        self.assertAlmostEqual(rec["net_pnl"], p.receipts + 5 * 112 * .999 * .999 - p.cost)
        self.assertAlmostEqual(rec["realized_net_pnl"], p.receipts - p.cost / 2)
        self.assertAlmostEqual(rec["net_pnl"], rec["realized_net_pnl"] + rec["unrealized_net_pnl"])

    def test_gap_target_precedes_later_stop(self):
        p = position()
        m.advance(p, bar(o=130, h=132, l=85, c=90), {}, "low_first")
        self.assertEqual(p.qty, 0)
        self.assertEqual(p.receipts, 1250)  # Conservative target, not the better open.

    def test_future_pivot_cannot_move_stop(self):
        p = position("family", family="trend_pullback")
        m.advance(p, bar(h=110, l=96), {"confirmedLow": {"knownAt": "20260714", "price": 105}}, "low_first")
        self.assertEqual(p.stop, 90)

    def test_consumed_first_obstacle_not_skipped(self):
        s = signal()
        s["reference_close"] = 125
        _, reason = m.entry_geometry(s, bar(o=125, h=130, l=120, c=128), 0, 0)
        self.assertEqual(reason, "first_obstacle_consumed")

    def test_prior_close_only_and_portfolio_ledger(self):
        s = signal()
        hist = {"A": [bar("20260710"), bar("20260713"), bar("20260714", o=110, h=112, l=95, c=100)]}
        tape = {"start": "20260713", "cutoff": "20260714", "frames": {"A": [
            {"date": "20260710", "atr": 2, "signals": [s]},
            {"date": "20260713", "atr": 2, "signals": []},
            {"date": "20260714", "atr": 2, "signals": []}]}}
        data = m.prepare(hist, tape)
        run = m.simulate(data, "uniform", 10, 10, "low_first")
        self.assertEqual(run["trades"], 1)
        self.assertAlmostEqual(run["ledger_error"], 0, places=6)
        self.assertEqual(run["trades_detail"][0]["entry_date"], "20260713")
        s["known_at"] = "20260713"
        with self.assertRaises(ValueError):
            m.prepare(hist, tape)

    def test_holding_timeout_and_single_share(self):
        p = position("family", family="trend_pullback")
        for i in range(20):
            m.advance(p, bar(h=110, l=96, c=105), {}, "low_first")
        self.assertEqual(p.qty, 0)
        self.assertEqual(p.fills[-1]["reason"], "max_holding_close")
        p = m.create_position("A", signal(), {"atr": 2}, bar(), "uniform", 0, 0, 1)
        m.advance(p, bar(h=120, l=96), {}, "low_first")
        self.assertEqual(p.qty, 1)
        m.advance(p, bar(o=110, h=130, l=100), {}, "low_first")
        self.assertEqual(p.qty, 0)


if __name__ == "__main__":
    unittest.main()
