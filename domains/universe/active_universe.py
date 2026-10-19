from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from domains.universe.shadow_universe import verify_shadow_universe


ROOT = Path(__file__).resolve().parents[2]
ACTIVE_UNIVERSE_SCHEMA_VERSION = "active-tradable-core-universe-v2"
ACTIVE_UNIVERSE_AUTHORITY_CONTRACT = "operator-approved-maximum-safe-live-v1"
DEFAULT_ACTIVE_UNIVERSE_ROOT = ROOT / "cache" / "active-universe"
DEFAULT_ACTIVE_UNIVERSE_PATH = DEFAULT_ACTIVE_UNIVERSE_ROOT / "current.json"
# The approved candidate already seals its exact expected count and membership.
# Keep only a non-empty lower bound here; the measured capacity ceiling remains
# a separate hard safety constraint.
MINIMUM_LIVE_UNIVERSE_COUNT = 1
MAXIMUM_LIVE_UNIVERSE_COUNT = 2_000
MAXIMUM_SOURCE_AGE_DAYS = 7
_CODE = re.compile(r"[0-9]{6}")
_SHA256 = re.compile(r"[0-9a-f]{64}")


def _canonical_bytes(payload: Any) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha256(payload: Any) -> str:
    raw = payload if isinstance(payload, bytes) else _canonical_bytes(payload)
    return hashlib.sha256(raw).hexdigest()


def _membership_fingerprint(codes: Iterable[str]) -> str:
    return hashlib.sha256("\n".join(sorted(codes)).encode("ascii")).hexdigest()


def _parse_session(value: Any, *, field: str) -> datetime:
    token = str(value or "").strip()
    try:
        parsed = datetime.strptime(token, "%Y%m%d")
    except ValueError as exc:
        raise ValueError(f"active universe {field} is invalid") from exc
    return parsed.replace(tzinfo=timezone.utc)


def _validated_codes(values: Iterable[Any]) -> list[str]:
    codes = [str(value or "").strip() for value in values]
    if (
        not MINIMUM_LIVE_UNIVERSE_COUNT <= len(codes) <= MAXIMUM_LIVE_UNIVERSE_COUNT
        or codes != sorted(set(codes))
        or any(_CODE.fullmatch(code) is None for code in codes)
    ):
        raise ValueError("active universe membership is invalid")
    return codes


def _metadata_references(
    references: Sequence[Sequence[Mapping[str, Any]]],
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    by_code: dict[str, dict[str, Any]] = {}
    fingerprints: list[str] = []
    for rows in references:
        normalized: list[dict[str, Any]] = []
        for raw in rows:
            if not isinstance(raw, Mapping):
                raise ValueError("active universe metadata reference is invalid")
            row = dict(raw)
            code = str(row.get("code") or "").strip()
            if _CODE.fullmatch(code) is None:
                raise ValueError("active universe metadata reference code is invalid")
            row["code"] = code
            normalized.append(row)
            by_code.setdefault(code, row)
        fingerprints.append(_sha256(normalized))
    return by_code, fingerprints


def build_active_universe_candidate(
    shadow_payload: Mapping[str, Any],
    *,
    metadata_references: Sequence[Sequence[Mapping[str, Any]]],
    expected_shadow_artifact_fingerprint: str,
    expected_count: int,
    approval_id: str,
    approved_at: datetime,
) -> dict[str, Any]:
    """Convert one sealed current-membership research artifact into live membership.

    This grants membership authority only. It never grants order or broker authority,
    and it does not turn current membership into point-in-time research evidence.
    """

    source_fingerprint = str(shadow_payload.get("artifact_fingerprint") or "")
    shadow = verify_shadow_universe(shadow_payload)
    if (
        not _SHA256.fullmatch(expected_shadow_artifact_fingerprint)
        or source_fingerprint != expected_shadow_artifact_fingerprint
    ):
        raise ValueError("active universe shadow artifact fingerprint mismatch")
    if int(shadow.get("actual_count") or 0) != int(expected_count):
        raise ValueError("active universe expected count mismatch")
    codes = _validated_codes(shadow.get("codes") or [])
    if len(codes) != int(expected_count):
        raise ValueError("active universe shadow membership count mismatch")
    rows = shadow.get("rows")
    if (
        not isinstance(rows, list)
        or any(not isinstance(row, Mapping) for row in rows)
        or [str(row.get("code") or "") for row in rows] != codes
    ):
        raise ValueError("active universe shadow rows are invalid")
    if (
        shadow.get("research_only") is not True
        or shadow.get("live_authority") is not False
        or shadow.get("activation_allowed") is not False
        or shadow.get("point_in_time_membership") is not False
    ):
        raise ValueError("active universe source authority is invalid")

    approved = approved_at.astimezone(timezone.utc)
    selection = _parse_session(shadow.get("selection_session"), field="selection_session")
    source_age = approved - selection
    if source_age < timedelta(0) or source_age > timedelta(days=MAXIMUM_SOURCE_AGE_DAYS + 1):
        raise ValueError("active universe source is stale or from the future")
    approval = str(approval_id or "").strip()
    if not approval or len(approval) > 200:
        raise ValueError("active universe approval id is invalid")

    reference_by_code, reference_fingerprints = _metadata_references(
        metadata_references
    )
    resolved_rows: list[dict[str, Any]] = []
    unclassified_codes: list[str] = []
    for source in rows:
        code = str(source["code"])
        reference = reference_by_code.get(code, {})
        group_key = str(reference.get("group_key") or "").strip()
        if not group_key:
            group_key = f"unclassified_{code}"
            unclassified_codes.append(code)
        name = str(source.get("name") or reference.get("name") or code).strip()
        market = str(source.get("market") or reference.get("market") or "").strip()
        if not name or len(name) > 200 or len(group_key) > 100 or not market:
            raise ValueError("active universe resolved metadata is invalid")
        resolved_rows.append(
            {
                "code": code,
                "name": name,
                "group_key": group_key,
                "industry": reference.get("industry") or source.get("industry"),
                "sub_industry": reference.get("sub_industry"),
                "market": market,
                "is_etf": False,
            }
        )

    payload: dict[str, Any] = {
        "schema_version": ACTIVE_UNIVERSE_SCHEMA_VERSION,
        "authority_contract": ACTIVE_UNIVERSE_AUTHORITY_CONTRACT,
        "activation_scope": "live_current_membership_only",
        "historical_point_in_time_authority": False,
        "orders_authorized": False,
        "broker_authority_granted": False,
        "target_count": int(shadow.get("target_count") or 0),
        "universe_count": len(codes),
        "codes": codes,
        "membership_fingerprint": _membership_fingerprint(codes),
        "rows": resolved_rows,
        "source_shadow_artifact_fingerprint": source_fingerprint,
        "source_shadow_membership_fingerprint": shadow.get("membership_fingerprint"),
        "source_selection_session": shadow.get("selection_session"),
        "source_receipts": shadow.get("sources"),
        "approval_id": approval,
        "approved_at": approved.isoformat(),
        "metadata_reference_sha256": reference_fingerprints,
        "classified_metadata_count": len(codes) - len(unclassified_codes),
        "unclassified_metadata_count": len(unclassified_codes),
        "unclassified_codes_sha256": _sha256(unclassified_codes),
    }
    payload["artifact_id"] = _sha256(payload)
    return verify_active_universe(payload)


def repair_missing_industries(
    payload: Mapping[str, Any],
    *,
    official_rows: Sequence[Mapping[str, Any]],
    source_receipt: Mapping[str, Any],
    expected_artifact_id: str,
) -> dict[str, Any]:
    """Fill missing official metadata without reselecting or reapproving members."""
    verified = verify_active_universe(payload, expected_artifact_id=expected_artifact_id)
    if (
        source_receipt.get("provider") != "krx"
        or not _SHA256.fullmatch(str(source_receipt.get("raw_sha256") or ""))
        or source_receipt.get("normalized_rows_sha256") != _sha256(official_rows)
    ):
        raise ValueError("industry metadata source receipt is invalid")
    official_by_code: dict[str, dict[str, Any]] = {}
    for raw in official_rows:
        row = dict(raw)
        code = str(row.get("code") or "")
        if _CODE.fullmatch(code) is None:
            raise ValueError("industry metadata source code is invalid")
        if code in official_by_code and official_by_code[code] != row:
            raise ValueError(f"industry metadata source conflicts: {code}")
        official_by_code[code] = row
    rows = []
    repaired = False
    for original in verified["rows"]:
        row = dict(original)
        if not str(row.get("industry") or "").strip():
            official = official_by_code.get(row["code"], {})
            industry = " ".join(str(official.get("industry") or "").split())
            if industry:
                if official.get("market") != row.get("market"):
                    raise ValueError(f"industry metadata market mismatch: {row['code']}")
                row["industry"] = industry
                repaired = True
        rows.append(row)
    if not repaired:
        return verified
    amended = {
        **verified,
        "rows": rows,
        "source_receipts": {
            **verified["source_receipts"],
            "industry_metadata": {
                **source_receipt,
                "previous_active_artifact_id": verified["artifact_id"],
            },
        },
    }
    amended.pop("artifact_id")
    amended["artifact_id"] = _sha256(amended)
    return verify_active_universe(amended)


def remove_approved_members(
    payload: Mapping[str, Any], *, codes: Sequence[str],
    source_receipt: Mapping[str, Any], expected_artifact_id: str,
    source_shadow: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Remove an explicitly approved subset without reselecting other members."""
    verified = verify_active_universe(payload, expected_artifact_id=expected_artifact_id)
    removed = _validated_codes(sorted(codes))
    if not set(removed) < set(verified["codes"]):
        raise ValueError("membership removal must be a non-empty proper subset of current codes")
    if (source_receipt.get("codes") != removed
            or not str(source_receipt.get("approval_id") or "").strip()):
        raise ValueError("membership removal source receipt does not bind the approved codes")
    shadow = verify_shadow_universe(source_shadow)
    if (source_shadow.get("artifact_fingerprint") != verified["source_shadow_artifact_fingerprint"]
            or shadow["codes"] != verified["codes"]
            or shadow["membership_fingerprint"] != verified["membership_fingerprint"]):
        raise ValueError("membership removal source shadow does not match current membership")
    remaining = [code for code in verified["codes"] if code not in removed]
    rows = [dict(row) for row in verified["rows"] if row["code"] not in removed]
    # Keep the source/active equality required by existing feature-tape owners.
    # This is an approved subtraction, never a new ranking or source collection.
    removed_shadow_rows = [row for row in shadow["rows"] if row["code"] in removed]
    shadow_rows = [row for row in shadow["rows"] if row["code"] not in removed]
    ranks = {row["code"]: rank for rank, row in enumerate(
        sorted(shadow_rows, key=lambda row: row["selection_rank"]), 1)}
    shadow["rows"] = [{**row, "selection_rank": ranks[row["code"]]} for row in shadow_rows]
    shadow["codes"] = remaining
    shadow["membership_fingerprint"] = _membership_fingerprint(remaining)
    shadow["actual_count"] = len(remaining)
    shadow["target_reached"] = len(remaining) == shadow["target_count"]
    shadow["target_shortfall"] = shadow["target_count"] - len(remaining)
    shadow["shadow_universe_id"] = f"shadow_common_equity_{len(remaining)}_of_{shadow['target_count']}_v1"
    shadow["counts"]["selected"] = len(remaining)
    shadow["counts"]["eligible"] -= len(removed)
    removed_anchors = sum(bool(row["active_anchor"]) for row in removed_shadow_rows)
    shadow["counts"]["active_retained"] -= removed_anchors
    shadow["counts"]["active_removed"] += removed_anchors
    shadow["counts"]["selected_additions"] -= len(removed) - removed_anchors
    for row in removed_shadow_rows:
        shadow["classification_source_counts"][row["classification_source"]] -= 1
    reason = "operator_approved_delisting"
    shadow["excluded_rows"] = sorted(
        shadow["excluded_rows"] + [{"code": code, "reason": reason} for code in removed],
        key=lambda row: (row["code"], row["reason"]))
    shadow["excluded_counts"][reason] = shadow["excluded_counts"].get(reason, 0) + len(removed)
    shadow["excluded_rows_fingerprint"] = _sha256(shadow["excluded_rows"])
    if shadow["target_shortfall"] and "target_count_not_reached" not in shadow["blockers"]:
        shadow["blockers"].append("target_count_not_reached")
    shadow["sources"]["membership_removal"] = {
        **source_receipt, "previous_shadow_artifact_fingerprint": source_shadow["artifact_fingerprint"]}
    shadow["artifact_fingerprint"] = _sha256(shadow)
    verify_shadow_universe(shadow)
    unclassified = [row["code"] for row in rows
                    if row["group_key"] == f"unclassified_{row['code']}"]
    amended = {
        **verified, "codes": remaining, "rows": rows, "universe_count": len(remaining),
        "membership_fingerprint": _membership_fingerprint(remaining),
        "source_shadow_artifact_fingerprint": shadow["artifact_fingerprint"],
        "source_shadow_membership_fingerprint": shadow["membership_fingerprint"],
        "classified_metadata_count": len(remaining) - len(unclassified),
        "unclassified_metadata_count": len(unclassified),
        "unclassified_codes_sha256": _sha256(unclassified),
        "source_receipts": {
            **verified["source_receipts"],
            "membership_removal": {**source_receipt, "previous_active_artifact_id": verified["artifact_id"]},
        },
    }
    # The original selection and its approval remain historical. The removal
    # receipt records this narrower authority; immutable releases retain both.
    amended.pop("artifact_id")
    amended["artifact_id"] = _sha256(amended)
    return verify_active_universe(amended), shadow


def verify_active_universe(
    payload: Mapping[str, Any],
    *,
    expected_artifact_id: str | None = None,
) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise ValueError("active universe payload must be an object")
    body = dict(payload)
    artifact_id = str(body.pop("artifact_id", ""))
    if not _SHA256.fullmatch(artifact_id) or _sha256(body) != artifact_id:
        raise ValueError("active universe artifact identity mismatch")
    if expected_artifact_id is not None and artifact_id != expected_artifact_id:
        raise ValueError("active universe expected artifact mismatch")
    if (
        body.get("schema_version") != ACTIVE_UNIVERSE_SCHEMA_VERSION
        or body.get("authority_contract") != ACTIVE_UNIVERSE_AUTHORITY_CONTRACT
        or body.get("activation_scope") != "live_current_membership_only"
        or body.get("historical_point_in_time_authority") is not False
        or body.get("orders_authorized") is not False
        or body.get("broker_authority_granted") is not False
    ):
        raise ValueError("active universe authority contract is invalid")
    codes = _validated_codes(body.get("codes") or [])
    if (
        int(body.get("universe_count") or 0) != len(codes)
        or body.get("membership_fingerprint") != _membership_fingerprint(codes)
        or not _SHA256.fullmatch(
            str(body.get("source_shadow_artifact_fingerprint") or "")
        )
        or not _SHA256.fullmatch(
            str(body.get("source_shadow_membership_fingerprint") or "")
        )
    ):
        raise ValueError("active universe sealed membership is invalid")
    rows = body.get("rows")
    if (
        not isinstance(rows, list)
        or len(rows) != len(codes)
        or any(not isinstance(row, Mapping) for row in rows)
        or [str(row.get("code") or "") for row in rows] != codes
    ):
        raise ValueError("active universe rows are invalid")
    for row in rows:
        if (
            _CODE.fullmatch(str(row.get("code") or "")) is None
            or not str(row.get("name") or "").strip()
            or not str(row.get("group_key") or "").strip()
            or not str(row.get("market") or "").strip()
            or row.get("is_etf") is not False
        ):
            raise ValueError("active universe row metadata is invalid")
    if not str(body.get("approval_id") or "").strip():
        raise ValueError("active universe approval is missing")
    try:
        datetime.fromisoformat(str(body.get("approved_at") or ""))
    except ValueError as exc:
        raise ValueError("active universe approval time is invalid") from exc
    body["artifact_id"] = artifact_id
    return body


def load_active_universe(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("active universe file is unreadable") from exc
    return verify_active_universe(payload)


def configured_active_universe_path() -> Path:
    configured = str(os.environ.get("KIWOM_ACTIVE_UNIVERSE_PATH") or "").strip()
    return Path(configured).resolve() if configured else DEFAULT_ACTIVE_UNIVERSE_PATH


def _is_link_or_reparse(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return True
    return bool(
        path.is_symlink()
        or (
            getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
            and getattr(info, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT
        )
    )


def materialize_active_universe(
    payload: Mapping[str, Any],
    *,
    active_root: Path = DEFAULT_ACTIVE_UNIVERSE_ROOT,
    current_path: Path | None = None,
    source_shadow: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    verified = verify_active_universe(payload)
    artifact_id = str(verified["artifact_id"])
    root = Path(active_root).absolute()
    if root.exists() and _is_link_or_reparse(root):
        raise ValueError("active universe root must not be a link or reparse")
    root.mkdir(parents=True, exist_ok=True)
    if _is_link_or_reparse(root):
        raise ValueError("active universe root must not be a link or reparse")
    releases = root / "releases"
    releases.mkdir(exist_ok=True)
    if _is_link_or_reparse(releases):
        raise ValueError("active universe releases root must not be a link or reparse")
    source_shadow_path: Path | None = None
    if source_shadow is not None:
        from domains.universe.shadow_universe import verify_shadow_universe

        source_fingerprint = str(source_shadow.get("artifact_fingerprint") or "")
        verified_shadow = verify_shadow_universe(source_shadow)
        if (
            not _SHA256.fullmatch(source_fingerprint)
            or source_fingerprint != verified["source_shadow_artifact_fingerprint"]
        ):
            raise ValueError("active universe source shadow fingerprint mismatch")
        sources = root / "sources"
        sources.mkdir(exist_ok=True)
        if _is_link_or_reparse(sources):
            raise ValueError("active universe sources root must not be a link or reparse")
        source_shadow_path = sources / f"{source_fingerprint}.json"
        source_raw = _canonical_bytes(
            {**verified_shadow, "artifact_fingerprint": source_fingerprint}
        ) + b"\n"
        if source_shadow_path.exists():
            if _is_link_or_reparse(source_shadow_path) or source_shadow_path.read_bytes() != source_raw:
                raise ValueError("active universe immutable source shadow conflicts")
        else:
            fd = os.open(source_shadow_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(source_raw)
                handle.flush()
                os.fsync(handle.fileno())
    release_path = releases / f"{artifact_id}.json"
    raw = _canonical_bytes(verified) + b"\n"
    if release_path.exists():
        if _is_link_or_reparse(release_path) or release_path.read_bytes() != raw:
            raise ValueError("active universe immutable release conflicts")
    else:
        try:
            fd = os.open(release_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError as exc:
            raise ValueError("active universe immutable release already exists") from exc
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())

    pointer = Path(current_path) if current_path is not None else root / "current.json"
    if pointer.parent.absolute() != root:
        raise ValueError("active universe current pointer escaped its fixed root")
    temporary = root / f".current.{uuid.uuid4().hex}.tmp"
    try:
        fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, pointer)
    finally:
        temporary.unlink(missing_ok=True)
    observed = load_active_universe(pointer)
    if observed["artifact_id"] != artifact_id:
        raise ValueError("active universe current pointer verification failed")
    return {
        "status": "active_universe_materialized",
        "artifact_id": artifact_id,
        "universe_count": observed["universe_count"],
        "membership_fingerprint": observed["membership_fingerprint"],
        "release_path": str(release_path),
        "current_path": str(pointer),
        "source_shadow_path": str(source_shadow_path) if source_shadow_path else None,
        "orders_authorized": False,
    }


def resolve_active_source_shadow_path(
    active_payload: Mapping[str, Any],
    *,
    active_path: Path | None = None,
) -> Path:
    verified = verify_active_universe(active_payload)
    pointer = Path(active_path) if active_path is not None else configured_active_universe_path()
    return pointer.parent / "sources" / f"{verified['source_shadow_artifact_fingerprint']}.json"


__all__ = [
    "ACTIVE_UNIVERSE_AUTHORITY_CONTRACT",
    "ACTIVE_UNIVERSE_SCHEMA_VERSION",
    "DEFAULT_ACTIVE_UNIVERSE_PATH",
    "MAXIMUM_LIVE_UNIVERSE_COUNT",
    "MINIMUM_LIVE_UNIVERSE_COUNT",
    "build_active_universe_candidate",
    "configured_active_universe_path",
    "load_active_universe",
    "materialize_active_universe",
    "remove_approved_members",
    "resolve_active_source_shadow_path",
    "verify_active_universe",
]
