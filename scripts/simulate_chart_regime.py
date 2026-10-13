"""Offline next-open chart-entry portfolio experiment; no broker dependencies.

Use saved OHLCV plus a prefix-computed detector tape. Both policies receive the
same candidate stream; capacity differences are logged. Independent one-unit
paired trades additionally isolate exits without portfolio selection effects.
"""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import gzip
import hashlib
import json
import math
from pathlib import Path


CONFIG = {
    "version": "chart-regime-pilot-v1", "authority": "research_only",
    "orders_authorized": False, "initial_cash": 10_000_000,
    "max_positions": 10, "max_notional": 1_000_000,
    "equity_risk_fraction": 0.005, "max_holding_sessions": 20,
    "max_entry_gap": 0.03, "min_first_obstacle_rr": 1.5,
    "entry": "fresh prior-close event, next calendar session open",
    "rank": "chartScore+trendScore descending, median20 turnover descending, code",
    "uniform": "structural stop; half 1.5 price-R, remainder 2.5 price-R (entry-fill minus raw stop); after partial nominal breakeven and ATR trail effective next session",
    "reported_net_r": "net PnL divided by initial loss at structural stop including both-side costs; distinct from target price-R",
    "family": {
        "trend_pullback": "no fixed target; confirmed pivot-low stop updated after close",
        "breakout": "half nearest overhead objective, rest measured target if farther else next overhead; after partial breakeven + confirmed pivot low",
        "reversal": "half nearest overhead objective, rest next overhead; after partial breakeven",
    },
    "one_target": "exit all at the only overhead objective",
    "cost_scenarios_bps_each_side": [[0, 0], [10, 10], [20, 20]],
    "paths": ["low_first", "high_first"],
    "gap_fills": "stop at worse open; target at limit, without favorable gap improvement",
    "cash": "new entries cannot spend same-session sale proceeds",
    "final_mark": "open holdings at last close less hypothetical exit fee/slippage",
    "stale_history": "keep available history; no stale new entries; carry last mark, disclose remaining stale value and zero-value sensitivity",
    "membership": "current scan replay; not point-in-time constituents",
    "validation": "exploratory, not holdout; no parameter search",
}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@dataclass
class Position:
    code: str
    signal: dict
    date: str
    entry: float
    stop: float
    initial_stop: float
    qty: int
    original_qty: int
    atr: float
    targets: list
    policy: str
    fee: float
    slip: float
    partial: bool = False
    age: int = 0
    peak: float = 0
    receipts: float = 0
    cost: float = 0
    fills: list = field(default_factory=list)

    def sell(self, date, price, qty, reason):
        qty = min(self.qty, qty)
        fill = price * (1 - self.slip)
        proceeds = qty * fill * (1 - self.fee)
        self.qty -= qty
        self.receipts += proceeds
        self.fills.append({"date": date, "price": fill, "qty": qty,
                           "proceeds": proceeds, "reason": reason})
        return proceeds


def entry_geometry(signal, bar, fee, slip):
    raw = bar["open"]
    entry = raw * (1 + slip)
    stop = signal["stop"]
    targets = signal["targets"]
    if raw <= stop or raw <= signal["boundary"]:
        return None, "invalidated_open"
    if raw > signal["reference_close"] * (1 + CONFIG["max_entry_gap"]):
        return None, "gap_chase"
    # Never discard a consumed first obstacle in favour of a more distant one.
    if raw >= targets[0]:
        return None, "first_obstacle_consumed"
    unit_cost = entry * (1 + fee)
    stop_net = stop * (1 - slip) * (1 - fee)
    loss = unit_cost - stop_net
    reward = targets[0] * (1 - slip) * (1 - fee) - unit_cost
    if loss <= 0 or reward / loss < CONFIG["min_first_obstacle_rr"]:
        return None, "insufficient_net_rr"
    return {"entry": entry, "stop": stop, "unit_cost": unit_cost, "unit_risk": loss}, None


def create_position(code, signal, frame, bar, policy, fee, slip, qty):
    geo, reason = entry_geometry(signal, bar, fee, slip)
    if reason:
        raise ValueError(reason)
    entry, stop = geo["entry"], geo["stop"]
    if policy == "uniform":
        targets = [entry + 1.5 * (entry - stop), entry + 2.5 * (entry - stop)]
    elif signal["family"] == "trend_pullback":
        targets = []
    else:
        first = signal["targets"][0]
        projected = signal.get("projected_target")
        second = (projected if signal["family"] == "breakout" and projected and projected > first
                  else next((t for t in signal["targets"] if t > first), None))
        targets = [first] + ([second] if second else [])
    return Position(code, signal, bar["date"], entry, stop, stop, qty, qty,
                    frame["atr"], targets, policy, fee, slip, peak=entry,
                    cost=geo["unit_cost"] * qty)


def target_fill(p, date, price):
    if len(p.targets) == 1 or p.partial:
        return p.sell(date, price, p.qty, "target_final")
    # For a single share there is no fractional-share partial exit.
    quantity = p.original_qty // 2
    if not quantity:
        return 0.0
    cash = p.sell(date, price, quantity, "target_partial")
    p.partial = True
    return cash


def advance(p, bar, frame, path):
    """Process today's frozen stop; today's close can only raise tomorrow's stop."""
    date = bar["date"]
    cash = 0.0
    if bar["open"] <= p.stop:
        return p.sell(date, bar["open"], p.qty, "gap_stop")
    # A target already crossed in the opening gap is executable before later lows.
    if p.targets and bar["open"] >= p.targets[-1]:
        return p.sell(date, p.targets[-1], p.qty, "gap_target_final")
    if len(p.targets) > 1 and not p.partial and bar["open"] >= p.targets[0]:
        cash += target_fill(p, date, p.targets[0])
    nodes = [bar["open"], bar["low"], bar["high"], bar["close"]] if path == "low_first" else [bar["open"], bar["high"], bar["low"], bar["close"]]
    for left, right in zip(nodes, nodes[1:]):
        if not p.qty:
            break
        if right < left and right <= p.stop <= left:
            cash += p.sell(date, p.stop, p.qty, "stop")
            break
        if right > left and p.targets:
            if len(p.targets) > 1 and not p.partial and left <= p.targets[0] <= right:
                cash += target_fill(p, date, p.targets[0])
            if p.qty and left <= p.targets[-1] <= right:
                cash += p.sell(date, p.targets[-1], p.qty, "target_final")
    p.age += 1
    if p.qty and p.age >= CONFIG["max_holding_sessions"]:
        cash += p.sell(date, bar["close"], p.qty, "max_holding_close")
    if p.qty:
        p.peak = max(p.peak, bar["high"])
        candidate = p.stop
        if p.partial:
            candidate = max(candidate, p.entry)
        if p.policy == "uniform" and p.partial:
            width = min(0.022, max(0.012, 0.8 * p.atr / p.entry))
            candidate = max(candidate, p.peak * (1 - width))
        if p.policy == "family" and (p.signal["family"] == "trend_pullback" or
                (p.signal["family"] == "breakout" and p.partial)):
            pivot = (frame or {}).get("confirmedLow")
            if pivot and pivot["knownAt"] <= date and pivot["price"] < bar["close"]:
                candidate = max(candidate, pivot["price"])
        # A close below a newly chosen trailing stop cannot be sold retroactively.
        # Keep the stop for the following open, where gap processing handles it.
        p.stop = candidate
    return cash


def value_position(p, close):
    return p.qty * close * (1 - p.slip) * (1 - p.fee)


def record(p, close):
    marked = value_position(p, close)
    pnl = p.receipts + marked - p.cost
    remaining_basis = p.cost * p.qty / p.original_qty
    initial_risk = p.cost - p.original_qty * p.initial_stop * (1 - p.slip) * (1 - p.fee)
    return {"code": p.code, "family": p.signal["family"], "kind": p.signal["kind"],
            "event_id": p.signal["event_id"], "signal_date": p.signal["signal_date"],
            "entry_date": p.date, "entry": p.entry, "qty": p.original_qty,
            "remaining_qty": p.qty, "entry_cost": p.cost, "receipts": p.receipts,
            "marked_value": marked, "net_pnl": pnl, "net_r": pnl / initial_risk,
            "realized_net_pnl": p.receipts - (p.cost - remaining_basis),
            "unrealized_net_pnl": marked - remaining_basis,
            "initial_risk": initial_risk, "fills": p.fills}


def aggregates(rows):
    pnl = sum(t["net_pnl"] for t in rows)
    positive = sum(max(0, t["net_pnl"]) for t in rows)
    negative = -sum(min(0, t["net_pnl"]) for t in rows)
    return {"trades": len(rows), "open_trades": sum(t["remaining_qty"] > 0 for t in rows),
            "net_pnl": pnl, "win_rate": sum(t["net_pnl"] > 0 for t in rows) / len(rows) if rows else None,
            "realized_net_pnl": sum(t["realized_net_pnl"] for t in rows),
            "unrealized_net_pnl": sum(t["unrealized_net_pnl"] for t in rows),
            "mean_net_r": sum(t["net_r"] for t in rows) / len(rows) if rows else None,
            "profit_factor": positive / negative if negative else None}


def prepare(history, tape):
    bars = {code: {b["date"]: b for b in history[code]} for code in tape["frames"]}
    frames = {code: {f["date"]: f for f in rows} for code, rows in tape["frames"].items()}
    calendar = sorted({date for series in bars.values() for date in series
                       if tape["start"] <= date <= tape["cutoff"]})
    before = max(date for series in bars.values() for date in series if date < tape["start"])
    previous = dict(zip(calendar, [before] + calendar[:-1]))
    candidates = {}
    for date in calendar:
        values = []
        for code, series in frames.items():
            prior = series.get(previous[date])
            if not prior or date not in bars[code]:
                continue
            for signal in prior["signals"]:
                if signal["signal_date"] != previous[date] or signal.get("known_at", previous[date]) > previous[date]:
                    raise ValueError("non-causal signal")
                values.append((code, signal, prior))
        candidates[date] = sorted(values, key=lambda x: (-x[1]["rank"], -x[1]["turnover"], x[0]))
    return bars, frames, calendar, candidates


def simulate(prepared, policy, fee_bps, slip_bps, path):
    bars, frames, calendar, candidates = prepared
    fee, slip = fee_bps / 10000, slip_bps / 10000
    cash = float(CONFIG["initial_cash"])
    positions, all_positions, seen = {}, [], set()
    equity = cash
    curve, rejects, last_close, last_date = [], Counter(), {}, {}
    for date in calendar:
        spendable = cash
        for code, signal, prior in candidates[date]:
            key = (code, signal["event_id"], signal["signal_date"])
            if key in seen:
                rejects["duplicate_event"] += 1
                continue
            seen.add(key)
            if code in positions:
                rejects["already_held"] += 1
                continue
            if len(positions) >= CONFIG["max_positions"]:
                rejects["position_capacity"] += 1
                continue
            geo, reason = entry_geometry(signal, bars[code][date], fee, slip)
            if reason:
                rejects[reason] += 1
                continue
            qty = math.floor(min(spendable / geo["unit_cost"], CONFIG["max_notional"] / geo["entry"],
                                 equity * CONFIG["equity_risk_fraction"] / geo["unit_risk"]))
            if qty <= 0:
                rejects["cash_or_whole_share"] += 1
                continue
            p = create_position(code, signal, prior, bars[code][date], policy, fee, slip, qty)
            cash -= p.cost
            spendable -= p.cost
            positions[code] = p
            all_positions.append(p)
        for code, p in list(positions.items()):
            bar = bars[code].get(date)
            if bar:
                cash += advance(p, bar, frames[code].get(date), path)
                last_close[code] = bar["close"]
                last_date[code] = date
            else:
                rejects["held_missing_session_mark_carried"] += 1
            if not p.qty:
                del positions[code]
        if cash < -1e-6:
            raise AssertionError("negative cash")
        marked = sum(value_position(p, last_close[code]) for code, p in positions.items())
        equity = cash + marked
        curve.append({"date": date, "cash": cash, "holdings": marked, "equity": equity,
                      "positions": len(positions)})
    trades = [record(p, last_close[p.code]) for p in all_positions]
    stale_value = sum(value_position(p, last_close[code]) for code, p in positions.items()
                      if last_date[code] < calendar[-1])
    summary = aggregates(trades)
    reconciliation = equity - CONFIG["initial_cash"] - summary["net_pnl"]
    if abs(reconciliation) > 1e-5:
        raise AssertionError(f"cash/lot ledger mismatch {reconciliation}")
    peak = float(CONFIG["initial_cash"])
    drawdown = 0.0
    for point in curve:
        peak = max(peak, point["equity"])
        drawdown = min(drawdown, point["equity"] / peak - 1)
    monthly = {}
    last = float(CONFIG["initial_cash"])
    for month in sorted({p["date"][:6] for p in curve}):
        closing = [p for p in curve if p["date"].startswith(month)][-1]["equity"]
        monthly[month] = {"net_pnl": closing - last, "return_pct": 100 * (closing / last - 1)}
        last = closing
    return {"policy": policy, "fee_bps": fee_bps, "slip_bps": slip_bps, "path": path,
            **summary, "return_pct": 100 * (equity / CONFIG["initial_cash"] - 1),
            "max_drawdown_pct": 100 * drawdown, "ending_equity": equity,
            "stale_open_value": stale_value,
            "stale_zero_value_return_pct": 100 * ((equity - stale_value) / CONFIG["initial_cash"] - 1),
            "monthly": monthly, "rejections": dict(rejects), "ledger_error": reconciliation,
            "by_family": {k: aggregates([t for t in trades if t["family"] == k]) for k in CONFIG["family"]},
            "curve": curve, "trades_detail": trades}


def paired_exits(prepared, fee_bps=10, slip_bps=10, path="low_first"):
    bars, frames, calendar, candidates = prepared
    fee, slip = fee_bps / 10000, slip_bps / 10000
    pairs, rejects = [], Counter()
    for i, date in enumerate(calendar):
        for code, signal, prior in candidates[date]:
            geo, reason = entry_geometry(signal, bars[code][date], fee, slip)
            if reason:
                rejects[reason] += 1
                continue
            # Two shares permits exactly matched half exits; R normalizes size.
            pair = {"code": code, "date": date, "setup_family": signal["family"]}
            for policy in ("uniform", "family"):
                p = create_position(code, signal, prior, bars[code][date], policy, fee, slip, 2)
                last = bars[code][date]["close"]
                for later in calendar[i:]:
                    bar = bars[code].get(later)
                    if not bar:
                        continue
                    last = bar["close"]
                    advance(p, bar, frames[code].get(later), path)
                    if not p.qty:
                        break
                pair[policy] = record(p, last)["net_r"]
            pair["delta_r"] = pair["family"] - pair["uniform"]
            pairs.append(pair)
    return {"fee_bps": fee_bps, "slip_bps": slip_bps, "path": path, "count": len(pairs),
            "mean_delta_r": sum(p["delta_r"] for p in pairs) / len(pairs) if pairs else None,
            "better": sum(p["delta_r"] > 1e-9 for p in pairs),
            "worse": sum(p["delta_r"] < -1e-9 for p in pairs),
            "equal": sum(abs(p["delta_r"]) <= 1e-9 for p in pairs),
            "by_family": {k: {"count": sum(p["setup_family"] == k for p in pairs),
                "mean_delta_r": (sum(p["delta_r"] for p in pairs if p["setup_family"] == k) /
                     sum(p["setup_family"] == k for p in pairs)) if any(p["setup_family"] == k for p in pairs) else None}
                for k in CONFIG["family"]}, "rejections": dict(rejects), "pairs": pairs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", type=Path)
    parser.add_argument("--tape", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--freeze-config", type=Path)
    args = parser.parse_args()
    if args.freeze_config:
        args.freeze_config.write_text(json.dumps(CONFIG, ensure_ascii=False, indent=2), encoding="utf-8")
        print(digest(args.freeze_config))
        return
    with gzip.open(args.history, "rt", encoding="utf-8") as stream:
        history = json.load(stream)
    tape = json.loads(args.tape.read_text(encoding="utf-8"))
    if tape["input_sha256"] != digest(args.history):
        raise ValueError("history/tape identity mismatch")
    prepared = prepare(history["histories"], tape)
    runs = [simulate(prepared, policy, fee, slip, path)
            for fee, slip in CONFIG["cost_scenarios_bps_each_side"]
            for path in CONFIG["paths"] for policy in ("uniform", "family")]
    pairs = [paired_exits(prepared, path=path) for path in CONFIG["paths"]]
    eligibility = defaultdict(Counter)
    for date, values in prepared[3].items():
        for code, signal, _ in values:
            _, reason = entry_geometry(signal, prepared[0][code][date], .001, .001)
            eligibility[signal["family"]][reason or "eligible"] += 1
    discontinuities = [{"code": code, "date": b["date"], "gap_pct": 100 * (b["open"] / a["close"] - 1)}
        for code, values in history["histories"].items() for a, b in zip(values, values[1:])
        if abs(b["open"] / a["close"] - 1) > .35]
    flagged_codes = {v["code"] for v in discontinuities}
    for run in runs:
        run["discontinuity_codes_trades"] = aggregates([t for t in run["trades_detail"] if t["code"] in flagged_codes])
    result = {"config": CONFIG, "sources": {str(p): digest(p) for p in (args.history, args.tape, Path(__file__))},
              "start": tape["start"], "cutoff": tape["cutoff"], "codes": len(tape["frames"]),
              "sessions": len(prepared[2]), "candidate_events": sum(map(len, prepared[3].values())),
              "signal_policy": tape.get("policy", {}),
              "excluded": tape["excluded"], "export_warnings": history["warnings"],
              "price_discontinuities_over_35pct": discontinuities,
              "eligibility_basic_cost_before_capacity": dict(eligibility),
              "runs": runs, "paired_exits": pairs}
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"codes": result["codes"], "sessions": result["sessions"], "candidate_events": result["candidate_events"],
                      "runs": [{k: r[k] for k in ("policy", "fee_bps", "slip_bps", "path", "trades", "net_pnl", "return_pct", "max_drawdown_pct")} for r in runs]}, indent=2))


if __name__ == "__main__":
    main()
