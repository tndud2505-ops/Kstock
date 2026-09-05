from __future__ import annotations

import hashlib
import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from domains.anomaly.rest_snapshot_application import (
    CALCULATION_VERSION,
    RISK_POLICY_VERSION,
    validate_anomaly_scoring_snapshot,
    validate_anomaly_summary,
)
from domains.universe.tradable_core import tradable_core_membership_identity
from scripts.market_data_lifecycle import latest_completed_session_date, parse_closed_dates


RECEIPT_SCHEMA_VERSION = 2
DEFAULT_MAX_WALL_AGE_MINUTES = 8 * 24 * 60
ANOMALY_MAX_PROVIDER_SESSION_LAG = 1
RECEIPT_FILENAME = "premarket_data_ready.json"


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"premarket artifact is unreadable: {path}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError(f"premarket artifact must be a JSON object: {path}")
    return payload


def _parse_timestamp(value: Any) -> datetime:
    raw = str(value or "").strip()
    if not raw:
        raise RuntimeError("premarket artifact timestamp is missing")
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RuntimeError("premarket artifact timestamp is invalid") from exc
    if parsed.tzinfo is None:
        raise RuntimeError("premarket artifact timestamp must include a timezone")
    return parsed


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _expected_as_of_date(now: datetime, closed_dates: Iterable[str] | None = None) -> str:
    compact = latest_completed_session_date(now, closed_dates=closed_dates)
    return datetime.strptime(compact, "%Y%m%d").date().isoformat()


def _session_lag(
    actual_as_of: str,
    expected_as_of: str,
    *,
    closed_dates: Iterable[str] | None = None,
) -> int:
    try:
        actual = date.fromisoformat(actual_as_of)
        expected = date.fromisoformat(expected_as_of)
    except ValueError as exc:
        raise RuntimeError("anomaly as_of_date is invalid") from exc
    if actual > expected:
        raise RuntimeError(
            "anomaly as_of_date is later than the latest completed KRX session: "
            f"actual={actual_as_of} expected={expected_as_of}"
        )
    closed = parse_closed_dates(
        closed_dates,
        years=range(actual.year, expected.year + 1),
    )
    if actual.weekday() >= 5 or actual.strftime("%Y%m%d") in closed:
        raise RuntimeError(f"anomaly as_of_date is not a KRX session: actual={actual_as_of}")
    cursor = expected
    lag = 0
    while cursor > actual:
        cursor -= timedelta(days=1)
        while cursor.weekday() >= 5 or cursor.strftime("%Y%m%d") in closed:
            cursor -= timedelta(days=1)
        lag += 1
    if cursor != actual:
        raise RuntimeError(f"anomaly as_of_date is not aligned to a KRX session: actual={actual_as_of}")
    return lag


def _snapshot_paths(project_root: Path) -> tuple[Path, Path, Path]:
    cache_root = Path(project_root) / "cache"
    return (
        cache_root / "public_anomaly_summary.json",
        cache_root / "anomaly_scoring_latest.json",
        cache_root / RECEIPT_FILENAME,
    )


def validate_anomaly_premarket_data(
    project_root: Path,
    *,
    active_codes: Iterable[str],
    now: datetime,
    max_wall_age_minutes: float = DEFAULT_MAX_WALL_AGE_MINUTES,
    require_receipt: bool = True,
    closed_dates: Iterable[str] | None = None,
    max_as_of_session_lag: int = 0,
) -> dict[str, Any]:
    """Validate one exact, point-in-time anomaly pair for the next KRX session."""

    if int(max_as_of_session_lag) < 0:
        raise ValueError("max_as_of_session_lag must be zero or positive")
    normalized_closed_dates = tuple(closed_dates or ())
    codes = [str(code or "").strip() for code in active_codes]
    identity = tradable_core_membership_identity(codes)
    public_path, scoring_path, receipt_path = _snapshot_paths(project_root)
    if not public_path.is_file():
        raise RuntimeError(f"anomaly public snapshot is missing: {public_path}")
    if not scoring_path.is_file():
        raise RuntimeError(f"anomaly scoring snapshot is missing: {scoring_path}")
    public = _read_json(public_path)
    scoring = _read_json(scoring_path)
    try:
        validate_anomaly_summary(public, expected_universe_count=identity["count"])
        validate_anomaly_scoring_snapshot(scoring, expected_codes=set(codes))
    except (TypeError, ValueError, OverflowError) as exc:
        raise RuntimeError(f"anomaly artifact schema validation failed: {str(exc)[:500]}") from exc

    public_snapshot = public.get("snapshot") if isinstance(public.get("snapshot"), dict) else {}
    scoring_snapshot = scoring.get("snapshot") if isinstance(scoring.get("snapshot"), dict) else {}
    public_rows = public.get("risk_pressure") if isinstance(public.get("risk_pressure"), list) else []
    scoring_rows = scoring.get("rows") if isinstance(scoring.get("rows"), list) else []

    expected_as_of = _expected_as_of_date(now, normalized_closed_dates)
    actual_as_of = str(public_snapshot.get("as_of_date") or "")
    session_lag = _session_lag(
        actual_as_of,
        expected_as_of,
        closed_dates=normalized_closed_dates,
    )
    if session_lag > int(max_as_of_session_lag):
        raise RuntimeError(
            "anomaly as_of_date does not match the latest completed KRX session: "
            f"actual={actual_as_of} expected={expected_as_of} "
            f"session_lag={session_lag} allowed={int(max_as_of_session_lag)}"
        )
    collected_at = _parse_timestamp(public_snapshot.get("collected_at"))
    age_minutes = max(
        0.0,
        (now.astimezone(timezone.utc) - collected_at.astimezone(timezone.utc)).total_seconds() / 60.0,
    )
    if age_minutes > float(max_wall_age_minutes):
        raise RuntimeError(f"anomaly snapshot exceeds wall-age limit: age_minutes={age_minutes:.1f}")
    if public_snapshot.get("calculation_version") != CALCULATION_VERSION:
        raise RuntimeError(
            f"anomaly public snapshot calculation version must be {CALCULATION_VERSION}"
        )
    if scoring_snapshot.get("calculation_version") != CALCULATION_VERSION:
        raise RuntimeError(
            f"anomaly scoring snapshot calculation version must be {CALCULATION_VERSION}"
        )

    public_codes = [str(row.get("code") or "") for row in public_rows if isinstance(row, dict)]
    scoring_codes = [str(row.get("code") or "") for row in scoring_rows if isinstance(row, dict)]
    if tuple(sorted(public_codes)) != identity["codes"] or tuple(sorted(scoring_codes)) != identity["codes"]:
        raise RuntimeError("anomaly pair does not match the exact active tradable-core membership")
    if public_snapshot.get("universe_fingerprint") != identity["fingerprint"]:
        raise RuntimeError("anomaly universe fingerprint does not match the active membership")
    if any(
        not isinstance(row, dict) or row.get("risk_policy_version") != RISK_POLICY_VERSION
        for row in (*public_rows, *scoring_rows)
    ):
        raise RuntimeError(
            f"anomaly rows risk policy version must be {RISK_POLICY_VERSION}"
        )
    for field in ("snapshot_id", "universe_fingerprint", "as_of_date"):
        value = public_snapshot.get(field)
        if not value or scoring_snapshot.get(field) != value:
            raise RuntimeError(f"anomaly snapshot identity mismatch: {field}")

    result = {
        "as_of_date": actual_as_of,
        "expected_as_of_date": expected_as_of,
        "session_lag": session_lag,
        "trading_session_ready": session_lag == 0,
        "collected_at": collected_at.isoformat(),
        "age_minutes": round(age_minutes, 3),
        "snapshot_id": str(public_snapshot["snapshot_id"]),
        "universe_count": int(identity["count"]),
        "universe_fingerprint": str(identity["fingerprint"]),
        "calculation_version": CALCULATION_VERSION,
        "risk_policy_version": RISK_POLICY_VERSION,
        "public_sha256": _sha256_file(public_path),
        "scoring_sha256": _sha256_file(scoring_path),
    }
    if not require_receipt:
        return result

    if not receipt_path.is_file():
        raise RuntimeError(f"premarket data receipt is missing: {receipt_path}")
    receipt = _read_json(receipt_path)
    required_receipt = {
        "schema_version": RECEIPT_SCHEMA_VERSION,
        "status": "ready",
        **{key: result[key] for key in (
            "as_of_date",
            "expected_as_of_date",
            "session_lag",
            "trading_session_ready",
            "snapshot_id",
            "universe_count",
            "universe_fingerprint",
            "calculation_version",
            "risk_policy_version",
            "public_sha256",
            "scoring_sha256",
        )},
    }
    for key, expected in required_receipt.items():
        if receipt.get(key) != expected:
            raise RuntimeError(f"premarket data receipt mismatch: {key}")
    _parse_timestamp(receipt.get("verified_at"))
    result["receipt_path"] = str(receipt_path)
    result["verified_at"] = str(receipt.get("verified_at") or "")
    return result


def write_anomaly_premarket_receipt(
    project_root: Path,
    *,
    active_codes: Iterable[str],
    now: datetime,
    max_wall_age_minutes: float = DEFAULT_MAX_WALL_AGE_MINUTES,
    closed_dates: Iterable[str] | None = None,
    max_as_of_session_lag: int = 0,
) -> dict[str, Any]:
    validated = validate_anomaly_premarket_data(
        project_root,
        active_codes=active_codes,
        now=now,
        max_wall_age_minutes=max_wall_age_minutes,
        require_receipt=False,
        closed_dates=closed_dates,
        max_as_of_session_lag=max_as_of_session_lag,
    )
    receipt = {
        "schema_version": RECEIPT_SCHEMA_VERSION,
        "status": "ready",
        "verified_at": now.isoformat(),
        **{key: validated[key] for key in (
            "as_of_date",
            "expected_as_of_date",
            "session_lag",
            "trading_session_ready",
            "snapshot_id",
            "universe_count",
            "universe_fingerprint",
            "calculation_version",
            "risk_policy_version",
            "public_sha256",
            "scoring_sha256",
        )},
    }
    _, _, receipt_path = _snapshot_paths(project_root)
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = receipt_path.with_name(f".{receipt_path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, receipt_path)
    return receipt


__all__ = [
    "ANOMALY_MAX_PROVIDER_SESSION_LAG",
    "DEFAULT_MAX_WALL_AGE_MINUTES",
    "RECEIPT_FILENAME",
    "validate_anomaly_premarket_data",
    "write_anomaly_premarket_receipt",
]
