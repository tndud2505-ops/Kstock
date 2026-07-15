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

from scripts import run_real_scan


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refresh the public scanner through read-only Kiwoom REST market data.")
    parser.add_argument("--env-file", type=Path, default=ROOT / "kiwoom.rest.env")
    parser.add_argument("--expected-count", type=int, default=948)
    parser.add_argument("--min-success-ratio", type=float, default=1.0)
    parser.add_argument(
        "--source-snapshot",
        type=Path,
        default=ROOT / "public-web" / "public" / "data" / "scan-snapshot.json",
    )
    parser.add_argument("--output-snapshot", type=Path, default=ROOT / "cache" / "latest_scan.json")
    args = parser.parse_args()
    if args.expected_count <= 0:
        parser.error("--expected-count must be positive")
    if not 0 < args.min_success_ratio <= 1:
        parser.error("--min-success-ratio must be in (0, 1]")
    return args


def load_public_codes(path: Path, expected_count: int) -> list[str]:
    payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    rows = payload.get("rows") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise RuntimeError("Public scan projection must contain a rows list")
    codes = [str(row.get("code") or "").strip() for row in rows if isinstance(row, dict)]
    if (
        len(codes) != expected_count
        or len(set(codes)) != expected_count
        or any(len(code) != 6 or not code.isdigit() for code in codes)
    ):
        raise RuntimeError(f"Expected {expected_count} unique six-digit public stock codes, got {len(codes)}")
    return codes


def validate_snapshot(path: Path, expected_codes: list[str], *, cache_root: Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise RuntimeError("REST scan snapshot must be an object")
    items = payload.get("items")
    if not isinstance(items, list):
        raise RuntimeError("REST scan snapshot must contain an items list")
    item_codes = [str(item.get("code") or "").strip() for item in items if isinstance(item, dict)]
    if (
        len(item_codes) != len(expected_codes)
        or len(set(item_codes)) != len(expected_codes)
        or set(item_codes) != set(expected_codes)
    ):
        raise RuntimeError(
            "REST scan snapshot code mismatch. "
            f"expected={len(expected_codes)} actual={len(item_codes)} unique={len(set(item_codes))}"
        )
    if not str(payload.get("scanned_at") or "").strip():
        raise RuntimeError("REST scan snapshot is missing scanned_at")
    missing_caches = [code for code in expected_codes if not (Path(cache_root) / f"{code}.pkl").is_file()]
    if missing_caches:
        raise RuntimeError(f"REST scan is missing {len(missing_caches)} daily cache files")
    return payload


def main() -> int:
    args = parse_args()
    env_file = args.env_file.resolve()
    if not env_file.is_file():
        raise FileNotFoundError(f"Kiwoom REST env file was not found: {env_file}")
    codes = load_public_codes(args.source_snapshot.resolve(), args.expected_count)
    temporary_dir = ROOT / "tmp"
    temporary_dir.mkdir(parents=True, exist_ok=True)
    temporary_snapshot = temporary_dir / f"public-rest-scan-{uuid.uuid4().hex}.json"
    original_argv = list(sys.argv)
    previous_auto_refresh = os.environ.get("KIWOOM_SCAN_AUTO_REFRESH_PUBLIC_WEB")
    try:
        os.environ["KIWOOM_SCAN_AUTO_REFRESH_PUBLIC_WEB"] = "0"
        sys.argv = [
            "run_real_scan.py",
            "--provider",
            "rest",
            "--env-file",
            str(env_file),
            "--codes",
            *codes,
            "--output-path",
            str(temporary_snapshot),
            "--min-success-ratio",
            str(args.min_success_ratio),
            "--no-include-foreign-metrics",
            "--keep-stale-cache",
        ]
        exit_code = int(run_real_scan.main())
        if exit_code != 0:
            return exit_code
        payload = validate_snapshot(temporary_snapshot, codes, cache_root=ROOT / "cache" / "daily")
        output_path = args.output_snapshot.resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        os.replace(temporary_snapshot, output_path)
        print(
            json.dumps(
                {
                    "ok": True,
                    "source": "kiwoom_rest_scan_read_only",
                    "scanned_at": payload.get("scanned_at"),
                    "stock_count": len(payload.get("items") or []),
                    "required_success_ratio": args.min_success_ratio,
                    "output": str(output_path),
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        return 0
    finally:
        sys.argv = original_argv
        if previous_auto_refresh is None:
            os.environ.pop("KIWOOM_SCAN_AUTO_REFRESH_PUBLIC_WEB", None)
        else:
            os.environ["KIWOOM_SCAN_AUTO_REFRESH_PUBLIC_WEB"] = previous_auto_refresh
        temporary_snapshot.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
