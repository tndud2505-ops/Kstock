from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from domains.rs.rs_logic_domain import (
    INDUSTRY_MOMENTUM_MODEL_VERSION,
    LEGACY_RS_MODEL_VERSION,
)


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RS_MODEL_POLICY_PATH = ROOT / "config" / "rs_model_policy.json"
DEFAULT_RS_PROMOTION_EVIDENCE_PATH = ROOT / "cache" / "rs_model_promotion_evidence.json"
_ALLOWED_MODELS = {LEGACY_RS_MODEL_VERSION, INDUSTRY_MOMENTUM_MODEL_VERSION}


@dataclass(frozen=True)
class RSModelPolicy:
    active_model: str = LEGACY_RS_MODEL_VERSION
    shadow_model: str = INDUSTRY_MOMENTUM_MODEL_VERSION
    promotion_status: str = "pending_evidence"


def build_public_rs_model_contract(
    legacy_parameters: dict[str, Any] | None,
) -> dict[str, Any]:
    """Expose fixed candidate semantics while retaining legacy inputs as read-only."""
    parameters = dict(legacy_parameters or {})
    policy = load_rs_model_policy()
    return {
        "model_version": policy.active_model,
        "comparison_model_version": policy.shadow_model,
        "customizable": False,
        "industry_formula": {
            "return_20d_rank_weight": 50,
            "return_60d_rank_weight": 30,
            "breadth_20d_rank_weight": 20,
        },
        "stock_formula": {
            "return_20d_rank_weight": 60,
            "return_60d_rank_weight": 25,
            "relative_volume_weight": 15,
            "relative_volume_ideal": 1.2,
        },
        "final_formula": {"industry_weight": 60, "stock_weight": 40},
        "legacy_read_only": {
            "gap_weight": parameters.get("gap_weight"),
            "similarity_weight": parameters.get("similarity_weight"),
            "score_max": parameters.get("score_max"),
        },
        "gap_weight": parameters.get("gap_weight"),
        "similarity_weight": parameters.get("similarity_weight"),
        "score_max": parameters.get("score_max"),
    }


def _finite_number(payload: dict[str, object], key: str) -> float | None:
    try:
        value = float(payload.get(key))
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def industry_model_promotion_is_eligible(
    payload: object,
    *,
    expected_model: str = INDUSTRY_MOMENTUM_MODEL_VERSION,
) -> bool:
    if not isinstance(payload, dict):
        return False
    required_true = (
        "point_in_time_membership",
        "lookahead_free",
        "fees_slippage_included",
    )
    if any(payload.get(key) is not True for key in required_true):
        return False
    if str(payload.get("candidate_model") or "") != expected_model:
        return False
    if str(payload.get("execution_price_basis") or "") != "next_session_open":
        return False
    coverage = _finite_number(payload, "taxonomy_coverage_ratio")
    min_bucket = _finite_number(payload, "minimum_bucket_size")
    fold_count = _finite_number(payload, "chronological_fold_count")
    win_count = _finite_number(payload, "candidate_top_rs_return_win_count")
    candidate_net = _finite_number(payload, "candidate_aggregate_net_return")
    legacy_net = _finite_number(payload, "legacy_aggregate_net_return")
    drawdown_degradation = _finite_number(payload, "candidate_max_drawdown_degradation_pct")
    parity_delta = _finite_number(payload, "backend_browser_max_score_delta")
    if None in {
        coverage,
        min_bucket,
        fold_count,
        win_count,
        candidate_net,
        legacy_net,
        drawdown_degradation,
        parity_delta,
    }:
        return False
    if coverage < 1.0 or min_bucket < 3 or fold_count < 3 or win_count < 2:
        return False
    if candidate_net < legacy_net or drawdown_degradation > 5.0 or parity_delta > 0.01:
        return False
    for key in (
        "formula_fingerprint",
        "taxonomy_fingerprint",
        "universe_fingerprint",
        "data_fingerprint",
    ):
        if re.fullmatch(r"[0-9a-f]{64}", str(payload.get(key) or "")) is None:
            return False
    return True


def _load_promotion_evidence(path: Path) -> object:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, TypeError, ValueError):
        return None


def _approved_fingerprints_match(policy: dict[str, object], evidence: object) -> bool:
    if not isinstance(evidence, dict):
        return False
    approved = policy.get("approved_fingerprints")
    if not isinstance(approved, dict):
        return False
    fingerprint_fields = (
        "formula_fingerprint",
        "taxonomy_fingerprint",
        "universe_fingerprint",
        "data_fingerprint",
    )
    return all(
        re.fullmatch(r"[0-9a-f]{64}", str(approved.get(key) or "")) is not None
        and str(approved.get(key)) == str(evidence.get(key))
        for key in fingerprint_fields
    )


def load_rs_model_policy(
    path: Path = DEFAULT_RS_MODEL_POLICY_PATH,
    *,
    promotion_evidence_path: Path = DEFAULT_RS_PROMOTION_EVIDENCE_PATH,
) -> RSModelPolicy:
    """Load the version switch; invalid evidence fails closed to the legacy model."""
    if str(os.environ.get("KIWOM_RS_FORCE_LEGACY") or "").strip().lower() in {"1", "true", "yes", "on"}:
        return RSModelPolicy()
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, TypeError, ValueError):
        return RSModelPolicy()
    if not isinstance(payload, dict):
        return RSModelPolicy()
    active = str(payload.get("active_model") or "").strip()
    shadow = str(payload.get("shadow_model") or "").strip()
    promotion_status = str(payload.get("promotion_status") or "pending_evidence").strip()
    if active not in _ALLOWED_MODELS or shadow not in _ALLOWED_MODELS or active == shadow:
        return RSModelPolicy()
    if active == INDUSTRY_MOMENTUM_MODEL_VERSION:
        if promotion_status != "promoted":
            return RSModelPolicy()
        evidence = _load_promotion_evidence(promotion_evidence_path)
        if (
            not industry_model_promotion_is_eligible(evidence)
            or not _approved_fingerprints_match(payload, evidence)
        ):
            return RSModelPolicy()
    return RSModelPolicy(
        active_model=active,
        shadow_model=shadow,
        promotion_status=promotion_status,
    )
