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


def request_json(
    method: str,
    path: str,
    *,
    base_url: str,
    timeout: float,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}{path}"
    payload_bytes = None
    if method.upper() == "POST":
        payload_bytes = json.dumps(body or {}, ensure_ascii=False).encode("utf-8")
    headers = {"Accept": "application/json"}
    if payload_bytes is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=payload_bytes, headers=headers, method=method.upper())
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


def choose_refresh_request(state_payload: dict[str, Any]) -> dict[str, Any]:
    state = state_payload.get("data") if isinstance(state_payload.get("data"), dict) else state_payload
    engine_state = str(state.get("engine_state") or "").upper()
    is_active = bool(state.get("is_active"))
    if (not is_active) or engine_state in {"STOPPED", "ERROR"}:
        return {
            "method": "POST",
            "path": "/api/longterm/start",
            "body": {"force_refresh": True},
        }
    return {
        "method": "POST",
        "path": "/api/longterm/run-close-cycle",
        "body": {},
    }


def build_refresh_report(refresh_payload: dict[str, Any], *, base_url: str, source_path: str) -> dict[str, Any]:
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
            "path": source_path,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Refresh the long-term close reevaluation board through the local API.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"API base URL (default: {DEFAULT_BASE_URL})")
    parser.add_argument("--timeout", type=float, default=180.0, help="HTTP timeout seconds")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PATH), help="refresh summary output path")
    args = parser.parse_args(argv)

    state_payload = request_json("GET", "/api/longterm/state", base_url=args.base_url, timeout=args.timeout)
    request = choose_refresh_request(state_payload)
    payload = request_json(
        request["method"],
        request["path"],
        base_url=args.base_url,
        timeout=args.timeout,
        body=request.get("body"),
    )
    report = build_refresh_report(payload, base_url=args.base_url, source_path=str(request["path"]))
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "output": str(output_path), "actionable_count": report["actionable_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
