from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import uuid
from html.parser import HTMLParser
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.universe.tradable_core import (  # noqa: E402
    TRADABLE_CORE_SNAPSHOT_PATH,
    tradable_core_membership_identity,
)


DEFAULT_OUTPUT_PATH = ROOT / "data" / "rs_industry_reference_kr.json"


class _KindTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        normalized = tag.lower()
        if normalized == "tr":
            self._row = []
        elif normalized in {"th", "td"} and self._row is not None:
            self._cell = []

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        normalized = tag.lower()
        if normalized in {"th", "td"} and self._row is not None and self._cell is not None:
            self._row.append("".join(self._cell).strip())
            self._cell = None
        elif normalized == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None
            self._cell = None


def _read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _snapshot_industry(row: dict[str, Any]) -> str:
    direct = str(row.get("industry") or "").strip()
    if direct:
        return direct
    rs_group_key = str(row.get("rs_group_key") or "").strip()
    if rs_group_key.startswith("industry:"):
        return rs_group_key.removeprefix("industry:").strip()
    return ""


def _kind_industries(path: Path) -> dict[str, dict[str, str]]:
    parser = _KindTableParser()
    parser.feed(Path(path).read_bytes().decode("euc-kr"))
    if not parser.rows:
        raise RuntimeError("KRX KIND company list has no table rows.")
    headers = parser.rows[0]
    required = {"회사명", "시장구분", "종목코드", "업종"}
    if not required.issubset(headers):
        raise RuntimeError("KRX KIND company list columns are incomplete.")
    indexes = {header: headers.index(header) for header in required}
    result: dict[str, dict[str, str]] = {}
    for cells in parser.rows[1:]:
        if len(cells) < len(headers):
            continue
        code = cells[indexes["종목코드"]].strip().zfill(6)
        industry = cells[indexes["업종"]].strip()
        if len(code) != 6 or not code.isdigit() or not industry:
            continue
        candidate = {
            "name": cells[indexes["회사명"]].strip(),
            "market": cells[indexes["시장구분"]].strip(),
            "industry": industry,
        }
        if code in result:
            if result[code] != candidate:
                raise RuntimeError(f"KRX KIND company list contains a conflicting duplicate code: {code}")
            continue
        result[code] = candidate
    return result


def _write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build the complete RS industry reference from a scanner snapshot and KRX KIND."
    )
    parser.add_argument("--snapshot", type=Path, default=TRADABLE_CORE_SNAPSHOT_PATH)
    parser.add_argument("--kind-corp-list", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--evidence-dir", type=Path)
    args = parser.parse_args()

    snapshot = _read_json(args.snapshot)
    rows = snapshot.get("rows") if isinstance(snapshot, dict) else None
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise RuntimeError("RS scanner snapshot must contain stock rows.")
    kind = _kind_industries(args.kind_corp_list)
    identity = tradable_core_membership_identity(row.get("code") for row in rows)

    reference: list[dict[str, Any]] = []
    missing: list[dict[str, str]] = []
    kind_filled = 0
    for row in rows:
        code = str(row.get("code") or "").strip()
        industry = _snapshot_industry(row)
        source = "scanner_official_industry"
        if not industry:
            official = kind.get(code)
            industry = str((official or {}).get("industry") or "").strip()
            source = "krx_kind_company_list"
            if industry:
                kind_filled += 1
        if not industry:
            missing.append({"code": code, "name": str(row.get("name") or "").strip()})
            continue
        reference.append(
            {
                "code": code,
                "name": str(row.get("name") or "").strip(),
                "group_key": str(row.get("group_key") or "other").strip() or "other",
                "industry": industry,
                "sub_industry": str(row.get("sub_industry") or "").strip() or None,
                "market": str(row.get("market") or "").strip() or None,
                "is_etf": bool(row.get("is_etf", False)),
                "industry_source": source,
            }
        )

    _write_json_atomic(args.output, reference)
    raw_sha256 = hashlib.sha256(args.kind_corp_list.read_bytes()).hexdigest()
    receipt = {
        "snapshot": str(args.snapshot.resolve()),
        "output": str(args.output.resolve()),
        "universe_count": identity["count"],
        "universe_fingerprint": identity["fingerprint"],
        "classified_count": len(reference),
        "coverage_ratio": round(len(reference) / identity["count"], 6),
        "kind_filled_count": kind_filled,
        "excluded_count": len(missing),
        "excluded_symbols": missing,
        "kind_source_sha256": raw_sha256,
    }
    if args.evidence_dir is not None:
        args.evidence_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(args.kind_corp_list, args.evidence_dir / "krx-kind-company-list-2026-08-31.xls")
        _write_json_atomic(args.evidence_dir / "rs-industry-reference-receipt.json", receipt)
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0 if not missing else 2


if __name__ == "__main__":
    raise SystemExit(main())
