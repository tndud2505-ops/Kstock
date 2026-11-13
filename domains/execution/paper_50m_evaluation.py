"""Read-only KRW50m paper evaluation built from recorded live decisions.

Every run recomputes the ledger from the entry-evidence journal, completed daily
bars and the order ledger. It never touches broker, account, order or risk state
and is a warning metric only: no deployment or order depends on it. The cost is
linear in recorded decisions (about 0.2 s per session), not a historical
re-scoring of the universe like the retired public weight simulation.

Each variant removes one or more recorded rejections and asks what buying those
candidates would have produced since then. "baseline" keeps today's gates and
only checks agreement with reality. The decision moment's live price is not
recorded, so every variant is priced twice: at the session open (favourable)
and at the session high (unfavourable). A 0.3 % round-trip cost is deducted.
Long-term "hard_stop_15" replays actual long-term holdings with a stop that
ignores the research decision: first close at or below -15 % exits at the next
open. See docs/strategy_memory/paper-50m-evaluation.md for adoption rules.
"""
from __future__ import annotations

import json
import math
import pickle
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import pandas as pd

PLANNING_CAPITAL_KRW = 50_000_000.0
PER_TRADE_RISK_RATIO = 0.0045
POSITION_PCT_CAP = 0.14
GENERAL_ORDER_CEILING_KRW = 1_000_000.0
MINIMUM_ORDER_KRW = 100_000.0
MAX_DAILY_NEW_POSITIONS = 5
MAX_OPEN_POSITIONS = 24
MIN_SCORE = 55.0
MIN_RR1 = 1.5
ROUND_TRIP_COST_RATIO = 0.003
ENTRY_MODES = ("open", "high")
LONGTERM_HARD_STOP_PCT = -15.0
DEFAULT_START = "2026-10-30"  # first session with complete decision facts
SCHEMA = "paper-50m-evaluation-v2"
LIMITATIONS = (
    "entry_price_bounded_by_session_open_and_high_because_decision_time_price_is_not_recorded",
    "only_candidates_that_reached_the_entry_gate_are_covered",
    "live_only_gates_quote_cycle_cap_and_budget_are_not_replayed",
    "same_day_stop_and_target_order_unknown_stop_assumed_first",
    "results_describe_the_observed_market_regime_only",
)


def _num(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _day(value: Any) -> str:
    text = str(value or "")
    return f"{text[:4]}-{text[4:6]}-{text[6:8]}" if len(text) == 8 and text.isdigit() else text[:10]


class DailyBars:
    def __init__(self, root: Path):
        self.root = root
        self._cache: dict[str, dict[str, dict[str, float]] | None] = {}

    def get(self, code: str) -> dict[str, dict[str, float]] | None:
        if code not in self._cache:
            try:
                frame = pd.read_pickle(self.root / f"{code}.pkl")
                self._cache[code] = {
                    _day(row["date"]): {k: float(row[k]) for k in ("open", "high", "low", "close")}
                    for row in frame[["date", "open", "high", "low", "close"]].to_dict("records")
                    if all(_num(row[k]) for k in ("open", "high", "low", "close"))
                }
            except (OSError, ValueError, KeyError, EOFError, TypeError, AttributeError, pickle.UnpicklingError):
                self._cache[code] = None
        return self._cache[code]


def load_shortterm_decisions(db_path: Path, start: str, end: str) -> dict[str, list[dict[str, Any]]]:
    """Intraday short-term (legacy lane) decisions per session, oldest first."""
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "select e.observed_at, v.payload, e.payload from entry_events e "
            "join entry_evidence v on v.entry_evidence_id = e.entry_evidence_id "
            "where e.kind = 'decision' and e.observed_at >= ? and e.observed_at < ? "
            "and v.payload like '%total_score%' and v.payload not like '%chart_signal%' "
            "order by e.observed_at",
            (start, end + "T23:59:59"),
        ).fetchall()
    finally:
        con.close()
    by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for observed_at, evidence_payload, event_payload in rows:
        hour = int(str(observed_at)[11:13] or 0)
        if hour < 9 or hour >= 15:
            continue
        evidence = json.loads(evidence_payload)
        facts = evidence.get("facts") or {}
        event = json.loads(event_payload)
        by_day[str(observed_at)[:10]].append({
            "observed_at": str(observed_at), "code": str(evidence.get("code") or ""),
            "reason": str(event.get("reason") or event.get("decision") or ""),
            "score": _num(facts.get("total_score")), "rr1": _num(facts.get("risk_reward_1")),
            "chase": facts.get("execution_status") == "chase_forbidden",
            "entry_min": _num(facts.get("entry_min")), "entry_max": _num(facts.get("entry_max")),
            "stop": _num(facts.get("stop_loss")), "target_1": _num(facts.get("target_1")),
            "target_2": _num(facts.get("target_2")), "setup": facts.get("trade_setup"),
        })
    return by_day


Gate = Callable[[dict[str, Any]], bool]


def _gate(min_score: float, min_rr1: float, allow_chase: bool) -> Gate:
    return lambda d: (d["score"] or 0) >= min_score and (d["rr1"] or 0) >= min_rr1 and (allow_chase or not d["chase"])


# name -> (gate, require planned entry range at the open)
VARIANTS: dict[str, tuple[Gate, bool]] = {
    "baseline": (_gate(55.0, 1.5, False), True),
    "chase_off": (_gate(55.0, 1.5, True), False),
    "rr_1_0": (_gate(55.0, 1.0, False), True),
    "chase_off_rr_1_0": (_gate(55.0, 1.0, True), False),
    "all_relaxed_score_50": (_gate(50.0, 1.0, True), False),
}


def _order_notional(entry: float, stop: float, cash: float) -> float:
    risk_per_share = entry - stop
    if risk_per_share <= 0:
        return 0.0
    by_risk = PLANNING_CAPITAL_KRW * PER_TRADE_RISK_RATIO / risk_per_share * entry
    return max(0.0, min(by_risk, GENERAL_ORDER_CEILING_KRW, PLANNING_CAPITAL_KRW * POSITION_PCT_CAP, cash))


def simulate_variant(days: list[str], decisions: dict[str, list[dict[str, Any]]], bars: DailyBars,
                     gate: Gate, require_range: bool, executable_cash_krw: float | None,
                     entry_mode: str = "open") -> dict[str, Any]:
    cash = PLANNING_CAPITAL_KRW
    open_positions: dict[str, dict[str, Any]] = {}
    closed: list[dict[str, Any]] = []
    daily: list[dict[str, Any]] = []
    cash_cap_first_date = None
    for day in days:
        new_today = 0
        skipped: Counter[str] = Counter()
        seen: set[str] = set()
        for decision in decisions.get(day, []):
            code = decision["code"]
            if code in seen or code in open_positions or not gate(decision):
                continue
            seen.add(code)
            if new_today >= MAX_DAILY_NEW_POSITIONS or len(open_positions) >= MAX_OPEN_POSITIONS:
                skipped["position_limits"] += 1
                continue
            bar = (bars.get(code) or {}).get(day)
            stop, t1 = decision["stop"], decision["target_1"]
            if not bar or not stop or not t1:
                skipped["price_missing"] += 1
                continue
            entry = bar[entry_mode]
            if require_range and decision["entry_max"] and entry > decision["entry_max"]:
                skipped["opened_above_entry_range"] += 1
                continue
            if entry <= stop:
                skipped["opened_below_stop"] += 1
                continue
            if entry >= t1:
                skipped["entry_at_or_above_target_1"] += 1
                continue
            qty = int(_order_notional(entry, stop, cash) // entry)
            if qty * entry < MINIMUM_ORDER_KRW:
                skipped["below_minimum_order"] += 1
                continue
            cash -= qty * entry
            new_today += 1
            open_positions[code] = {"code": code, "entry_date": day, "entry": entry, "qty": qty, "remaining": qty,
                                    "stop": stop, "target_1": t1, "target_2": decision["target_2"] or t1,
                                    "partial": False, "realized": 0.0, "setup": decision["setup"], "mark": entry}
        for code, pos in list(open_positions.items()):
            bar = (bars.get(code) or {}).get(day)
            if not bar:
                continue
            pos["mark"] = bar["close"]
            exit_price, reason = None, ""
            entry_day = day == pos["entry_date"]
            if not entry_day and bar["open"] <= pos["stop"]:
                exit_price, reason = bar["open"], "stop_gap"
            elif bar["low"] <= pos["stop"]:
                exit_price, reason = pos["stop"], ("break_even" if pos["partial"] else "stop")
            elif not (entry_day and entry_mode == "high"):
                # Bought at the high: no later same-day target can be assumed.
                if not pos["partial"] and bar["high"] >= pos["target_1"]:
                    sold = pos["remaining"] // 2 if pos["remaining"] > 1 else pos["remaining"]
                    pos["realized"] += sold * (pos["target_1"] - pos["entry"] * (1 + ROUND_TRIP_COST_RATIO))
                    cash += sold * pos["target_1"]
                    pos["remaining"] -= sold
                    pos["partial"] = True
                    pos["stop"] = pos["entry"]
                if pos["remaining"] and bar["high"] >= pos["target_2"]:
                    exit_price, reason = pos["target_2"], "target_2"
            if exit_price is not None and pos["remaining"]:
                pos["realized"] += pos["remaining"] * (exit_price - pos["entry"] * (1 + ROUND_TRIP_COST_RATIO))
                cash += pos["remaining"] * exit_price
                pos["remaining"] = 0
            if not pos["remaining"]:
                closed.append({**{k: pos[k] for k in ("code", "entry_date", "entry", "qty", "setup")},
                               "exit_date": day, "exit_reason": reason or "target_1_all",
                               "realized_krw": round(pos["realized"]),
                               "return_pct": round(pos["realized"] / (pos["qty"] * pos["entry"]) * 100, 2)})
                del open_positions[code]
        holdings_cost = sum(p["remaining"] * p["entry"] for p in open_positions.values())
        # Days whose bar is not collected yet keep the last observed close.
        holdings_value = sum(p["remaining"] * p["mark"] for p in open_positions.values())
        if executable_cash_krw is not None and holdings_cost > executable_cash_krw and cash_cap_first_date is None:
            cash_cap_first_date = day
        daily.append({"date": day, "new_positions": new_today, "open_positions": len(open_positions),
                      "holdings_cost_krw": round(holdings_cost), "holdings_value_krw": round(holdings_value),
                      "deployed_ratio": round(holdings_cost / PLANNING_CAPITAL_KRW, 4), "skipped": dict(skipped)})
    realized = sum(t["realized_krw"] for t in closed) + sum(p["realized"] for p in open_positions.values())
    last = daily[-1] if daily else {}
    wins = sum(1 for t in closed if t["realized_krw"] > 0)
    return {
        "entry_mode": entry_mode,
        "entries": len(closed) + len(open_positions), "closed": len(closed), "open": len(open_positions),
        "win_rate": round(wins / len(closed), 4) if closed else None,
        "realized_krw": round(realized),
        "unrealized_krw": round(last.get("holdings_value_krw", 0) - last.get("holdings_cost_krw", 0)),
        "worst_trade_krw": min((t["realized_krw"] for t in closed), default=None),
        "deployed_ratio_latest": last.get("deployed_ratio", 0.0),
        "deployed_ratio_max": max((d["deployed_ratio"] for d in daily), default=0.0),
        "executable_cash_cap_first_date": cash_cap_first_date,
        "trades": closed[-30:],
        "open_positions": [{k: p[k] for k in ("code", "entry_date", "entry", "remaining", "stop", "partial")}
                           for p in open_positions.values()],
        "daily": daily,
    }


def gate_rejections(days: list[str], decisions: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    rows = []
    for day in days:
        first: dict[str, str] = {}
        for decision in decisions.get(day, []):
            first.setdefault(decision["code"], decision["reason"])
        rows.append({"date": day, "symbols": len(first), "first_reason": dict(Counter(first.values()).most_common())})
    return rows


def longterm_hard_stop(orders: list[dict[str, Any]], bars: DailyBars) -> dict[str, Any]:
    episodes: dict[str, dict[str, Any]] = {}
    for row in sorted(orders, key=lambda r: str(r.get("ts") or "")):
        if str(row.get("strategy_scope") or "") != "longterm":
            continue
        status = str(row.get("normalized_status") or row.get("status") or "").upper()
        qty = int(_num(row.get("filled_qty")) or 0)
        price = _num(row.get("fill_price"))
        if status not in {"FILLED", "PARTIAL"} or qty <= 0 or not price:
            continue
        code, day, action = str(row.get("code")), str(row.get("ts"))[:10], str(row.get("action")).upper()
        ep = episodes.setdefault(code, {"code": code, "qty": 0, "cost": 0.0, "sold_qty": 0, "sold_value": 0.0,
                                        "entry_date": day, "exit_date": None})
        if action == "BUY":
            ep["qty"] += qty
            ep["cost"] += qty * price
        elif action == "SELL":
            ep["sold_qty"] += qty
            ep["sold_value"] += qty * price
            ep["exit_date"] = day
    result = []
    for ep in episodes.values():
        if not ep["qty"]:
            continue
        avg = ep["cost"] / ep["qty"]
        series = bars.get(ep["code"]) or {}
        dates = sorted(d for d in series if d > ep["entry_date"] and (ep["exit_date"] is None or d <= ep["exit_date"]))
        trigger = next((d for d in dates if (series[d]["close"] / avg - 1) * 100 <= LONGTERM_HARD_STOP_PCT), None)
        later = [d for d in sorted(series) if trigger and d > trigger]
        shadow = (later[0], series[later[0]]["open"]) if later else None
        actual_price = ep["sold_value"] / ep["sold_qty"] if ep["sold_qty"] else None
        earlier = bool(shadow and ep["exit_date"] and shadow[0] < ep["exit_date"])
        result.append({
            "code": ep["code"], "entry_date": ep["entry_date"], "exit_date": ep["exit_date"],
            "average_price": round(avg, 2), "qty": ep["qty"], "trigger_close_date": trigger,
            "shadow_exit": {"date": shadow[0], "price": shadow[1]} if shadow else None,
            "actual_return_pct": round((actual_price / avg - 1) * 100, 2) if actual_price else None,
            "shadow_return_pct": round((shadow[1] / avg - 1) * 100, 2) if shadow else None,
            "shadow_minus_actual_krw": round((shadow[1] - actual_price) * ep["qty"]) if earlier and actual_price else None,
        })
    total = sum(r["shadow_minus_actual_krw"] or 0 for r in result)
    return {"stop_pct": LONGTERM_HARD_STOP_PCT, "episodes": result, "shadow_minus_actual_krw_total": total}


def run_evaluation(project_root: Path, *, as_of: str, journal_db: Path | None = None,
                   start: str = DEFAULT_START, output_path: Path | None = None) -> dict[str, Any]:
    root = Path(project_root)
    db = journal_db or root / "cache/strategy_parameter_research_journal/entry_evidence.sqlite3"
    end = _day(as_of)
    decisions = load_shortterm_decisions(db, start, end)
    days = _sessions(start, end, decisions)
    bars = DailyBars(root / "cache/daily")
    state = _json(root / "cache/autotrade_state.json")
    capital = state.get("strategy_capital_policy") or {}
    regime = (state.get("last_cycle_summary") or {}).get("market_regime") or {}
    executable = _num(capital.get("executable_cash_krw"))
    orders_payload = _json(root / "cache/orders.json")
    orders = orders_payload.get("orders") if isinstance(orders_payload, dict) else orders_payload
    orders = list(orders.values()) if isinstance(orders, dict) else list(orders or [])
    report = {
        "schema": SCHEMA, "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "as_of": end, "start": start, "sessions": days, "planning_capital_krw": PLANNING_CAPITAL_KRW,
        "actual_executable_cash_krw": executable,
        "live_target_investment_ratio": _num(regime.get("target_investment_ratio")),
        "live_deployed_capital_krw": _num(capital.get("strategy_deployed_capital_krw")),
        "advisory_only": True, "orders_authorized": False, "blocks_deployment": False,
        "round_trip_cost_ratio": ROUND_TRIP_COST_RATIO, "limitations": list(LIMITATIONS),
        "variants": {name: {mode: simulate_variant(days, decisions, bars, gate, require_range, executable, mode)
                            for mode in ENTRY_MODES}
                     for name, (gate, require_range) in VARIANTS.items()},
        "gate_rejections": gate_rejections(days, decisions),
        "longterm_hard_stop": longterm_hard_stop(orders, bars),
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = output_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(output_path)
    return report


def summary(report: dict[str, Any]) -> dict[str, Any]:
    fields = ("entries", "closed", "open", "win_rate", "realized_krw", "unrealized_krw", "worst_trade_krw",
              "deployed_ratio_latest", "executable_cash_cap_first_date")
    return {"as_of": report["as_of"], "sessions": len(report["sessions"]),
            "variants": {k: {mode: {f: v[mode][f] for f in fields} for mode in v} for k, v in report["variants"].items()},
            "longterm_hard_stop_minus_actual_krw": report["longterm_hard_stop"]["shadow_minus_actual_krw_total"]}


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _sessions(start: str, end: str, decisions: dict[str, Any]) -> list[str]:
    """Every KRX session in range, so held positions are marked on days without decisions."""
    try:
        from domains.longterm.entry_risk_policy import trading_sessions
        calendar = [_day(d) for d in trading_sessions(start, end)]
    except Exception:
        calendar = []
    return sorted({d for d in [*calendar, *decisions] if start <= d <= end})

