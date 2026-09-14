from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.strategy_parameters.promotion_policy import (
    canonical_fingerprint,
    write_json_atomic,
)
from scripts.run_trading_parameter_harness import run_holdings_goal_scenarios


def _goal_summary(goal: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: goal.get(key)
        for key in (
            "status",
            "checkpoint_date",
            "observed_sessions",
            "target_min_krw",
            "target_max_krw",
            "checkpoint_holdings_krw",
            "checkpoint_holdings_by_scope_krw",
            "shortfall_krw",
            "checkpoint_cash_krw",
            "checkpoint_reserved_cash_krw",
            "checkpoint_total_equity_krw",
            "checkpoint_adaptive_target_krw",
            "buy_block_reasons",
            "advisory_only",
            "orders_authorized",
            "forced_buy",
            "forced_sell",
        )
    }


def _daily_goal_records(
    scenario: Mapping[str, Any],
    goal: Mapping[str, Any],
) -> list[dict[str, Any]]:
    reasons_by_date: dict[str, dict[str, int]] = {}
    for event in scenario.get("events") or []:
        if not isinstance(event, Mapping) or event.get("event") not in {
            "buy_blocked",
            "research_intent_blocked",
        }:
            continue
        session_date = str(event.get("date") or "")
        reason = str(event.get("reason") or "unknown")
        counts = reasons_by_date.setdefault(session_date, {})
        counts[reason] = counts.get(reason, 0) + 1
    for session_date, reasons in dict(
        scenario.get("modeled_buy_block_reasons") or {}
    ).items():
        counts = reasons_by_date.setdefault(str(session_date), {})
        for reason in reasons:
            text = str(reason or "unknown")
            counts[text] = counts.get(text, 0) + 1

    target_min = float(goal["target_min_krw"])
    target_max = float(goal["target_max_krw"])
    records = []
    for session in scenario.get("sessions") or []:
        if not isinstance(session, Mapping):
            continue
        holdings = float(session.get("market_value") or 0)
        allocation = session.get("allocation_cap_evidence")
        adaptive_target = None
        if isinstance(allocation, Mapping):
            adaptive_target = round(
                float(allocation.get("allocation_capital_krw") or 0)
                * float(allocation.get("target_exposure_ratio") or 0),
                2,
            )
        session_date = str(session.get("date") or "")
        records.append(
            {
                "date": session_date,
                "holdings_krw": holdings,
                "holdings_by_scope_krw": dict(
                    session.get("market_value_by_scope") or {}
                ),
                "target_min_krw": target_min,
                "target_max_krw": target_max,
                "shortfall_krw": max(0.0, target_min - holdings),
                "adaptive_target_krw": adaptive_target,
                "cash_krw": session.get("cash"),
                "reserved_cash_krw": session.get("reserved_cash"),
                "total_equity_krw": session.get("equity"),
                "buy_block_reasons": dict(
                    sorted(reasons_by_date.get(session_date, {}).items())
                ),
            }
        )
    return records


def build_deployment_holdings_goal_check(
    *,
    source_commit: str,
) -> dict[str, Any]:
    structural = run_holdings_goal_scenarios()
    scenarios: dict[str, Any] = {}
    integrity_failures: list[str] = []
    for name, scenario in structural["scenarios"].items():
        if scenario.get("completeness") is not True:
            integrity_failures.append(f"{name}:account_replay_incomplete")
        goal = scenario.get("goal")
        if not isinstance(goal, Mapping):
            integrity_failures.append(f"{name}:holdings_goal_missing")
            continue
        scenarios[name] = {
            **_goal_summary(goal),
            "daily_records": _daily_goal_records(scenario, goal),
        }
        if any(
            goal.get(field) is not False
            for field in ("orders_authorized", "forced_buy", "forced_sell")
        ):
            integrity_failures.append(f"{name}:replay_order_authority_invalid")

    capacities = structural.get("position_capacities")
    if structural.get("scope") != "combined_shortterm_longterm_capacity_stress":
        integrity_failures.append("combined_replay_scope_missing")
    if not isinstance(capacities, Mapping) or set(capacities) != {
        "shortterm",
        "longterm",
    }:
        integrity_failures.append("combined_lane_capacities_missing")
    strong = scenarios.get("strong_cash_start") or {}
    strong_by_scope = strong.get("checkpoint_holdings_by_scope_krw") or {}
    if strong.get("status") != "within_goal":
        integrity_failures.append("strong_combined_capacity_does_not_reach_goal_range")
    if any(float(strong_by_scope.get(scope) or 0) <= 0 for scope in ("shortterm", "longterm")):
        integrity_failures.append("strong_combined_capacity_did_not_use_both_lanes")
    if structural.get("orders_authorized") is not False:
        integrity_failures.append("replay_must_not_authorize_orders")

    result = {
        "schema_version": "deployment-holdings-goal-check-v2",
        "source_commit": source_commit,
        "status": "failed" if integrity_failures else "ok",
        "deployment_admission": "block" if integrity_failures else "pass",
        "goal_outcome_blocks_deployment": False,
        "orders_authorized": False,
        "forced_buy": False,
        "forced_sell": False,
        "config_fingerprint": structural.get("config_fingerprint"),
        "position_capacity": structural.get("position_capacity"),
        "position_capacities": capacities,
        "structural_replay": {
            "scope": structural.get("scope"),
            "scenarios": scenarios,
            "limitations": structural.get("limitations"),
        },
        "integrity_failures": sorted(set(integrity_failures)),
    }
    result["receipt_fingerprint"] = canonical_fingerprint(result)
    return result


def _source_commit(project_root: Path) -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=project_root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check the advisory combined holdings goal without placing orders."
    )
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = build_deployment_holdings_goal_check(
        source_commit=_source_commit(args.project_root.resolve()),
    )
    write_json_atomic(args.output, result)
    print(
        json.dumps(
            {
                "status": result["status"],
                "deployment_admission": result["deployment_admission"],
                "receipt_fingerprint": result["receipt_fingerprint"],
                "output": str(args.output),
            },
            ensure_ascii=False,
        )
    )
    return 1 if result["deployment_admission"] == "block" else 0


if __name__ == "__main__":
    raise SystemExit(main())
