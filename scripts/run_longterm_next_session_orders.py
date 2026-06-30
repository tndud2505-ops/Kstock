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
DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "output" / "longterm_next_session_orders_latest.json"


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


def build_execution_report(payload: dict[str, Any], *, base_url: str) -> dict[str, Any]:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    return {
        "generated_at": data.get("generated_at") or data.get("last_updated_at"),
        "strategy_scope": str(data.get("strategy_scope") or "longterm"),
        "engine_state": str(data.get("engine_state") or ""),
        "is_active": bool(data.get("is_active")),
        "submitted_count": int(data.get("submitted_count") or 0),
        "skipped_count": int(data.get("skipped_count") or 0),
        "submitted": list(data.get("submitted") or []),
        "skipped": list(data.get("skipped") or []),
        "source": {
            "base_url": base_url,
            "path": "/api/longterm/run-next-session-orders",
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Submit long-term next-session rebalance orders through the local API.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"API base URL (default: {DEFAULT_BASE_URL})")
    parser.add_argument("--timeout", type=float, default=180.0, help="HTTP timeout seconds")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PATH), help="execution summary output path")
    args = parser.parse_args(argv)

    payload = request_json("POST", "/api/longterm/run-next-session-orders", base_url=args.base_url, timeout=args.timeout)
    report = build_execution_report(payload, base_url=args.base_url)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "output": str(output_path), "submitted_count": report["submitted_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
