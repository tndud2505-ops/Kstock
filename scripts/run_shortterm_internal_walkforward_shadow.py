from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.recommendation.simulation_service import (
    prepare_shortterm_simulation_base,
    validate_shortterm_simulation_base_identity,
)
from domains.risk.premarket_parameter_policy import (
    load_premarket_parameter_config,
)
from domains.strategy_parameters.evaluation_harness import (
    evaluate_shortterm_public_base_profile,
)
from domains.strategy_parameters.profile_search import (
    build_default_shortterm_profile,
)
from domains.strategy_parameters.promotion_policy import (
    canonical_fingerprint,
    write_json_atomic,
)
from scripts.market_data_lifecycle import (
    latest_completed_session_date,
    parse_closed_dates,
)
from scripts.run_shortterm_internal_parameter_shadow import (
    MAX_SHADOW_UNIVERSE_COUNT,
    PATTERN_COMPONENT_KEYS,
    _compact_result,
    _load_base,
    _numeric_values,
    _outer_profiles,
    _pattern_coarse_profiles,
    _pattern_component_weights,
    _pattern_pairwise_profiles,
    _profile_body,
    run_staged_exact_search,
)


WALK_FORWARD_SCHEMA_VERSION = 1
TOTAL_SESSION_COUNT = 63
SEALED_OOS_SESSION_COUNT = 12
MINIMUM_CONSENSUS_FOLDS = 2
ABSOLUTE_MAX_DRAWDOWN_PCT = 20.0
EXPECTED_COST_BPS = 40.0
MAXIMUM_RESEARCH_COST_BPS = 200.0
EXPECTED_PORTFOLIO_CONTRACT = "public_recommendation_lifecycle_equal_weight_v1"
SEARCH_CONTRACT_VERSION = "outer37-rs10-quality231-cross28-exact-v2"
PATTERN_SEARCH_CONTRACT_VERSION = (
    "outer37-rs10-quality231-pattern-bounded-cross17-exact-v3"
)
EVALUATOR_CONTRACT_VERSION = "public-browser-parity-net-cost-v1"
DEFAULT_OOS_RECEIPT_STORE = ROOT / "cache" / "strategy-parameter-oos-receipts"
_PATTERN_SCOPE_FINGERPRINTS: dict[str, frozenset[str]] = {}


def _session_fingerprint(sessions: Iterable[str]) -> str:
    return canonical_fingerprint(list(sessions))


def _calendar_from_prepared(prepared: Mapping[str, Any]) -> list[str]:
    row_maps = prepared.get("row_maps")
    if not isinstance(row_maps, Mapping):
        raise ValueError("prepared shortterm row maps are missing")
    sessions = sorted(
        {
            str(session)
            for rows in row_maps.values()
            if isinstance(rows, Mapping)
            for session in rows
            if str(session)
        }
    )
    if len(sessions) < TOTAL_SESSION_COUNT:
        raise ValueError("walk-forward requires at least 63 completed sessions")
    return sessions[-TOTAL_SESSION_COUNT:]


def build_walk_forward_geometry(sessions: Iterable[str]) -> dict[str, Any]:
    ordered = [str(value) for value in sessions]
    if len(ordered) != TOTAL_SESSION_COUNT or ordered != sorted(set(ordered)):
        raise ValueError("walk-forward calendar must contain 63 ordered sessions")
    folds = []
    for index, (train_end, test_end) in enumerate(
        ((21, 31), (31, 41), (41, 51)),
        1,
    ):
        training = ordered[:train_end]
        test = ordered[train_end:test_end]
        folds.append(
            {
                "fold": index,
                "training": training,
                "test": test,
                "training_fingerprint": _session_fingerprint(training),
                "test_fingerprint": _session_fingerprint(test),
            }
        )
    sealed_oos = ordered[-SEALED_OOS_SESSION_COUNT:]
    return {
        "sessions": ordered,
        "session_fingerprint": _session_fingerprint(ordered),
        "folds": folds,
        "sealed_oos": sealed_oos,
        "sealed_oos_fingerprint": _session_fingerprint(sealed_oos),
    }


def _profile_fingerprint(profile: Mapping[str, Any]) -> str:
    return canonical_fingerprint(_profile_body(dict(profile)))


def _completion_evidence(
    *,
    identity: Mapping[str, Any],
    geometry: Mapping[str, Any],
) -> dict[str, Any]:
    snapshot_scanned_at = str(identity.get("snapshot_scanned_at") or "")
    closed_dates = sorted(parse_closed_dates())
    observed_session = str((geometry.get("sessions") or [""])[-1])
    try:
        scanned_at = datetime.fromisoformat(snapshot_scanned_at.replace("Z", "+00:00"))
        if scanned_at.tzinfo is None:
            raise ValueError("snapshot timestamp must be timezone-aware")
        expected_session = latest_completed_session_date(
            scanned_at,
            closed_dates=closed_dates,
        )
    except (TypeError, ValueError):
        expected_session = ""
    return {
        "snapshot_scanned_at": snapshot_scanned_at,
        "expected_completed_session": expected_session,
        "observed_latest_session": observed_session,
        "configured_closed_dates": closed_dates,
        "configured_closed_dates_fingerprint": canonical_fingerprint(closed_dates),
        "completed_session_verified": bool(
            expected_session and expected_session == observed_session
        ),
    }


def _evaluate_profile(
    *,
    prepared: dict[str, Any],
    profile: dict[str, Any],
    sessions: list[str],
) -> dict[str, Any]:
    return _compact_result(
        evaluate_shortterm_public_base_profile(
            None,
            profile,
            window_sessions=len(sessions),
            prepared_base=prepared,
            session_dates=sessions,
        )
    )


def _validated_base(
    base_payload: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    identity = validate_shortterm_simulation_base_identity(base_payload)
    if int(identity["universe_count"]) > MAX_SHADOW_UNIVERSE_COUNT:
        raise ValueError("walk-forward shadow is not approved above 1,000 symbols")
    prepared = prepare_shortterm_simulation_base(base_payload, window="1y")
    config = load_premarket_parameter_config()
    return identity, prepared, config


def _validated_cost_bps(value: Any) -> float:
    try:
        cost = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("walk-forward cost is invalid") from exc
    if not math.isfinite(cost) or not EXPECTED_COST_BPS <= cost <= MAXIMUM_RESEARCH_COST_BPS:
        raise ValueError("walk-forward cost is outside the approved range")
    return round(cost, 6)


def prepare_development_lock(
    base_payload: dict[str, Any],
    *,
    round_trip_cost_bps: float = EXPECTED_COST_BPS,
    learn_pattern_components: bool = False,
    source_base_file_fingerprint: str | None = None,
) -> dict[str, Any]:
    identity, prepared, config = _validated_base(base_payload)
    evaluated_cost_bps = _validated_cost_bps(round_trip_cost_bps)
    geometry = build_walk_forward_geometry(_calendar_from_prepared(prepared))
    baseline = build_default_shortterm_profile(config)
    baseline["round_trip_cost_bps"] = evaluated_cost_bps
    baseline_fingerprint = _profile_fingerprint(baseline)
    folds: list[dict[str, Any]] = []
    winners: dict[str, dict[str, Any]] = {}
    winner_counts: Counter[str] = Counter()
    for fold in geometry["folds"]:
        winner, stages = run_staged_exact_search(
            config=config,
            default_profile=baseline,
            prepared_base=prepared,
            window_sessions=len(fold["training"]),
            session_dates=fold["training"],
            learn_pattern_components=learn_pattern_components,
        )
        winner_fingerprint = _profile_fingerprint(winner)
        winner_counts[winner_fingerprint] += 1
        winners[winner_fingerprint] = deepcopy(winner)
        candidate_test = _evaluate_profile(
            prepared=prepared,
            profile=winner,
            sessions=fold["test"],
        )
        baseline_test = (
            deepcopy(candidate_test)
            if winner_fingerprint == baseline_fingerprint
            else _evaluate_profile(
                prepared=prepared,
                profile=baseline,
                sessions=fold["test"],
            )
        )
        folds.append(
            {
                **deepcopy(fold),
                "status": "evaluated",
                "winner_profile": deepcopy(winner),
                "winner_profile_fingerprint": winner_fingerprint,
                "training_stages": stages,
                "test_sessions": list(fold["test"]),
                "winner_test": candidate_test,
                "baseline_test": baseline_test,
            }
        )
    consensus_fingerprint = max(
        sorted(winner_counts),
        key=lambda value: (winner_counts[value], value),
    )
    consensus_count = int(winner_counts[consensus_fingerprint])
    consensus_profile = winners[consensus_fingerprint]
    for fold in folds:
        fold["consensus_test"] = (
            deepcopy(fold["winner_test"])
            if fold["winner_profile_fingerprint"] == consensus_fingerprint
            else _evaluate_profile(
                prepared=prepared,
                profile=consensus_profile,
                sessions=list(fold["test_sessions"]),
            )
        )
    completion_evidence = _completion_evidence(
        identity=identity,
        geometry=geometry,
    )
    blockers: list[str] = []
    if source_base_file_fingerprint is not None and (
        len(source_base_file_fingerprint) != 64
        or any(
            character not in "0123456789abcdef"
            for character in source_base_file_fingerprint
        )
    ):
        raise ValueError("development lock source base fingerprint is invalid")
    if consensus_count < MINIMUM_CONSENSUS_FOLDS:
        blockers.append("fold_winner_consensus_below_two_of_three")
    if completion_evidence["completed_session_verified"] is not True:
        blockers.append("completed_session_evidence_invalid")
    lock = {
        "schema_version": WALK_FORWARD_SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "development_locked",
        "mode": "shortterm_internal_walk_forward_development_lock",
        "live_apply_allowed": False,
        "promotion_allowed": False,
        "selection_completed_before_oos": True,
        "base_identity": identity,
        "config_fingerprint": canonical_fingerprint(config),
        "evaluation_contract": EXPECTED_PORTFOLIO_CONTRACT,
        "evaluator_contract_version": EVALUATOR_CONTRACT_VERSION,
        "search_contract_version": (
            PATTERN_SEARCH_CONTRACT_VERSION
            if learn_pattern_components
            else SEARCH_CONTRACT_VERSION
        ),
        "cost_contract": {
            "round_trip_cost_bps": evaluated_cost_bps,
            "application": "equal_round_trip_factor_per_completed_trade",
        },
        "geometry": geometry,
        "completion_evidence": completion_evidence,
        "baseline_profile": baseline,
        "baseline_profile_fingerprint": baseline_fingerprint,
        "folds": folds,
        "consensus_profile": consensus_profile,
        "consensus_profile_fingerprint": consensus_fingerprint,
        "consensus_fold_count": consensus_count,
        "consensus_ratio": round(consensus_count / 3.0, 6),
        "sealed_oos_evaluated": False,
        "blockers": blockers,
    }
    if source_base_file_fingerprint is not None:
        lock["source_base_file_fingerprint"] = source_base_file_fingerprint
    lock["development_lock_fingerprint"] = canonical_fingerprint(lock)
    return lock


def _verify_development_lock(
    *,
    lock: dict[str, Any],
    identity: Mapping[str, Any],
    config: Mapping[str, Any],
    geometry: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    if lock.get("schema_version") != WALK_FORWARD_SCHEMA_VERSION:
        raise ValueError("development lock schema is invalid")
    expected_lock_fingerprint = str(lock.get("development_lock_fingerprint") or "")
    lock_body = {
        key: deepcopy(value)
        for key, value in lock.items()
        if key != "development_lock_fingerprint"
    }
    if canonical_fingerprint(lock_body) != expected_lock_fingerprint:
        raise ValueError("development lock fingerprint mismatch")
    if lock.get("mode") != "shortterm_internal_walk_forward_development_lock":
        raise ValueError("development lock mode is invalid")
    if lock.get("selection_completed_before_oos") is not True:
        raise ValueError("development lock selection boundary is invalid")
    if lock.get("live_apply_allowed") is not False or lock.get(
        "promotion_allowed"
    ) is not False:
        raise ValueError("development lock authority boundary is invalid")
    if lock.get("sealed_oos_evaluated") is not False:
        raise ValueError("development lock must not contain OOS evaluation")
    locked_identity = lock.get("base_identity")
    if not isinstance(locked_identity, Mapping):
        raise ValueError("development lock base identity is missing")
    if dict(locked_identity) != dict(identity):
        raise ValueError("development lock base identity mismatch")
    if str(lock.get("config_fingerprint") or "") != canonical_fingerprint(config):
        raise ValueError("development lock config fingerprint mismatch")
    locked_cost_contract = lock.get("cost_contract")
    locked_cost_bps = _validated_cost_bps(
        locked_cost_contract.get("round_trip_cost_bps")
        if isinstance(locked_cost_contract, Mapping)
        else None
    )
    if lock.get("evaluation_contract") != EXPECTED_PORTFOLIO_CONTRACT or locked_cost_contract != {
        "round_trip_cost_bps": locked_cost_bps,
        "application": "equal_round_trip_factor_per_completed_trade",
    }:
        raise ValueError("development lock evaluation contract mismatch")
    search_contract_version = str(lock.get("search_contract_version") or "")
    if (
        lock.get("evaluator_contract_version") != EVALUATOR_CONTRACT_VERSION
        or search_contract_version
        not in {SEARCH_CONTRACT_VERSION, PATTERN_SEARCH_CONTRACT_VERSION}
    ):
        raise ValueError("development lock implementation contract mismatch")
    learn_pattern_components = (
        search_contract_version == PATTERN_SEARCH_CONTRACT_VERSION
    )
    locked_geometry = lock.get("geometry")
    if not isinstance(locked_geometry, Mapping) or dict(locked_geometry) != dict(
        geometry
    ):
        raise ValueError("development lock session geometry mismatch")
    expected_completion_evidence = _completion_evidence(
        identity=identity,
        geometry=geometry,
    )
    if lock.get("completion_evidence") != expected_completion_evidence:
        raise ValueError("development lock completion evidence mismatch")
    candidate = lock.get("consensus_profile")
    baseline = lock.get("baseline_profile")
    if not isinstance(candidate, dict) or not isinstance(baseline, dict):
        raise ValueError("development lock profiles are missing")
    if _profile_fingerprint(candidate) != str(
        lock.get("consensus_profile_fingerprint") or ""
    ):
        raise ValueError("development lock candidate fingerprint mismatch")
    expected_baseline = build_default_shortterm_profile(dict(config))
    expected_baseline["round_trip_cost_bps"] = locked_cost_bps
    if baseline != expected_baseline or _profile_fingerprint(baseline) != str(
        lock.get("baseline_profile_fingerprint") or ""
    ):
        raise ValueError("development lock baseline fingerprint mismatch")
    _validate_candidate_scope(
        candidate,
        baseline=expected_baseline,
        config=config,
        learn_pattern_components=learn_pattern_components,
    )
    locked_folds = lock.get("folds")
    geometry_folds = geometry.get("folds")
    if not isinstance(locked_folds, list) or not isinstance(geometry_folds, list):
        raise ValueError("development lock folds are missing")
    if len(locked_folds) != 3 or len(geometry_folds) != 3:
        raise ValueError("development lock must contain three folds")
    winner_counts: Counter[str] = Counter()
    winners: dict[str, dict[str, Any]] = {}
    expected_stage_names = (
        (
            "outer_weights",
            "rs_gap_similarity",
            "quality_components",
            "pattern_components_coarse",
            "pattern_components_pairwise",
            "exact_cross_replay",
        )
        if learn_pattern_components
        else (
            "outer_weights",
            "rs_gap_similarity",
            "quality_components",
            "exact_cross_replay",
        )
    )
    expected_stage_counts = (37, 10, 231)
    for locked_fold, expected_fold in zip(locked_folds, geometry_folds):
        if not isinstance(locked_fold, Mapping):
            raise ValueError("development lock fold is invalid")
        for field in (
            "fold",
            "training",
            "training_fingerprint",
            "test_fingerprint",
        ):
            if locked_fold.get(field) != expected_fold.get(field):
                raise ValueError("development lock fold geometry mismatch")
        if locked_fold.get("test_sessions") != expected_fold.get("test"):
            raise ValueError("development lock fold test sessions mismatch")
        winner = locked_fold.get("winner_profile")
        winner_fingerprint = str(
            locked_fold.get("winner_profile_fingerprint") or ""
        )
        if not isinstance(winner, dict) or _profile_fingerprint(
            winner
        ) != winner_fingerprint:
            raise ValueError("development lock fold winner fingerprint mismatch")
        _validate_candidate_scope(
            winner,
            baseline=expected_baseline,
            config=config,
            learn_pattern_components=learn_pattern_components,
        )
        stages = locked_fold.get("training_stages")
        if not isinstance(stages, list) or len(stages) != len(
            expected_stage_names
        ):
            raise ValueError("development lock training stages are invalid")
        if tuple(str(stage.get("stage") or "") for stage in stages) != (
            expected_stage_names
        ):
            raise ValueError("development lock training stage order mismatch")
        if tuple(int(stage.get("candidate_count") or 0) for stage in stages[:3]) != (
            expected_stage_counts
        ):
            raise ValueError("development lock training stage geometry mismatch")
        if learn_pattern_components:
            if not 1 <= int(stages[3].get("candidate_count") or 0) <= 16:
                raise ValueError("development lock pattern coarse geometry mismatch")
            if not 1 <= int(stages[4].get("candidate_count") or 0) <= 57:
                raise ValueError("development lock pattern pairwise geometry mismatch")
            final_limit = 17
        else:
            final_limit = 28
        if not 1 <= int(stages[-1].get("candidate_count") or 0) <= final_limit:
            raise ValueError("development lock final stage geometry mismatch")
        if str(stages[-1].get("winner_profile_fingerprint") or "") != (
            winner_fingerprint
        ):
            raise ValueError("development lock final winner mismatch")
        _validate_compact_result(
            locked_fold.get("winner_test"),
            expected_sessions=10,
            expected_cost_bps=locked_cost_bps,
            label="fold winner test",
        )
        _validate_compact_result(
            locked_fold.get("consensus_test"),
            expected_sessions=10,
            expected_cost_bps=locked_cost_bps,
            label="fold consensus test",
        )
        _validate_compact_result(
            locked_fold.get("baseline_test"),
            expected_sessions=10,
            expected_cost_bps=locked_cost_bps,
            label="fold baseline test",
        )
        winner_counts[winner_fingerprint] += 1
        winners[winner_fingerprint] = winner
    consensus_fingerprint = max(
        sorted(winner_counts),
        key=lambda value: (winner_counts[value], value),
    )
    consensus_count = int(winner_counts[consensus_fingerprint])
    if (
        str(lock.get("consensus_profile_fingerprint") or "")
        != consensus_fingerprint
        or int(lock.get("consensus_fold_count") or 0) != consensus_count
        or float(lock.get("consensus_ratio") or 0.0)
        != round(consensus_count / 3.0, 6)
        or candidate != winners[consensus_fingerprint]
    ):
        raise ValueError("development lock consensus is invalid")
    expected_blockers: list[str] = []
    if consensus_count < MINIMUM_CONSENSUS_FOLDS:
        expected_blockers.append("fold_winner_consensus_below_two_of_three")
    if expected_completion_evidence["completed_session_verified"] is not True:
        expected_blockers.append("completed_session_evidence_invalid")
    if lock.get("blockers") != expected_blockers:
        raise ValueError("development lock blockers are invalid")
    return deepcopy(candidate), deepcopy(baseline)


def _validate_candidate_scope(
    candidate: Mapping[str, Any],
    *,
    baseline: Mapping[str, Any],
    config: Mapping[str, Any],
    learn_pattern_components: bool,
) -> None:
    allowed_top_level = {
        "profile_id",
        "mutation_paths",
        "search_kind",
        "outer_weights",
        "pattern_parameters",
        "rs_parameters",
        "quality_parameters",
    }
    for key in set(candidate) | set(baseline):
        if key not in allowed_top_level and candidate.get(key) != baseline.get(key):
            raise ValueError("development lock candidate changed a blocked parameter")
    candidate_rs = candidate.get("rs_parameters")
    baseline_rs = baseline.get("rs_parameters")
    candidate_quality = candidate.get("quality_parameters")
    baseline_quality = baseline.get("quality_parameters")
    candidate_pattern = candidate.get("pattern_parameters")
    baseline_pattern = baseline.get("pattern_parameters")
    if not isinstance(candidate_rs, Mapping) or not isinstance(
        baseline_rs,
        Mapping,
    ):
        raise ValueError("development lock RS parameters are invalid")
    if not isinstance(candidate_quality, Mapping) or not isinstance(
        baseline_quality,
        Mapping,
    ):
        raise ValueError("development lock quality parameters are invalid")
    if not isinstance(candidate_pattern, Mapping) or not isinstance(
        baseline_pattern,
        Mapping,
    ):
        raise ValueError("development lock pattern parameters are invalid")
    if not learn_pattern_components and candidate_pattern != baseline_pattern:
        raise ValueError(
            "development lock candidate changed pattern parameters outside the legacy contract"
        )
    for key in set(candidate_rs) | set(baseline_rs):
        if key not in {"gap_weight", "similarity_weight"} and candidate_rs.get(
            key
        ) != baseline_rs.get(key):
            raise ValueError("development lock candidate changed a blocked RS parameter")
    allowed_quality = {
        "atr_weight",
        "gap20_weight",
        "gap60_weight",
        "volume_weight",
    }
    for key in set(candidate_quality) | set(baseline_quality):
        if key not in allowed_quality and candidate_quality.get(
            key
        ) != baseline_quality.get(key):
            raise ValueError(
                "development lock candidate changed a blocked quality parameter"
            )
    outer = candidate.get("outer_weights")
    if not isinstance(outer, Mapping) or set(outer) != {"rs", "pattern", "quality"}:
        raise ValueError("development lock candidate outer weights are invalid")
    numeric_values = [
        float(value)
        for value in (
            *outer.values(),
            candidate_rs["gap_weight"],
            candidate_rs["similarity_weight"],
            *(candidate_quality[key] for key in allowed_quality),
        )
    ]
    if any(not math.isfinite(value) for value in numeric_values):
        raise ValueError("development lock candidate weights must be finite")
    if abs(sum(float(value) for value in outer.values()) - 100.0) > 1e-9:
        raise ValueError("development lock candidate outer weights must sum to 100")
    if abs(float(candidate_rs["gap_weight"]) + float(
        candidate_rs["similarity_weight"]
    ) - 100.0) > 1e-9:
        raise ValueError("development lock candidate RS weights must sum to 100")
    if abs(sum(float(candidate_quality[key]) for key in allowed_quality) - 100.0) > 1e-9:
        raise ValueError("development lock candidate quality weights must sum to 100")
    allowed_outer = {
        tuple(float(profile["outer_weights"][key]) for key in ("rs", "pattern", "quality"))
        for profile in _outer_profiles(dict(config))
    }
    outer_tuple = tuple(float(outer[key]) for key in ("rs", "pattern", "quality"))
    if outer_tuple not in allowed_outer:
        raise ValueError("development lock candidate outer weights are outside the exact grid")
    rs_values = set(
        _numeric_values(
            config["shortterm"]["scoring"]["rs"]["search"]["gap_weight"]
        )
    )
    gap_weight = float(candidate_rs["gap_weight"])
    if gap_weight not in rs_values or float(candidate_rs["similarity_weight"]) != round(
        100.0 - gap_weight,
        6,
    ):
        raise ValueError("development lock candidate RS weights are outside the exact grid")
    quality_values = set(
        _numeric_values(
            config["shortterm"]["scoring"]["quality"]["search"][
                "component_weight"
            ]
        )
    )
    if any(float(candidate_quality[key]) not in quality_values for key in allowed_quality):
        raise ValueError("development lock candidate quality weights are outside the exact grid")
    if not learn_pattern_components:
        return
    allowed_pattern_fields = {
        *PATTERN_COMPONENT_KEYS.values(),
        "volume_partial_weight",
    }
    for key in set(candidate_pattern) | set(baseline_pattern):
        if key not in allowed_pattern_fields and candidate_pattern.get(
            key
        ) != baseline_pattern.get(key):
            raise ValueError(
                "development lock candidate changed a blocked pattern parameter"
            )
    pattern_weights = _pattern_component_weights(
        {"pattern_parameters": dict(candidate_pattern)}
    )
    if (
        any(not math.isfinite(value) for value in pattern_weights.values())
        or abs(sum(pattern_weights.values()) - 100.0) > 1e-6
    ):
        raise ValueError("development lock candidate pattern weights are invalid")
    pattern_scope_key = canonical_fingerprint(dict(baseline_pattern))
    allowed_pattern_fingerprints = _PATTERN_SCOPE_FINGERPRINTS.get(
        pattern_scope_key
    )
    if allowed_pattern_fingerprints is None:
        generated: set[str] = set()
        baseline_profile = deepcopy(dict(baseline))
        for coarse in _pattern_coarse_profiles(dict(config), baseline_profile):
            for profile in _pattern_pairwise_profiles(dict(config), coarse):
                generated.add(canonical_fingerprint(profile["pattern_parameters"]))
        allowed_pattern_fingerprints = frozenset(generated)
        _PATTERN_SCOPE_FINGERPRINTS[pattern_scope_key] = allowed_pattern_fingerprints
    if canonical_fingerprint(dict(candidate_pattern)) not in allowed_pattern_fingerprints:
        raise ValueError(
            "development lock candidate pattern weights are outside the exact grid"
        )


def _validate_compact_result(
    result: Any,
    *,
    expected_sessions: int,
    expected_cost_bps: float = EXPECTED_COST_BPS,
    label: str,
) -> dict[str, Any]:
    if not isinstance(result, Mapping):
        raise ValueError(f"{label} is missing")
    for field in (
        "objective",
        "cumulative_return_pct",
        "max_drawdown_pct",
        "win_rate_pct",
        "average_trade_return_pct",
        "cost_bps",
    ):
        if _finite_number(result, field) is None:
            raise ValueError(f"{label} {field} is invalid")
    for field in (
        "trade_count",
        "total_sessions",
        "traded_sessions",
        "no_trade_sessions",
    ):
        value = result.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{label} {field} is invalid")
    if int(result["total_sessions"]) != expected_sessions:
        raise ValueError(f"{label} session count mismatch")
    if int(result["traded_sessions"]) + int(result["no_trade_sessions"]) != (
        expected_sessions
    ):
        raise ValueError(f"{label} activity geometry mismatch")
    if float(result["cost_bps"]) != _validated_cost_bps(expected_cost_bps):
        raise ValueError(f"{label} cost contract mismatch")
    if result.get("portfolio_contract") != EXPECTED_PORTFOLIO_CONTRACT:
        raise ValueError(f"{label} portfolio contract mismatch")
    return dict(result)


def _finite_number(result: Mapping[str, Any], field: str) -> float | None:
    try:
        value = float(result.get(field))
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _development_gate_blockers(
    *,
    lock: Mapping[str, Any],
) -> list[str]:
    blockers: list[str] = []
    folds = [row for row in lock.get("folds") or [] if isinstance(row, Mapping)]
    if len(folds) != 3 or any(row.get("status") != "evaluated" for row in folds):
        blockers.append("three_walk_forward_folds_required")
    if int(lock.get("consensus_fold_count") or 0) < MINIMUM_CONSENSUS_FOLDS:
        blockers.append("fold_winner_consensus_below_two_of_three")
    completion_evidence = lock.get("completion_evidence")
    if not isinstance(completion_evidence, Mapping) or completion_evidence.get(
        "completed_session_verified"
    ) is not True:
        blockers.append("completed_session_evidence_invalid")
    if lock.get("consensus_profile_fingerprint") == lock.get(
        "baseline_profile_fingerprint"
    ):
        blockers.append("selected_profile_matches_checked_in_baseline")
    positive_fold_count = 0
    for index, fold in enumerate(folds, 1):
        selected_test = (
            fold.get("consensus_test")
            if isinstance(fold.get("consensus_test"), Mapping)
            else {}
        )
        baseline_test = (
            fold.get("baseline_test")
            if isinstance(fold.get("baseline_test"), Mapping)
            else {}
        )
        selected_return = _finite_number(selected_test, "cumulative_return_pct")
        baseline_return = _finite_number(baseline_test, "cumulative_return_pct")
        if selected_return is not None and selected_return > 0.0:
            positive_fold_count += 1
        if (
            selected_return is None
            or baseline_return is None
            or selected_return <= baseline_return
        ):
            blockers.append(f"fold_{index}_net_return_did_not_beat_baseline")
        selected_objective = _finite_number(selected_test, "objective")
        baseline_objective = _finite_number(baseline_test, "objective")
        if (
            selected_objective is None
            or baseline_objective is None
            or selected_objective <= baseline_objective
        ):
            blockers.append(f"fold_{index}_objective_did_not_beat_baseline")
        selected_drawdown = _finite_number(selected_test, "max_drawdown_pct")
        baseline_drawdown = _finite_number(baseline_test, "max_drawdown_pct")
        if (
            selected_drawdown is None
            or baseline_drawdown is None
            or selected_drawdown < baseline_drawdown
        ):
            blockers.append(f"fold_{index}_drawdown_worse_than_baseline")
        if (
            selected_drawdown is None
            or selected_drawdown < -ABSOLUTE_MAX_DRAWDOWN_PCT
        ):
            blockers.append(f"fold_{index}_absolute_drawdown_exceeded")
        if int(selected_test.get("trade_count") or 0) < 5:
            blockers.append(f"fold_{index}_trade_count_below_five")
        if int(selected_test.get("traded_sessions") or 0) < 3:
            blockers.append(f"fold_{index}_traded_sessions_below_three")
    if positive_fold_count < 2:
        blockers.append("fewer_than_two_positive_fold_tests")
    return sorted(set(blockers))


def _sealed_oos_gate_blockers(
    *,
    candidate: Mapping[str, Any],
    baseline: Mapping[str, Any],
) -> list[str]:
    blockers: list[str] = []
    candidate_return = _finite_number(candidate, "cumulative_return_pct")
    baseline_return = _finite_number(baseline, "cumulative_return_pct")
    if candidate_return is None or candidate_return <= 0.0:
        blockers.append("sealed_oos_net_return_not_positive")
    if (
        candidate_return is None
        or baseline_return is None
        or candidate_return <= baseline_return
    ):
        blockers.append("sealed_oos_net_return_did_not_beat_baseline")
    candidate_objective = _finite_number(candidate, "objective")
    baseline_objective = _finite_number(baseline, "objective")
    if (
        candidate_objective is None
        or baseline_objective is None
        or candidate_objective <= baseline_objective
    ):
        blockers.append("sealed_oos_objective_did_not_beat_baseline")
    candidate_drawdown = _finite_number(candidate, "max_drawdown_pct")
    baseline_drawdown = _finite_number(baseline, "max_drawdown_pct")
    if (
        candidate_drawdown is None
        or baseline_drawdown is None
        or candidate_drawdown < baseline_drawdown
    ):
        blockers.append("sealed_oos_drawdown_worse_than_baseline")
    if (
        candidate_drawdown is None
        or candidate_drawdown < -ABSOLUTE_MAX_DRAWDOWN_PCT
    ):
        blockers.append("sealed_oos_absolute_drawdown_exceeded")
    if int(candidate.get("trade_count") or 0) < 6:
        blockers.append("sealed_oos_trade_count_below_six")
    if int(candidate.get("traded_sessions") or 0) < 3:
        blockers.append("sealed_oos_traded_sessions_below_three")
    return sorted(set(blockers))


def _verify_fold_replays(
    *,
    prepared: dict[str, Any],
    lock: Mapping[str, Any],
    config: dict[str, Any],
    consensus_profile: dict[str, Any],
    baseline_profile: dict[str, Any],
) -> None:
    learn_pattern_components = (
        lock.get("search_contract_version") == PATTERN_SEARCH_CONTRACT_VERSION
    )
    for fold in lock.get("folds") or []:
        if not isinstance(fold, Mapping):
            raise ValueError("development lock fold is invalid")
        winner = fold.get("winner_profile")
        sessions = [str(value) for value in fold.get("test_sessions") or []]
        training_sessions = [str(value) for value in fold.get("training") or []]
        if (
            not isinstance(winner, dict)
            or len(sessions) != 10
            or not training_sessions
        ):
            raise ValueError("development lock fold replay input is invalid")
        reproduced_winner, reproduced_stages = run_staged_exact_search(
            config=config,
            default_profile=baseline_profile,
            prepared_base=prepared,
            window_sessions=len(training_sessions),
            session_dates=training_sessions,
            learn_pattern_components=learn_pattern_components,
        )
        if reproduced_winner != winner or reproduced_stages != fold.get(
            "training_stages"
        ):
            raise ValueError("development lock exact search evidence mismatch")
        winner_result = _evaluate_profile(
            prepared=prepared,
            profile=winner,
            sessions=sessions,
        )
        consensus_result = (
            deepcopy(winner_result)
            if _profile_fingerprint(winner) == _profile_fingerprint(consensus_profile)
            else _evaluate_profile(
                prepared=prepared,
                profile=consensus_profile,
                sessions=sessions,
            )
        )
        baseline_result = _evaluate_profile(
            prepared=prepared,
            profile=baseline_profile,
            sessions=sessions,
        )
        if (
            winner_result != fold.get("winner_test")
            or consensus_result != fold.get("consensus_test")
            or baseline_result != fold.get("baseline_test")
        ):
            raise ValueError("development lock fold replay evidence mismatch")


def _oos_receipt_key(
    *,
    identity: Mapping[str, Any],
    geometry: Mapping[str, Any],
    cost_bps: float = EXPECTED_COST_BPS,
    development_gate_override_id: str | None = None,
) -> str:
    membership_fingerprint = str(identity.get("membership_fingerprint") or "")
    if len(membership_fingerprint) != 64:
        raise ValueError("sealed OOS membership identity is missing")
    identity_payload = {
        "holdout_registry_version": "calendar-membership-once-v1",
        "membership_fingerprint": membership_fingerprint,
        "sealed_oos_fingerprint": geometry["sealed_oos_fingerprint"],
        "evaluation_contract": EXPECTED_PORTFOLIO_CONTRACT,
        "cost_bps": _validated_cost_bps(cost_bps),
    }
    if development_gate_override_id is not None:
        identity_payload["development_gate_override_id"] = str(
            development_gate_override_id
        )
    return canonical_fingerprint(identity_payload)


def _receipt_fingerprint(receipt: Mapping[str, Any]) -> str:
    return canonical_fingerprint(
        {
            key: deepcopy(value)
            for key, value in receipt.items()
            if key != "receipt_fingerprint"
        }
    )


def _load_oos_receipt(path: Path) -> dict[str, Any]:
    try:
        receipt = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("sealed OOS receipt is unreadable") from exc
    if not isinstance(receipt, dict) or receipt.get("schema_version") != 1:
        raise ValueError("sealed OOS receipt schema is invalid")
    if str(receipt.get("receipt_fingerprint") or "") != _receipt_fingerprint(
        receipt
    ):
        raise ValueError("sealed OOS receipt fingerprint mismatch")
    return receipt


def _claim_oos_receipt(
    *,
    receipt_store: Path,
    receipt_key: str,
    lock_fingerprint: str,
) -> tuple[Path, dict[str, Any] | None]:
    store = Path(receipt_store)
    if store.exists() and (
        store.is_symlink()
        or bool(getattr(store.stat(), "st_file_attributes", 0) & 0x400)
    ):
        raise ValueError("sealed OOS receipt store must not be a link or junction")
    store.mkdir(parents=True, exist_ok=True)
    path = store / f"{receipt_key}.json"
    if path.exists():
        receipt = _load_oos_receipt(path)
        if receipt.get("receipt_key") != receipt_key:
            raise ValueError("sealed OOS receipt key mismatch")
        if receipt.get("development_lock_fingerprint") != lock_fingerprint:
            raise ValueError("sealed OOS was already claimed by a different lock")
        if receipt.get("status") == "completed":
            report = receipt.get("report")
            if not isinstance(report, dict) or report.get(
                "artifact_fingerprint"
            ) != canonical_fingerprint(
                {
                    key: deepcopy(value)
                    for key, value in report.items()
                    if key != "artifact_fingerprint"
                }
            ):
                raise ValueError("sealed OOS completed report is invalid")
            return path, deepcopy(report)
        if receipt.get("status") != "pending":
            raise ValueError("sealed OOS receipt status is invalid")
        raise ValueError(
            "sealed OOS receipt is pending and requires audited recovery"
        )
    pending = {
        "schema_version": 1,
        "status": "pending",
        "receipt_key": receipt_key,
        "development_lock_fingerprint": lock_fingerprint,
    }
    pending["receipt_fingerprint"] = _receipt_fingerprint(pending)
    encoded = json.dumps(
        pending,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8") + b"\n"
    try:
        descriptor = os.open(
            path,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
            0o600,
        )
    except FileExistsError:
        return _claim_oos_receipt(
            receipt_store=store,
            receipt_key=receipt_key,
            lock_fingerprint=lock_fingerprint,
        )
    try:
        os.write(descriptor, encoded)
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    return path, None


def _complete_oos_receipt(
    *,
    path: Path,
    receipt_key: str,
    lock_fingerprint: str,
    report: dict[str, Any],
) -> None:
    receipt = {
        "schema_version": 1,
        "status": "completed",
        "receipt_key": receipt_key,
        "development_lock_fingerprint": lock_fingerprint,
        "report": report,
    }
    receipt["receipt_fingerprint"] = _receipt_fingerprint(receipt)
    write_json_atomic(path, receipt)


def _base_oos_report(
    *,
    identity: Mapping[str, Any],
    config_fingerprint: str,
    geometry: Mapping[str, Any],
    development_lock: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "schema_version": WALK_FORWARD_SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": "shortterm_internal_walk_forward_sealed_oos",
        "development_lock_fingerprint": development_lock[
            "development_lock_fingerprint"
        ],
        "base_identity": dict(identity),
        "config_fingerprint": config_fingerprint,
        "sealed_oos_sessions": list(geometry["sealed_oos"]),
        "sealed_oos_session_fingerprint": geometry["sealed_oos_fingerprint"],
        "selected_profile_fingerprint": development_lock[
            "consensus_profile_fingerprint"
        ],
        "baseline_profile_fingerprint": development_lock[
            "baseline_profile_fingerprint"
        ],
        "cost_contract": deepcopy(development_lock["cost_contract"]),
        "live_apply_allowed": False,
        "promotion_allowed": False,
        "promotion_blockers": [
            "shadow_only_no_runtime_consumer",
            "physical_oos_input_separation_required",
            "official_completed_session_calendar_coverage_required",
            "point_in_time_anomaly_evidence_required",
            "account_cash_pending_order_replay_required",
            "two_thousand_symbol_capacity_not_approved",
            "separate_live_promotion_approval_required",
        ],
    }


def _verify_completed_oos_report(
    report: Mapping[str, Any],
    *,
    base_report: Mapping[str, Any],
    receipt_key: str,
) -> dict[str, Any]:
    payload = deepcopy(dict(report))
    fingerprint = str(payload.get("artifact_fingerprint") or "")
    if fingerprint != canonical_fingerprint(
        {
            key: deepcopy(value)
            for key, value in payload.items()
            if key != "artifact_fingerprint"
        }
    ):
        raise ValueError("sealed OOS completed report fingerprint mismatch")
    expected_keys = set(base_report) | {
        "status",
        "sealed_oos_opened",
        "oos_receipt_key",
        "selected_result",
        "baseline_result",
        "research_gate_passed",
        "research_gate_blockers",
        "artifact_fingerprint",
    }
    if set(payload) != expected_keys:
        raise ValueError("sealed OOS completed report shape is invalid")
    for key, value in base_report.items():
        if key != "generated_at" and payload.get(key) != value:
            raise ValueError("sealed OOS completed report identity mismatch")
    try:
        generated_at = datetime.fromisoformat(
            str(payload.get("generated_at") or "").replace("Z", "+00:00")
        )
    except ValueError as exc:
        raise ValueError("sealed OOS completed report timestamp is invalid") from exc
    if generated_at.tzinfo is None:
        raise ValueError("sealed OOS completed report timestamp is invalid")
    if (
        payload.get("live_apply_allowed") is not False
        or payload.get("promotion_allowed") is not False
        or payload.get("sealed_oos_opened") is not True
        or payload.get("oos_receipt_key") != receipt_key
    ):
        raise ValueError("sealed OOS completed report authority is invalid")
    selected = _validate_compact_result(
        payload.get("selected_result"),
        expected_sessions=SEALED_OOS_SESSION_COUNT,
        expected_cost_bps=float(base_report["cost_contract"]["round_trip_cost_bps"]),
        label="stored sealed OOS candidate",
    )
    baseline = _validate_compact_result(
        payload.get("baseline_result"),
        expected_sessions=SEALED_OOS_SESSION_COUNT,
        expected_cost_bps=float(base_report["cost_contract"]["round_trip_cost_bps"]),
        label="stored sealed OOS baseline",
    )
    blockers = _sealed_oos_gate_blockers(candidate=selected, baseline=baseline)
    passed = not blockers
    if (
        payload.get("research_gate_blockers") != blockers
        or payload.get("research_gate_passed") is not passed
        or payload.get("status")
        != ("research_gate_passed" if passed else "research_rejected")
    ):
        raise ValueError("sealed OOS completed report gate is invalid")
    return payload


def evaluate_sealed_oos(
    base_payload: dict[str, Any],
    development_lock: dict[str, Any],
    *,
    receipt_store: Path = DEFAULT_OOS_RECEIPT_STORE,
    development_gate_override_id: str | None = None,
) -> dict[str, Any]:
    identity, prepared, config = _validated_base(base_payload)
    geometry = build_walk_forward_geometry(_calendar_from_prepared(prepared))
    candidate_profile, baseline_profile = _verify_development_lock(
        lock=development_lock,
        identity=identity,
        config=config,
        geometry=geometry,
    )
    _verify_fold_replays(
        prepared=prepared,
        lock=development_lock,
        config=config,
        consensus_profile=candidate_profile,
        baseline_profile=baseline_profile,
    )
    config_fingerprint = canonical_fingerprint(config)
    base_report = _base_oos_report(
        identity=identity,
        config_fingerprint=config_fingerprint,
        geometry=geometry,
        development_lock=development_lock,
    )
    development_blockers = _development_gate_blockers(lock=development_lock)
    override_id = str(development_gate_override_id or "").strip()
    override_applied = bool(
        development_blockers and override_id.startswith("user-approved-")
    )
    if development_blockers and not override_applied:
        report = {
            **base_report,
            "status": "research_rejected_oos_unopened",
            "sealed_oos_opened": False,
            "oos_receipt_key": None,
            "selected_result": None,
            "baseline_result": None,
            "research_gate_passed": False,
            "research_gate_blockers": development_blockers,
        }
        report["artifact_fingerprint"] = canonical_fingerprint(report)
        return report
    if override_applied:
        base_report["development_gate_override"] = {
            "approval_id": override_id,
            "original_blockers": development_blockers,
            "orders_authorized": False,
        }
    receipt_key = _oos_receipt_key(
        identity=identity,
        geometry=geometry,
        cost_bps=float(development_lock["cost_contract"]["round_trip_cost_bps"]),
        development_gate_override_id=override_id if override_applied else None,
    )
    receipt_path, completed_report = _claim_oos_receipt(
        receipt_store=receipt_store,
        receipt_key=receipt_key,
        lock_fingerprint=development_lock["development_lock_fingerprint"],
    )
    if completed_report is not None:
        return _verify_completed_oos_report(
            completed_report,
            base_report=base_report,
            receipt_key=receipt_key,
        )
    sealed_oos = list(geometry["sealed_oos"])
    candidate = _evaluate_profile(
        prepared=prepared,
        profile=candidate_profile,
        sessions=sealed_oos,
    )
    baseline = _evaluate_profile(
        prepared=prepared,
        profile=baseline_profile,
        sessions=sealed_oos,
    )
    _validate_compact_result(
        candidate,
        expected_sessions=SEALED_OOS_SESSION_COUNT,
        expected_cost_bps=float(development_lock["cost_contract"]["round_trip_cost_bps"]),
        label="sealed OOS candidate",
    )
    _validate_compact_result(
        baseline,
        expected_sessions=SEALED_OOS_SESSION_COUNT,
        expected_cost_bps=float(development_lock["cost_contract"]["round_trip_cost_bps"]),
        label="sealed OOS baseline",
    )
    research_blockers = _sealed_oos_gate_blockers(
        candidate=candidate,
        baseline=baseline,
    )
    report = {
        **base_report,
        "status": (
            "research_gate_passed" if not research_blockers else "research_rejected"
        ),
        "sealed_oos_opened": True,
        "oos_receipt_key": receipt_key,
        "selected_result": candidate,
        "baseline_result": baseline,
        "research_gate_passed": not research_blockers,
        "research_gate_blockers": research_blockers,
    }
    report["artifact_fingerprint"] = canonical_fingerprint(report)
    _complete_oos_receipt(
        path=receipt_path,
        receipt_key=receipt_key,
        lock_fingerprint=development_lock["development_lock_fingerprint"],
        report=report,
    )
    return report


def _load_json_object(path: Path, *, label: str) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label} is unreadable") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{label} must be an object")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run sealed walk-forward evaluation for internal shortterm weights."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare_parser = subparsers.add_parser("prepare")
    prepare_parser.add_argument("--shortterm-base", type=Path, required=True)
    prepare_parser.add_argument("--output", type=Path, required=True)
    prepare_parser.add_argument(
        "--learn-pattern-components",
        action="store_true",
        help="Use the research-only bounded pattern-component contract.",
    )
    evaluate_parser = subparsers.add_parser("evaluate")
    evaluate_parser.add_argument("--shortterm-base", type=Path, required=True)
    evaluate_parser.add_argument("--development-lock", type=Path, required=True)
    evaluate_parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    base_payload = _load_base(args.shortterm_base)
    if args.command == "prepare":
        report = prepare_development_lock(
            base_payload,
            learn_pattern_components=args.learn_pattern_components,
        )
    else:
        report = evaluate_sealed_oos(
            base_payload,
            _load_json_object(args.development_lock, label="development lock"),
        )
    write_json_atomic(args.output, report)
    print(
        json.dumps(
            {
                "status": report["status"],
                "output": str(args.output),
                "live_apply_allowed": False,
                "promotion_allowed": False,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
