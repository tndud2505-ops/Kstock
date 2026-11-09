"""Optional OpenDART report-period financials; no broker or runtime API calls.

Only explicit account aliases are accepted. All amounts are KRW, interim income
uses cumulative amounts when available, and CFS/OFS are never mixed. Diagnostics
are fixed tokens: raw responses, request URLs and exceptions are never logged.
"""

from __future__ import annotations

import io
import json
import math
import re
import time
import zipfile
from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from domains.market_data.public_company_fundamentals import (
    KST, _code, _codes, _name, _now, _timestamp, load_company_fundamentals_universe,
    write_json_atomic,
)

SOURCE = "opendart_fnlttMultiAcnt"
REPORTS = {"11013": (3, "1분기"), "11012": (6, "반기"), "11014": (9, "3분기"), "11011": (12, "사업보고서")}
ACCOUNTS = {
    "revenue_krw": ("매출액", "수익(매출액)", "영업수익", "매출", "영업수익(매출액)"),
    "operating_income_krw": ("영업이익", "영업이익(손실)", "영업손익"),
    "net_income_krw": ("당기순이익", "당기순이익(손실)", "당기순손익", "분기순이익", "분기순이익(손실)", "반기순이익", "반기순이익(손실)"),
    "total_assets_krw": ("자산총계",),
    "total_liabilities_krw": ("부채총계",),
    "total_equity_krw": ("자본총계",),
}
METRIC_FIELDS = tuple(ACCOUNTS)
PERIOD_FIELDS = ("bsns_year", "reprt_code", "period_label", "fs_div", "period_end", "rcept_no")
STOCK_FIELDS = frozenset(("code", "name", "status", *PERIOD_FIELDS, "cumulative_income", *METRIC_FIELDS))
PAYLOAD_FIELDS = frozenset(("schema_version", "source", "updated_at", "stocks"))


class FinancialsValidationError(ValueError):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def report_candidates(now: datetime | None = None) -> list[tuple[int, str]]:
    """Five most recent completed calendar periods, newest first (KST)."""
    current = _now(now).date()
    periods = [(year, report) for year in range(current.year, current.year - 3, -1)
               for report, (month, _) in sorted(REPORTS.items(), key=lambda item: -item[1][0])
               if date(year + (month == 12), month % 12 + 1, 1) <= current]
    return periods[:5]


def _amount(value: Any) -> int | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    if re.fullmatch(r"[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)", value) is None:
        return None
    # Keep exact KRW integers; an implausibly large value must not overflow JS.
    result = int(value.replace(",", ""))
    return result if abs(result) <= 2**53 - 1 else None


def _public_number(value: Any) -> bool:
    return type(value) is int and abs(value) <= 2**53 - 1


def _period_end(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    matches = re.findall(r"([0-9]{4})[.\-/]([0-9]{1,2})[.\-/]([0-9]{1,2})", value)
    try:
        return date(*map(int, matches[-1])).isoformat() if matches else None
    except ValueError:
        return None


def _unavailable(code: str, name: str = "") -> dict[str, Any]:
    return {"code": code, "name": name, "status": "unavailable", **dict.fromkeys(PERIOD_FIELDS),
            "cumulative_income": False, **dict.fromkeys(METRIC_FIELDS)}


def parse_corp_codes(content: bytes) -> dict[str, str]:
    """Read only CORPCODE.xml from the in-memory ZIP; never extract files."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            info = archive.getinfo("CORPCODE.xml")
            if info.file_size > 50_000_000:
                raise FinancialsValidationError("corp_map_too_large")
            root = ElementTree.fromstring(archive.read(info))
    except (KeyError, OSError, ValueError, zipfile.BadZipFile, ElementTree.ParseError):
        raise FinancialsValidationError("invalid_corp_map") from None
    result: dict[str, str] = {}
    for row in root.findall("list"):
        code, corp = (row.findtext(field, "").strip() for field in ("stock_code", "corp_code"))
        if not re.fullmatch(r"[0-9]{6}", code) or not re.fullmatch(r"[0-9]{8}", corp):
            continue
        if code in result and result[code] != corp:
            raise FinancialsValidationError("ambiguous_corp_identity")
        result[code] = corp
    if not result or len(set(result.values())) != len(result):
        raise FinancialsValidationError("invalid_corp_map_identity")
    return result


def normalize_company_financials(code: str, corp_code: str, rows: list[Any], *,
                                bsns_year: int, reprt_code: str, name: str) -> dict[str, Any]:
    _code(code)
    if reprt_code not in REPORTS or not _name(name):
        raise FinancialsValidationError("invalid_report_metadata")
    for row in rows:
        if (not isinstance(row, Mapping) or row.get("stock_code") != code or row.get("corp_code") != corp_code
                or str(row.get("bsns_year")) != str(bsns_year) or row.get("reprt_code") != reprt_code):
            raise FinancialsValidationError("identity_mismatch")
    for fs_div in ("CFS", "OFS"):
        # A correction's receipt is one observation; do not combine filings.
        receipts = sorted({row.get("rcept_no") for row in rows if row.get("fs_div") == fs_div
                           and isinstance(row.get("rcept_no"), str)
                           and re.fullmatch(r"[0-9]{14}", row["rcept_no"])}, reverse=True)
        for receipt in receipts:
            group = [row for row in rows if row.get("fs_div") == fs_div and row.get("rcept_no") == receipt]
            values: dict[str, int | None] = dict.fromkeys(METRIC_FIELDS)
            cumulative: list[bool] = []
            ends: set[str] = set()
            for field, aliases in ACCOUNTS.items():
                section = "BS" if field.startswith("total_") else "IS"
                for alias in aliases:
                    matches = [row for row in group if row.get("sj_div") == section
                               and re.sub(r"\s+", "", str(row.get("account_nm") or "")) == alias]
                    if not matches:
                        continue
                    row = matches[0]
                    added = _amount(row.get("thstrm_add_amount")) if section == "IS" else None
                    values[field] = added if added is not None else _amount(row.get("thstrm_amount"))
                    if values[field] is None:
                        continue
                    end = _period_end(row.get("thstrm_dt"))
                    if end:
                        ends.add(end)
                    if section == "IS":
                        cumulative.append(added is not None or reprt_code == "11011")
                    break
            if all(value is None for value in values.values()):
                continue
            if len(ends) > 1:
                raise FinancialsValidationError("inconsistent_report_basis")
            return {"code": code, "name": _name(name), "status": "observed", "bsns_year": bsns_year,
                    "reprt_code": reprt_code, "period_label": f"{bsns_year}년 {REPORTS[reprt_code][1]}",
                    "fs_div": fs_div, "period_end": next(iter(ends), None),
                    "cumulative_income": bool(cumulative) and all(cumulative), "rcept_no": receipt, **values}
    raise FinancialsValidationError("empty_metrics")


def _valid_observation(row: Mapping[str, Any]) -> bool:
    year, report = row.get("bsns_year"), row.get("reprt_code")
    end = row.get("period_end")
    return (row.get("status") == "observed" and bool(_name(row.get("name")))
            and type(year) is int and 1000 <= year <= 9999 and isinstance(report, str) and report in REPORTS
            and row.get("period_label") == f"{year}년 {REPORTS[report][1]}" and row.get("fs_div") in ("CFS", "OFS")
            and (end is None or (isinstance(end, str) and _period_end(end) == end))
            and isinstance(row.get("rcept_no"), str) and re.fullmatch(r"[0-9]{14}", row["rcept_no"]) is not None
            and type(row.get("cumulative_income")) is bool
            and any(_public_number(row.get(key)) for key in METRIC_FIELDS))


def project_public_company_financials(payload: Any, accepted_codes: Iterable[str],
                                     now: datetime | None = None) -> dict[str, Any]:
    """Whitelist accepted identities and fields. Report data never ages by day."""
    current, codes = _now(now), _codes(accepted_codes)
    valid = (isinstance(payload, Mapping) and type(payload.get("schema_version")) is int
             and payload.get("schema_version") == 1 and payload.get("source") == SOURCE)
    raw = payload.get("stocks") if valid else None
    raw = raw if isinstance(raw, Mapping) else {}
    stocks = {}
    for code in codes:
        row = raw.get(code)
        if not isinstance(row, Mapping) or row.get("code") != code:
            stocks[code] = _unavailable(code)
            continue
        sanitized = {"code": code, "name": _name(row.get("name")), "status": row.get("status"),
                     **{key: row.get(key) for key in PERIOD_FIELDS}, "cumulative_income": row.get("cumulative_income"),
                     **{key: row.get(key) if _public_number(row.get(key)) else None for key in METRIC_FIELDS}}
        stocks[code] = sanitized if _valid_observation(sanitized) else _unavailable(code, sanitized["name"])
    updated = payload.get("updated_at") if valid else None
    return {"schema_version": 1, "source": SOURCE, "updated_at": updated if _timestamp(updated) else current.isoformat(), "stocks": stocks}


def validate_public_company_financials(payload: Any, allowed_codes: Iterable[str]) -> None:
    allowed = set(_codes(allowed_codes))
    if (not isinstance(payload, dict) or set(payload) != PAYLOAD_FIELDS
            or type(payload["schema_version"]) is not int or payload["schema_version"] != 1 or payload["source"] != SOURCE
            or _timestamp(payload["updated_at"]) is None or not isinstance(payload["stocks"], dict)):
        raise FinancialsValidationError("invalid_public_contract")
    for code, row in payload["stocks"].items():
        _code(code)
        if code not in allowed:
            raise FinancialsValidationError("stock_outside_allowed_membership")
        if (not isinstance(row, dict) or set(row) != STOCK_FIELDS or row["code"] != code
                or not isinstance(row["name"], str) or type(row["cumulative_income"]) is not bool):
            raise FinancialsValidationError("invalid_public_stock_fields_or_identity")
        if any(row[key] is not None and not _public_number(row[key]) for key in METRIC_FIELDS):
            raise FinancialsValidationError("invalid_public_numeric_value")
        if row["status"] == "unavailable":
            if row != _unavailable(code, row["name"]):
                raise FinancialsValidationError("unavailable_has_observed_values")
        elif not _valid_observation(row):
            raise FinancialsValidationError("invalid_report_observation")


class OpenDartTransport:
    """Bounded read-only requests, no retries and no credential-bearing errors."""

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    def request(self, endpoint: str, params: Mapping[str, Any], *, timeout_seconds: float) -> Any:
        try:
            request = Request(f"https://opendart.fss.or.kr/api/{endpoint}?{urlencode({**params, 'crtfc_key': self._api_key})}",
                              headers={"User-Agent": "KSTOCK public financials"})
            with urlopen(request, timeout=timeout_seconds) as response:
                raw = response.read(50_000_001)
            if len(raw) > 50_000_000:
                raise ValueError()
            return raw if endpoint == "corpCode.xml" else json.loads(raw)
        except Exception:
            raise FinancialsValidationError("request_failed") from None


def collect_public_company_financials(transport: Any, universe: Mapping[str, str], *,
                                     corp_cache_path: Path, previous: Any = None, now: datetime | None = None,
                                     max_calls: int = 300, max_duration_seconds: float = 600,
                                     monotonic: Callable[[], float] = time.monotonic) -> tuple[dict[str, Any], dict[str, Any]]:
    current, codes = _now(now), _codes(universe)
    if not codes or type(max_calls) is not int or max_calls <= 0 or not math.isfinite(max_duration_seconds) or max_duration_seconds <= 0:
        raise FinancialsValidationError("invalid_collection_budget_or_membership")
    deadline = monotonic() + max_duration_seconds
    payload = project_public_company_financials(previous, codes, current)
    stocks = payload["stocks"]
    for code in codes:
        stocks[code]["name"] = stocks[code]["name"] or _name(universe[code])
    receipt: dict[str, Any] = {"source": SOURCE, "started_at": current.isoformat(), "requested_count": len(codes),
                               "attempted_count": 0, "refreshed_count": 0, "quarantined_count": 0,
                               "stop_reason": None, "warnings": []}

    def warn(reason: str, **details: Any) -> None:
        receipt["warnings"].append({"reason": reason, **details})

    def request(endpoint: str, params: Mapping[str, Any]) -> Any:
        remaining = deadline - monotonic()
        if receipt["attempted_count"] >= max_calls or remaining < 0.1:
            receipt["stop_reason"] = "call_budget_exhausted" if receipt["attempted_count"] >= max_calls else "duration_budget_exhausted"
            raise FinancialsValidationError(receipt["stop_reason"])
        receipt["attempted_count"] += 1
        return transport.request(endpoint, params, timeout_seconds=min(10.0, remaining))

    corp_codes = None
    try:
        cached = json.loads(corp_cache_path.read_text(encoding="utf-8-sig"))
        cached_at = _timestamp(cached.get("updated_at"))
        mapping = cached.get("stocks")
        if (cached_at and timedelta(0) <= current - cached_at < timedelta(days=7) and isinstance(mapping, dict) and mapping
                and all(isinstance(k, str) and re.fullmatch(r"[0-9]{6}", k) and isinstance(v, str) and re.fullmatch(r"[0-9]{8}", v) for k, v in mapping.items())
                and len(set(mapping.values())) == len(mapping)):
            corp_codes = mapping
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    if corp_codes is None:
        try:
            corp_codes = parse_corp_codes(request("corpCode.xml", {}))
            try:
                write_json_atomic(corp_cache_path, {"updated_at": current.isoformat(), "stocks": corp_codes})
            except OSError:
                warn("corp_map_cache_write_failed")
        except Exception:
            receipt["stop_reason"] = receipt["stop_reason"] or "corp_map_request_failed"
            warn(receipt["stop_reason"])
            corp_codes = {}
    pending = [code for code in codes if code in corp_codes]
    for code in codes:
        if code not in corp_codes:
            warn("corp_code_unavailable", code=code)
    found: set[str] = set()
    for year, report in report_candidates(current):
        if not pending or receipt["stop_reason"]:
            break
        for offset in range(0, len(pending), 100):
            if receipt["stop_reason"]:
                break
            batch = pending[offset:offset + 100]
            try:
                body = request("fnlttMultiAcnt.json", {"corp_code": ",".join(corp_codes[code] for code in batch),
                                                      "bsns_year": str(year), "reprt_code": report})
                if not isinstance(body, Mapping):
                    raise FinancialsValidationError("invalid_response")
                status = body.get("status")
                if status == "013":
                    continue
                if status == "020":
                    receipt["stop_reason"] = "rate_limited"
                    warn("rate_limited")
                    break
                if status != "000" or not isinstance(body.get("list"), list):
                    raise FinancialsValidationError("batch_response_failed")
                rows = body["list"]
                for code in batch:
                    related = [row for row in rows if isinstance(row, Mapping)
                               and (row.get("corp_code") == corp_codes[code] or row.get("stock_code") == code)]
                    if not related:
                        continue
                    try:
                        observed = normalize_company_financials(code, corp_codes[code], related,
                            bsns_year=year, reprt_code=report, name=universe[code])
                        old = stocks[code]
                        old_order = (old["bsns_year"], REPORTS[old["reprt_code"]][0], old["rcept_no"]) if old["status"] == "observed" else (0, 0, "")
                        new_order = (year, REPORTS[report][0], observed["rcept_no"])
                        if new_order >= old_order:
                            stocks[code] = observed
                            receipt["refreshed_count"] += 1
                        # The company has data at this candidate; no older calls.
                        found.add(code)
                    except FinancialsValidationError as exc:
                        warn(exc.reason, code=code)
                        receipt["quarantined_count"] += int(exc.reason == "identity_mismatch")
            except Exception:
                warn(receipt["stop_reason"] or "batch_request_failed", bsns_year=year, reprt_code=report)
        pending = [code for code in pending if code not in found]
    for code in pending:
        warn(receipt["stop_reason"] or "report_unavailable", code=code)
    payload["updated_at"] = current.isoformat()
    validate_public_company_financials(payload, codes)
    receipt.update({"ok": True, "status": "complete_with_warnings" if receipt["warnings"] else "complete",
                    "finished_at": current.isoformat(),
                    "retained_count": sum(row["status"] == "observed" for row in stocks.values()) - receipt["refreshed_count"],
                    "unavailable_count": sum(row["status"] == "unavailable" for row in stocks.values())})
    return payload, receipt
