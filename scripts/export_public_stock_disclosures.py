"""Export official OpenDART disclosures as public, per-stock static JSON.

The API key is read only by this build-time script.  Browser clients consume
the generated files under ``data/disclosures`` and never receive the key.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.events.watchlist_event_service_application import (  # noqa: E402
    GoogleNewsRssProvider,
    OpenDartFetchError,
)


_KST = timezone(timedelta(hours=9))
_DEFAULT_SCAN_PATH = ROOT / "public-web" / "public" / "data" / "scan-snapshot.json"
_DEFAULT_OUTPUT_ROOT = ROOT / "public-web" / "public" / "data" / "disclosures"


def _normalize_code(value: Any) -> str:
    code = str(value or "").strip().upper().removeprefix("A")
    return code if re.fullmatch(r"\d{6}", code) else ""


def _receipt_date(value: Any) -> str:
    text = re.sub(r"\D", "", str(value or ""))
    if len(text) != 8:
        return ""
    try:
        return datetime.strptime(text, "%Y%m%d").date().isoformat()
    except ValueError:
        return ""


def _disclosure_category(title: str) -> str:
    normalized = str(title or "").replace(" ", "")
    normalized_lower = normalized.lower()
    if (
        any(token in normalized for token in ("사업보고서", "반기보고서", "분기보고서"))
        or any(token in normalized_lower for token in ("businessreport", "semiannualreport", "quarterlyreport"))
    ):
        return "정기공시"
    if any(token in normalized for token in ("대량보유", "임원ㆍ주요주주", "의결권대리")):
        return "지분공시"
    if any(
        token in normalized
        for token in (
            "주요사항보고",
            "단일판매",
            "공급계약",
            "자기주식",
            "유상증자",
            "무상증자",
            "합병",
            "분할",
            "영업정지",
        )
    ):
        return "주요경영"
    return "기타공시"


def build_public_disclosure_payload(
    *,
    code: str,
    name: str,
    rows: Iterable[dict[str, Any]],
    updated_at: str,
    max_items: int = 20,
) -> dict[str, Any]:
    normalized_code = _normalize_code(code)
    if not normalized_code:
        raise ValueError("stock code must be six digits")

    disclosures: list[dict[str, str]] = []
    seen_receipts: set[str] = set()
    for raw in rows:
        if _normalize_code(raw.get("stock_code")) != normalized_code:
            continue
        receipt_no = str(raw.get("rcept_no") or "").strip()
        title = str(raw.get("report_nm") or "").strip()
        received_at = _receipt_date(raw.get("rcept_dt"))
        if not re.fullmatch(r"\d{14}", receipt_no) or not title or not received_at:
            continue
        if receipt_no in seen_receipts:
            continue
        seen_receipts.add(receipt_no)
        disclosures.append(
            {
                "receipt_no": receipt_no,
                "received_at": received_at,
                "category": _disclosure_category(title),
                "title": title,
                "source": "OpenDART",
                "source_url": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt_no}",
            }
        )

    disclosures.sort(
        key=lambda item: (item["received_at"], item["receipt_no"]),
        reverse=True,
    )
    return {
        "code": normalized_code,
        "name": str(name or "").strip(),
        "updated_at": str(updated_at or "").strip(),
        "disclosures": disclosures[: max(1, int(max_items))],
    }


def _load_symbols(scan_path: Path, selected_codes: set[str]) -> list[dict[str, str]]:
    try:
        payload = json.loads(scan_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"public scan snapshot is unavailable: {scan_path}") from exc
    rows = payload.get("rows") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise RuntimeError("public scan snapshot rows are unavailable")

    symbols: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in rows:
        if not isinstance(raw, dict):
            continue
        code = _normalize_code(raw.get("code"))
        if not code or code in seen or (selected_codes and code not in selected_codes):
            continue
        seen.add(code)
        symbols.append({"code": code, "name": str(raw.get("name") or "").strip()})
    if selected_codes - seen:
        missing = ",".join(sorted(selected_codes - seen))
        raise RuntimeError(f"requested codes are absent from the public scan snapshot: {missing}")
    return symbols


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def export_public_stock_disclosures(
    *,
    api_key: str,
    scan_path: Path,
    output_root: Path,
    selected_codes: set[str],
    days_back: int,
    max_items: int,
    timeout_sec: int,
    max_pages: int,
) -> dict[str, Any]:
    symbols = _load_symbols(scan_path, selected_codes)
    now = datetime.now(timezone.utc)
    local_date = now.astimezone(_KST).date()
    start_date = local_date - timedelta(days=max(1, min(90, int(days_back))))
    fetch_args = {
        "api_key": api_key,
        "bgn_de": start_date.strftime("%Y%m%d"),
        "end_de": local_date.strftime("%Y%m%d"),
        "page_count": 100,
        "timeout_sec": max(1, int(timeout_sec)),
        "max_pages": max(1, int(max_pages)),
        "raise_on_error": True,
    }
    rows: list[dict[str, Any]] = []
    source_row_counts: dict[str, int] = {}
    if selected_codes:
        provider = GoogleNewsRssProvider(timeout_sec=max(1, int(timeout_sec)))
        provider.opendart_api_key = api_key
        for symbol in symbols:
            corp_code = provider._open_dart_corp_code(symbol["code"])
            if not corp_code:
                raise RuntimeError(f"OpenDART corporation code is missing for {symbol['code']}")
            rows.extend(
                GoogleNewsRssProvider._default_open_dart_fetcher(
                    **fetch_args,
                    corp_code=corp_code,
                )
            )
        source_row_counts["selected"] = len(rows)
    else:
        for corp_cls in ("Y", "K", "N"):
            class_rows = GoogleNewsRssProvider._default_open_dart_fetcher(
                **fetch_args,
                corp_cls=corp_cls,
            )
            source_row_counts[corp_cls] = len(class_rows)
            if not class_rows:
                raise RuntimeError(f"OpenDART market-wide disclosure export returned no {corp_cls} rows")
            rows.extend(class_rows)

    updated_at = now.isoformat(timespec="seconds")
    payloads = [
        build_public_disclosure_payload(
            code=symbol["code"],
            name=symbol["name"],
            rows=rows,
            updated_at=updated_at,
            max_items=max_items,
        )
        for symbol in symbols
    ]
    for payload in payloads:
        _write_json_atomic(output_root / f"{payload['code']}.json", payload)

    manifest = {
        "schema_version": 1,
        "updated_at": updated_at,
        "window": {"from": start_date.isoformat(), "to": local_date.isoformat()},
        "source": "OpenDART",
        "source_row_count": len(rows),
        "source_row_counts": source_row_counts,
        "symbol_count": len(payloads),
        "disclosure_count": sum(len(payload["disclosures"]) for payload in payloads),
    }
    _write_json_atomic(output_root / "manifest.json", manifest)
    return manifest


def _parse_codes(value: str) -> set[str]:
    codes = {_normalize_code(item) for item in str(value or "").split(",")}
    return {code for code in codes if code}


def main() -> int:
    parser = argparse.ArgumentParser(description="Export official per-stock OpenDART disclosure JSON.")
    parser.add_argument("--scan-path", type=Path, default=_DEFAULT_SCAN_PATH)
    parser.add_argument("--output-root", type=Path, default=_DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--codes", default="", help="Optional comma-separated six-digit stock codes.")
    parser.add_argument("--days-back", type=int, default=90)
    parser.add_argument("--max-items", type=int, default=20)
    parser.add_argument("--timeout-sec", type=int, default=10)
    parser.add_argument("--max-pages", type=int, default=500)
    args = parser.parse_args()

    api_key = str(os.getenv("OPENDART_API_KEY") or "").strip()
    if not api_key:
        print(
            json.dumps({"ok": False, "status": "blocked_missing_api_key"}),
            file=sys.stderr,
        )
        return 1
    try:
        manifest = export_public_stock_disclosures(
            api_key=api_key,
            scan_path=args.scan_path.resolve(),
            output_root=args.output_root.resolve(),
            selected_codes=_parse_codes(args.codes),
            days_back=max(1, min(90, int(args.days_back))),
            max_items=max(1, int(args.max_items)),
            timeout_sec=max(1, int(args.timeout_sec)),
            max_pages=max(1, int(args.max_pages)),
        )
    except (OpenDartFetchError, RuntimeError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, "status": "exported", **manifest}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
