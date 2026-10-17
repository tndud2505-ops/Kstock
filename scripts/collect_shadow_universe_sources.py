from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from statistics import median
from typing import Any, Iterable, Mapping

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.market_data.provider_factory import create_market_data_client
from domains.strategy_parameters.promotion_policy import write_json_atomic
from domains.universe.shadow_universe import (
    DEFAULT_TARGET_COUNT,
    OFFICIAL_SOURCE_RECEIPT_SCHEMA_VERSION,
    build_active_common_equity_evidence,
    build_shadow_universe,
    verify_legacy_common_equity_evidence,
)
from domains.universe.symbol_exclusion_policy import public_data_exclusion_codes
from domains.universe.tradable_core import (
    load_tradable_core_reference_codes,
    resolve_tradable_core_reference_path,
)


KST = timezone(timedelta(hours=9))
KIND_LIST_URL = (
    "https://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13"
)
SOURCE_CONTRACT = "shadow-universe-official-collection-v1"
DEFAULT_SOURCE_ROOT = ROOT / "cache" / "shadow-universe-sources"
DEFAULT_REPORT_ROOT = ROOT / "cache" / "shadow-universe"
DEFAULT_REUSE_DAILY_ROOT = ROOT / "cache" / "daily"
LEGACY_COMMON_EQUITY_REFERENCE = (
    ROOT
    / "data"
    / "reference"
    / "manual_universe_kr_common_equity_candidates_reference.json"
)
_KIWOOM_MARKETS = {"거래소": "KOSPI", "코스닥": "KOSDAQ"}
_KIND_MARKETS = {"유가증권": "KOSPI", "유가": "KOSPI", "코스닥": "KOSDAQ"}


class _KindTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if tag.lower() == "tr":
            self._row = []
        elif tag.lower() in {"td", "th"} and self._row is not None:
            self._cell = []

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.lower()
        if lowered in {"td", "th"} and self._row is not None and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif lowered == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None
            self._cell = None


def _canonical_sha256(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()


def _six_digit_code(value: Any) -> str | None:
    code = str(value or "").strip().upper()
    if len(code) == 7 and code.startswith("A"):
        code = code[1:]
    return code if len(code) == 6 and code.isdigit() else None


def _number(value: Any) -> float:
    text = str(value or "").replace(",", "").strip()
    try:
        number = abs(float(text))
    except (TypeError, ValueError):
        return 0.0
    return number if math.isfinite(number) else 0.0


def parse_kind_company_list(raw: bytes) -> list[dict[str, Any]]:
    try:
        text = raw.decode("euc-kr")
    except UnicodeDecodeError as exc:
        raise ValueError("KIND company list is not valid EUC-KR HTML") from exc
    parser = _KindTableParser()
    parser.feed(text)
    if not parser.rows:
        raise ValueError("KIND company list table is missing")
    header = parser.rows[0]
    expected = ["회사명", "시장구분", "종목코드"]
    if len(header) < 3 or header[:3] != expected:
        raise ValueError("KIND company list header is invalid")
    industry_index = header.index("업종") if "업종" in header else None
    rows_by_code: dict[str, dict[str, Any]] = {}
    for cells in parser.rows[1:]:
        if len(cells) < 3:
            continue
        code = _six_digit_code(cells[2])
        market = _KIND_MARKETS.get(cells[1].strip())
        if code is None or market is None:
            continue
        normalized = {
            "code": code,
            "name": cells[0].strip() or code,
            "market": market,
        }
        if industry_index is not None and industry_index < len(cells):
            industry = " ".join(cells[industry_index].split())
            if industry:
                normalized["industry"] = industry
        existing = rows_by_code.get(code)
        if existing is not None and existing != normalized:
            raise ValueError(f"KIND company list contains conflicting code: {code}")
        rows_by_code[code] = normalized
    if not rows_by_code:
        raise ValueError("KIND company list has no KOSPI/KOSDAQ six-digit codes")
    return [rows_by_code[code] for code in sorted(rows_by_code)]


def normalize_kiwoom_master_rows(
    raw_rows: Iterable[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    rows_by_code: dict[str, dict[str, Any]] = {}
    audit_by_code: dict[str, dict[str, Any]] = {}
    for raw in raw_rows:
        code = _six_digit_code(raw.get("code"))
        market = _KIWOOM_MARKETS.get(str(raw.get("marketName") or "").strip())
        if code is None or market is None:
            continue
        if code in rows_by_code:
            raise ValueError(f"Kiwoom master contains duplicate code: {code}")
        rows_by_code[code] = {
            "code": code,
            "name": str(raw.get("name") or code).strip() or code,
            "market": market,
        }
        industry = " ".join(str(raw.get("upName") or "").split())
        if industry:
            rows_by_code[code]["industry"] = industry
        audit_by_code[code] = {
            "list_count": _number(raw.get("listCount")),
            "last_price": _number(raw.get("lastPrice")),
            "company_class_name": str(raw.get("companyClassName") or "").strip(),
            "state": str(raw.get("state") or "").strip(),
        }
    if not rows_by_code:
        raise ValueError("Kiwoom master has no KOSPI/KOSDAQ six-digit codes")
    return [rows_by_code[code] for code in sorted(rows_by_code)], audit_by_code


def _history_row(
    code: str,
    frame: pd.DataFrame,
    *,
    selection_session: str,
    audit: Mapping[str, Any],
) -> dict[str, Any] | None:
    required = {"date", "close", "volume"}
    if not isinstance(frame, pd.DataFrame) or not required.issubset(frame.columns):
        return None
    scoped = frame.loc[:, ["date", "close", "volume"]].copy()
    scoped["date"] = scoped["date"].astype(str).str.strip()
    scoped["close"] = pd.to_numeric(scoped["close"], errors="coerce")
    scoped["volume"] = pd.to_numeric(scoped["volume"], errors="coerce")
    scoped = scoped[
        scoped["date"].str.fullmatch(r"[0-9]{8}", na=False)
        & (scoped["date"] <= selection_session)
        & scoped["close"].notna()
        & (scoped["close"] > 0)
    ]
    scoped = scoped.drop_duplicates("date", keep="last").sort_values("date")
    if scoped.empty:
        return None
    recent = scoped.tail(20)
    values = [
        max(0.0, float(close)) * max(0.0, float(volume))
        for close, volume in zip(recent["close"], recent["volume"], strict=True)
    ]
    if not values:
        return None
    latest_close = float(scoped.iloc[-1]["close"])
    listed = _number(audit.get("list_count"))
    last_price = _number(audit.get("last_price")) or latest_close
    return {
        "code": code,
        "average_trading_value_20d": sum(values) / len(values),
        "median_trading_value_20d": float(median(values)),
        "market_cap": listed * last_price,
        "completed_session_count": int(len(scoped)),
        "latest_session": str(scoped.iloc[-1]["date"]),
    }


def _load_legacy_evidence(path: Path = LEGACY_COMMON_EQUITY_REFERENCE) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("legacy common-equity evidence is unreadable") from exc
    if not isinstance(payload, dict):
        raise ValueError("legacy common-equity evidence must be an object")
    return verify_legacy_common_equity_evidence(payload)


def _source_receipt(
    provider: str,
    *,
    as_of: str,
    rows: list[dict[str, Any]],
    upstream_raw_sha256: str,
    source_id: str,
    fetched_at: str,
) -> dict[str, Any]:
    rows_sha256 = _canonical_sha256(rows)
    return {
        "schema_version": OFFICIAL_SOURCE_RECEIPT_SCHEMA_VERSION,
        "provider": provider,
        "as_of": as_of,
        "raw_sha256": rows_sha256,
        "raw_row_count": len(rows),
        "normalized_rows_sha256": rows_sha256,
        "upstream_raw_sha256": upstream_raw_sha256,
        "source_id": source_id,
        "fetched_at": fetched_at,
        "collector_contract": SOURCE_CONTRACT,
    }


def _write_source(path: Path, source: Mapping[str, Any], rows: list[dict[str, Any]]) -> None:
    write_json_atomic(path, {"source": dict(source), "rows": rows})


def _assert_safe_root(path: Path, *, expected_parent: Path) -> Path:
    expected_parent = Path(expected_parent)
    path = Path(path)
    parent = expected_parent.resolve()
    resolved = path.resolve()
    if parent not in resolved.parents:
        raise ValueError("shadow universe collection output escaped its fixed cache root")
    lexical_chain = [expected_parent]
    relative = path.relative_to(expected_parent)
    for part in relative.parts:
        lexical_chain.append(lexical_chain[-1] / part)
    for current in lexical_chain:
        if current.exists() and current.is_symlink():
            raise ValueError("shadow universe collection output must not use links")
        try:
            if current.exists() and bool(current.stat().st_file_attributes & 0x400):
                raise ValueError("shadow universe collection output must not use junctions")
        except AttributeError:
            pass
    return resolved


def _download_kind(url: str = KIND_LIST_URL) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "KSTOCK-shadow-universe-research/1.0"},
        method="GET",
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        if int(getattr(response, "status", 200)) != 200:
            raise RuntimeError("KIND company list request failed")
        raw = response.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError("KIND company list exceeds the byte cap")
    return raw


def _read_cached_frame(path: Path) -> pd.DataFrame | None:
    if not path.is_file() or path.is_symlink():
        return None
    try:
        frame = pd.read_pickle(path)
    except Exception:
        return None
    return frame if isinstance(frame, pd.DataFrame) else None


def collect_shadow_universe(
    *,
    env_file: Path,
    as_of: str,
    selection_session: str,
    target_count: int,
    progress_every: int = 50,
    source_root_base: Path = DEFAULT_SOURCE_ROOT,
    report_root_base: Path = DEFAULT_REPORT_ROOT,
    reuse_daily_root: Path = DEFAULT_REUSE_DAILY_ROOT,
) -> dict[str, Any]:
    fetched_at = datetime.now(KST).isoformat()
    if as_of != datetime.now(KST).strftime("%Y%m%d"):
        raise ValueError("official source as_of must equal the current KST date")
    for value, label in ((as_of, "as_of"), (selection_session, "selection_session")):
        try:
            datetime.strptime(value, "%Y%m%d")
        except ValueError as exc:
            raise ValueError(f"shadow universe {label} is invalid") from exc
    source_root = _assert_safe_root(
        Path(source_root_base) / as_of,
        expected_parent=Path(source_root_base),
    )
    report_root = _assert_safe_root(
        Path(report_root_base) / as_of,
        expected_parent=Path(report_root_base),
    )
    source_root.mkdir(parents=True, exist_ok=True)
    report_root.mkdir(parents=True, exist_ok=True)
    shadow_daily_root = source_root / "daily"
    shadow_daily_root.mkdir(parents=True, exist_ok=True)

    client = create_market_data_client(
        provider="rest",
        env_file=env_file,
        cache_dir=shadow_daily_root,
    )
    client.ensure_login()
    status = dict(client.backend_status() or {})
    if status.get("backend") != "kiwoom_rest_read_only" or status.get(
        "live_orders_enabled"
    ) is not False:
        raise RuntimeError("shadow universe collector requires read-only Kiwoom REST")
    raw_kiwoom = client.list_stocks(("0", "10"))
    kiwoom_rows, kiwoom_audit = normalize_kiwoom_master_rows(raw_kiwoom)
    kind_raw = _download_kind()
    krx_rows = parse_kind_company_list(kind_raw)
    legacy = _load_legacy_evidence()
    legacy_codes = set(str(value) for value in legacy["codes"])
    active_path = resolve_tradable_core_reference_path()
    active_codes = set(load_tradable_core_reference_codes(active_path))
    active_evidence = build_active_common_equity_evidence(
        codes=load_tradable_core_reference_codes(active_path),
        source_bytes=active_path.read_bytes(),
    )
    kiwoom_codes = {str(row["code"]) for row in kiwoom_rows}
    krx_codes = {str(row["code"]) for row in krx_rows}
    candidates = sorted((active_codes | legacy_codes) & kiwoom_codes & krx_codes)

    history_rows: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    reuse_root = Path(reuse_daily_root).resolve()
    for index, code in enumerate(candidates, 1):
        frame = _read_cached_frame(shadow_daily_root / f"{code}.pkl")
        source = "shadow_daily_cache"
        if frame is None:
            frame = _read_cached_frame(reuse_root / f"{code}.pkl")
            source = "active_daily_cache"
        row = (
            _history_row(
                code,
                frame,
                selection_session=selection_session,
                audit=kiwoom_audit[code],
            )
            if frame is not None
            else None
        )
        if row is None or int(row["completed_session_count"]) < 252 or row[
            "latest_session"
        ] != selection_session:
            source = "shadow_kiwoom_rest_daily"
            try:
                frame = client.get_daily(code, selection_session, force_refresh=True)
                row = _history_row(
                    code,
                    frame,
                    selection_session=selection_session,
                    audit=kiwoom_audit[code],
                )
            except Exception as exc:
                failures.append({"code": code, "error_type": type(exc).__name__})
                row = None
        if row is not None:
            row["history_source"] = source
            history_rows.append(row)
        if index % max(1, progress_every) == 0 or index == len(candidates):
            print(
                json.dumps(
                    {
                        "progress": True,
                        "processed": index,
                        "total": len(candidates),
                        "history_rows": len(history_rows),
                        "failures": len(failures),
                    }
                ),
                flush=True,
            )

    kiwoom_source = _source_receipt(
        "kiwoom",
        as_of=as_of,
        rows=kiwoom_rows,
        upstream_raw_sha256=_canonical_sha256(raw_kiwoom),
        source_id="kiwoom-rest-ka10099-markets-0-10",
        fetched_at=fetched_at,
    )
    krx_source = _source_receipt(
        "krx",
        as_of=as_of,
        rows=krx_rows,
        upstream_raw_sha256=hashlib.sha256(kind_raw).hexdigest(),
        source_id=KIND_LIST_URL,
        fetched_at=fetched_at,
    )
    history_rows.sort(key=lambda row: str(row["code"]))
    history_source = _source_receipt(
        "kiwoom_daily",
        as_of=selection_session,
        rows=history_rows,
        upstream_raw_sha256=_canonical_sha256(history_rows),
        source_id="kiwoom-rest-ka10081-with-sealed-active-cache-reuse",
        fetched_at=fetched_at,
    )
    _write_source(source_root / "kiwoom-master.json", kiwoom_source, kiwoom_rows)
    _write_source(source_root / "krx-kind-master.json", krx_source, krx_rows)
    _write_source(source_root / "daily-history.json", history_source, history_rows)
    write_json_atomic(
        source_root / "collection-audit.json",
        {
            "contract": SOURCE_CONTRACT,
            "as_of": as_of,
            "selection_session": selection_session,
            "kiwoom_raw_count": len(raw_kiwoom),
            "kiwoom_stock_count": len(kiwoom_rows),
            "kind_stock_count": len(krx_rows),
            "legacy_classified_count": len(legacy_codes),
            "active_classified_count": len(active_codes),
            "candidate_intersection_count": len(candidates),
            "history_count": len(history_rows),
            "failures": failures,
            "research_only": True,
            "live_authority": False,
            "orders_authorized": False,
        },
    )
    report = build_shadow_universe(
        kiwoom_rows=kiwoom_rows,
        krx_rows=krx_rows,
        history_rows=history_rows,
        active_codes=active_codes,
        kiwoom_source=kiwoom_source,
        krx_source=krx_source,
        history_source=history_source,
        selection_session=selection_session,
        explicit_exclusion_codes=public_data_exclusion_codes(),
        active_common_equity_evidence=active_evidence,
        legacy_common_equity_evidence=legacy,
        target_count=target_count,
    )
    write_json_atomic(report_root / "shadow_universe.json", report)
    return {
        "status": "shadow_universe_collected",
        "report_path": str(report_root / "shadow_universe.json"),
        "source_root": str(source_root),
        "target_count": report["target_count"],
        "actual_count": report["actual_count"],
        "target_reached": report["target_reached"],
        "target_shortfall": report["target_shortfall"],
        "membership_fingerprint": report["membership_fingerprint"],
        "research_only": True,
        "orders_authorized": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Collect a current official maximum-safe shadow universe."
    )
    parser.add_argument("--env-file", type=Path, default=ROOT / "kiwoom.rest.env")
    parser.add_argument("--as-of", default=datetime.now(KST).strftime("%Y%m%d"))
    parser.add_argument("--selection-session", required=True)
    parser.add_argument("--target-count", type=int, default=DEFAULT_TARGET_COUNT)
    parser.add_argument("--progress-every", type=int, default=50)
    parser.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    parser.add_argument("--report-root", type=Path, default=DEFAULT_REPORT_ROOT)
    parser.add_argument("--reuse-daily-root", type=Path, default=DEFAULT_REUSE_DAILY_ROOT)
    args = parser.parse_args()
    if not 1 <= int(args.target_count) <= DEFAULT_TARGET_COUNT:
        parser.error("--target-count must be between 1 and 2,000")
    if int(args.progress_every) < 1:
        parser.error("--progress-every must be positive")
    result = collect_shadow_universe(
        env_file=args.env_file.resolve(),
        as_of=str(args.as_of),
        selection_session=str(args.selection_session),
        target_count=int(args.target_count),
        progress_every=int(args.progress_every),
        source_root_base=args.source_root.resolve(),
        report_root_base=args.report_root.resolve(),
        reuse_daily_root=args.reuse_daily_root.resolve(),
    )
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
