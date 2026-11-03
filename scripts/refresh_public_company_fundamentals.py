"""Optional daily ka10001 collection; no scheduler, orders, or dividends."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.market_data.public_company_fundamentals import (
    FundamentalsValidationError,
    collect_public_company_fundamentals,
    load_company_fundamentals_universe,
    read_company_fundamentals_cache,
    write_json_atomic,
)
from domains.universe.tradable_core import TRADABLE_CORE_REFERENCE_PATH


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=ROOT / "kiwoom.rest.env")
    parser.add_argument("--universe-path", type=Path, default=TRADABLE_CORE_REFERENCE_PATH)
    parser.add_argument("--output", type=Path, default=ROOT / "cache" / "public_company_fundamentals.json")
    parser.add_argument("--report", type=Path, default=None, help="Defaults to <output-stem>.receipt.json beside output.")
    parser.add_argument("--codes", nargs="+", help="Selected universe codes, separated by spaces or commas; preserves other members.")
    parser.add_argument("--progress-every", type=int, default=100)
    parser.add_argument("--max-duration-seconds", type=float, default=600,
                        help="Budget for starting optional requests; existing in-flight auth policy is unchanged.")
    parser.add_argument("--force", action="store_true", help="Refresh even complete same-KST-day observations.")
    args = parser.parse_args(argv)
    if not math.isfinite(args.max_duration_seconds) or args.max_duration_seconds <= 0:
        parser.error("--max-duration-seconds must be finite and positive")
    if args.progress_every <= 0:
        parser.error("--progress-every must be positive")
    if args.codes is not None:
        args.codes = [code for group in args.codes for code in re.split(r"[,\s]+", group.strip()) if code]
        if not args.codes:
            parser.error("--codes must contain stock codes")
    return args


def create_transport(env_file: Path):
    """Reuse existing credential loader/config/transport, without changing os.environ."""
    from domains.market_data.kiwoom_rest_client import KiwoomRestConfig, KiwoomRestTransport
    from domains.market_data.provider_factory import load_key_value_env

    environ = dict(os.environ)
    load_key_value_env(env_file, required=True, environ=environ)
    return KiwoomRestTransport(KiwoomRestConfig.from_env(environ))


class _LazyTransport:
    """Do not load credentials or authenticate when every selected row is reused."""

    def __init__(self, env_file: Path) -> None:
        self.env_file = env_file
        self.transport = None

    def request(self, *args, **kwargs):
        if self.transport is None:
            self.transport = create_transport(self.env_file)
        return self.transport.request(*args, **kwargs)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        universe_path = args.universe_path.resolve()
        output = args.output.resolve()
        report_path = args.report.resolve() if args.report else output.with_name(f"{output.stem}.receipt.json")
        env_file = args.env_file.resolve()
        if len({universe_path, output, report_path, env_file}) != 4:
            raise FundamentalsValidationError("input_output_path_collision")
        universe = load_company_fundamentals_universe(universe_path)
        previous = read_company_fundamentals_cache(output)
        # Invalid env paths are configuration errors, even when data is reusable.
        if not env_file.is_file():
            raise FundamentalsValidationError("unreadable_env_path")
        payload, receipt = collect_public_company_fundamentals(
            _LazyTransport(env_file), universe, previous=previous, codes=args.codes, force=args.force,
            max_duration_seconds=args.max_duration_seconds, progress_every=args.progress_every,
            progress=lambda value: print(json.dumps(value, ensure_ascii=False), flush=True),
        )
        write_json_atomic(output, payload)
        write_json_atomic(report_path, receipt)
        summary = {key: value for key, value in receipt.items() if key != "warnings"}
        summary.update({"warning_count": len(receipt["warnings"]), "receipt_path": str(report_path)})
        print(json.dumps(summary, ensure_ascii=False), flush=True)
        # Optional data/auth/network failures are represented in the receipt.
        return 0
    except FundamentalsValidationError as exc:
        print(json.dumps({"ok": False, "reason": exc.reason}), flush=True)
        return 1
    except (OSError, ValueError):
        # Never stringify config, network, env-loader errors, or credentials.
        print(json.dumps({"ok": False, "reason": "configuration_or_output_failed"}), flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
