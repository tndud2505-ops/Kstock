from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.execution.kiwoom_gateway_client import KiwoomGatewayClient
from scripts import run_real_scan


class PublicMarketDataGateway:
    """Expose only the Gateway market-data methods used by the scanner."""

    def __init__(self, base_url: str) -> None:
        self._client = KiwoomGatewayClient(base_url=base_url)

    def ensure_login(self) -> None:
        self._client.ensure_login()

    def backend_status(self) -> dict[str, Any]:
        status = self._client.backend_status()
        return {
            "ok": bool(status.get("ok", True)),
            "source": "external_session_gateway",
            "connected": bool(status.get("connected")),
            "backend": status.get("backend"),
            "server_mode": status.get("server_mode"),
            "live_orders_enabled": bool(status.get("live_orders_enabled")),
            "capabilities": {
                key: value
                for key, value in dict(status.get("capabilities") or {}).items()
                if key in {"quotes", "daily_bars", "foreign_avg_prices", "foreign_avg_price_source"}
            },
        }

    def get_daily(self, code: str, end_yyyymmdd: str | None = None) -> list[dict[str, Any]]:
        return self._client.get_daily(code, end_yyyymmdd=end_yyyymmdd)

    def get_current_price(self, code: str) -> float | None:
        return self._client.get_current_price(code)

    def get_foreign_avg_prices(
        self,
        code: str,
        end_yyyymmdd: str,
        windows: tuple[int, int, int] = (5, 20, 40),
    ) -> dict[str, float | None]:
        return self._client.get_foreign_avg_prices(code, end_yyyymmdd=end_yyyymmdd, windows=windows)

    def get_foreign_avg_price_source(
        self,
        code: str,
        end_yyyymmdd: str,
        count: int = 200,
    ) -> list[dict[str, Any]]:
        return self._client.get_foreign_avg_price_source(code, end_yyyymmdd=end_yyyymmdd, count=count)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refresh the public scanner through the read-only session Gateway.")
    parser.add_argument("--gateway-url", default=os.environ.get("KIWOM_SESSION_GATEWAY_URL", "http://127.0.0.1:18765"))
    parser.add_argument("--expected-count", type=int, default=948)
    parser.add_argument("--source-snapshot", type=Path, default=ROOT / "public-web" / "public" / "data" / "scan-snapshot.json")
    parser.add_argument("--output-snapshot", type=Path, default=ROOT / "cache" / "latest_scan.json")
    return parser.parse_args()


def load_public_codes(path: Path, expected_count: int) -> list[str]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    codes = [str(row.get("code") or "").strip() for row in payload.get("rows", []) if isinstance(row, dict)]
    if len(codes) != expected_count or len(set(codes)) != expected_count or any(len(code) != 6 or not code.isdigit() for code in codes):
        raise RuntimeError(f"Expected {expected_count} unique six-digit public stock codes, got {len(codes)}")
    return codes


def validate_snapshot(path: Path, expected_codes: list[str]) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    items = list(payload.get("items") or [])
    item_codes = [str(item.get("code") or "").strip() for item in items if isinstance(item, dict)]
    if len(item_codes) != len(expected_codes) or set(item_codes) != set(expected_codes):
        raise RuntimeError(
            f"Gateway scan snapshot code mismatch. expected={len(expected_codes)} actual={len(item_codes)} unique={len(set(item_codes))}"
        )
    missing_caches = [code for code in expected_codes if not (ROOT / "cache" / "daily" / f"{code}.pkl").is_file()]
    if missing_caches:
        raise RuntimeError(f"Gateway scan is missing {len(missing_caches)} daily cache files")
    return payload


def main() -> int:
    args = parse_args()
    codes = load_public_codes(args.source_snapshot.resolve(), args.expected_count)
    tmp_dir = ROOT / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    temporary_snapshot = tmp_dir / f"public-gateway-scan-{uuid.uuid4().hex}.json"
    original_argv = list(sys.argv)
    original_client = run_real_scan.KiwoomClient
    previous_auto_refresh = os.environ.get("KIWOM_SCAN_AUTO_REFRESH_PUBLIC_WEB")
    try:
        run_real_scan.KiwoomClient = lambda: PublicMarketDataGateway(args.gateway_url)
        os.environ["KIWOM_SCAN_AUTO_REFRESH_PUBLIC_WEB"] = "0"
        sys.argv = [
            "run_real_scan.py",
            "--codes",
            *codes,
            "--output-path",
            str(temporary_snapshot),
        ]
        exit_code = int(run_real_scan.main())
        if exit_code != 0:
            return exit_code
        payload = validate_snapshot(temporary_snapshot, codes)
        output_path = args.output_snapshot.resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        os.replace(temporary_snapshot, output_path)
        print(
            json.dumps(
                {
                    "ok": True,
                    "source": "external_session_gateway_read_only",
                    "scanned_at": payload.get("scanned_at"),
                    "stock_count": len(payload.get("items") or []),
                    "output": str(output_path),
                },
                ensure_ascii=False,
            )
        )
        return 0
    finally:
        sys.argv = original_argv
        run_real_scan.KiwoomClient = original_client
        if previous_auto_refresh is None:
            os.environ.pop("KIWOM_SCAN_AUTO_REFRESH_PUBLIC_WEB", None)
        else:
            os.environ["KIWOM_SCAN_AUTO_REFRESH_PUBLIC_WEB"] = previous_auto_refresh
        temporary_snapshot.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
