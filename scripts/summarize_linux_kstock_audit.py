"""Print a compact, secret-free operator summary from the full AWS audit."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Mapping, Sequence


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, dict) else {}


def _text(value: object, fallback: str = "unknown") -> str:
    normalized = str(value or "").strip()
    return normalized if normalized else fallback


def _boolean(value: object) -> str:
    return "yes" if value is True else "no"


def summarize(report: Mapping[str, Any]) -> list[str]:
    readiness = _mapping(report.get("readiness"))
    services = _mapping(report.get("services"))
    auth = _mapping(services.get("account_auth_state"))
    autotrade = _mapping(report.get("autotrade"))
    monitoring = _mapping(report.get("position_monitoring"))
    longterm = _mapping(report.get("longterm"))
    evidence = _mapping(report.get("trade_evidence"))
    scheduler = _mapping(report.get("scheduler"))
    public_scheduler = _mapping(scheduler.get("public_pipeline_scheduler"))
    partitioned_research = _mapping(public_scheduler.get("last_partitioned_research"))
    critical = [str(item) for item in report.get("critical_failures", []) if str(item).strip()]
    warnings = [str(item) for item in report.get("warnings", []) if str(item).strip()]

    verdict = _text(report.get("verdict")).upper()
    auth_state = "ready" if auth.get("ok") is True else "not-ready"
    lines = [
        (
            f"KSTOCK audit={verdict} ready={_boolean(readiness.get('ready'))} "
            f"live-orders={_boolean(readiness.get('live_order_ready'))} auth={auth_state}"
        ),
        (
            f"runtime shortterm={_text(autotrade.get('engine_state'))} "
            f"longterm={_text(longterm.get('engine_state'))} "
            f"positions={monitoring.get('known_position_count', 'unknown')} "
            f"pending={monitoring.get('known_pending_order_count', 'unknown')} "
            f"orders-today={evidence.get('current_kst_session_submitted_intent_count', 'unknown')}"
        ),
    ]
    if critical:
        lines.append("critical=" + ",".join(critical))
    if warnings:
        lines.append("warnings=" + ",".join(warnings))
    if partitioned_research:
        research_symbols = partitioned_research.get(
            "universe_count",
            partitioned_research.get("selected_count", "unknown"),
        )
        lines.append(
            "partitioned-research "
            f"ok={_boolean(partitioned_research.get('ok'))} "
            f"status={_text(partitioned_research.get('status'))} "
            f"symbols={research_symbols} "
            "orders-authorized="
            f"{_boolean(partitioned_research.get('orders_authorized'))}"
        )
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        payload = json.loads(args.report.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"KSTOCK audit summary unavailable: {exc}")
        return 1
    if not isinstance(payload, dict):
        print("KSTOCK audit summary unavailable: report root is not an object")
        return 1
    print("\n".join(summarize(payload)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
