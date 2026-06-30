from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts import today_real_trade_check
from scripts import tomorrow_automation_go_no_go


DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "output" / "pre_live_full_verification_latest.json"
_KST = timezone(timedelta(hours=9))


def build_verification_bundle(
    *,
    base_url: str = today_real_trade_check.DEFAULT_BASE_URL,
    cache_dir: Path | str = PROJECT_ROOT / "cache",
    timeout: float = today_real_trade_check.DEFAULT_TIMEOUT,
    longterm_output: Path | str = tomorrow_automation_go_no_go.DEFAULT_LONGTERM_OUTPUT,
) -> dict[str, Any]:
    shortterm_report = today_real_trade_check.build_report(
        base_url=base_url,
        cache_dir=Path(cache_dir),
        timeout=timeout,
    )
    tomorrow_report = tomorrow_automation_go_no_go.build_go_no_go_report(
        base_url=base_url,
        cache_dir=Path(cache_dir),
        timeout=timeout,
        longterm_output=Path(longterm_output),
    )

    return {
        "generated_at": datetime.now(_KST).isoformat(),
        "base_url": base_url,
        "cache_dir": str(Path(cache_dir)),
        "longterm_output": str(Path(longterm_output)),
        "summary": {
            "shortterm_trade_available": shortterm_report.trade_available,
            "shortterm_blocker_count": len(shortterm_report.blockers),
            "shortterm_warning_count": len(shortterm_report.warnings),
            "automation_structure_ready": tomorrow_report["automation_structure_ready"],
            "needs_morning_recheck": tomorrow_report["needs_morning_recheck"],
            "tomorrow_automation_ready": tomorrow_report["tomorrow_automation_ready"],
            "dual_live_order_ready": tomorrow_report["dual_live_order_ready"],
            "longterm_automation_ready": tomorrow_report["longterm"]["automation_ready"],
            "longterm_live_order_ready": tomorrow_report["longterm"]["live_order_ready"],
        },
        "shortterm_readiness": {
            "trade_available": shortterm_report.trade_available,
            "blockers": shortterm_report.blockers,
            "warnings": shortterm_report.warnings,
            "harness_summary": shortterm_report.harness_summary,
            "automatic_recovery_paths": tomorrow_report["shortterm"]["automatic_recovery_paths"],
            "candidate_summary": shortterm_report.candidate_summary,
            "position_summary": shortterm_report.position_summary,
            "order_summary": shortterm_report.order_summary,
        },
        "tomorrow_go_no_go": tomorrow_report,
        "recommended_actions": tomorrow_report["recommended_actions"],
    }


def render_report(bundle: dict[str, Any]) -> str:
    summary = bundle["summary"]
    harness = bundle["shortterm_readiness"]["harness_summary"]
    recovery_paths = bundle["shortterm_readiness"].get("automatic_recovery_paths") or []
    recommended_actions = bundle.get("recommended_actions") or []
    lines = [
        "Pre-live verification bundle:",
        (
            f"- shortterm_trade_available={summary['shortterm_trade_available']} "
            f"shortterm_blockers={summary['shortterm_blocker_count']} "
            f"shortterm_warnings={summary['shortterm_warning_count']}"
        ),
        (
            f"- automation_structure_ready={summary['automation_structure_ready']} "
            f"needs_morning_recheck={summary['needs_morning_recheck']}"
        ),
        (
            f"- tomorrow_automation_ready={summary['tomorrow_automation_ready']} "
            f"dual_live_order_ready={summary['dual_live_order_ready']}"
        ),
        (
            f"- longterm_automation_ready={summary['longterm_automation_ready']} "
            f"longterm_live_order_ready={summary['longterm_live_order_ready']}"
        ),
        (
            f"- harness startup_launcher={harness.get('startup_launcher_exists')} "
            f"owner_loop_recent={harness.get('owner_loop_log_recent')} "
            f"owner_loop_stale={harness.get('owner_loop_process_is_stale')} "
            f"longterm_marker={harness.get('longterm_close_refresh_marker_exists')}"
        ),
        (
            f"- recovery evidence auto_arm_done={harness.get('morning_auto_arm_done_count')} "
            f"watchdog_started={harness.get('morning_watchdog_engine_started_count')} "
            f"safe_start_ok={harness.get('morning_watchdog_safe_start_ok_count')}"
        ),
    ]
    lines.append("Automatic morning recovery paths:" if recovery_paths else "Automatic morning recovery paths: none")
    lines.extend([f"- {item}" for item in recovery_paths])
    lines.append("Recommended actions:" if recommended_actions else "Recommended actions: none")
    lines.extend([f"- {item}" for item in recommended_actions])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the full pre-live verification bundle for short-term, long-term, and harness readiness.")
    parser.add_argument("--base-url", default=today_real_trade_check.DEFAULT_BASE_URL, help=f"API base URL (default: {today_real_trade_check.DEFAULT_BASE_URL})")
    parser.add_argument("--cache-dir", default=str(PROJECT_ROOT / "cache"), help="cache directory path")
    parser.add_argument("--timeout", type=float, default=today_real_trade_check.DEFAULT_TIMEOUT, help="HTTP timeout seconds")
    parser.add_argument("--longterm-output", default=str(tomorrow_automation_go_no_go.DEFAULT_LONGTERM_OUTPUT), help="long-term close refresh summary path")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PATH), help="bundle output path")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    args = parser.parse_args(argv)

    bundle = build_verification_bundle(
        base_url=args.base_url,
        cache_dir=Path(args.cache_dir),
        timeout=args.timeout,
        longterm_output=Path(args.longterm_output),
    )
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(bundle, ensure_ascii=False, indent=2))
    else:
        print(render_report(bundle))
        print(f"output: {output_path}")

    return 0 if bundle["summary"]["tomorrow_automation_ready"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
