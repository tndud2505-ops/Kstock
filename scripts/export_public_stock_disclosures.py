"""Export official OpenDART disclosures as per-stock public JSON."""

from __future__ import annotations

import argparse
import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
_KST = timezone(timedelta(hours=9))
_DEFAULT_SCAN_PATH = ROOT / "public-web" / "public" / "data" / "scan-snapshot.json"
_DEFAULT_OUTPUT_ROOT = ROOT / "public-web" / "public" / "data" / "disclosures"


def _normalize_code(value: Any) -> str:
    code = str(value or "").strip().upper().removeprefix("A")
    return code if re.fullmatch(r"\d{6}", code) else ""


def _receipt_date(value: Any) -> str:
    digits = re.sub(r"\D", "", str(value or ""))
    if len(digits) != 8:
        return ""
    try:
        return datetime.strptime(digits, "%Y%m%d").date().isoformat()
    except ValueError:
        return ""


def _disclosure_category(title: str) -> str:
    normalized = str(title or "").replace(" ", "")
    if any(token in normalized for token in ("사업보고서", "반기보고서", "분기보고서")):
        return "정기공시"
    if any(token in normalized for token in ("대량보유", "임원ㆍ주요주주", "의결권대리")):
        return "지분공시"
    if any(
        token in normalized
        for token in ("주요사항보고", "단일판매", "공급계약", "자기주식", "유상증자", "무상증자", "합병", "분할", "영업정지")
    ):
        return "주요경영"
    return "기타공시"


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
    missing = selected_codes - seen
    if missing:
        raise RuntimeError(f"requested codes are absent from the public scan snapshot: {','.join(sorted(missing))}")
    return symbols


def _fetch_open_dart_rows(*, api_key: str, start_date: str, end_date: str, timeout_sec: int, max_pages: int) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for corp_cls in ("Y", "K", "N"):
        for page_no in range(1, max(1, int(max_pages)) + 1):
            params = {
                "crtfc_key": api_key,
                "bgn_de": start_date,
                "end_de": end_date,
                "corp_cls": corp_cls,
                "page_no": page_no,
                "page_count": 100,
                "sort": "date",
                "sort_mth": "desc",
            }
            request = Request(
                f"https://opendart.fss.or.kr/api/list.json?{urlencode(params)}",
                headers={"User-Agent": "Mozilla/5.0"},
            )
            try:
                with urlopen(request, timeout=max(1, int(timeout_sec))) as response:
                    payload = json.loads(response.read().decode("utf-8"))
            except Exception as exc:
                raise RuntimeError(f"OpenDART disclosure request failed for corp class {corp_cls} page {page_no}") from exc
            if not isinstance(payload, dict):
                raise RuntimeError("OpenDART disclosure response was not an object")
            status = str(payload.get("status") or "").strip()
            if status == "013":
                break
            if status != "000":
                raise RuntimeError(f"OpenDART disclosure response status was {status or 'missing'}")
            page_rows = payload.get("list")
            if not isinstance(page_rows, list):
                raise RuntimeError("OpenDART disclosure rows were missing")
            rows.extend(item for item in page_rows if isinstance(item, dict))
            try:
                total_pages = max(1, int(payload.get("total_page") or 1))
            except (TypeError, ValueError) as exc:
                raise RuntimeError("OpenDART disclosure total_page was invalid") from exc
            if total_pages > max_pages:
                raise RuntimeError(f"OpenDART disclosure result exceeds the {max_pages}-page safety limit")
            if page_no >= total_pages:
                break
    return rows


def build_public_disclosure_payload(
    *,
    code: str,
    name: str,
    rows: list[dict[str, Any]],
    updated_at: str,
    max_items: int = 20,
) -> dict[str, Any]:
    disclosures: list[dict[str, str]] = []
    seen_receipts: set[str] = set()
    for raw in rows:
        if _normalize_code(raw.get("stock_code")) != code:
            continue
        receipt_no = str(raw.get("rcept_no") or "").strip()
        title = str(raw.get("report_nm") or "").strip()
        received_at = _receipt_date(raw.get("rcept_dt"))
        if not re.fullmatch(r"\d{14}", receipt_no) or not title or not received_at or receipt_no in seen_receipts:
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
    disclosures.sort(key=lambda item: (item["received_at"], item["receipt_no"]), reverse=True)
    return {"code": code, "name": name, "updated_at": updated_at, "disclosures": disclosures[: max(1, int(max_items))]}


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
    try:
        temporary.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Export official per-stock OpenDART JSON.")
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
        print(json.dumps({"ok": False, "status": "skipped_missing_api_key"}), flush=True)
        return 2
    try:
        symbols = _load_symbols(args.scan_path.resolve(), {
            _normalize_code(code) for code in str(args.codes or "").split(",") if _normalize_code(code)
        })
        now = datetime.now(timezone.utc)
        local_date = now.astimezone(_KST).date()
        start_date = local_date - timedelta(days=max(1, min(90, int(args.days_back))))
        rows = _fetch_open_dart_rows(
            api_key=api_key,
            start_date=start_date.strftime("%Y%m%d"),
            end_date=local_date.strftime("%Y%m%d"),
            timeout_sec=args.timeout_sec,
            max_pages=max(1, int(args.max_pages)),
        )
        updated_at = now.isoformat(timespec="seconds")
        payloads = [
            build_public_disclosure_payload(
                code=symbol["code"],
                name=symbol["name"],
                rows=rows,
                updated_at=updated_at,
                max_items=args.max_items,
            )
            for symbol in symbols
        ]
        for payload in payloads:
            _write_json_atomic(args.output_root.resolve() / f"{payload['code']}.json", payload)
        manifest = {
            "schema_version": 1,
            "updated_at": updated_at,
            "window": {"from": start_date.isoformat(), "to": local_date.isoformat()},
            "source": "OpenDART",
            "source_row_count": len(rows),
            "symbol_count": len(payloads),
            "disclosure_count": sum(len(payload["disclosures"]) for payload in payloads),
        }
        _write_json_atomic(args.output_root.resolve() / "manifest.json", manifest)
    except (OSError, RuntimeError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), flush=True)
        return 1
    print(json.dumps({"ok": True, "status": "exported", **manifest}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
