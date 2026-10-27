from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from domains.risk.premarket_parameter_policy import load_premarket_parameter_config
from domains.strategy_parameters.runtime_profile import (
    DEFAULT_ACTIVE_PROFILE_PATH,
    build_checked_in_runtime_profile,
    build_shared_promotion_metadata,
    config_fingerprint,
    profile_fingerprint,
    load_runtime_profile,
    validate_runtime_profile,
)


KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PROPOSAL_PATH = ROOT / "config" / "candidate_score_deployment_proposal.json"
DEFAULT_SEALED_PROFILE_PATH = ROOT / "cache" / "candidate_score_deployment_profile.json"
DEPLOYMENT_PROFILE_SOURCE = "deployment_gpt_profile"
DEPLOYMENT_PROFILE_STATUS = "deployment_gpt_profile_applied"
WEIGHT_KEYS = ("lead_lag", "chart_type", "trend_structure", "quality")
WEIGHT_BOUNDS = {
    "lead_lag": (30.0, 55.0),
    "chart_type": (5.0, 25.0),
    "trend_structure": (20.0, 45.0),
    "quality": (10.0, 25.0),
}


def current_source_commit() -> str | None:
    import os

    candidates = [str(os.getenv("KSTOCK_SOURCE_COMMIT") or "").strip()]
    try:
        candidates.append(Path("/opt/kstock/source-commit").read_text(encoding="utf-8").strip())
    except OSError:
        pass
    for candidate in candidates:
        if re.fullmatch(r"[0-9a-f]{40}", candidate):
            return candidate
    return None


def _fingerprint(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _read_json(path: str | Path) -> dict[str, Any]:
    value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {path}")
    return value


def _validated_weights(value: Any) -> dict[str, float]:
    if not isinstance(value, dict) or set(value) != set(WEIGHT_KEYS):
        raise ValueError("deployment score weights must contain exactly four factors")
    weights = {key: float(value[key]) for key in WEIGHT_KEYS}
    for key, weight in weights.items():
        minimum, maximum = WEIGHT_BOUNDS[key]
        if not minimum <= weight <= maximum or abs(weight / 5.0 - round(weight / 5.0)) > 1e-9:
            raise ValueError(f"deployment score weight is outside the 5% contract: {key}")
    if abs(sum(weights.values()) - 100.0) > 1e-9:
        raise ValueError("deployment score weights must total 100")
    return weights


def seal_deployment_score_profile(
    proposal: dict[str, Any],
    *,
    source_commit: str,
    reference_trading_date: str | date,
    decision_data: bytes,
    generated_at: datetime | None = None,
) -> dict[str, Any]:
    config = load_premarket_parameter_config()
    if int(proposal.get("schema_version") or 0) != 1:
        raise ValueError("deployment score proposal schema is invalid")
    if proposal.get("score_model_version") != config.get("score_model_version"):
        raise ValueError("deployment score proposal model version mismatch")
    if proposal.get("uses_account_state") is not False or proposal.get("orders_authorized") is not False:
        raise ValueError("deployment score proposal safety boundary is invalid")
    if not re.fullmatch(r"[0-9a-f]{40}", str(source_commit or "")):
        raise ValueError("source commit must be an exact lowercase Git SHA")
    session = date.fromisoformat(str(reference_trading_date)).isoformat()
    weights = _validated_weights(proposal.get("weights"))
    rationale = [str(item).strip() for item in proposal.get("rationale", []) if str(item).strip()]
    if not rationale:
        raise ValueError("deployment score proposal rationale is missing")
    now = (generated_at or datetime.now(KST)).astimezone(KST)
    body = {
        "schema_version": 1,
        "kind": "candidate_score_deployment_profile",
        "generator": "gpt_local_source_deploy_proposal",
        "score_model_version": config["score_model_version"],
        "source_commit": source_commit,
        "reference_trading_date": session,
        "decision_data_fingerprint": hashlib.sha256(decision_data).hexdigest(),
        "config_fingerprint": config_fingerprint(config),
        "proposal_fingerprint": _fingerprint(proposal),
        "weights": weights,
        "rationale": rationale,
        "uses_account_state": False,
        "orders_authorized": False,
        "generated_at": now.isoformat(timespec="seconds"),
    }
    return {**body, "profile_fingerprint": _fingerprint(body)}


def _validate_deployment_score_profile(
    payload: dict[str, Any],
    *,
    expected_source_commit: str | None = None,
    require_decision_context: bool = False,
    # Preparation may supply an identity independently derived from historical
    # Git blobs. Runtime consumers always use the current scorer default.
    expected_calculation_id: str | None = None,
) -> dict[str, Any]:
    config = load_premarket_parameter_config()
    if not isinstance(payload, dict) or int(payload.get("schema_version") or 0) != 1:
        raise ValueError("deployment score profile schema is invalid")
    if payload.get("kind") != "candidate_score_deployment_profile":
        raise ValueError("deployment score profile kind is invalid")
    if payload.get("score_model_version") != config.get("score_model_version"):
        raise ValueError("deployment score profile model version mismatch")
    if payload.get("config_fingerprint") != config_fingerprint(config):
        raise ValueError("deployment score profile config fingerprint mismatch")
    source_commit = str(payload.get("source_commit") or "")
    if not re.fullmatch(r"[0-9a-f]{40}", source_commit):
        raise ValueError("deployment score profile source commit is invalid")
    if expected_source_commit and source_commit != expected_source_commit:
        # The sealed weights were reviewed for a scoring calculation, not for a
        # whole repository revision. Another revision may use them only when
        # its scoring files hash to the identity recorded in the reviewed
        # completed-session context. The source commit remains provenance.
        reviewed_context = payload.get("decision_context")
        reviewed_identity = (
            (reviewed_context.get("data_status") or {}).get("calculation_id")
            if isinstance(reviewed_context, dict) else None
        )
        current_identity = expected_calculation_id
        if current_identity is None:
            from shared.analysis.chart_factors import scoring_identity
            current_identity = scoring_identity()
        if not reviewed_identity or reviewed_identity != current_identity:
            raise ValueError("deployment score profile source commit mismatch")
    date.fromisoformat(str(payload.get("reference_trading_date") or ""))
    for key in ("decision_data_fingerprint", "proposal_fingerprint"):
        if not re.fullmatch(r"[0-9a-f]{64}", str(payload.get(key) or "")):
            raise ValueError(f"deployment score profile {key} is invalid")
    context = payload.get("decision_context")
    if require_decision_context and not isinstance(context, dict):
        raise ValueError("deployment score profile completed-session context is missing")
    if context is not None:
        if not isinstance(context, dict) or _fingerprint(context) != payload["decision_data_fingerprint"]:
            raise ValueError("deployment score profile decision data fingerprint mismatch")
        if context.get("reference_trading_date") != payload["reference_trading_date"]:
            raise ValueError("deployment score profile decision session mismatch")
        if set(context) != {
            "schema_version", "reference_trading_date", "source_snapshot_fingerprint",
            "market_strength", "industry_breadth", "candidate_distribution", "data_status",
        } or context.get("data_status", {}).get("completed_session") is not True:
            raise ValueError("deployment score profile decision data contract is invalid")
        from shared.analysis.chart_factors import SCORE_MODEL_VERSION, scoring_identity
        data_status = context["data_status"]
        if (data_status.get("score_model_version") != SCORE_MODEL_VERSION
                or data_status.get("calculation_id") != (expected_calculation_id or scoring_identity())
                or not isinstance(data_status.get("chart_observed"), int)
                or data_status["chart_observed"] <= 0):
            raise ValueError("deployment score profile chart calculation identity mismatch")
    _validated_weights(payload.get("weights"))
    if payload.get("uses_account_state") is not False or payload.get("orders_authorized") is not False:
        raise ValueError("deployment score profile safety boundary is invalid")
    generated_at = datetime.fromisoformat(str(payload.get("generated_at") or ""))
    if generated_at.tzinfo is None or generated_at.utcoffset() is None:
        raise ValueError("deployment score profile generated_at is invalid")
    body = {key: deepcopy(value) for key, value in payload.items() if key != "profile_fingerprint"}
    if payload.get("profile_fingerprint") != _fingerprint(body):
        raise ValueError("deployment score profile fingerprint mismatch")
    return deepcopy(payload)


def validate_deployment_score_profile(
    payload: dict[str, Any], *, expected_source_commit: str | None = None,
    require_decision_context: bool = False,
) -> dict[str, Any]:
    """Runtime/publication admission always uses the running calculation."""
    return _validate_deployment_score_profile(payload,
        expected_source_commit=expected_source_commit,
        require_decision_context=require_decision_context)


def load_deployment_score_profile(
    path: str | Path = DEFAULT_SEALED_PROFILE_PATH,
    *,
    expected_source_commit: str | None = None,
    require_decision_context: bool = False,
) -> dict[str, Any]:
    return validate_deployment_score_profile(
        _read_json(path), expected_source_commit=expected_source_commit,
        require_decision_context=require_decision_context,
    )


def build_deployment_runtime_profile(
    sealed_profile: dict[str, Any],
    *,
    session_date: str | date,
    generated_at: datetime | None = None,
) -> dict[str, Any]:
    sealed = validate_deployment_score_profile(sealed_profile)
    runtime = build_checked_in_runtime_profile(
        session_date=session_date,
        generated_at=generated_at,
        fallback_reasons=["deployment_profile_required"],
        source_report=str(DEFAULT_SEALED_PROFILE_PATH),
    )
    shortterm = deepcopy(runtime["lanes"]["shortterm"]["profile"])
    longterm = deepcopy(runtime["lanes"]["longterm"]["profile"])
    shortterm["outer_weights"] = deepcopy(sealed["weights"])
    shortterm["mutation_paths"] = ["shortterm.scoring.final.outer_weights"]
    shortterm["profile_id"] = f"deployment-gpt:{sealed['profile_fingerprint'][:16]}:short"
    # GPT changes only the short-term outer weights. The long lane keeps its
    # own effective-parameter identity; source/evidence/consumer seals remain
    # separately exact and must not masquerade as a long-term rule change.
    longterm["profile_id"] = f"longterm-default:{profile_fingerprint(longterm)[:16]}"
    profiles = {"shortterm": shortterm, "longterm": longterm}
    lanes = {
        lane: {
            "lane": lane,
            "source": DEPLOYMENT_PROFILE_SOURCE,
            "auto_validation_eligible": True,
            "profile_id": profile["profile_id"],
            "profile_fingerprint": profile_fingerprint(profile),
            "profile": profile,
            "fallback_reasons": [],
        }
        for lane, profile in profiles.items()
    }
    shared = build_shared_promotion_metadata(shortterm, longterm)
    identity = {
        "session_date": str(session_date),
        "config_fingerprint": runtime["config_fingerprint"],
        "evidence_fingerprint": sealed["profile_fingerprint"],
        "lanes": {lane: item["profile_fingerprint"] for lane, item in lanes.items()},
    }
    runtime.update(shared)
    runtime.update({
        "status": DEPLOYMENT_PROFILE_STATUS,
        "session_date": str(session_date),
        "generated_at": (generated_at or datetime.now(KST)).astimezone(KST).isoformat(timespec="seconds"),
        "evidence_fingerprint": sealed["profile_fingerprint"],
        "profile_fingerprint": _fingerprint(identity),
        "source_report": str(DEFAULT_SEALED_PROFILE_PATH),
        "deployment_score_profile": sealed,
        "automatic_validation": {
            "status": "deployment_profile_validated",
            "live_apply_allowed": True,
            "blockers": [],
            "applied_lanes": ["shortterm", "longterm"],
            "fallback_lanes": [],
        },
        "fallback_used": False,
        "fallback_reasons": [],
        "applied_lanes": ["shortterm", "longterm"],
        "fallback_lanes": [],
        "lanes": lanes,
        "atomic_application": {
            "status": "applied",
            "partial_lane_profile_allowed": False,
            "all_runtime_parameters_present": True,
            "applied_lanes": ["shortterm", "longterm"],
            "fallback_lanes": [],
            **{key: value for key, value in shared.items() if key.startswith("shared_")},
        },
    })
    return runtime


def load_current_runtime_profile(
    *,
    now: datetime | None = None,
    sealed_profile_path: str | Path = DEFAULT_SEALED_PROFILE_PATH,
    active_profile_path: str | Path = DEFAULT_ACTIVE_PROFILE_PATH,
) -> dict[str, Any]:
    """Resolve the same current deployment for trading and research consumers."""
    current = (now or datetime.now(KST)).astimezone(KST)
    try:
        sealed = load_deployment_score_profile(
            sealed_profile_path, expected_source_commit=current_source_commit(),
        )
        return validate_runtime_profile(
            build_deployment_runtime_profile(
                sealed, session_date=current.date(), generated_at=current,
            ),
            expected_session_date=current.date(),
        )
    except (OSError, TypeError, ValueError):
        pass
    return load_runtime_profile(
        path=active_profile_path, expected_session_date=current.date(),
    )


def write_sealed_deployment_score_profile(payload: dict[str, Any], path: str | Path = DEFAULT_SEALED_PROFILE_PATH) -> Path:
    validated = validate_deployment_score_profile(payload)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(json.dumps(validated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(target)
    return target
