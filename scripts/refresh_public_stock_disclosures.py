"""Optional incremental OpenDART collection for the existing public publisher."""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.market_data.public_company_fundamentals import KST, load_company_fundamentals_universe
from scripts.export_public_stock_disclosures import _fetch_open_dart_page, _write_json_atomic, merge_disclosure_rows

CORP_CLASSES = ("Y", "K", "N")


def collect_disclosures(universe: dict[str, str], *, api_key: str, previous: dict[str, Any] | None = None,
                        now: datetime | None = None, max_calls: int = 300, max_duration_seconds: float = 180,
                        fetch_page: Callable[..., Any] = _fetch_open_dart_page,
                        monotonic: Callable[[], float] = time.monotonic) -> tuple[dict[str, Any], dict[str, Any]]:
    current = (now or datetime.now(KST)).astimezone(KST)
    today = current.date()
    cutoff = today - timedelta(days=90)
    previous = previous or {}
    last_success = previous.get("last_successful_collection_date")
    start = max(cutoff, date.fromisoformat(last_success) - timedelta(days=1)) if last_success else cutoff
    # Resume pages instead of repeatedly requesting the same first budget-sized
    # slice of a large backfill. Completion alone advances the watermark.
    pending = previous.get("pending")
    if pending and cutoff <= date.fromisoformat(pending["end_date"]) <= today:
        # Ascending age removes only the oldest tail of the descending result;
        # retain the page cursor across midnight rather than restarting backfill.
        start, end = max(cutoff, date.fromisoformat(pending["start_date"])), date.fromisoformat(pending["end_date"])
        corp_index, page_no = pending["corp_index"], pending["page_no"]
    else:
        end, corp_index, page_no = today, 0, 1
    if (not universe or start > end or not 0 <= corp_index < len(CORP_CLASSES) or page_no < 1
            or max_calls <= 0 or not math.isfinite(max_duration_seconds) or max_duration_seconds <= 0):
        raise ValueError("invalid_collection_input")
    receipt: dict[str, Any] = {"source": "OpenDART", "ok": True, "started_at": current.isoformat(),
                               "window": {"from": start.isoformat(), "to": end.isoformat()},
                               "attempted_count": 0, "collected_pages": 0, "warnings": [], "stop_reason": None}
    deadline = monotonic() + max_duration_seconds
    incoming: list[dict[str, Any]] = []
    while corp_index < len(CORP_CLASSES):
        remaining = deadline - monotonic()
        if receipt["attempted_count"] >= max_calls or remaining < 0.1:
            receipt["stop_reason"] = "call_budget_exhausted" if receipt["attempted_count"] >= max_calls else "duration_budget_exhausted"
            break
        receipt["attempted_count"] += 1
        try:
            body = fetch_page(api_key=api_key, timeout_sec=min(10.0, remaining), params={
                "bgn_de": start.strftime("%Y%m%d"), "end_de": end.strftime("%Y%m%d"),
                "corp_cls": CORP_CLASSES[corp_index], "page_no": page_no, "page_count": 100,
                "sort": "date", "sort_mth": "desc",
            })
            if not isinstance(body, dict):
                raise ValueError()
            status = body.get("status")
            if status == "020":
                receipt["stop_reason"] = "rate_limited"
                break
            if status == "013":
                total_pages, rows = page_no, []
            elif status == "000" and isinstance(body.get("list"), list):
                total_pages, rows = max(1, int(body.get("total_page") or 1)), body["list"]
            else:
                raise ValueError()
        except Exception:
            # No response messages or raw exception strings (URLs may hold keys).
            receipt["stop_reason"] = "disclosure_request_failed"
            break
        incoming.extend(rows)
        receipt["collected_pages"] += 1
        if page_no >= total_pages:
            corp_index, page_no = corp_index + 1, 1
        else:
            page_no += 1
    complete = corp_index == len(CORP_CLASSES)
    if complete:
        last_success = end.isoformat()
    payload = {"schema_version": 1, "source": "OpenDART", "updated_at": current.isoformat(),
               "last_successful_collection_date": last_success,
               "pending": None if complete else {"start_date": start.isoformat(), "end_date": end.isoformat(),
                                                   "corp_index": corp_index, "page_no": page_no},
               "names": universe,
               "rows": merge_disclosure_rows(previous.get("rows", []), incoming, codes=set(universe), today=today)}
    if receipt["stop_reason"]:
        receipt["warnings"].append({"reason": receipt["stop_reason"]})
    receipt.update({"status": "complete_with_warnings" if receipt["warnings"] else "complete",
                    "finished_at": datetime.now(KST).isoformat(), "source_row_count": len(payload["rows"]),
                    "last_successful_collection_date": last_success})
    return payload, receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--universe-path", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, default=ROOT / "cache/public_stock_disclosures")
    parser.add_argument("--max-calls", type=int, default=300)
    parser.add_argument("--max-duration-seconds", type=float, default=180)
    args = parser.parse_args(argv)
    cache_dir = args.cache_dir.resolve()
    output, report = cache_dir / "raw-window.json", cache_dir / "receipt.json"
    # Never let a receipt or cache replace the universe input.
    if args.universe_path.resolve() in (output, report):
        print(json.dumps({"ok": True, "status": "complete_with_warnings", "stop_reason": "input_output_path_collision"}), flush=True)
        return 0
    receipt: dict[str, Any] = {"source": "OpenDART", "ok": True, "status": "complete_with_warnings", "warnings": []}
    try:
        if not str(os.environ.get("OPENDART_API_KEY") or "").strip():
            receipt["stop_reason"] = "missing_api_key"
            receipt["warnings"].append({"reason": "missing_api_key"})
        else:
            previous = None
            if output.exists():
                previous = json.loads(output.read_text(encoding="utf-8-sig"))
                if (not isinstance(previous, dict) or previous.get("schema_version") != 1
                        or previous.get("source") != "OpenDART" or not isinstance(previous.get("rows"), list)):
                    raise ValueError()
            payload, receipt = collect_disclosures(load_company_fundamentals_universe(args.universe_path),
                api_key=os.environ["OPENDART_API_KEY"].strip(), previous=previous,
                max_calls=args.max_calls, max_duration_seconds=args.max_duration_seconds)
            # Successful pages may be checkpointed while all old observations
            # survive the merge. A wholly failed run preserves bytes/timestamps.
            if receipt["collected_pages"]:
                _write_json_atomic(output, payload)
    except Exception:
        receipt.update({"status": "complete_with_warnings", "stop_reason": "optional_refresh_failed"})
        receipt["warnings"].append({"reason": "optional_refresh_failed"})
    try:
        _write_json_atomic(report, receipt)
    except Exception:
        receipt["warnings"].append({"reason": "receipt_write_failed"})
    print(json.dumps({**{key: value for key, value in receipt.items() if key != "warnings"},
                      "warning_count": len(receipt["warnings"]), "receipt_path": str(report)}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
