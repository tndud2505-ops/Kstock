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
DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "output" / "longterm_engine_ensure_latest.json"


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


def _response_data(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get("data")
    return data if isinstance(data, dict) else payload


def engine_needs_start(state_payload: dict[str, Any]) -> bool:
    state = _response_data(state_payload)
    if not bool(state.get("is_active")):
        return True
    return str(state.get("engine_state") or "").upper() in {"STOPPED", "ERROR"}


def build_ensure_report(
    result_payload: dict[str, Any],
    *,
    base_url: str,
    source_path: str,
    action: str,
) -> dict[str, Any]:
    state = _response_data(result_payload)
    readiness = state.get("readiness") if isinstance(state.get("readiness"), dict) else {}
    return {
        "generated_at": state.get("last_updated_at") or state.get("generated_at"),
        "strategy_scope": str(state.get("strategy_scope") or "longterm"),
        "engine_state": str(state.get("engine_state") or ""),
        "is_active": bool(state.get("is_active")),
        "start_available": bool(state.get("start_available")),
        "stop_available": bool(state.get("stop_available")),
        "freshness_status": readiness.get("freshness_status"),
        "board_generated_at": readiness.get("board_generated_at"),
        "readiness_ready": bool(readiness.get("ready")),
        "readiness_blockers": [str(item) for item in list(readiness.get("blockers") or []) if str(item).strip()],
        "action": action,
        "source": {
            "base_url": base_url,
            "path": source_path,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ensure the long-term engine is active through the local API.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"API base URL (default: {DEFAULT_BASE_URL})")
    parser.add_argument("--timeout", type=float, default=120.0, help="HTTP timeout seconds")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PATH), help="ensure summary output path")
    args = parser.parse_args(argv)

    state_payload = request_json("GET", "/api/longterm/state", base_url=args.base_url, timeout=args.timeout)
    action = "already_active"
    source_path = "/api/longterm/state"
    result_payload = state_payload
    if engine_needs_start(state_payload):
        action = "started_with_force_refresh"
        source_path = "/api/longterm/start"
        result_payload = request_json(
            "POST",
            source_path,
            base_url=args.base_url,
            timeout=args.timeout,
            body={"force_refresh": True},
        )

    report = build_ensure_report(
        result_payload,
        base_url=args.base_url,
        source_path=source_path,
        action=action,
    )
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "ok": True,
                "output": str(output_path),
                "action": report["action"],
                "engine_state": report["engine_state"],
                "is_active": report["is_active"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
