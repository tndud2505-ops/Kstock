from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.execution.execution_cost_learning import build_execution_cost_report
from domains.strategy_parameters.operator_canary import (
    build_operator_canary_promotion_report,
    load_internal_canary_policy,
)
from domains.strategy_parameters.promotion_policy import write_json_atomic
from domains.strategy_parameters.selection_artifact import file_fingerprint
from scripts.run_shortterm_internal_parameter_shadow import _load_base
from scripts.run_shortterm_internal_walkforward_shadow import (
    evaluate_sealed_oos,
    prepare_development_lock,
)


KST = timezone(timedelta(hours=9))
DEFAULT_BASE = ROOT / "cache" / "public_shortterm_simulation_base.json"
DEFAULT_ORDERS = ROOT / "cache" / "orders.json"
DEFAULT_POLICY = ROOT / "config" / "internal_parameter_canary_policy.json"
DEFAULT_OUTPUT_ROOT = ROOT / "cache" / "strategy-parameter-internal-canary"


def _load_orders(path: Path) -> list[dict[str, Any]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return []
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("orders journal is unreadable") from exc
    rows = payload.get("orders") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise ValueError("orders journal must contain an orders array")
    return [dict(row) for row in rows if isinstance(row, dict)]


def run_weekly_internal_canary(
    *,
    base_payload: dict[str, Any],
    orders: list[dict[str, Any]],
    policy: dict[str, Any],
    receipt_store: Path,
    generated_at: str,
    source_base_file_fingerprint: str,
) -> dict[str, Any]:
    execution_cost = build_execution_cost_report(
        orders,
        generated_at=generated_at,
    )
    development_lock = prepare_development_lock(
        base_payload,
        round_trip_cost_bps=float(execution_cost["effective_round_trip_cost_bps"]),
        source_base_file_fingerprint=source_base_file_fingerprint,
    )
    sealed_oos = evaluate_sealed_oos(
        base_payload,
        development_lock,
        receipt_store=receipt_store,
        development_gate_override_id=str(policy.get("approval_id") or ""),
    )
    promotion = build_operator_canary_promotion_report(
        development_lock=development_lock,
        sealed_oos_report=sealed_oos,
        execution_cost_report=execution_cost,
        policy=policy,
    )
    return {
        "schema_version": "weekly-internal-parameter-canary-v2",
        "generated_at": generated_at,
        "development_lock": development_lock,
        "sealed_oos_report": sealed_oos,
        "execution_cost_report": execution_cost,
        **promotion,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run the bounded weekly internal-parameter live canary research job."
    )
    parser.add_argument("--shortterm-base", type=Path, default=DEFAULT_BASE)
    parser.add_argument("--orders", type=Path, default=DEFAULT_ORDERS)
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--session-date")
    args = parser.parse_args()

    now = datetime.now(KST)
    session_date = str(args.session_date or now.date().isoformat())
    output_root = args.output_root.resolve()
    receipt_store = output_root / "oos-receipts"
    output_root.mkdir(parents=True, exist_ok=True)
    base_file_fingerprint = file_fingerprint(args.shortterm_base)
    if (
        base_file_fingerprint is None
        or len(base_file_fingerprint) != 64
        or any(
            character not in "0123456789abcdef"
            for character in base_file_fingerprint
        )
    ):
        raise ValueError("short-term base file fingerprint is invalid")
    report = run_weekly_internal_canary(
        base_payload=_load_base(args.shortterm_base),
        orders=_load_orders(args.orders),
        policy=load_internal_canary_policy(args.policy),
        receipt_store=receipt_store,
        generated_at=now.isoformat(timespec="seconds"),
        source_base_file_fingerprint=base_file_fingerprint,
    )
    dated_output = output_root / f"{session_date}.json"
    latest_output = output_root / "latest.json"
    write_json_atomic(dated_output, report)
    write_json_atomic(latest_output, report)
    print(
        json.dumps(
            {
                "ok": report["automatic_promotion"]["live_apply_allowed"] is True,
                "status": report["automatic_promotion"]["status"],
                "live_apply_allowed": report["automatic_promotion"]["live_apply_allowed"],
                "orders_authorized": False,
                "output": str(latest_output),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
