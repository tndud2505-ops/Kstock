"""Research-only matched-fill exit experiment; never imports a trading engine.

This is a daily-bar counterfactual, not a production emulator or portfolio return.
Actual entry fills are fixed, entry-day bars excluded, and all arms share a cutoff.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import unittest


POLICIES = ("legacy_daily_model", "early_protection", "early_protection_and_partial")
PATHS = ("open_low_high_close", "open_high_low_close")
# Sensitivity assumptions, NOT the user's broker commission/tax schedule.
SCENARIOS = (("no_cost", 0, 0), ("fee10_slip10_bps", 10, 10),
             ("fee20_slip20_bps", 20, 20))


def date_key(value):
    result = str(value)[:10].replace("-", "")
    datetime.strptime(result, "%Y%m%d")
    return result


def positive(value):
    value = float(value)
    if not math.isfinite(value) or value <= 0:
        raise ValueError("expected positive finite price/quantity")
    return value


def shares(value):
    value = positive(value)
    if not value.is_integer():
        raise ValueError("share quantity must be a positive integer")
    return int(value)


def fill_date(order):
    return date_key(order.get("filled_at") or order["ts"])


def fill_time(order):
    return str(order.get("filled_at") or order["ts"])


@dataclass(frozen=True)
class Trade:
    code: str
    name: str
    entry_date: str
    entry_price: float
    qty: int
    stop: float
    target1: float
    target2: float
    atr_pct: float
    setup: str


def cost_breakeven(entry, fee_bps, sell_slippage_bps):
    fee, slip = fee_bps / 10000, sell_slippage_bps / 10000
    if not 0 <= fee < 1 or not 0 <= slip < 1:
        raise ValueError("invalid cost assumption")
    return entry * (1 + fee) / ((1 - fee) * (1 - slip))


def validate_bars(bars):
    dates = [date_key(b["date"]) for b in bars]
    if dates != sorted(set(dates)):
        raise ValueError("bar dates must be unique and ascending")
    for b in bars:
        o, h, l, c = [positive(b[k]) for k in ("open", "high", "low", "close")]
        if not l <= min(o, c) <= max(o, c) <= h:
            raise ValueError("invalid OHLC envelope")


def replay(trade, history, cutoff, policy, path, fee_bps=0, slippage_bps=0):
    """Daily stop promotions apply only to the following session in every arm.

    Existing stops execute at a worse opening gap, or their level on a later
    crossing. Targets execute at their level even on a favorable opening gap.
    The two stated OHLC paths are scenarios, not exhaustive price-path bounds.
    """
    if policy not in POLICIES or path not in PATHS:
        raise ValueError("unknown policy/path")
    risk = trade.entry_price - trade.stop
    if risk <= 0 or trade.qty < 1 or trade.target2 <= trade.target1:
        raise ValueError("invalid initial plan")
    validate_bars(history)
    bars = [b for b in history if trade.entry_date < date_key(b["date"]) <= cutoff]
    if not bars or date_key(bars[-1]["date"]) != cutoff:
        raise ValueError("missing shared cutoff or post-entry bars")
    fee, slip = fee_bps / 10000, slippage_bps / 10000
    be = cost_breakeven(trade.entry_price, fee_bps, slippage_bps)
    t1 = trade.entry_price + 1.5 * risk if policy.endswith("and_partial") else trade.target1
    if t1 >= trade.target2:
        raise ValueError("proposed first target must precede original second target")
    qty, stop, peak = trade.qty, trade.stop, trade.entry_price
    partial = False
    events, promotions, collisions = [], [], []
    initial_cost = trade.qty * trade.entry_price * (1 + fee)

    def sell(date, amount, reference, reason):
        nonlocal qty
        if not 0 < amount <= qty:
            raise ValueError("oversell")
        price = reference * (1 - slip)
        events.append(dict(date=date, qty=amount, reference_price=reference,
                           modeled_fill=price, net_proceeds=amount * price * (1 - fee),
                           reason=reason))
        qty -= amount

    for b in bars:
        if qty == 0:
            break
        d = date_key(b["date"])
        o, h, l, c = [float(b[k]) for k in ("open", "high", "low", "close")]
        if o <= stop:
            sell(d, qty, o, "opening_gap_stop")
            continue
        peak = max(peak, o)
        # Live priority at an opening quote is T2, then T1; continuous rises
        # below are modeled as crossings (not the live polling cadence).
        if o >= trade.target2:
            sell(d, qty, trade.target2, "opening_target2")
            continue
        if not partial and o >= t1:
            sell(d, max(1, qty // 2), t1, "opening_target1")
            partial = True
        target = trade.target2 if partial else t1
        if qty and l <= stop and h >= target:
            collisions.append(d)
        nodes = [o, l, h, c] if path == PATHS[0] else [o, h, l, c]
        previous = o
        for price in nodes[1:]:
            if qty == 0:
                break
            if price <= stop:
                sell(d, qty, stop, "active_stop")
                break
            if price > previous:
                if not partial and price >= t1:
                    sell(d, max(1, qty // 2), t1, "target1")
                    partial = True
                if qty and price >= trade.target2:
                    sell(d, qty, trade.target2, "target2")
            if qty:
                peak = max(peak, price)
            previous = price
        if qty:
            new_stop = stop
            # One-variable arm isolates protection from early profit-taking.
            if policy != POLICIES[0] and peak >= trade.entry_price + risk:
                new_stop = max(new_stop, be)
            if partial:
                width = max(1.2, min(2.2, trade.atr_pct * .8 or 1.8))
                new_stop = max(new_stop, trade.entry_price, peak * (1 - width / 100))
            if new_stop > stop:
                promotions.append(dict(after_session=d, old_stop=stop,
                                       next_session_stop=new_stop))
                stop = new_stop
    mark = float(bars[-1]["close"])
    proceeds = sum(e["net_proceeds"] for e in events)
    mark_value = qty * mark
    # Mark-to-market has no fabricated liquidation; an additional liquidation
    # equivalent reserves modeled sell costs/slippage for the remaining shares.
    pnl = proceeds + mark_value - initial_cost
    liquidated = proceeds + mark_value * (1 - slip) * (1 - fee) - initial_cost
    return dict(net_mtm_pnl=round(pnl, 4), liquidation_equivalent_pnl=round(liquidated, 4),
                remaining_qty=qty, mark_price=mark, exit_events=events,
                stop_promotions=promotions, stop_target_same_bar_dates=collisions,
                initial_risk=risk, total_initial_risk=risk * trade.qty,
                pnl_in_initial_R=round(pnl / (risk * trade.qty), 6),
                effective_target1=t1, final_stop=stop)


def actual_result(trade, sells, cutoff, mark, fee_bps):
    fee = fee_bps / 10000
    relevant = [o for o in sells if fill_date(o) <= cutoff]
    sold = sum(shares(o["filled_qty"]) for o in relevant)
    if sold > trade.qty:
        raise ValueError("actual ledger oversells matched entry")
    proceeds = sum(positive(o["fill_price"]) * shares(o["filled_qty"]) for o in relevant)
    remaining = trade.qty - sold
    gross = proceeds + remaining * mark - trade.entry_price * trade.qty
    net = proceeds * (1 - fee) + remaining * mark - trade.entry_price * trade.qty * (1 + fee)
    return dict(gross_mtm_pnl=round(gross, 4), net_mtm_pnl=round(net, 4),
                remaining_qty=remaining, realized_gross_pnl=round(
                    proceeds - sold * trade.entry_price, 4),
                unrealized_gross_pnl=round(remaining * (mark - trade.entry_price), 4),
                sell_rows=len(relevant), same_entry_day_sell_rows=sum(
                    fill_date(o) == trade.entry_date for o in relevant))


def load_trades(cohort, orders, histories, cutoff):
    filled = sorted([o for o in orders if o.get("broker_mode") == "real" and
                     o.get("status") == "FILLED" and (o.get("filled_qty") or 0) > 0],
                    key=fill_time)
    records = []
    for row in cohort:
        buys = [o for o in filled if o.get("action") == "BUY" and o["code"] == row["code"]
                and fill_date(o) == date_key(row["date"])]
        if len(buys) != 1:
            raise ValueError("ambiguous entry identity")
        b = buys[0]
        if b.get("strategy_scope") != "shortterm":
            raise ValueError("cohort must be shortterm")
        entry, stop, t1, t2 = [positive(b[k]) for k in ("fill_price", "stop_loss", "target_1", "target_2")]
        qty = shares(b["filled_qty"])
        trade = Trade(row["code"], row["name"], fill_date(b), entry, qty, stop,
                      t1, t2, positive(b["atr"]), row["setup"])
        later_buys = [o for o in filled if o["code"] == trade.code and
                      o["action"] == "BUY" and fill_time(o) > fill_time(b)]
        next_buy = fill_time(later_buys[0]) if later_buys else "9999"
        sells = [o for o in filled if o["code"] == trade.code and o["action"] == "SELL"
                 and fill_time(b) < fill_time(o) < next_buy]
        if later_buys and sum(shares(o["filled_qty"]) for o in sells) != qty:
            raise ValueError("overlapping actual buys need lot accounting, not this matcher")
        history = histories[trade.code]
        validate_bars(history)
        entry_bars = [x for x in history if date_key(x["date"]) == trade.entry_date]
        final = [x for x in history if date_key(x["date"]) == cutoff]
        if len(entry_bars) != 1 or len(final) != 1:
            raise ValueError("entry/cutoff bar missing")
        eb = entry_bars[0]
        if not float(eb["low"]) <= entry <= float(eb["high"]):
            raise ValueError("fill outside saved daily range; adjustment/source reconciliation required")
        if bool(b.get("partial_taken")):
            raise ValueError("entry journal is not an unmodified initial plan")
        records.append((trade, sells, history, float(final[0]["close"])))
    return records


def run_experiment(root, cutoff):
    names = ("entry-cohort.json", "orders.json", "strategy-redesign/daily-bars.json")
    read = lambda n: json.loads((root / n).read_text(encoding="utf-8-sig"))
    cohort, orders, histories = [read(n) for n in names]
    records = load_trades(cohort, orders["orders"], histories, cutoff)
    rows, summaries = [], []
    for label, fee, slip in SCENARIOS:
        actuals = {f"{t.code}:{t.entry_date}": actual_result(t, sells, cutoff, mark, fee)
                   for t, sells, history, mark in records}
        for path in PATHS:
            by_policy = {}
            for policy in POLICIES:
                selected = []
                for t, sells, history, mark in records:
                    out = replay(t, history, cutoff, policy, path, fee, slip)
                    row = dict(code=t.code, name=t.name, entry_date=t.entry_date,
                               setup=t.setup, entry_price=t.entry_price, qty=t.qty,
                               initial_stop=t.stop, original_target1=t.target1,
                               original_target2=t.target2, scenario=label, path=path,
                               policy=policy, actual=actuals[f"{t.code}:{t.entry_date}"], **out)
                    rows.append(row)
                    selected.append(row)
                by_policy[policy] = selected
            baseline = by_policy[POLICIES[0]]
            for policy, selected in by_policy.items():
                for scope in ("all_actual_entries", "without_same_entry_day_exits"):
                    paired = [(r,b) for r,b in zip(selected,baseline) if scope == "all_actual_entries"
                              or not r["actual"]["same_entry_day_sell_rows"]]
                    subset = [r for r,b in paired]
                    deltas = [r["net_mtm_pnl"] - b["net_mtm_pnl"] for r, b in paired]
                    sums = lambda key: round(sum(r[key] for r in subset), 4)
                    summaries.append(dict(scope=scope, scenario=label, fee_bps_per_side=fee,
                        modeled_sell_slippage_bps=slip, path=path, policy=policy,
                        trades=len(subset), net_mtm_pnl=sums("net_mtm_pnl"),
                        liquidation_equivalent_pnl=sums("liquidation_equivalent_pnl"),
                        delta_vs_legacy_model=round(sum(deltas), 4),
                        improved=sum(d > .01 for d in deltas), worsened=sum(d < -.01 for d in deltas),
                        unchanged=sum(abs(d) <= .01 for d in deltas),
                        positive_mtm_trades=sum(r["net_mtm_pnl"] > 0 for r in subset),
                        still_open=sum(r["remaining_qty"] > 0 for r in subset),
                        actual_gross_mtm_pnl=round(sum(r["actual"]["gross_mtm_pnl"] for r in subset),4),
                        actual_net_mtm_pnl=round(sum(r["actual"]["net_mtm_pnl"] for r in subset),4)))
    return dict(authority="research_only", orders_authorized=False,
        experiment="matched_actual_entries_exit_only_v1", cutoff=cutoff,
        entry_count=len(records), unique_codes=len({t.code for t, *_ in records}),
        entry_notional=sum(t.entry_price*t.qty for t, *_ in records),
        is_portfolio_backtest=False, is_out_of_sample=False,
        provenance={"inputs": {n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in names},
                    "evaluator_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},
        assumptions=["Actual entry fills/quantities fixed; entry-session OHLC never used for exits",
            "No capital recycling or new-entry selection; independent matched lots can overlap",
            "All arms marked at common completed daily close; no live Oct12 quote mixing",
            "Daily promotion takes effect next session, including legacy model",
            "Legacy uses fixed entry ATR regular-session trailing; no intraday phase or quote cadence",
            "Two canonical OHLC paths, not exhaustive bounds or probabilities",
            "Fractional theoretical thresholds; market tick/queue/halts not simulated",
            "Fee and sell slippage are illustrative sensitivities, not verified broker charges",
            "Actual fills already include execution slippage; only modeled sells add slippage",
            "Current saved history lacks original corporate-action/adjustment vintage",
            "Cohort informed proposal: diagnostic in-sample, not validation of future profitability"],
        summaries=summaries, rows=rows)


class ReplaySafetyTests(unittest.TestCase):
    def setUp(self):
        self.t = Trade("TEST", "test", "20260101", 100, 5, 95, 120, 130, 2, "rebound")

    def bars(self, *values):
        return [dict(date=f"2026010{i+2}", open=o, high=h, low=l, close=c)
                for i,(o,h,l,c) in enumerate(values)]

    def test_promoted_stop_not_retroactive_and_gap_fills_worse(self):
        bars=self.bars((100,106,96,104),(98,102,97,100))
        r=replay(self.t,bars,"20260103",POLICIES[1],PATHS[0])
        self.assertEqual(r["exit_events"][0]["date"],"20260103")
        self.assertEqual(r["exit_events"][0]["modeled_fill"],98)
        self.assertEqual(r["exit_events"][0]["reason"],"opening_gap_stop")
        opening_exit = replay(self.t,self.bars((94,140,90,130)),
                              "20260102",POLICIES[2],PATHS[0])
        self.assertFalse(opening_exit["stop_target_same_bar_dates"])

    def test_two_path_ambiguity_is_visible(self):
        b=self.bars((100,109,94,101))
        low=replay(self.t,b,"20260102",POLICIES[2],PATHS[0])
        high=replay(self.t,b,"20260102",POLICIES[2],PATHS[1])
        self.assertGreater(high["net_mtm_pnl"],low["net_mtm_pnl"])
        self.assertTrue(low["stop_target_same_bar_dates"])

    def test_partial_once_and_integer_qty_conserved(self):
        r=replay(self.t,self.bars((100,109,99,108),(108,110,107,109)),
                 "20260103",POLICIES[2],PATHS[0])
        self.assertEqual(sum(e["reason"]=="target1" for e in r["exit_events"]),1)
        self.assertEqual(sum(e["qty"] for e in r["exit_events"])+r["remaining_qty"],5)
        self.assertEqual(r["exit_events"][0]["qty"],2)

    def test_one_share_partial_closes_only_one(self):
        t=Trade(**(self.t.__dict__|{"qty":1}))
        r=replay(t,self.bars((100,109,99,108)),"20260102",POLICIES[2],PATHS[0])
        self.assertEqual(r["remaining_qty"],0)
        self.assertEqual(sum(e["qty"] for e in r["exit_events"]),1)

    def test_cost_aware_break_even(self):
        be=cost_breakeven(100,20,20)
        self.assertAlmostEqual(be*.998*.998,100*1.002)

    def test_entry_day_and_future_bars_excluded(self):
        b=[dict(date="20260101",open=100,high=1000,low=1,close=100)]+self.bars((100,102,99,101))
        b+=[dict(date="20260103",open=1,high=1000,low=1,close=100)]
        r=replay(self.t,b,"20260102",POLICIES[2],PATHS[0])
        self.assertFalse(r["exit_events"])
        self.assertEqual(r["net_mtm_pnl"],5)

    def test_legacy_does_not_protect_before_partial(self):
        b=self.bars((100,106,96,104),(98,102,97,100))
        r=replay(self.t,b,"20260103",POLICIES[0],PATHS[0])
        self.assertFalse(r["stop_promotions"])
        self.assertEqual(r["remaining_qty"],5)

    def test_bad_data_and_unknown_policy_rejected(self):
        with self.assertRaises(ValueError):
            replay(self.t,self.bars((100,99,95,101)),"20260102",POLICIES[0],PATHS[0])
        with self.assertRaises(ValueError):
            replay(self.t,self.bars((100,101,99,100)),"20260103",POLICIES[0],PATHS[0])

    def test_actual_cashflow_uses_fill_basis_not_saved_pnl(self):
        sells=[dict(filled_at="2026-01-02",filled_qty=2,fill_price=110,realized_pnl=999)]
        r=actual_result(self.t,sells,"20260102",90,0)
        self.assertEqual(r["gross_mtm_pnl"],-10)
        self.assertEqual(r["realized_gross_pnl"],20)
        self.assertEqual(r["unrealized_gross_pnl"],-30)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-root",type=Path)
    parser.add_argument("--cutoff",default="20261008")
    parser.add_argument("--output",type=Path)
    parser.add_argument("--self-check",action="store_true")
    args=parser.parse_args()
    if args.self_check:
        result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ReplaySafetyTests))
        return 0 if result.wasSuccessful() else 1
    if not args.evidence_root or not args.output:
        parser.error("--evidence-root and --output required")
    result=run_experiment(args.evidence_root,date_key(args.cutoff))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(dict(entry_count=result["entry_count"],cutoff=result["cutoff"],
                         comparisons=len(result["summaries"]),output=str(args.output)),ensure_ascii=True))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
