from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path
from typing import Any


RS_LEAD_LAG_SCHEMA_VERSION = 1
RS_LEAD_LAG_MODEL_VERSION = "industry_lead_lag_v1"
_INDUSTRY_KEY_PATTERN = re.compile(r"^[a-z0-9_]+$")


class RSLeadLagPayloadError(ValueError):
    pass


def validate_rs_lead_lag_payload(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise RSLeadLagPayloadError("RS lead-lag payload must be an object")
    if int(payload.get("schema_version") or 0) != RS_LEAD_LAG_SCHEMA_VERSION:
        raise RSLeadLagPayloadError("unsupported RS lead-lag schema version")
    if str(payload.get("analysis_model_version") or "") != RS_LEAD_LAG_MODEL_VERSION:
        raise RSLeadLagPayloadError("unsupported RS lead-lag model version")
    if str(payload.get("status") or "") not in {"ready", "insufficient_data"}:
        raise RSLeadLagPayloadError("invalid RS lead-lag status")

    fingerprint = str(payload.get("universe_fingerprint") or "")
    formula_fingerprint = str(payload.get("formula_fingerprint") or "")
    if re.fullmatch(r"[0-9a-f]{64}", fingerprint) is None:
        raise RSLeadLagPayloadError("invalid RS lead-lag universe fingerprint")
    if re.fullmatch(r"[0-9a-f]{64}", formula_fingerprint) is None:
        raise RSLeadLagPayloadError("invalid RS lead-lag formula fingerprint")

    industries = payload.get("industries")
    score_inputs = payload.get("score_inputs")
    details = payload.get("industry_details")
    if not isinstance(industries, list):
        raise RSLeadLagPayloadError("RS lead-lag industries must be a list")
    if not isinstance(score_inputs, dict):
        raise RSLeadLagPayloadError("RS lead-lag score inputs must be an object")
    if not isinstance(details, dict):
        raise RSLeadLagPayloadError("RS lead-lag industry details must be an object")

    summary_keys: set[str] = set()
    for industry in industries:
        if not isinstance(industry, dict):
            raise RSLeadLagPayloadError("RS lead-lag industry summary must be an object")
        key = str(industry.get("industry_key") or "")
        if _INDUSTRY_KEY_PATTERN.fullmatch(key) is None or key in summary_keys:
            raise RSLeadLagPayloadError("invalid or duplicate RS lead-lag industry key")
        summary_keys.add(key)
    if set(details) != summary_keys:
        raise RSLeadLagPayloadError("RS lead-lag summary/detail industry keys differ")
    for key, detail in details.items():
        if _INDUSTRY_KEY_PATTERN.fullmatch(str(key)) is None or not isinstance(detail, dict):
            raise RSLeadLagPayloadError("invalid RS lead-lag industry detail")
        if str(detail.get("industry_key") or "") != key:
            raise RSLeadLagPayloadError("RS lead-lag detail key mismatch")
    return payload


def load_rs_lead_lag_payload(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RSLeadLagPayloadError(f"RS lead-lag payload is unreadable: {path}") from exc
    return validate_rs_lead_lag_payload(payload)


def write_rs_lead_lag_payload(path: Path, payload: dict[str, Any]) -> Path:
    validated = validate_rs_lead_lag_payload(payload)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(validated, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        os.replace(temporary, target)
    finally:
        if temporary.exists():
            temporary.unlink()
    return target


def rs_lead_lag_manifest(payload: dict[str, Any]) -> dict[str, Any]:
    validated = validate_rs_lead_lag_payload(payload)
    return {
        key: value
        for key, value in validated.items()
        if key != "industry_details"
    }


def rs_lead_lag_industry_detail(payload: dict[str, Any], industry_key: str) -> dict[str, Any]:
    validated = validate_rs_lead_lag_payload(payload)
    key = str(industry_key or "").strip()
    if _INDUSTRY_KEY_PATTERN.fullmatch(key) is None:
        raise KeyError(key)
    detail = validated["industry_details"].get(key)
    if not isinstance(detail, dict):
        raise KeyError(key)
    return detail
