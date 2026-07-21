from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts import today_real_trade_check

DEFAULT_LONGTERM_OUTPUT = PROJECT_ROOT / "output" / "longterm_close_refresh_latest.json"


def _load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError(f"JSON object expected: {path}")
    return payload


def _assess_longterm_lane(output_path: Path) -> dict[str, Any]:
    blockers: list[str] = []
    warnings: list[str] = []

    output_exists = output_path.exists()
    if not output_exists:
        blockers.append(f"longterm output is missing: {output_path}")
        return {
            "automation_ready": False,
            "live_order_ready": False,
            "mode": "missing",
            "output_exists": False,
            "paper_only": None,
            "order_enabled": None,
            "autotrade_eligible": None,
            "live_trading_approved": None,
            "freshness_status": None,
            "primary_scenario_id": None,
            "blockers": blockers,
            "warnings": warnings,
        }

    payload = _load_json(output_path)
    paper_only = bool(payload.get("paper_only"))
    order_enabled = bool(payload.get("order_enabled"))
    autotrade_eligible = bool(payload.get("autotrade_eligible"))
    live_trading_approved = bool(payload.get("live_trading_approved"))
    freshness_status = payload.get("freshness_status")
    strategy_scope = str(payload.get("strategy_scope") or "unknown")
    engine_state = str(payload.get("engine_state") or "unknown")
    is_active = bool(payload.get("is_active"))

    automation_ready = True
    if freshness_status not in {None, "fresh"}:
        automation_ready = False
        blockers.append(f"longterm freshness_status is not fresh: {freshness_status}")
    if not is_active:
        automation_ready = False
        blockers.append("longterm engine is not active.")
    if engine_state not in {"READY_FOR_NEXT_SESSION", "RUNNING", "SCHEDULED", "PAUSED"}:
        warnings.append(f"longterm engine state should be reviewed: {engine_state}")
    if paper_only:
        automation_ready = False
        blockers.append("longterm lane is still paper_only.")

    live_order_ready = order_enabled and autotrade_eligible and live_trading_approved and not paper_only and is_active
    if not live_order_ready:
        blockers.append(
            "longterm lane is not live-order ready "
            f"(strategy_scope={strategy_scope}, engine_state={engine_state}, is_active={is_active}, paper_only={paper_only}, "
            f"order_enabled={order_enabled}, autotrade_eligible={autotrade_eligible}, "
            f"live_trading_approved={live_trading_approved})"
        )

    return {
        "automation_ready": automation_ready,
        "live_order_ready": live_order_ready,
        "mode": strategy_scope,
        "engine_state": engine_state,
        "is_active": is_active,
        "output_exists": True,
        "paper_only": paper_only,
        "order_enabled": order_enabled,
        "autotrade_eligible": autotrade_eligible,
        "live_trading_approved": live_trading_approved,
        "freshness_status": freshness_status,
        "primary_scenario_id": payload.get("primary_scenario_id"),
        "blockers": blockers,
        "warnings": warnings[:10],
    }


def _classify_shortterm_blockers(blockers: list[str], harness: dict[str, Any]) -> dict[str, list[str]]:
    structural: list[str] = []
    morning_recheck: list[str] = []
    other: list[str] = []

    structural_tokens = (
        "Running API signature version does not match local source",
        "Running API runtime source hashes do not match the local workspace source.",
        "Startup launcher is missing",
        "Startup launcher does not point",
        "Owner loop log is stale",
        "Owner loop process is not running",
        "Multiple owner loop processes are running",
    )
    morning_tokens = (
        "auth_status=",
        "server_mode=",
        "Account overview/authentication is not ready yet.",
        "Account financial snapshot is incomplete.",
        "A fresh live account sync is required before real trading.",
        "스캔 스냅샷이 오래되었습니다",
        "Candidate scan is older than 180 minutes.",
        "candidate snapshot is older than 180 minutes.",
        "Kiwoom login is required.",
        "Kiwoom primary order/API session is not connected.",
        "A live server session is required for real trading.",
        "External Kiwoom Gateway is not connected.",
        "External Kiwoom Gateway live order submission is not enabled.",
        "스캔 데이터가 오래되었습니다",
    )

    for blocker in blockers:
        if any(token in blocker for token in structural_tokens):
            structural.append(blocker)
        elif any(token in blocker for token in morning_tokens):
            morning_recheck.append(blocker)
        else:
            other.append(blocker)

    if harness.get("owner_loop_process_is_stale"):
        structural.append(
            "The running owner loop process predates the current run_kiwoom_auto_prepare_forever.ps1 file."
        )

    return {
        "structural": structural,
        "morning_recheck": morning_recheck,
        "other": other,
    }


def _derive_automatic_recovery_paths(morning_recheck_blockers: list[str]) -> list[str]:
    recovery_paths: list[str] = []

    if any("auth_status=" in blocker or "Account overview/authentication is not ready yet." in blocker for blocker in morning_recheck_blockers):
        recovery_paths.append("Owner loop account prepare plus the 09:12 readiness check will retry account/auth readiness before the opening start chain.")

    if any("Candidate scan is older than 180 minutes." in blocker or "스캔 스냅샷이 오래되었습니다" in blocker for blocker in morning_recheck_blockers):
        recovery_paths.append("The 08:40 premarket prepare and 09:05 opening full scan steps refresh the candidate snapshot before buy-window automation.")

    if any("External Kiwoom Gateway live order submission is not enabled." in blocker for blocker in morning_recheck_blockers):
        recovery_paths.append("The 09:15 watchdog calls conditional_real_autotrade_start, which can auto-arm Gateway live orders when the account and gateway are ready.")

    if any("A fresh live account sync is required before real trading." in blocker for blocker in morning_recheck_blockers):
        recovery_paths.append("The opening chain keeps refreshing account/gateway state so live sync readiness can recover before the final pre-live verification bundle.")

    return recovery_paths


def build_go_no_go_report(
    *,
    base_url: str = today_real_trade_check.DEFAULT_BASE_URL,
    cache_dir: Path | str = PROJECT_ROOT / "cache",
    timeout: float = today_real_trade_check.DEFAULT_TIMEOUT,
    longterm_output: Path | str = DEFAULT_LONGTERM_OUTPUT,
) -> dict[str, Any]:
    shortterm = today_real_trade_check.build_report(
        base_url=base_url,
        cache_dir=Path(cache_dir),
        timeout=timeout,
    )
    longterm = _assess_longterm_lane(Path(longterm_output))
    harness = shortterm.harness_summary
    shortterm_harness_ready = bool(
        harness.get("startup_launcher_exists")
        and harness.get("startup_launcher_bootstrap_ok")
        and harness.get("owner_loop_log_exists")
        and harness.get("owner_loop_log_recent")
    )
    blocker_classes = _classify_shortterm_blockers(shortterm.blockers, harness)
    structural_blockers = blocker_classes["structural"]
    morning_recheck_blockers = blocker_classes["morning_recheck"]
    other_blockers = blocker_classes["other"]
    automatic_recovery_paths = _derive_automatic_recovery_paths(morning_recheck_blockers)

    blockers = []
    blockers.extend([f"shortterm: {item}" for item in shortterm.blockers])
    blockers.extend([f"longterm: {item}" for item in longterm["blockers"]])
    warnings = []
    warnings.extend([f"shortterm: {item}" for item in shortterm.warnings])
    warnings.extend([f"longterm: {item}" for item in longterm["warnings"]])

    automation_structure_ready = bool(
        shortterm_harness_ready
        and not structural_blockers
        and not other_blockers
        and longterm["automation_ready"]
    )
    needs_morning_recheck = bool(morning_recheck_blockers)
    tomorrow_automation_ready = bool(
        automation_structure_ready
        and not needs_morning_recheck
    )
    dual_live_order_ready = bool(tomorrow_automation_ready and longterm["live_order_ready"])

    recommended_actions: list[str] = []
    if harness.get("owner_loop_process_is_stale"):
        recommended_actions.append("Run scripts\\restart_auto_prepare_loop.ps1 before the next session so the latest harness fixes are loaded.")
    if any("Running API signature version does not match local source" in blocker for blocker in structural_blockers):
        recommended_actions.append("Restart the API runtime safely when session_guard allows so runtime-v4 is actually loaded.")
    if morning_recheck_blockers:
        recommended_actions.append("Re-run the pre-live full verification bundle shortly before market open after account prepare refresh.")

    return {
        "automation_structure_ready": automation_structure_ready,
        "needs_morning_recheck": needs_morning_recheck,
        "tomorrow_automation_ready": tomorrow_automation_ready,
        "dual_live_order_ready": dual_live_order_ready,
        "shortterm": {
            "live_trade_ready": shortterm.trade_available,
            "automation_harness_ready": shortterm_harness_ready,
            "blocker_count": len(shortterm.blockers),
            "warning_count": len(shortterm.warnings),
            "structural_blockers": structural_blockers,
            "morning_recheck_blockers": morning_recheck_blockers,
            "other_blockers": other_blockers,
            "automatic_recovery_paths": automatic_recovery_paths,
            "harness_summary": harness,
            "blockers": shortterm.blockers,
            "warnings": shortterm.warnings,
        },
        "longterm": longterm,
        "blockers": blockers,
        "warnings": warnings,
        "recommended_actions": recommended_actions,
    }


def render_report(report: dict[str, Any]) -> str:
    shortterm = report["shortterm"]
    longterm = report["longterm"]
    harness = shortterm["harness_summary"]
    lines = [
        f"Automation structure ready: {'yes' if report['automation_structure_ready'] else 'no'}",
        f"Needs morning recheck: {'yes' if report['needs_morning_recheck'] else 'no'}",
        f"Tomorrow automation ready: {'yes' if report['tomorrow_automation_ready'] else 'no'}",
        f"Dual live-order ready: {'yes' if report['dual_live_order_ready'] else 'no'}",
        "",
        "Short-term lane:",
        (
            f"- live_trade_ready={shortterm['live_trade_ready']} "
            f"automation_harness_ready={shortterm['automation_harness_ready']} "
            f"blockers={shortterm['blocker_count']} warnings={shortterm['warning_count']}"
        ),
        (
            f"- structural_blockers={len(shortterm['structural_blockers'])} "
            f"morning_recheck_blockers={len(shortterm['morning_recheck_blockers'])} "
            f"other_blockers={len(shortterm['other_blockers'])}"
        ),
        (
            f"- startup_launcher={harness.get('startup_launcher_exists')} "
            f"owner_loop_recent={harness.get('owner_loop_log_recent')} "
            f"owner_loop_stale={harness.get('owner_loop_process_is_stale')} "
            f"longterm_scripts_ready={harness.get('longterm_scripts_ready')}"
        ),
        "",
        "Long-term lane:",
        (
            f"- automation_ready={longterm['automation_ready']} "
            f"live_order_ready={longterm['live_order_ready']} mode={longterm['mode']}"
        ),
        (
            f"- paper_only={longterm['paper_only']} order_enabled={longterm['order_enabled']} "
            f"autotrade_eligible={longterm['autotrade_eligible']} "
            f"live_trading_approved={longterm['live_trading_approved']}"
        ),
        "",
        "Blockers:" if report["blockers"] else "Blockers: none",
    ]
    lines.extend([f"- {item}" for item in report["blockers"]])
    lines.append("")
    lines.append("Warnings:" if report["warnings"] else "Warnings: none")
    lines.extend([f"- {item}" for item in report["warnings"]])
    lines.append("")
    lines.append("Automatic morning recovery paths:" if shortterm["automatic_recovery_paths"] else "Automatic morning recovery paths: none")
    lines.extend([f"- {item}" for item in shortterm["automatic_recovery_paths"]])
    lines.append("")
    lines.append("Recommended actions:" if report["recommended_actions"] else "Recommended actions: none")
    lines.extend([f"- {item}" for item in report["recommended_actions"]])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Summarize tomorrow automation go/no-go for short-term and long-term lanes.")
    parser.add_argument("--base-url", default=today_real_trade_check.DEFAULT_BASE_URL, help=f"API base URL (default: {today_real_trade_check.DEFAULT_BASE_URL})")
    parser.add_argument("--cache-dir", default=str(PROJECT_ROOT / "cache"), help="cache directory path")
    parser.add_argument("--timeout", type=float, default=today_real_trade_check.DEFAULT_TIMEOUT, help="HTTP timeout seconds")
    parser.add_argument("--longterm-output", default=str(DEFAULT_LONGTERM_OUTPUT), help="long-term close refresh summary path")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    args = parser.parse_args(argv)

    report = build_go_no_go_report(
        base_url=args.base_url,
        cache_dir=Path(args.cache_dir),
        timeout=args.timeout,
        longterm_output=Path(args.longterm_output),
    )
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_report(report))
    return 0 if report["tomorrow_automation_ready"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
