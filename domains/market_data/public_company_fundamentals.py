"""Read-only ka10001 snapshots and the public export boundary (no dividends).

Official contract, checked 2026-11-03:
https://openapi.kiwoom.com/guide/apiGuideContents/01/ka10001
``mac`` is in 100 million KRW; PER/ROE are vendor snapshots updated weekly or
during earnings season. ``collected_at`` is observation time, not fiscal time.
Only the documented _NX/_AL exchange suffixes may be removed from a response ID.

``observed`` means an identified, named response with at least one finite metric.
It does not mean all four metrics exist. Partial responses retain nulls and get
a receipt warning; only complete same-KST-day observations are reusable. Empty
responses are failures: keep the last observation stale, or emit unavailable.
Public export freshness follows the latest completed KRX session, so midnight
and market closures do not age a successful observation prematurely.
The export functions make no transport/auth calls. The existing package initializer
still imports the REST provider; this module does not change that behavior.
"""

from __future__ import annotations

import json
import math
import os
import re
import time
import uuid
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


KST = timezone(timedelta(hours=9))
SOURCE = "kiwoom_rest_ka10001"
METRIC_FIELDS = ("market_cap_krw", "per", "pbr", "roe")
STOCK_FIELDS = frozenset(("code", "name", *METRIC_FIELDS, "collected_at", "status"))
PAYLOAD_FIELDS = frozenset(("schema_version", "source", "updated_at", "stocks"))


class FundamentalsValidationError(ValueError):
    """A fixed, credential-free diagnostic; never includes a raw response."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def _code(value: Any) -> str:
    if not isinstance(value, str) or re.fullmatch(r"[0-9]{6}", value) is None:
        raise FundamentalsValidationError("invalid_stock_code")
    return value


def _codes(values: Iterable[str]) -> list[str]:
    result = [_code(value) for value in values]
    if len(result) != len(set(result)):
        raise FundamentalsValidationError("duplicate_stock_code")
    return result


def _now(value: datetime | None = None) -> datetime:
    value = value if value is not None else datetime.now(KST)
    if value.tzinfo is None or value.utcoffset() is None:
        raise FundamentalsValidationError("timezone_required")
    return value.astimezone(KST)


def _timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or "T" not in value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone(KST) if parsed.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    if isinstance(value, str):
        value = value.strip()
        if "," in value:
            if re.fullmatch(r"[+-]?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?", value) is None:
                return None
            value = value.replace(",", "")
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (ValueError, OverflowError):
        return None


def _metrics(row: Mapping[str, Any]) -> dict[str, float | None]:
    result = {key: _number(row.get(key)) for key in METRIC_FIELDS}
    if result["market_cap_krw"] is not None and result["market_cap_krw"] < 0:
        result["market_cap_krw"] = None
    return result


def _name(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _unavailable(code: str, name: str = "") -> dict[str, Any]:
    return {"code": code, "name": name, **dict.fromkeys(METRIC_FIELDS),
            "collected_at": None, "status": "unavailable"}


def normalize_company_fundamentals(
    code: str, body: Mapping[str, Any], *, collected_at: str, fallback_name: str = ""
) -> dict[str, Any]:
    """Validate response identity before reading the four public metric fields."""
    _code(code)
    if not isinstance(body, Mapping):
        raise FundamentalsValidationError("invalid_response")
    response_code = body.get("stk_cd")
    match = re.fullmatch(r"([0-9]{6})(?:_NX|_AL)?", response_code) if isinstance(response_code, str) else None
    if match is None or match.group(1) != code:
        raise FundamentalsValidationError("identity_mismatch")
    if _timestamp(collected_at) is None:
        raise FundamentalsValidationError("invalid_collected_at")
    name = _name(body.get("stk_nm")) or _name(fallback_name)
    if not name:
        raise FundamentalsValidationError("missing_name")
    market_cap = _number(body.get("mac"))
    if market_cap is not None:
        market_cap = _number(market_cap * 100_000_000) if market_cap >= 0 else None
    metrics = {"market_cap_krw": market_cap,
               **{key: _number(body.get(key)) for key in ("per", "pbr", "roe")}}
    if all(value is None for value in metrics.values()):
        raise FundamentalsValidationError("empty_metrics")
    return {"code": code, "name": name, **metrics,
            "collected_at": collected_at, "status": "observed"}


def project_public_company_fundamentals(
    payload: Any, accepted_codes: Iterable[str], now: datetime | None = None
) -> dict[str, Any]:
    """Project a sparse/untrusted cache into a strict public-only payload.

    Missing/invalid records become unavailable, never invented numbers or names.
    Staleness is based on each original observation, never top-level updated_at.
    Observations from the latest completed KRX session or later remain current
    until another session completes. Future timestamps and explicit collection
    failures remain stale even within that window.
    """
    from scripts.market_data_lifecycle import latest_completed_session_date

    current = _now(now)
    latest_session = latest_completed_session_date(current)
    codes = _codes(accepted_codes)
    valid_source = (isinstance(payload, Mapping) and type(payload.get("schema_version")) is int
                    and payload.get("schema_version") == 1
                    and payload.get("source") == SOURCE)
    raw_stocks = payload.get("stocks", {}) if valid_source else {}
    if not isinstance(raw_stocks, Mapping):
        raw_stocks = {}
    stocks: dict[str, dict[str, Any]] = {}
    for code in codes:
        row = raw_stocks.get(code)
        if not isinstance(row, Mapping) or row.get("code") != code:
            stocks[code] = _unavailable(code)
            continue
        name = _name(row.get("name"))
        collected = _timestamp(row.get("collected_at"))
        metrics = _metrics(row)
        if (row.get("status") not in ("observed", "stale") or not name
                or collected is None or all(value is None for value in metrics.values())):
            stocks[code] = _unavailable(code, name)
            continue
        fresh = collected.strftime("%Y%m%d") >= latest_session and collected <= current
        status = "observed" if fresh and row["status"] == "observed" else "stale"
        stocks[code] = {"code": code, "name": name, **metrics,
                        "collected_at": row["collected_at"], "status": status}
    updated_at = payload.get("updated_at") if valid_source else None
    return {"schema_version": 1, "source": SOURCE,
            "updated_at": updated_at if _timestamp(updated_at) else current.isoformat(),
            "stocks": stocks}


def sanitize_public_company_fundamentals(
    payload: Any, accepted_codes: Iterable[str], *, now: datetime | None = None
) -> dict[str, dict[str, Any]]:
    """Mapping-only convenience for exporters merging individual stock rows."""
    return project_public_company_fundamentals(payload, accepted_codes, now)["stocks"]


def load_public_company_fundamentals(
    cache_path: Path, accepted_codes: Iterable[str], *, now: datetime | None = None
) -> dict[str, dict[str, Any]]:
    """Optional cache read for exporters; unreadable cache yields unavailable rows."""
    try:
        payload = json.loads(Path(cache_path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        payload = None
    return sanitize_public_company_fundamentals(payload, accepted_codes, now=now)


def validate_public_company_fundamentals(payload: Any, allowed_codes: Iterable[str]) -> None:
    """Validate an accepted subset without freshness or coverage/count gates."""
    allowed = set(_codes(allowed_codes))
    if not isinstance(payload, dict) or set(payload) != PAYLOAD_FIELDS:
        raise FundamentalsValidationError("invalid_public_payload_fields")
    if type(payload["schema_version"]) is not int or payload["schema_version"] != 1 or payload["source"] != SOURCE:
        raise FundamentalsValidationError("invalid_cache_contract")
    if _timestamp(payload["updated_at"]) is None or not isinstance(payload["stocks"], dict):
        raise FundamentalsValidationError("invalid_cache_metadata")
    for code, row in payload["stocks"].items():
        _code(code)
        if code not in allowed:
            raise FundamentalsValidationError("stock_outside_allowed_membership")
        if not isinstance(row, dict) or set(row) != STOCK_FIELDS or row["code"] != code:
            raise FundamentalsValidationError("invalid_public_stock_fields_or_identity")
        if not isinstance(row["name"], str) or row["status"] not in ("observed", "stale", "unavailable"):
            raise FundamentalsValidationError("invalid_public_stock_metadata")
        for field in METRIC_FIELDS:
            value = row[field]
            if value is not None and (type(value) not in (int, float) or _number(value) is None
                                      or (field == "market_cap_krw" and value < 0)):
                raise FundamentalsValidationError("invalid_public_numeric_value")
        if row["status"] == "unavailable":
            if row["collected_at"] is not None or any(row[key] is not None for key in METRIC_FIELDS):
                raise FundamentalsValidationError("unavailable_has_observed_values")
        elif (not row["name"].strip() or _timestamp(row["collected_at"]) is None
              or all(row[key] is None for key in METRIC_FIELDS)):
            raise FundamentalsValidationError("observation_missing_values_or_provenance")


def load_company_fundamentals_universe(path: Path) -> dict[str, str]:
    """Same row-list or {rows: [...]} membership input as daily REST collectors."""
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        raise FundamentalsValidationError("unreadable_universe_path") from None
    rows = payload.get("rows") if isinstance(payload, dict) else payload
    if not isinstance(rows, list) or not rows or any(not isinstance(row, dict) for row in rows):
        raise FundamentalsValidationError("invalid_universe_rows")
    codes = _codes([str(row.get("code") or "").strip() for row in rows])
    # Use the existing public exclusion policy, without discovering new stocks.
    from domains.universe.symbol_exclusion_policy import public_data_exclusion_codes

    excluded = public_data_exclusion_codes()
    result = {code: _name(row.get("name")) for code, row in zip(codes, rows) if code not in excluded}
    if not result:
        raise FundamentalsValidationError("empty_public_universe")
    return result


def read_company_fundamentals_cache(path: Path) -> dict[str, Any] | None:
    """Fail on a damaged existing cache instead of silently overwriting it."""
    if not Path(path).exists():
        return None
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        raise FundamentalsValidationError("unreadable_existing_cache") from None
    if (not isinstance(payload, dict) or type(payload.get("schema_version")) is not int
            or payload.get("schema_version") != 1
            or payload.get("source") != SOURCE or not isinstance(payload.get("stocks"), dict)):
        raise FundamentalsValidationError("invalid_existing_cache_contract")
    return payload


def _request_failure_reason(exc: Exception) -> str:
    # Only collection needs the existing transport's error classification.
    from domains.market_data.kiwoom_rest_client import (
        AUTH_RETRY_RETURN_CODES, KiwoomRestApiError, KiwoomRestAuthenticationError,
        KiwoomRestHttpError,
    )

    if isinstance(exc, KiwoomRestAuthenticationError):
        return "authentication_failed"
    if isinstance(exc, KiwoomRestApiError) and exc.return_code in AUTH_RETRY_RETURN_CODES:
        return "authentication_failed"
    if isinstance(exc, KiwoomRestHttpError) and re.match(
        r"Kiwoom REST HTTP request failed \(status=(401|403),", str(exc)
    ):
        return "authentication_failed"
    return "request_failed"


def collect_public_company_fundamentals(
    transport: Any,
    universe: Mapping[str, str],
    *,
    previous: Any = None,
    codes: Iterable[str] | None = None,
    force: bool = False,
    now: datetime | None = None,
    max_duration_seconds: float = 600,
    progress_every: int = 100,
    progress: Callable[[dict[str, Any]], None] | None = None,
    monotonic: Callable[[], float] = time.monotonic,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Collect via existing rate-limited transport; never touch quote caches.

    A 10-minute default budget stops starting requests at the deadline. In-flight
    token acquisition still follows the existing transport's auth policy. Calls
    use <=5s data timeout and no extra data retries. Auth failure stops immediately;
    three consecutive request failures stop the remaining optional work. Identity
    mismatches are quarantined per code, never attributed to the requested stock.
    """
    membership = _codes(universe)
    selected = membership if codes is None else _codes(codes)
    if not membership or not selected or not set(selected).issubset(membership):
        raise FundamentalsValidationError("invalid_selected_membership")
    if not math.isfinite(max_duration_seconds) or max_duration_seconds <= 0:
        raise FundamentalsValidationError("invalid_collection_budget")
    started = _now(now)
    deadline = monotonic() + max_duration_seconds
    stocks = project_public_company_fundamentals(previous, membership, started)["stocks"]
    for code in membership:
        if not stocks[code]["name"]:
            stocks[code]["name"] = _name(universe[code])
    warnings: list[dict[str, Any]] = []
    receipt: dict[str, Any] = {"source": SOURCE, "started_at": started.isoformat(),
        "requested_count": len(selected), "attempted_count": 0, "refreshed_count": 0,
        "reused_count": 0, "failed_count": 0, "skipped_count": 0, "quarantined_count": 0,
        "stop_reason": None, "warnings": warnings}
    consecutive_failures = 0
    for index, code in enumerate(selected, 1):
        old = stocks[code]
        collected = _timestamp(old["collected_at"])
        # Export grace must not skip the existing daily collection/retry policy.
        reusable = (old["status"] == "observed" and collected is not None
                    and collected.date() == started.date()
                    and all(old[key] is not None for key in METRIC_FIELDS))
        if not force and reusable:
            receipt["reused_count"] += 1
        else:
            # A refresh failure must retain the original observation time.
            fallback = dict(old)
            if fallback["status"] != "unavailable":
                fallback["status"] = "stale"
            stocks[code] = fallback
            remaining = deadline - monotonic()
            if receipt["stop_reason"] is None and remaining < 0.1:
                receipt["stop_reason"] = "collection_budget_exhausted"
            if receipt["stop_reason"] is not None:
                receipt["skipped_count"] += 1
                warnings.append({"code": code, "reason": receipt["stop_reason"]})
            else:
                receipt["attempted_count"] += 1
                try:
                    response = transport.request("ka10001", "/api/dostk/stkinfo", {"stk_cd": code},
                                                 max_retries=0, timeout_seconds=min(5.0, remaining))
                    row = normalize_company_fundamentals(code, response.body,
                        collected_at=_now(now).isoformat(), fallback_name=universe[code])
                    stocks[code] = row
                    receipt["refreshed_count"] += 1
                    consecutive_failures = 0
                    missing = [field for field in METRIC_FIELDS if row[field] is None]
                    if missing:
                        warnings.append({"code": code, "reason": "partial_metrics", "fields": missing})
                except FundamentalsValidationError as exc:
                    warnings.append({"code": code, "reason": exc.reason})
                    receipt["failed_count"] += 1
                    receipt["quarantined_count"] += int(exc.reason == "identity_mismatch")
                    consecutive_failures = 0
                except Exception as exc:
                    reason = _request_failure_reason(exc)
                    warnings.append({"code": code, "reason": reason})
                    receipt["failed_count"] += 1
                    consecutive_failures += 1
                    if reason == "authentication_failed":
                        receipt["stop_reason"] = reason
                    elif consecutive_failures >= 3:
                        receipt["stop_reason"] = "consecutive_request_failures"
        if progress is not None and (index % max(1, progress_every) == 0 or index == len(selected)):
            progress({"stage": "company_fundamentals", "processed": index, "total": len(selected),
                      **{key: receipt[key] for key in ("attempted_count", "refreshed_count", "reused_count",
                                                     "failed_count", "skipped_count", "stop_reason")}})
    finished = _now(now).isoformat()
    payload = {"schema_version": 1, "source": SOURCE, "updated_at": finished, "stocks": stocks}
    validate_public_company_fundamentals(payload, membership)
    receipt.update({"finished_at": finished, "ok": True,
                    "status": "complete_with_warnings" if warnings else "complete",
                    "stale_count": sum(row["status"] == "stale" for row in stocks.values()),
                    "unavailable_count": sum(row["status"] == "unavailable" for row in stocks.values())})
    return payload, receipt


def write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, allow_nan=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
