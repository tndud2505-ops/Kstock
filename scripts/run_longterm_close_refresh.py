from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASE_URL = os.environ.get("KIWOM_API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "output" / "longterm_close_refresh_latest.json"


def request_json(method: str, path: str, *, base_url: str, timeout: float) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}{path}"
    body = b"{}" if method.upper() == "POST" else None
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=body, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {error.code}: {raw[:400]}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(str(error.reason)) from error
    payload = json.loads(raw) if raw.strip() else {}
    if not isinstance(payload, dict):
        raise RuntimeError(f"JSON object response expected from {path}")
    return payload


def build_refresh_report(refresh_payload: dict[str, Any], *, base_url: str) -> dict[str, Any]:
    board = refresh_payload.get("data") if isinstance(refresh_payload.get("data"), dict) else refresh_payload
    rebalance_plan = board.get("rebalance_plan") if isinstance(board.get("rebalance_plan"), dict) else {}
    warnings = [str(item) for item in list((board.get("readiness") or {}).get("blockers") or []) if str(item).strip()]
    return {
        "generated_at": board.get("last_updated_at") or board.get("generated_at"),
        "strategy_scope": str(board.get("strategy_scope") or "longterm"),
        "engine_state": str(board.get("engine_state") or ""),
        "is_active": bool(board.get("is_active")),
        "paper_only": bool(board.get("paper_only")),
        "order_enabled": bool(board.get("order_enabled")),
        "autotrade_eligible": bool(board.get("autotrade_eligible")),
        "live_trading_approved": bool(board.get("live_trading_approved")),
        "freshness_status": (board.get("readiness") or {}).get("freshness_status"),
        "board_generated_at": (board.get("readiness") or {}).get("board_generated_at"),
        "last_close_cycle_at": board.get("last_close_cycle_at"),
        "primary_scenario_id": rebalance_plan.get("scenario_id"),
        "primary_rebalance_interval": rebalance_plan.get("rebalance_interval"),
        "primary_selected_count": rebalance_plan.get("action_count"),
        "actionable_count": rebalance_plan.get("actionable_count"),
        "warnings": warnings[:10],
        "source": {
            "base_url": base_url,
            "path": "/api/longterm/run-close-cycle",
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Refresh the long-term close reevaluation board through the local API.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"API base URL (default: {DEFAULT_BASE_URL})")
    parser.add_argument("--timeout", type=float, default=180.0, help="HTTP timeout seconds")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PATH), help="refresh summary output path")
    args = parser.parse_args(argv)

    payload = request_json("POST", "/api/longterm/run-close-cycle", base_url=args.base_url, timeout=args.timeout)
    report = build_refresh_report(payload, base_url=args.base_url)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "output": str(output_path), "actionable_count": report["actionable_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
