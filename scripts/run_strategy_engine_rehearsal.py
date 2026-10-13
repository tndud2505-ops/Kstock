"""Synthetic, credential-free engine wiring exercise; never a live trading runner."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def fixture():
    return {
        "purpose": "synthetic-paper-engine-wiring", "now": "2026-10-13T09:16:00+09:00",
        "initial_cash": 4_000_000, "quote": 1000, "fixture_order_cap": 100_000,
        "legacy": {"code": "005930", "name": "synthetic", "group_key": "fixture",
                   "entry_min": 995, "entry_max": 1005, "stop_loss": 950,
                   "target_1": 1120, "target_2": 1200, "risk_reward_1": 2.4,
                   "trade_setup": "pullback", "total_score": 70,
                   "suggested_position_pct": 12, "atr": 2, "vol_ratio": 1},
        "chart": {"code": "000660", "name": "synthetic", "group_key": "fixture-chart",
                  "total_score": 70, "atr": 2,
                  "chart_signal": {"family": "breakout", "event_id": "fixture-breakout",
                      "kind": "descending_triangle", "signal_date": "20261012",
                      "known_at": "20261012", "stop": 950, "boundary": 980,
                      "reference_close": 1000, "targets": [1120, 1200],
                      "projected_target": 1200, "rank": 65, "turnover": 100000000}},
    }


def write(path, data):
    path = Path(path)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("fixture", "legacy", "chart", "executor"))
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--legacy", type=Path)
    parser.add_argument("--chart", type=Path)
    args = parser.parse_args()
    if args.role == "fixture":
        write(args.input, fixture())
        return
    data = json.loads(args.input.read_text(encoding="utf-8"))
    # This lane accepts only its versioned synthetic fixture, never user account data.
    if data != fixture():
        raise ValueError("not the synthetic wiring fixture")
    digest = hashlib.sha256(args.input.read_bytes()).hexdigest()
    if args.role in ("legacy", "chart"):
        write(args.output / "decision.json", {"worker": args.role, "input_sha256": digest,
              "orders_authorized": False, "candidate": data[args.role]})
        return
    for role, path in (("legacy", args.legacy), ("chart", args.chart)):
        envelope = json.loads((path / "decision.json").read_text(encoding="utf-8"))
        if envelope != {"worker": role, "input_sha256": digest,
                        "orders_authorized": False, "candidate": data[role]}:
            raise ValueError("worker identity or input integrity mismatch")
    from domains.execution.strategy_paper_engine import PaperStrategyAccount
    from domains.execution.strategy_instance_ledger import LEGACY, CHART
    now = datetime.fromisoformat(data["now"])
    account = PaperStrategyAccount(args.output / "account", initial_cash=data["initial_cash"], now=now)
    try:
        if account.report()["fills"]:
            raise ValueError("completed paper run already exists; inspect its receipt")
        candidate, reason = account.chart_candidate(data["chart"], data["quote"], now=now)
        if reason:
            raise ValueError(reason)
        decisions = {}
        for owner, row in ((LEGACY, SimpleNamespace(**data["legacy"])), (CHART, candidate)):
            decisions[owner] = account.evaluate(owner, row, data["quote"], now=now,
                                                max_order_value=data["fixture_order_cap"])
            if not decisions[owner]["ok"]:
                raise ValueError(decisions[owner])
        entered = account.report()
        if {r["engine_id"] for r in entered["holdings"]} != {LEGACY, CHART}:
            raise ValueError("two strategy ownership was not preserved")
        wrong_owner = SimpleNamespace(**vars(candidate))
        wrong_owner.code = data["legacy"]["code"]
        collision = account.evaluate(CHART, wrong_owner, data["quote"], now=now)
        if collision.get("reason") != "strategy_owner_conflict":
            raise ValueError("cross-strategy ownership was not enforced")
        account.monitor({"005930": 1000, "000660": 1125}, now=now)
        partial = account.report()
        account.monitor({"005930": 1000, "000660": 1210}, now=now + timedelta(minutes=1))
        final = account.report()
        if [r["code"] for r in final["holdings"]] != ["005930"]:
            raise ValueError("chart exit affected legacy inventory")
    finally:
        account.close()
    restarted = PaperStrategyAccount(args.output / "account", initial_cash=50_000_000, now=now)
    try:
        if restarted.report() != final:
            raise ValueError("restart changed paper account")
    finally:
        restarted.close()
    write(args.output / "report.json", {
        "status": "passed", "orders_authorized": False, "input_sha256": digest,
        "purpose": data["purpose"], "fixture_order_cap": data["fixture_order_cap"],
        "limitations": ["synthetic candidates and quotes", "no live broker or market connection",
                        "immediate full fills", "no fees or slippage", "not strategy performance evidence"],
        "decisions": decisions, "entered": entered, "collision": collision,
        "partial": partial, "final": final, "restart_equal": True})


if __name__ == "__main__":
    main()
