"""Optional OpenDART collection. Failures retain cached reports and exit zero."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.market_data.public_company_financials import (
    SOURCE, FinancialsValidationError, OpenDartTransport, collect_public_company_financials,
    load_company_fundamentals_universe, validate_public_company_financials, write_json_atomic,
)
from domains.market_data.public_company_fundamentals import KST


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--universe-path", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=ROOT / "cache/public_company_financials.json")
    parser.add_argument("--corp-cache", type=Path, default=ROOT / "cache/opendart_corp_codes.json")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--max-calls", type=int, default=300)
    parser.add_argument("--max-duration-seconds", type=float, default=600)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    output, universe_path, corp_cache = args.output.resolve(), args.universe_path.resolve(), args.corp_cache.resolve()
    report = args.report.resolve() if args.report else output.with_name(f"{output.stem}.receipt.json")
    # A bad destination must never replace an input or the last cached reports.
    if len({output, universe_path, corp_cache, report}) != 4:
        print(json.dumps({"ok": True, "status": "complete_with_warnings", "reason": "input_output_path_collision"}), flush=True)
        return 0
    receipt = {"source": SOURCE, "ok": True, "status": "complete_with_warnings",
               "finished_at": datetime.now(KST).isoformat(), "warnings": []}
    try:
        api_key = str(os.environ.get("OPENDART_API_KEY") or "").strip()
        if not api_key:
            raise FinancialsValidationError("missing_api_key")
        universe = load_company_fundamentals_universe(universe_path)
        previous = None
        if output.exists():
            try:
                previous = json.loads(output.read_text(encoding="utf-8-sig"))
                # Validate with its original membership before projecting today's.
                validate_public_company_financials(previous, previous["stocks"])
            except Exception:
                raise FinancialsValidationError("unreadable_existing_cache") from None
        payload, receipt = collect_public_company_financials(OpenDartTransport(api_key), universe,
            corp_cache_path=corp_cache, previous=previous, max_calls=args.max_calls,
            max_duration_seconds=args.max_duration_seconds)
        # A wholly failed refresh keeps the original cache bytes and timestamp.
        if receipt["refreshed_count"] or previous is None:
            write_json_atomic(output, payload)
    except Exception as exc:
        reason = exc.reason if isinstance(exc, FinancialsValidationError) else "optional_refresh_failed"
        receipt.update({"status": "complete_with_warnings", "stop_reason": reason})
        receipt["warnings"].append({"reason": reason})
    try:
        write_json_atomic(report, receipt)
    except Exception:
        receipt["warnings"].append({"reason": "receipt_write_failed"})
    print(json.dumps({**{key: value for key, value in receipt.items() if key != "warnings"},
                      "warning_count": len(receipt["warnings"]), "receipt_path": str(report)}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
