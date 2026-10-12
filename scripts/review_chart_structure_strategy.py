"""Offline proposal evaluator. No broker imports, live state writes or order authority.

Uses separately reconstructed *prior-close* chart evidence. Results describe
geometry at historical fills, not a replay, executable signal or profit forecast.
The supplied OHLC history may be adjusted/revised since the original session.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import json
import math
from pathlib import Path
import unittest


def day(value):
    result = str(value or "")[:10].replace("-", "")
    datetime.strptime(result, "%Y%m%d")
    return result


def number(value):
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
        return value if math.isfinite(value) and value > 0 else None
    except (TypeError, ValueError):
        return None


def known(event, as_of):
    try:
        # A pivot discovered after its apparent breakout cannot trade backward.
        dates = [day(event[k]) for k in ("knownAt", "signalDate")]
        if event.get("breakoutDate"):
            dates.append(day(event["breakoutDate"]))
        raw = event.get("raw") or {}
        for key in ("touchDate", "reactionDate", "terminalAt", "roleAt"):
            if raw.get(key):
                dates.append(day(raw[key]))
        return max(dates) <= as_of
    except (KeyError, ValueError, TypeError):
        return False


def evaluate_geometry(row, evidence, bars):
    """Return review plans only; entry-day high/low is never consumed."""
    rejected = []
    result = {"code": row["code"], "entry_date": row["date"],
              "legacy_setup": row["setup"], "authority": "research_only",
              "orders_authorized": False, "plans": [], "excluded": rejected}
    entry_day = day(row["date"])
    as_of = day(evidence.get("asOf"))
    if as_of >= entry_day or any(day(b["date"]) > as_of for b in bars):
        raise ValueError("future or entry-session bars in prior-close evidence")
    if evidence.get("status") != "ok" or not bars or day(bars[-1]["date"]) != as_of:
        result["status"] = "evidence_unavailable"
        return result
    entry = number(row.get("entry_price"))
    if entry is None:
        raise ValueError("positive historical fill price required")
    events = [e for e in evidence.get("evidence", []) if known(e, as_of)]
    uptrend = any(e.get("kind") == "uptrend" and e.get("phase") == "maintained"
                  and (e.get("freshness") or 0) > 0 for e in events)
    levels = [number(e.get("raw", {}).get("level")) for e in events
              if e.get("kind") == "resistance" and e.get("phase") in {"near", "reacted"}
              and (e.get("freshness") or 0) > 0]
    # These are observed obstacles, not evidence of future attainability.
    levels += [max(float(b["high"]) for b in bars[-n:]) for n in (20, 60, 120)]
    candidates = []
    for event in events:
        if (event.get("freshness") or 0) <= 0 or event.get("direction") != 1:
            continue
        kind = event.get("kind")
        if event.get("bucket") == "pattern" and event.get("phase") == "confirmed":
            boundary = number(event.get("breakoutLevel"))
            if boundary is None or entry <= boundary:
                rejected.append({"id": event["id"], "reason": "boundary_not_held_at_fill"})
                continue
            candidates.append((event, "confirmed_reversal" if kind in {
                "double_bottom", "inverse_head_shoulders"} else "confirmed_breakout",
                number(event.get("failureLevel")), number(event.get("target")), boundary))
        elif kind == "support" and event.get("phase") == "reacted":
            raw = event.get("raw", {})
            level = number(raw.get("level"))
            try:
                touch, reaction = day(raw["touchDate"]), day(raw["reactionDate"])
                window = ([b for b in bars if touch <= day(b["date"]) <= reaction]
                          if touch <= reaction <= as_of else [])
            except (KeyError, ValueError):
                window = []
            if not window or level is None or entry <= level:
                rejected.append({"id": event["id"], "reason": "support_reaction_not_actionable"})
                continue
            # Proposed structural invalidation, derived only from known reaction bars.
            candidates.append((event, "trend_pullback" if uptrend else "support_reclaim",
                               min(float(b["low"]) for b in window), None, level))
    for event, family, stop, projected, boundary in candidates:
        if stop is None or stop >= entry:
            rejected.append({"id": event["id"], "reason": "invalid_structural_risk"})
            continue
        risk = entry - stop
        obstacles = [v for v in levels + [projected] if v is not None and v > entry]
        if not obstacles:
            rejected.append({"id": event["id"], "reason": "no_observed_target"})
            continue
        target = min(obstacles)
        rr = (target - entry) / risk
        if rr < 1.5:
            rejected.append({"id": event["id"], "reason": "first_obstacle_below_existing_1_5R",
                             "reward_risk": round(rr, 4)})
            continue
        trigger_date = (event.get("raw", {}).get("reactionDate")
                        if event.get("kind") == "support" else event.get("signalDate"))
        fresh_event = bool(trigger_date and day(trigger_date) == as_of)
        result["plans"].append({"evidence_id": event["id"], "kind": event["kind"],
            "family": family, "evidence_as_of": as_of,
            "evidence_known_at": max(day(event[k]) for k in
                ("knownAt", "signalDate", "breakoutDate") if event.get(k)),
            "trigger_status": "fresh_event_pending_validation" if fresh_event else "context_only",
            "entry_eligible": False,
            "entry_reference": entry, "entry_boundary": boundary,
            "initial_stop": stop, "initial_risk": round(risk, 6),
            "first_obstacle": target, "reward_risk_before_costs": round(rr, 4),
            "profit_protection_trigger_reference": round(entry + risk, 6),
            "first_partial_reference": round(entry + 1.5 * risk, 6),
            "later_objective": target,
            "pending_checks": ["new_trigger_or_retest", "current_quote_and_tick_rounding",
                "costs_and_net_reward_risk", "existing_score_and_risk_budget",
                "opposing_evidence_and_liquidity"],
            "authority": "research_only"})
    # Preserve alternatives; a sum of overlapping pattern votes is not confirmation.
    result["status"] = "geometry_plan_available" if result["plans"] else "watch_only"
    result["positive_confirmed_pattern_count"] = sum(
        e.get("bucket") == "pattern" and e.get("phase") == "confirmed" and
        e.get("direction") == 1 for e in events)
    return result


def protective_stop(*, initial_stop, previous_stop, entry, initial_risk,
                    observed_high, round_trip_cost_per_share=0):
    """Proposal for a *subsequent* observation; never apply backward within a bar."""
    if initial_risk <= 0 or entry <= initial_stop or round_trip_cost_per_share < 0:
        raise ValueError("invalid frozen risk or cost")
    stop = max(initial_stop, previous_stop)
    if observed_high >= entry + initial_risk:
        stop = max(stop, entry + round_trip_cost_per_share)
    return stop


class SafetyScenarios(unittest.TestCase):
    def setUp(self):
        self.event = dict(id="w", kind="double_bottom", bucket="pattern", direction=1,
            phase="confirmed", knownAt="20260102", signalDate="20260102",
            breakoutDate="20260102", breakoutLevel=99, failureLevel=95, target=115,
            freshness=1)
        self.row = dict(code="TEST", date="2026-01-05", setup="rebound", entry_price=100)
        self.bars = [dict(date="20260102", open=98, high=115, low=97, close=101)]

    def run_case(self, **changes):
        event = self.event | changes
        return evaluate_geometry(self.row, dict(status="ok", asOf="20260102",
            evidence=[event]), self.bars)

    def test_future_pivot_not_eligible(self):
        self.assertFalse(self.run_case(knownAt="20260106")["plans"])
        self.assertFalse(self.run_case(raw={"reactionDate": "20260106"})["plans"])

    def test_old_confirmation_is_context_not_new_entry(self):
        plan = self.run_case(signalDate="20260101", breakoutDate="20260101")["plans"][0]
        self.assertEqual(plan["trigger_status"], "context_only")
        self.assertFalse(plan["entry_eligible"])

    def test_terminal_and_unconfirmed_not_promoted(self):
        for phase in ("forming", "returned", "failed", "reached", "expired"):
            with self.subTest(phase=phase):
                self.assertFalse(self.run_case(phase=phase)["plans"])

    def test_shape_does_not_override_lost_boundary(self):
        self.assertFalse(self.run_case(breakoutLevel=102)["plans"])

    def test_near_obstacle_not_replaced_by_far_target(self):
        self.assertFalse(self.run_case(target=104)["plans"])

    def test_no_order_authority_and_fixed_milestones(self):
        result = self.run_case()
        self.assertFalse(result["orders_authorized"])
        self.assertEqual(result["plans"][0]["first_partial_reference"], 107.5)
        self.assertEqual(result["plans"][0]["profit_protection_trigger_reference"], 105)

    def test_entry_day_is_not_previous_close(self):
        with self.assertRaises(ValueError):
            evaluate_geometry(self.row, dict(status="ok", asOf="20260105"), self.bars)

    def test_protection_before_partial_and_no_stop_widening(self):
        args = dict(initial_stop=95, previous_stop=95, entry=100, initial_risk=5,
                    observed_high=105, round_trip_cost_per_share=.2)
        self.assertEqual(protective_stop(**args), 100.2)
        self.assertEqual(protective_stop(**(args | dict(previous_stop=103))), 103)
        self.assertEqual(protective_stop(**(args | dict(observed_high=104))), 95)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-root", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--self-check", action="store_true")
    args = parser.parse_args()
    if args.self_check:
        outcome = unittest.TextTestRunner(verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(SafetyScenarios))
        return 0 if outcome.wasSuccessful() else 1
    if not args.evidence_root or not args.output:
        parser.error("--evidence-root and --output are required")
    root = args.evidence_root
    read = lambda path: json.loads(path.read_text(encoding="utf-8-sig"))
    cohort = read(root / "entry-cohort.json")
    orders = read(root / "orders.json")["orders"]
    evidence = read(root / "strategy-redesign/prior-close-chart-evidence.json")
    inputs = read(root / "strategy-redesign/prior-close-inputs.json")
    results = []
    for i, row in enumerate(cohort):
        buys = [o for o in orders if o.get("code") == row["code"] and o.get("action") == "BUY"
                and o.get("broker_mode") == "real" and o.get("status") == "FILLED"
                and o.get("ts", "")[:10] == row["date"] and (o.get("filled_qty") or 0) > 0]
        if len(buys) != 1:
            raise ValueError("ambiguous fill identity; match exact order before evaluating")
        result = evaluate_geometry(row | {"entry_price": buys[0]["fill_price"]},
                                   evidence[str(i)], inputs[str(i)]["candles"])
        result["historical_outcome_context"] = {k: row[k] for k in
            ("closed", "realized_gross", "current_unrealized_broker")}
        results.append(result)
    payload = {"policy": "chart-structure-proposal-v0", "authority": "research_only",
        "orders_authorized": False, "is_profit_backtest": False,
        "limitations": ["current adjusted history, not original publication archive",
            "new detector applied retrospectively to prior-close prefixes",
            "historical fills condition the sample; no opportunity or capital replay",
            "geometry plans still require live trigger, costs, sizing and liquidity checks",
            "1R protection and 1.5R partial are unvalidated research candidates"],
        "counts": dict(Counter(r["status"] for r in results)), "results": results}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"counts": payload["counts"], "is_profit_backtest": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
