from __future__ import annotations

import hashlib
import json
import math
import re
from copy import deepcopy
from datetime import datetime
from typing import Any, Iterable, Mapping


SHADOW_UNIVERSE_SCHEMA_VERSION = "shadow-common-equity-universe-v1"
OFFICIAL_SOURCE_RECEIPT_SCHEMA_VERSION = (
    "shadow-universe-official-source-receipt-v1"
)
LEGACY_CLASSIFICATION_SCHEMA_VERSION = "legacy-common-equity-evidence-v1"
ACTIVE_CLASSIFICATION_SCHEMA_VERSION = "active-common-equity-evidence-v2"
HISTORICAL_ACTIVE_CLASSIFICATION_SCHEMA_VERSION = (
    "active-common-equity-evidence-v1"
)
HISTORICAL_ACTIVE_V1_CODE_COUNT = 946
HISTORICAL_ACTIVE_V1_MEMBERSHIP_FINGERPRINT = (
    "8717408914d8d3765c8d689c8d950821bb9d2a422eafc708c8e5c266c820022a"
)
HISTORICAL_ACTIVE_V1_SOURCE_RAW_SHA256 = (
    "5cf2a781e75cfcb7af92a6f56266eddb744a8a533c231123f0ebefdfc6e64acd"
)
HISTORICAL_ACTIVE_V1_ARTIFACT_FINGERPRINT = (
    "71fcd9d164de2a780eaa451f4c53f2ef2f95c9812e0eb79aebc71b0cce1af80f"
)
PINNED_LEGACY_CODE_COUNT = 1_058
PINNED_LEGACY_MEMBERSHIP_FINGERPRINT = (
    "4526dc96f8cd78f766e5e08857713c1257adc81467ffa30ed8dca45793a45a6f"
)
PINNED_LEGACY_SOURCE_RAW_SHA256 = (
    "74790c8f139e287c4148a3d9e851ea700c4041d3624b81fa931f47936144bba3"
)
PINNED_LEGACY_ARTIFACT_FINGERPRINT = (
    "3a0ce0ce1cdc0a145bca00d4f5522d3b380af0a5655d21268c0a4a0a876f5484"
)
DEFAULT_TARGET_COUNT = 2_000
MINIMUM_HISTORY_SESSIONS = 252
MAX_OFFICIAL_SOURCE_LAG_DAYS = 7
ALLOWED_MARKETS = frozenset({"KOSPI", "KOSDAQ"})
COMMON_SECURITY_TYPE = "common_stock"
EXCLUSION_FLAGS = (
    "is_etf",
    "is_etn",
    "is_leveraged",
    "is_inverse",
    "is_bond",
    "is_futures",
    "is_spac",
    "is_preferred",
    "is_reit",
)


def _canonical_json_bytes(payload: Any) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _fingerprint(payload: Any) -> str:
    return hashlib.sha256(_canonical_json_bytes(payload)).hexdigest()


def _membership_fingerprint(codes: Iterable[str]) -> str:
    return hashlib.sha256("\n".join(sorted(codes)).encode("ascii")).hexdigest()


def _code(value: Any) -> str:
    token = str(value or "").strip().upper()
    if token.startswith("A") and len(token) == 7:
        token = token[1:]
    if not re.fullmatch(r"[0-9]{6}", token):
        raise ValueError("shadow universe code must be a six-digit value")
    return token


def _finite_nonnegative(value: Any, *, field: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"shadow universe {field} is invalid") from exc
    if not math.isfinite(number) or number < 0.0:
        raise ValueError(f"shadow universe {field} must be finite and nonnegative")
    return number


def _source_rows(
    rows: Iterable[Mapping[str, Any]],
    *,
    source: str,
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for raw in rows:
        if not isinstance(raw, Mapping):
            raise ValueError(f"shadow universe {source} row must be an object")
        code = _code(raw.get("code"))
        if code in result:
            raise ValueError(f"shadow universe {source} contains duplicate code {code}")
        result[code] = deepcopy(dict(raw))
        result[code]["code"] = code
    if not result:
        raise ValueError(f"shadow universe {source} rows are empty")
    return result


def _source_receipt(
    source: Mapping[str, Any],
    *,
    label: str,
    expected_provider: str,
) -> dict[str, Any]:
    receipt = dict(source)
    if receipt.get("schema_version") != OFFICIAL_SOURCE_RECEIPT_SCHEMA_VERSION:
        raise ValueError(f"shadow universe {label} receipt schema is invalid")
    if str(receipt.get("provider") or "") != expected_provider:
        raise ValueError(f"shadow universe {label} provider is invalid")
    as_of = str(receipt.get("as_of") or "")
    try:
        datetime.strptime(as_of, "%Y%m%d")
    except ValueError as exc:
        raise ValueError(f"shadow universe {label} as_of is invalid") from exc
    if not re.fullmatch(r"[0-9]{8}", as_of):
        raise ValueError(f"shadow universe {label} as_of is invalid")
    sha256 = str(receipt.get("raw_sha256") or "")
    if not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise ValueError(f"shadow universe {label} raw_sha256 is invalid")
    if int(receipt.get("raw_row_count") or 0) < 1:
        raise ValueError(f"shadow universe {label} raw_row_count is invalid")
    normalized_sha256 = str(receipt.get("normalized_rows_sha256") or "")
    if not re.fullmatch(r"[0-9a-f]{64}", normalized_sha256):
        raise ValueError(
            f"shadow universe {label} normalized_rows_sha256 is invalid"
        )
    return receipt


def _verify_source_binding(
    receipt: Mapping[str, Any],
    rows: Mapping[str, Mapping[str, Any]],
    *,
    label: str,
) -> str:
    normalized_sha256 = _fingerprint([rows[code] for code in sorted(rows)])
    if receipt.get("normalized_rows_sha256") != normalized_sha256:
        raise ValueError(
            f"shadow universe {label} normalized rows fingerprint mismatch"
        )
    return normalized_sha256


def _verify_raw_source_binding(
    receipt: Mapping[str, Any],
    rows: list[Mapping[str, Any]],
    *,
    label: str,
) -> None:
    if receipt.get("raw_sha256") != _fingerprint(rows):
        raise ValueError(f"shadow universe {label} raw rows fingerprint mismatch")


def verify_active_common_equity_evidence(
    evidence: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if evidence is None:
        return {
            "schema_version": ACTIVE_CLASSIFICATION_SCHEMA_VERSION,
            "codes": [],
            "code_count": 0,
            "membership_fingerprint": _membership_fingerprint([]),
            "source_raw_sha256": None,
            "artifact_fingerprint": None,
            "research_only": True,
            "live_authority": False,
            "activation_allowed": False,
        }
    payload = deepcopy(dict(evidence))
    schema_version = str(payload.get("schema_version") or "")
    if schema_version not in {
        ACTIVE_CLASSIFICATION_SCHEMA_VERSION,
        HISTORICAL_ACTIVE_CLASSIFICATION_SCHEMA_VERSION,
    }:
        raise ValueError("active classification evidence schema is invalid")
    if (
        payload.get("research_only") is not True
        or payload.get("live_authority") is not False
        or payload.get("activation_allowed") is not False
        or payload.get("listing_type") != "common_equity"
    ):
        raise ValueError("active classification evidence authority is invalid")
    codes = [_code(value) for value in payload.get("codes") or []]
    if (
        not codes
        or codes != sorted(set(codes))
        or int(payload.get("code_count") or 0) != len(codes)
        or len(codes) > DEFAULT_TARGET_COUNT
        or payload.get("membership_fingerprint") != _membership_fingerprint(codes)
        or re.fullmatch(
            r"[0-9a-f]{64}", str(payload.get("source_raw_sha256") or "")
        )
        is None
    ):
        raise ValueError("active classification evidence membership is invalid")
    expected_fingerprint = str(payload.pop("artifact_fingerprint", ""))
    if expected_fingerprint != _fingerprint(payload):
        raise ValueError("active classification evidence fingerprint mismatch")
    if schema_version == HISTORICAL_ACTIVE_CLASSIFICATION_SCHEMA_VERSION and (
        len(codes) != HISTORICAL_ACTIVE_V1_CODE_COUNT
        or payload.get("membership_fingerprint")
        != HISTORICAL_ACTIVE_V1_MEMBERSHIP_FINGERPRINT
        or payload.get("source_raw_sha256")
        != HISTORICAL_ACTIVE_V1_SOURCE_RAW_SHA256
        or expected_fingerprint != HISTORICAL_ACTIVE_V1_ARTIFACT_FINGERPRINT
    ):
        raise ValueError(
            "historical active classification evidence is not the pinned artifact"
        )
    payload["artifact_fingerprint"] = expected_fingerprint
    return payload


def build_active_common_equity_evidence(
    *, codes: Iterable[str], source_bytes: bytes
) -> dict[str, Any]:
    normalized_codes = sorted(_code(value) for value in codes)
    payload = {
        "schema_version": ACTIVE_CLASSIFICATION_SCHEMA_VERSION,
        "codes": normalized_codes,
        "code_count": len(normalized_codes),
        "membership_fingerprint": _membership_fingerprint(normalized_codes),
        "source_raw_sha256": hashlib.sha256(source_bytes).hexdigest(),
        "listing_type": "common_equity",
        "research_only": True,
        "live_authority": False,
        "activation_allowed": False,
    }
    payload["artifact_fingerprint"] = _fingerprint(payload)
    return verify_active_common_equity_evidence(payload)


def verify_legacy_common_equity_evidence(
    evidence: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if evidence is None:
        return {
            "schema_version": LEGACY_CLASSIFICATION_SCHEMA_VERSION,
            "codes": [],
            "code_count": 0,
            "membership_fingerprint": _membership_fingerprint([]),
            "research_only": True,
            "live_authority": False,
            "activation_allowed": False,
        }
    payload = deepcopy(dict(evidence))
    if payload.get("schema_version") != LEGACY_CLASSIFICATION_SCHEMA_VERSION:
        raise ValueError("legacy classification evidence schema is invalid")
    if (
        payload.get("research_only") is not True
        or payload.get("live_authority") is not False
        or payload.get("activation_allowed") is not False
        or payload.get("listing_type") != "common_equity"
    ):
        raise ValueError("legacy classification evidence authority is invalid")
    codes = [_code(value) for value in payload.get("codes") or []]
    if (
        not codes
        or codes != sorted(set(codes))
        or int(payload.get("code_count") or 0) != len(codes)
        or len(codes) != PINNED_LEGACY_CODE_COUNT
        or payload.get("membership_fingerprint") != _membership_fingerprint(codes)
        or payload.get("membership_fingerprint")
        != PINNED_LEGACY_MEMBERSHIP_FINGERPRINT
        or not re.fullmatch(r"[0-9a-f]{64}", str(payload.get("source_raw_sha256") or ""))
        or payload.get("source_raw_sha256") != PINNED_LEGACY_SOURCE_RAW_SHA256
    ):
        raise ValueError("legacy classification evidence membership is invalid")
    expected_fingerprint = str(payload.pop("artifact_fingerprint", ""))
    if expected_fingerprint != _fingerprint(payload):
        raise ValueError("legacy classification evidence fingerprint mismatch")
    if expected_fingerprint != PINNED_LEGACY_ARTIFACT_FINGERPRINT:
        raise ValueError("legacy classification evidence is not the pinned artifact")
    payload["artifact_fingerprint"] = expected_fingerprint
    return payload


def _classification(
    row: Mapping[str, Any],
    *,
    code: str,
    active_common_codes: set[str],
    legacy_common_codes: set[str],
) -> tuple[str | None, str | None]:
    market = str(row.get("market") or "").upper()
    if market not in ALLOWED_MARKETS:
        return "market_not_kospi_or_kosdaq", None
    security_type = str(row.get("security_type") or "").strip().lower()
    for field in EXCLUSION_FLAGS:
        if row.get(field) is True:
            return field.removeprefix("is_"), None
    structured = security_type == COMMON_SECURITY_TYPE and all(
        isinstance(row.get(field), bool) for field in EXCLUSION_FLAGS
    )
    if structured:
        return None, "current_structured_official"
    if security_type and security_type != COMMON_SECURITY_TYPE:
        return "security_type_not_common_stock", None
    if code in active_common_codes:
        return None, "active_common_equity_evidence"
    if code in legacy_common_codes:
        return None, "legacy_common_equity_evidence"
    return "classification_ambiguous", None


def build_shadow_universe(
    *,
    kiwoom_rows: Iterable[Mapping[str, Any]],
    krx_rows: Iterable[Mapping[str, Any]],
    history_rows: Iterable[Mapping[str, Any]],
    active_codes: Iterable[str],
    kiwoom_source: Mapping[str, Any],
    krx_source: Mapping[str, Any],
    history_source: Mapping[str, Any],
    selection_session: str,
    explicit_exclusion_codes: Iterable[str] = (),
    active_common_equity_evidence: Mapping[str, Any] | None = None,
    legacy_common_equity_evidence: Mapping[str, Any] | None = None,
    target_count: int = DEFAULT_TARGET_COUNT,
    minimum_history_sessions: int = MINIMUM_HISTORY_SESSIONS,
) -> dict[str, Any]:
    target = int(target_count)
    minimum_history = int(minimum_history_sessions)
    if target < 1 or target > DEFAULT_TARGET_COUNT:
        raise ValueError("shadow universe target_count must be between 1 and 2,000")
    if minimum_history < MINIMUM_HISTORY_SESSIONS:
        raise ValueError("shadow universe history requirement cannot be below 252")
    if not re.fullmatch(r"[0-9]{8}", selection_session):
        raise ValueError("shadow universe selection_session is invalid")
    try:
        selection_date = datetime.strptime(selection_session, "%Y%m%d").date()
    except ValueError as exc:
        raise ValueError("shadow universe selection_session is invalid") from exc
    raw_kiwoom_rows = list(kiwoom_rows)
    raw_krx_rows = list(krx_rows)
    raw_history_rows = list(history_rows)
    kiwoom_receipt = _source_receipt(
        kiwoom_source,
        label="kiwoom source",
        expected_provider="kiwoom",
    )
    krx_receipt = _source_receipt(
        krx_source,
        label="krx source",
        expected_provider="krx",
    )
    history_receipt = _source_receipt(
        history_source,
        label="history source",
        expected_provider="kiwoom_daily",
    )
    if kiwoom_receipt["as_of"] != krx_receipt["as_of"]:
        raise ValueError("shadow universe official source as_of dates do not match")
    official_date = datetime.strptime(kiwoom_receipt["as_of"], "%Y%m%d").date()
    official_lag_days = (official_date - selection_date).days
    if official_lag_days < 0 or official_lag_days > MAX_OFFICIAL_SOURCE_LAG_DAYS:
        raise ValueError(
            "shadow universe official source is not fresh for selection_session"
        )
    if history_receipt["as_of"] != selection_session:
        raise ValueError("shadow universe history source is not sealed to selection_session")
    _verify_raw_source_binding(
        kiwoom_receipt, raw_kiwoom_rows, label="kiwoom source"
    )
    _verify_raw_source_binding(krx_receipt, raw_krx_rows, label="krx source")
    _verify_raw_source_binding(
        history_receipt, raw_history_rows, label="history source"
    )
    kiwoom = _source_rows(raw_kiwoom_rows, source="kiwoom")
    krx = _source_rows(raw_krx_rows, source="krx")
    history = _source_rows(raw_history_rows, source="history")
    if int(kiwoom_receipt["raw_row_count"]) != len(kiwoom) or int(
        krx_receipt["raw_row_count"]
    ) != len(krx) or int(history_receipt["raw_row_count"]) != len(history):
        raise ValueError("shadow universe source receipt row count mismatch")
    kiwoom_normalized_sha256 = _verify_source_binding(
        kiwoom_receipt, kiwoom, label="kiwoom source"
    )
    krx_normalized_sha256 = _verify_source_binding(
        krx_receipt, krx, label="krx source"
    )
    history_normalized_sha256 = _verify_source_binding(
        history_receipt, history, label="history source"
    )
    active = {_code(value) for value in active_codes}
    explicit_exclusions = {_code(value) for value in explicit_exclusion_codes}
    active_evidence = verify_active_common_equity_evidence(
        active_common_equity_evidence
    )
    active_common_codes = {
        _code(value) for value in active_evidence.get("codes") or []
    }
    if active_common_codes and active != active_common_codes:
        raise ValueError("active anchor membership does not match sealed evidence")
    legacy_evidence = verify_legacy_common_equity_evidence(
        legacy_common_equity_evidence
    )
    legacy_common_codes = {
        _code(value) for value in legacy_evidence.get("codes") or []
    }
    intersection = sorted(set(kiwoom) & set(krx))
    excluded_counts: dict[str, int] = {}
    excluded_rows: list[dict[str, str]] = []

    def record_exclusion(code: str, reason: str) -> None:
        excluded_counts[reason] = excluded_counts.get(reason, 0) + 1
        excluded_rows.append({"code": code, "reason": reason})

    trusted_common_codes = active_common_codes | legacy_common_codes
    for code in sorted((set(kiwoom) | set(krx) | trusted_common_codes) - set(intersection)):
        if code in legacy_common_codes and code not in kiwoom and code not in krx:
            reason = "legacy_missing_from_current_official_sources"
        elif code in active_common_codes and code not in kiwoom and code not in krx:
            reason = "active_missing_from_current_official_sources"
        elif code not in kiwoom:
            reason = "missing_from_kiwoom_source"
        else:
            reason = "missing_from_krx_source"
        record_exclusion(code, reason)
    classification_source_counts: dict[str, int] = {}
    eligible: list[dict[str, Any]] = []
    for code in intersection:
        krx_row = krx[code]
        reason, classification_source = _classification(
            krx_row,
            code=code,
            active_common_codes=active_common_codes,
            legacy_common_codes=legacy_common_codes,
        )
        if reason is None and code in explicit_exclusions:
            reason = "explicit_policy"
        history_row = history.get(code)
        if reason is None and history_row is None:
            reason = "history_missing"
        if reason is None:
            latest_session = str(history_row.get("latest_session") or "")
            if latest_session != selection_session:
                reason = "history_not_current"
        if reason is None and int(
            history_row.get("completed_session_count") or 0
        ) < minimum_history:
            reason = "history_sessions_insufficient"
        if reason is not None:
            record_exclusion(code, reason)
            continue
        market = str(krx_row.get("market") or "").upper()
        kiwoom_market = str(kiwoom[code].get("market") or "").upper()
        if kiwoom_market != market:
            record_exclusion(code, "official_market_mismatch")
            continue
        if classification_source is None:
            raise ValueError("shadow universe classification source is missing")
        classification_source_counts[classification_source] = (
            classification_source_counts.get(classification_source, 0) + 1
        )
        eligible.append(
            {
                "code": code,
                "name": str(krx_row.get("name") or kiwoom[code].get("name") or code),
                "market": market,
                **({"industry": str(krx_row["industry"]).strip()}
                   if str(krx_row.get("industry") or "").strip() else {}),
                "active_anchor": code in active,
                "classification_source": classification_source,
                "average_trading_value_20d": _finite_nonnegative(
                    history_row.get("average_trading_value_20d"),
                    field="average_trading_value_20d",
                ),
                "median_trading_value_20d": _finite_nonnegative(
                    history_row.get("median_trading_value_20d"),
                    field="median_trading_value_20d",
                ),
                "market_cap": _finite_nonnegative(
                    history_row.get("market_cap"),
                    field="market_cap",
                ),
                "completed_session_count": int(
                    history_row.get("completed_session_count") or 0
                ),
                "latest_session": str(history_row.get("latest_session") or ""),
            }
        )
    if not eligible:
        raise ValueError("shadow universe has no safely classified eligible codes")
    eligible.sort(
        key=lambda row: (
            not bool(row["active_anchor"]),
            -float(row["average_trading_value_20d"]),
            -float(row["median_trading_value_20d"]),
            -float(row["market_cap"]),
            str(row["code"]),
        )
    )
    selected_by_rank = eligible[: min(target, len(eligible))]
    selected_codes = sorted(str(row["code"]) for row in selected_by_rank)
    selected_rows_by_code = {str(row["code"]): row for row in selected_by_rank}
    rank_by_code = {
        str(row["code"]): index
        for index, row in enumerate(selected_by_rank, 1)
    }
    selected_rows = [
        {
            **deepcopy(selected_rows_by_code[code]),
            "selection_rank": rank_by_code[code],
        }
        for code in selected_codes
    ]
    selected_set = set(selected_codes)
    for row in eligible[len(selected_by_rank) :]:
        record_exclusion(str(row["code"]), "eligible_below_target_cutoff")
    excluded_rows.sort(key=lambda row: (row["code"], row["reason"]))
    report = {
        "schema_version": SHADOW_UNIVERSE_SCHEMA_VERSION,
        "shadow_universe_id": (
            f"shadow_common_equity_{len(selected_codes)}_of_{target}_v1"
        ),
        "as_of": kiwoom_receipt["as_of"],
        "selection_session": selection_session,
        "research_only": True,
        "live_authority": False,
        "activation_allowed": False,
        "orders_authorized": False,
        "point_in_time_membership": False,
        "target_count": target,
        "actual_count": len(selected_codes),
        "target_reached": len(selected_codes) == target,
        "target_shortfall": max(0, target - len(selected_codes)),
        "membership_fingerprint": _membership_fingerprint(selected_codes),
        "codes": selected_codes,
        "rows": selected_rows,
        "sources": {
            "kiwoom": {
                **kiwoom_receipt,
                "normalized_rows_sha256": kiwoom_normalized_sha256,
            },
            "krx": {
                **krx_receipt,
                "normalized_rows_sha256": krx_normalized_sha256,
            },
            "history": {
                **history_receipt,
                "normalized_rows_sha256": history_normalized_sha256,
            },
            "active_common_equity": {
                "schema_version": active_evidence["schema_version"],
                "code_count": int(active_evidence.get("code_count") or 0),
                "membership_fingerprint": active_evidence[
                    "membership_fingerprint"
                ],
                "source_raw_sha256": active_evidence.get("source_raw_sha256"),
                "artifact_fingerprint": active_evidence.get(
                    "artifact_fingerprint"
                ),
                "classification_only": True,
                **(
                    {"codes": list(active_evidence.get("codes") or [])}
                    if active_evidence.get("schema_version")
                    == ACTIVE_CLASSIFICATION_SCHEMA_VERSION
                    else {}
                ),
            },
            "legacy_common_equity": {
                "schema_version": legacy_evidence["schema_version"],
                "code_count": int(legacy_evidence.get("code_count") or 0),
                "membership_fingerprint": legacy_evidence[
                    "membership_fingerprint"
                ],
                "source_raw_sha256": legacy_evidence.get("source_raw_sha256"),
                "artifact_fingerprint": legacy_evidence.get(
                    "artifact_fingerprint"
                ),
                "classification_only": True,
            },
        },
        "selection_policy": {
            "source_receipt_rows_binding_verified": True,
            "maximum_safe_eligible_below_target_allowed": True,
            "classification_ambiguous_excluded": True,
            "active_classification_evidence_pinned": (
                bool(active_common_codes)
                and active_evidence.get("schema_version")
                == HISTORICAL_ACTIVE_CLASSIFICATION_SCHEMA_VERSION
            ),
            "active_classification_evidence_sealed": (
                bool(active_common_codes)
                and active_evidence.get("schema_version")
                == ACTIVE_CLASSIFICATION_SCHEMA_VERSION
            ),
            "legacy_classification_evidence_pinned": bool(legacy_common_codes),
            "official_intersection_required": True,
            "security_type": COMMON_SECURITY_TYPE,
            "allowed_markets": sorted(ALLOWED_MARKETS),
            "exclusion_flags": list(EXCLUSION_FLAGS),
            "minimum_history_sessions": minimum_history,
            "history_latest_session": selection_session,
            "active_anchor_first": True,
            "fill_order": [
                "average_trading_value_20d_desc",
                "median_trading_value_20d_desc",
                "market_cap_desc",
                "code_asc",
            ],
            "scan_score_used": False,
        },
        "counts": {
            "kiwoom": len(kiwoom),
            "krx": len(krx),
            "official_intersection": len(intersection),
            "history": len(history),
            "eligible": len(eligible),
            "selected": len(selected_codes),
            "active_input": len(active),
            "active_retained": len(active & selected_set),
            "active_removed": len(active - selected_set),
            "selected_additions": len(selected_set - active),
        },
        "excluded_counts": dict(sorted(excluded_counts.items())),
        "excluded_rows": excluded_rows,
        "excluded_rows_fingerprint": _fingerprint(excluded_rows),
        "classification_source_counts": dict(
            sorted(classification_source_counts.items())
        ),
        "blockers": [
            "shadow_only_no_active_reference_write",
            "official_source_adapter_and_receipt_verification_required",
            "point_in_time_membership_history_required",
            "daily_history_input_recomputation_required",
            "shadow_collection_validation_required",
            "two_thousand_r2_and_mobile_capacity_required",
            "separate_activation_approval_required",
        ] + (
            ["target_count_not_reached"]
            if len(selected_codes) < target
            else []
        ),
    }
    report["artifact_fingerprint"] = _fingerprint(report)
    return report


def verify_shadow_universe(report: Mapping[str, Any]) -> dict[str, Any]:
    payload = deepcopy(dict(report))
    fingerprint = str(payload.pop("artifact_fingerprint", ""))
    if fingerprint != _fingerprint(payload):
        raise ValueError("shadow universe artifact fingerprint mismatch")
    if payload.get("schema_version") != SHADOW_UNIVERSE_SCHEMA_VERSION:
        raise ValueError("shadow universe schema is invalid")
    if (
        payload.get("research_only") is not True
        or payload.get("live_authority") is not False
        or payload.get("activation_allowed") is not False
        or payload.get("orders_authorized") is not False
        or payload.get("point_in_time_membership") is not False
    ):
        raise ValueError("shadow universe authority boundary is invalid")
    codes = [str(value) for value in payload.get("codes") or []]
    target_count = int(payload.get("target_count") or 0)
    if (
        not codes
        or codes != sorted(set(codes))
        or any(not re.fullmatch(r"[0-9]{6}", code) for code in codes)
        or int(payload.get("actual_count") or 0) != len(codes)
        or target_count < 1
        or target_count > DEFAULT_TARGET_COUNT
        or target_count < len(codes)
        or payload.get("target_reached")
        is not (len(codes) == target_count)
        or int(payload.get("target_shortfall") or 0)
        != max(0, target_count - len(codes))
        or payload.get("membership_fingerprint") != _membership_fingerprint(codes)
        or payload.get("shadow_universe_id")
        != f"shadow_common_equity_{len(codes)}_of_{target_count}_v1"
    ):
        raise ValueError("shadow universe membership is invalid")
    rows = payload.get("rows")
    allowed_sources = {
        "current_structured_official",
        "active_common_equity_evidence",
        "legacy_common_equity_evidence",
    }
    if (
        not isinstance(rows, list)
        or [row.get("code") for row in rows] != codes
        or sorted(int(row.get("selection_rank") or 0) for row in rows)
        != list(range(1, len(codes) + 1))
        or any(row.get("classification_source") not in allowed_sources for row in rows)
    ):
        raise ValueError("shadow universe rows do not match membership")
    excluded_rows = payload.get("excluded_rows")
    excluded_codes = [
        str(row.get("code") or "")
        for row in excluded_rows
    ] if isinstance(excluded_rows, list) else []
    if (
        not isinstance(excluded_rows, list)
        or excluded_rows
        != sorted(
            excluded_rows,
            key=lambda row: (str(row.get("code") or ""), str(row.get("reason") or "")),
        )
        or any(
            not re.fullmatch(r"[0-9]{6}", str(row.get("code") or ""))
            or not str(row.get("reason") or "")
            for row in excluded_rows
        )
        or payload.get("excluded_rows_fingerprint") != _fingerprint(excluded_rows)
        or len(excluded_codes) != len(set(excluded_codes))
        or bool(set(codes) & set(excluded_codes))
    ):
        raise ValueError("shadow universe exclusion ledger is invalid")
    expected_excluded_counts: dict[str, int] = {}
    for row in excluded_rows:
        reason = str(row["reason"])
        expected_excluded_counts[reason] = expected_excluded_counts.get(reason, 0) + 1
    if payload.get("excluded_counts") != dict(sorted(expected_excluded_counts.items())):
        raise ValueError("shadow universe exclusion counts are invalid")
    sources = payload.get("sources")
    if not isinstance(sources, Mapping):
        raise ValueError("shadow universe official source receipts are invalid")
    kiwoom_source = _source_receipt(
        sources.get("kiwoom") or {}, label="kiwoom source", expected_provider="kiwoom"
    )
    krx_source = _source_receipt(
        sources.get("krx") or {}, label="krx source", expected_provider="krx"
    )
    history_source = _source_receipt(
        sources.get("history") or {},
        label="history source",
        expected_provider="kiwoom_daily",
    )
    selection_session = str(payload.get("selection_session") or "")
    try:
        selection_date = datetime.strptime(selection_session, "%Y%m%d").date()
        official_date = datetime.strptime(kiwoom_source["as_of"], "%Y%m%d").date()
    except ValueError as exc:
        raise ValueError("shadow universe source dates are invalid") from exc
    counts = payload.get("counts")
    policy = payload.get("selection_policy")
    official_lag_days = (official_date - selection_date).days
    if (
        kiwoom_source["as_of"] != krx_source["as_of"]
        or payload.get("as_of") != kiwoom_source["as_of"]
        or history_source["as_of"] != selection_session
        or official_lag_days < 0
        or official_lag_days > MAX_OFFICIAL_SOURCE_LAG_DAYS
        or not isinstance(counts, Mapping)
        or int(kiwoom_source["raw_row_count"]) != int(counts.get("kiwoom") or 0)
        or int(krx_source["raw_row_count"]) != int(counts.get("krx") or 0)
        or int(history_source["raw_row_count"]) != int(counts.get("history") or 0)
        or not isinstance(policy, Mapping)
        or policy.get("source_receipt_rows_binding_verified") is not True
        or policy.get("maximum_safe_eligible_below_target_allowed") is not True
        or policy.get("classification_ambiguous_excluded") is not True
    ):
        raise ValueError("shadow universe official source receipts are invalid")
    active_source = sources.get("active_common_equity")
    if not isinstance(active_source, Mapping):
        raise ValueError("shadow universe active source receipt is invalid")
    active_schema = str(active_source.get("schema_version") or "")
    active_count = int(active_source.get("code_count") or 0)
    expected_active_source_keys = {
        "schema_version",
        "code_count",
        "membership_fingerprint",
        "source_raw_sha256",
        "artifact_fingerprint",
        "classification_only",
    }
    if active_schema == ACTIVE_CLASSIFICATION_SCHEMA_VERSION:
        expected_active_source_keys.add("codes")
    if set(active_source) != expected_active_source_keys:
        raise ValueError("shadow universe active source receipt is invalid")
    active_selected = any(
        row.get("classification_source") == "active_common_equity_evidence"
        for row in rows
    )
    if active_count == 0:
        empty_active_source = {
            "schema_version": active_schema,
            "code_count": 0,
            "membership_fingerprint": _membership_fingerprint([]),
            "source_raw_sha256": None,
            "artifact_fingerprint": None,
            "classification_only": True,
        }
        if active_schema == ACTIVE_CLASSIFICATION_SCHEMA_VERSION:
            empty_active_source["codes"] = []
        if active_selected or active_source != empty_active_source:
            raise ValueError("shadow universe active classification is unsealed")
    elif active_schema == ACTIVE_CLASSIFICATION_SCHEMA_VERSION:
        verified_active = verify_active_common_equity_evidence(
            {
                "schema_version": active_schema,
                "codes": list(active_source.get("codes") or []),
                "code_count": active_count,
                "membership_fingerprint": active_source.get(
                    "membership_fingerprint"
                ),
                "source_raw_sha256": active_source.get("source_raw_sha256"),
                "artifact_fingerprint": active_source.get(
                    "artifact_fingerprint"
                ),
                "listing_type": "common_equity",
                "research_only": True,
                "live_authority": False,
                "activation_allowed": False,
            }
        )
        if active_source.get("membership_fingerprint") != verified_active.get(
            "membership_fingerprint"
        ):
            raise ValueError("shadow universe active source membership is invalid")
    elif active_schema == HISTORICAL_ACTIVE_CLASSIFICATION_SCHEMA_VERSION:
        if (
            active_count != HISTORICAL_ACTIVE_V1_CODE_COUNT
            or active_source.get("membership_fingerprint")
            != HISTORICAL_ACTIVE_V1_MEMBERSHIP_FINGERPRINT
            or active_source.get("source_raw_sha256")
            != HISTORICAL_ACTIVE_V1_SOURCE_RAW_SHA256
            or active_source.get("artifact_fingerprint")
            != HISTORICAL_ACTIVE_V1_ARTIFACT_FINGERPRINT
        ):
            raise ValueError("shadow universe historical active source is not pinned")
    else:
        raise ValueError("shadow universe active source schema is invalid")
    expected_pinned = (
        active_count > 0
        and active_schema == HISTORICAL_ACTIVE_CLASSIFICATION_SCHEMA_VERSION
    )
    expected_sealed = (
        active_count > 0 and active_schema == ACTIVE_CLASSIFICATION_SCHEMA_VERSION
    )
    if policy.get("active_classification_evidence_pinned") is not expected_pinned:
        raise ValueError("shadow universe active classification policy is invalid")
    if active_schema == ACTIVE_CLASSIFICATION_SCHEMA_VERSION and policy.get(
        "active_classification_evidence_sealed"
    ) is not expected_sealed:
        raise ValueError("shadow universe active sealed policy is invalid")

    legacy_source = sources.get("legacy_common_equity")
    if not isinstance(legacy_source, Mapping) or legacy_source != {
        "schema_version": LEGACY_CLASSIFICATION_SCHEMA_VERSION,
        "code_count": int(legacy_source.get("code_count") or 0),
        "membership_fingerprint": legacy_source.get("membership_fingerprint"),
        "source_raw_sha256": legacy_source.get("source_raw_sha256"),
        "artifact_fingerprint": legacy_source.get("artifact_fingerprint"),
        "classification_only": True,
    }:
        raise ValueError("shadow universe legacy source receipt is invalid")
    if int(legacy_source.get("code_count") or 0) not in {
        0,
        PINNED_LEGACY_CODE_COUNT,
    }:
        raise ValueError("shadow universe legacy source count is invalid")
    if int(legacy_source.get("code_count") or 0) == PINNED_LEGACY_CODE_COUNT and (
        legacy_source.get("membership_fingerprint")
        != PINNED_LEGACY_MEMBERSHIP_FINGERPRINT
        or legacy_source.get("source_raw_sha256")
        != PINNED_LEGACY_SOURCE_RAW_SHA256
        or legacy_source.get("artifact_fingerprint")
        != PINNED_LEGACY_ARTIFACT_FINGERPRINT
    ):
        raise ValueError("shadow universe legacy source is not pinned")
    legacy_selected = any(
        row.get("classification_source") == "legacy_common_equity_evidence"
        for row in rows
    )
    if int(legacy_source.get("code_count") or 0) == 0:
        if legacy_selected or legacy_source != {
            "schema_version": LEGACY_CLASSIFICATION_SCHEMA_VERSION,
            "code_count": 0,
            "membership_fingerprint": _membership_fingerprint([]),
            "source_raw_sha256": None,
            "artifact_fingerprint": None,
            "classification_only": True,
        }:
            raise ValueError("shadow universe legacy classification is unsealed")
    if policy.get("legacy_classification_evidence_pinned") is not (
        int(legacy_source.get("code_count") or 0) == PINNED_LEGACY_CODE_COUNT
    ):
        raise ValueError("shadow universe legacy classification policy is invalid")
    declared_classification_counts = payload.get("classification_source_counts")
    selected_classification_counts: dict[str, int] = {}
    for row in rows:
        source = str(row["classification_source"])
        selected_classification_counts[source] = (
            selected_classification_counts.get(source, 0) + 1
        )
    if (
        not isinstance(declared_classification_counts, Mapping)
        or sum(int(value) for value in declared_classification_counts.values())
        != int(counts.get("eligible") or 0)
        or any(
            int(declared_classification_counts.get(source) or 0) < count
            for source, count in selected_classification_counts.items()
        )
    ):
        raise ValueError("shadow universe classification counts are invalid")
    blockers = list(payload.get("blockers") or [])
    if (len(codes) < target_count) is not ("target_count_not_reached" in blockers):
        raise ValueError("shadow universe shortfall blocker is invalid")
    return payload


__all__ = [
    "ACTIVE_CLASSIFICATION_SCHEMA_VERSION",
    "DEFAULT_TARGET_COUNT",
    "EXCLUSION_FLAGS",
    "MAX_OFFICIAL_SOURCE_LAG_DAYS",
    "MINIMUM_HISTORY_SESSIONS",
    "OFFICIAL_SOURCE_RECEIPT_SCHEMA_VERSION",
    "SHADOW_UNIVERSE_SCHEMA_VERSION",
    "build_active_common_equity_evidence",
    "build_shadow_universe",
    "verify_active_common_equity_evidence",
    "verify_legacy_common_equity_evidence",
    "verify_shadow_universe",
]
