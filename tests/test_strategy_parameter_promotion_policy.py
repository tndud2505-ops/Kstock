from __future__ import annotations

import hashlib
import json
from pathlib import Path

from domains.risk.premarket_parameter_policy import (
    load_premarket_parameter_config,
)
from domains.strategy_parameters.promotion_policy import (
    build_atomic_promotion_decision,
    canonical_fingerprint,
    evaluate_lane_promotion,
    write_json_atomic,
)


def test_canonical_fingerprint_matches_compact_json_bytes() -> None:
    payload = {
        "한글": [3, {"z": False, "a": None}],
        "ascii": "value",
    }
    expected = hashlib.sha256(
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()

    assert canonical_fingerprint(payload) == expected


def _walk_forward(
    *,
    scope: str,
    folds: int = 5,
    selected_return: float = 3.0,
    baseline_return: float = 1.0,
    latest_return: float | None = None,
    drawdown: float = -5.0,
) -> dict:
    allocation = load_premarket_parameter_config()["allocation"]
    profile = {
        "profile_id": f"{scope}-candidate",
        "mutation_paths": [f"{scope}.candidate"],
        "parameter": 2,
        "anomaly_parameters": {
            "short_window_weights": {
                "today": 50,
                "five_day": 30,
                "twenty_day": 20,
            },
            "composite_weights": {
                "short_flow": 85,
                "loan_balance": 15,
            },
            "short_ratio_risk_start_pct": 10,
            "short_ratio_risk_full_pct": 40,
            "loan_change_risk_start_pct": 10,
            "loan_change_risk_full_pct": 50,
            "loan_requires_short_confirmation": True,
            "net_short_balance_enabled": False,
        },
        "max_penalty": 10,
        "allocation_parameters": {
            "market_strength_weights": allocation["market_strength"][
                "defaults"
            ],
            "curve": allocation["curve"],
            "ramp_sessions": allocation["ramp"]["default_sessions"],
        },
        "daily_overlay_parameters": {
            "schema_version": 1,
            **load_premarket_parameter_config()["daily_overlay"]["defaults"],
        },
    }
    baseline = {
        "profile_id": f"{scope}-default",
        "mutation_paths": [],
        "parameter": 1,
    }
    rows: list[dict] = []
    for index in range(folds):
        selected = selected_return
        if scope == "shortterm":
            selected_test = {
                "cumulative_return_pct": selected,
                "max_drawdown_pct": drawdown,
            }
            baseline_test = {
                "cumulative_return_pct": baseline_return,
                "max_drawdown_pct": drawdown,
            }
        else:
            selected_test = {
                "average_net_return_pct": {"1m": selected, "3m": selected, "6m": selected},
                "average_benchmark_excess_return_pct": {"1m": 2.0, "3m": 2.0, "6m": 2.0},
                "candidate_count_by_horizon": {"1m": 20, "3m": 20, "6m": 20},
                "benchmark_count_by_horizon": {"1m": 20, "3m": 20, "6m": 20},
                "max_drawdown_pct": drawdown,
            }
            baseline_test = {
                "average_net_return_pct": {"1m": baseline_return, "3m": baseline_return, "6m": baseline_return},
                "average_benchmark_excess_return_pct": {"1m": 0.5, "3m": 0.5, "6m": 0.5},
                "candidate_count_by_horizon": {"1m": 20, "3m": 20, "6m": 20},
                "benchmark_count_by_horizon": {"1m": 20, "3m": 20, "6m": 20},
                "max_drawdown_pct": drawdown,
            }
        rows.append(
            {
                "fold": index + 1,
                "status": "evaluated",
                "test": selected_test,
                "baseline_test": baseline_test,
            }
        )
    holdout_return = latest_return if latest_return is not None else selected_return
    if scope == "shortterm":
        holdout_test = {
            "cumulative_return_pct": holdout_return,
            "max_drawdown_pct": drawdown,
        }
        holdout_baseline = {
            "cumulative_return_pct": baseline_return,
            "max_drawdown_pct": drawdown,
        }
    else:
        holdout_test = {
            "average_net_return_pct": {
                "1m": holdout_return,
                "3m": holdout_return,
                "6m": holdout_return,
            },
            "average_benchmark_excess_return_pct": {
                "1m": 2.0,
                "3m": 2.0,
                "6m": 2.0,
            },
            "candidate_count_by_horizon": {"1m": 20, "3m": 20, "6m": 20},
            "benchmark_count_by_horizon": {"1m": 20, "3m": 20, "6m": 20},
            "max_drawdown_pct": drawdown,
        }
        holdout_baseline = {
            "average_net_return_pct": {
                "1m": baseline_return,
                "3m": baseline_return,
                "6m": baseline_return,
            },
            "average_benchmark_excess_return_pct": {
                "1m": 0.5,
                "3m": 0.5,
                "6m": 0.5,
            },
            "candidate_count_by_horizon": {"1m": 20, "3m": 20, "6m": 20},
            "benchmark_count_by_horizon": {"1m": 20, "3m": 20, "6m": 20},
            "max_drawdown_pct": drawdown,
        }
    return {
        "folds": rows,
        "evaluated_fold_count": folds,
        "consensus_profile_id": profile["profile_id"],
        "consensus_profile_payload": profile,
        "consensus_profile_fingerprint": canonical_fingerprint(profile),
        "consensus_ratio": 1.0,
        "baseline_profile_id": baseline["profile_id"],
        "baseline_profile_payload": baseline,
        "baseline_profile_fingerprint": canonical_fingerprint(baseline),
        "final_holdout": {
            "status": "evaluated",
            "sessions": ["2026-07-31"],
            "profile_id": profile["profile_id"],
            "profile_fingerprint": canonical_fingerprint(profile),
            "test": holdout_test,
            "baseline_test": holdout_baseline,
            "evidence_count": 30,
            "minimum_evidence_count": 20,
            "eligible": True,
        },
    }


def _effectiveness() -> dict:
    return {
        "status": "effective",
        "dead_parameter_paths": [],
        "untested_parameter_paths": [],
    }


def _coverage(scope: str, count: int = 100) -> dict:
    if scope == "longterm":
        return {"observations": count}
    return {
        "rs_raw_components": {"complete_observations": count},
        "pattern_raw_components": {"complete_observations": count},
        "quality_raw_components": {"complete_observations": count},
        "anomaly_raw_components": {"complete_observations": count},
        "wait_distance": {"complete_observations": count},
    }


def _provenance() -> dict:
    return {
        "point_in_time_membership": True,
        "fees_slippage_included": True,
        "point_in_time_anomaly": True,
        "lookahead_free": True,
        "config_fingerprint": "a" * 64,
        "evidence_fingerprint": "b" * 64,
    }


def _lane(scope: str, **walk_overrides) -> dict:
    lane = evaluate_lane_promotion(
        scope=scope,
        walk_forward=_walk_forward(scope=scope, **walk_overrides),
        effectiveness=_effectiveness(),
        observation_count=100,
        input_coverage=_coverage(scope),
        provenance=_provenance(),
    )
    short_profile = _walk_forward(scope="shortterm")[
        "consensus_profile_payload"
    ]
    long_profile = _walk_forward(scope="longterm")[
        "consensus_profile_payload"
    ]
    components = {
        "shortterm_profile_fingerprint": canonical_fingerprint(short_profile),
        "longterm_profile_fingerprint": canonical_fingerprint(long_profile),
        "shared_profile_fingerprint": canonical_fingerprint(
            {
                "allocation_parameters": short_profile[
                    "allocation_parameters"
                ],
                "daily_overlay_parameters": short_profile[
                    "daily_overlay_parameters"
                ],
            }
        ),
    }
    lane["shared_deployment_components"] = components
    lane["shared_deployment_profile_fingerprint"] = canonical_fingerprint(
        components
    )
    return lane


def _refresh_deployment_metadata(short: dict, long: dict) -> None:
    components = {
        "shortterm_profile_fingerprint": short["profile_fingerprint"],
        "longterm_profile_fingerprint": long["profile_fingerprint"],
        "shared_profile_fingerprint": short["shared_deployment_components"][
            "shared_profile_fingerprint"
        ],
    }
    fingerprint = canonical_fingerprint(components)
    for lane in (short, long):
        lane["shared_deployment_components"] = dict(components)
        lane["shared_deployment_profile_fingerprint"] = fingerprint


def test_five_stable_positive_oos_folds_are_auto_live_eligible() -> None:
    short = _lane("shortterm")
    long = _lane("longterm")

    assert short["status"] == "auto_live_eligible"
    assert short["auto_live_allowed"] is True
    assert short["metrics"]["paired_delta_lower_bound_pct"] > 0
    assert long["status"] == "auto_live_eligible"
    assert long["metrics"]["average_benchmark_excess_return_pct"] > 0


def test_longterm_missing_horizon_evidence_rejects_auto_live() -> None:
    walk = _walk_forward(scope="longterm")
    walk["final_holdout"]["test"]["candidate_count_by_horizon"]["6m"] = 0
    result = evaluate_lane_promotion(
        scope="longterm",
        walk_forward=walk,
        effectiveness=_effectiveness(),
        observation_count=100,
        input_coverage=_coverage("longterm"),
        provenance=_provenance(),
    )

    assert result["auto_live_allowed"] is False
    assert any(row["code"] == "longterm_horizon_evidence_missing" for row in result["blockers"])


def test_promotion_uses_consensus_profile_oos_not_fold_selected_profiles() -> None:
    walk = _walk_forward(scope="shortterm")
    walk["final_holdout"]["test"] = {
        "cumulative_return_pct": -3.0,
        "max_drawdown_pct": -8.0,
    }
    result = evaluate_lane_promotion(
        scope="shortterm",
        walk_forward=walk,
        effectiveness=_effectiveness(),
        observation_count=100,
        input_coverage=_coverage("shortterm"),
        provenance=_provenance(),
    )

    assert result["auto_live_allowed"] is False
    assert any(row["code"] == "shortterm_oos_net_return_not_positive" for row in result["blockers"])


def test_promotion_rejects_legacy_walk_forward_without_final_holdout() -> None:
    walk = _walk_forward(scope="shortterm")
    walk.pop("final_holdout")

    result = evaluate_lane_promotion(
        scope="shortterm",
        walk_forward=walk,
        effectiveness=_effectiveness(),
        observation_count=100,
        input_coverage=_coverage("shortterm"),
        provenance=_provenance(),
    )

    assert result["auto_live_allowed"] is False
    assert any(
        row["code"] == "shortterm_final_holdout_missing"
        for row in result["blockers"]
    )


def test_three_good_folds_are_shadow_only() -> None:
    result = _lane("shortterm", folds=3)

    assert result["status"] == "shadow_eligible"
    assert result["shadow_eligible"] is True
    assert result["auto_live_allowed"] is False
    assert result["auto_live_blockers"][0]["code"] == (
        "shortterm_insufficient_auto_live_folds"
    )


def test_negative_latest_fold_and_large_drawdown_reject() -> None:
    result = _lane(
        "shortterm",
        latest_return=-2.0,
        drawdown=-25.0,
    )
    codes = {row["code"] for row in result["blockers"]}

    assert result["status"] == "rejected"
    assert "shortterm_final_holdout_negative" in codes
    assert "shortterm_maximum_drawdown_exceeded" in codes


def test_missing_effectiveness_coverage_and_provenance_reject() -> None:
    result = evaluate_lane_promotion(
        scope="shortterm",
        walk_forward=_walk_forward(scope="shortterm"),
        effectiveness={
            "status": "dead_parameters_detected",
            "dead_parameter_paths": ["shortterm.dead"],
            "untested_parameter_paths": [],
        },
        observation_count=100,
        input_coverage={
            "rs_raw_components": {"complete_observations": 0},
        },
        provenance={},
    )
    codes = {row["code"] for row in result["blockers"]}

    assert "shortterm_parameter_effectiveness_incomplete" in codes
    assert "shortterm_incomplete_raw_input_coverage" in codes
    assert "shortterm_provenance_not_ready" in codes


def test_profile_fingerprint_mismatch_rejects() -> None:
    walk = _walk_forward(scope="shortterm")
    walk["consensus_profile_fingerprint"] = "0" * 64
    result = evaluate_lane_promotion(
        scope="shortterm",
        walk_forward=walk,
        effectiveness=_effectiveness(),
        observation_count=100,
        input_coverage=_coverage("shortterm"),
        provenance=_provenance(),
    )

    assert any(
        row["code"] == "shortterm_consensus_profile_fingerprint_mismatch"
        for row in result["blockers"]
    )


def test_atomic_decision_requires_both_lanes() -> None:
    short = _lane("shortterm")
    long = _lane("longterm", latest_return=-2.0)
    result = build_atomic_promotion_decision(
        policy_key="policy-v1",
        generated_at="2026-07-31T08:20:00+09:00",
        config_fingerprint="a" * 64,
        shortterm=short,
        longterm=long,
    )

    assert result["status"] == "rejected"
    assert result["live_apply_allowed"] is False
    assert result["atomic_application"]["partial_apply_allowed"] is False
    assert len(result["artifact_fingerprint"]) == 64


def test_atomic_decision_requires_one_shared_anomaly_subprofile() -> None:
    short = _lane("shortterm")
    long = _lane("longterm")
    long["profile_payload"]["max_penalty"] = 10.0
    long["profile_fingerprint"] = canonical_fingerprint(
        long["profile_payload"]
    )
    _refresh_deployment_metadata(short, long)
    matching = build_atomic_promotion_decision(
        policy_key="policy-v1",
        generated_at="2026-07-31T08:20:00+09:00",
        config_fingerprint="a" * 64,
        shortterm=short,
        longterm=long,
    )

    assert matching["status"] == "auto_live_ready"
    assert matching["live_apply_allowed"] is True
    assert len(matching["shared_anomaly_profile_fingerprint"]) == 64

    long["profile_payload"]["anomaly_parameters"]["composite_weights"] = {
        "short_flow": 90,
        "loan_balance": 10,
    }
    long["profile_fingerprint"] = canonical_fingerprint(
        long["profile_payload"]
    )
    mismatched = build_atomic_promotion_decision(
        policy_key="policy-v1",
        generated_at="2026-07-31T08:20:00+09:00",
        config_fingerprint="a" * 64,
        shortterm=short,
        longterm=long,
    )

    assert mismatched["status"] == "rejected"
    assert mismatched["live_apply_allowed"] is False
    assert mismatched["shared_anomaly_profile_fingerprint"] is None
    assert any(
        blocker["code"] == "atomic_shared_anomaly_profile_mismatch"
        for blocker in mismatched["blockers"]
    )


def test_atomic_decision_requires_one_shared_allocation_subprofile() -> None:
    short = _lane("shortterm")
    long = _lane("longterm")
    matching = build_atomic_promotion_decision(
        policy_key="policy-v1",
        generated_at="2026-07-31T08:20:00+09:00",
        config_fingerprint="a" * 64,
        shortterm=short,
        longterm=long,
    )

    assert matching["live_apply_allowed"] is True
    assert len(matching["shared_allocation_profile_fingerprint"]) == 64

    long["profile_payload"]["allocation_parameters"]["ramp_sessions"] = 40
    long["profile_fingerprint"] = canonical_fingerprint(
        long["profile_payload"]
    )
    mismatched = build_atomic_promotion_decision(
        policy_key="policy-v1",
        generated_at="2026-07-31T08:20:00+09:00",
        config_fingerprint="a" * 64,
        shortterm=short,
        longterm=long,
    )

    assert mismatched["live_apply_allowed"] is False
    assert mismatched["shared_allocation_profile_fingerprint"] is None
    assert any(
        blocker["code"] == "atomic_shared_allocation_profile_mismatch"
        for blocker in mismatched["blockers"]
    )


def test_atomic_decision_rejects_missing_exact_shared_deployment_metadata() -> None:
    short = _lane("shortterm")
    long = _lane("longterm")
    short.pop("shared_deployment_profile_fingerprint")
    short.pop("shared_deployment_components")

    result = build_atomic_promotion_decision(
        policy_key="policy-v1",
        generated_at="2026-07-31T08:20:00+09:00",
        config_fingerprint="a" * 64,
        shortterm=short,
        longterm=long,
    )

    assert result["live_apply_allowed"] is False
    assert result["shared_deployment_profile_required"] is True
    assert result["shared_deployment_profile_fingerprint"] is None
    assert any(
        blocker["code"]
        == "atomic_shared_deployment_profile_metadata_missing_or_mismatch"
        for blocker in result["blockers"]
    )


def test_atomic_decision_requires_one_shared_daily_overlay_subprofile() -> None:
    short = _lane("shortterm")
    long = _lane("longterm")
    long["profile_payload"]["daily_overlay_parameters"]["shortterm"][
        "minimum_total_score"
    ]["maximum_daily_relaxation"] = 0.5
    long["profile_fingerprint"] = canonical_fingerprint(
        long["profile_payload"]
    )

    result = build_atomic_promotion_decision(
        policy_key="policy-v1",
        generated_at="2026-07-31T08:20:00+09:00",
        config_fingerprint="a" * 64,
        shortterm=short,
        longterm=long,
    )

    assert result["live_apply_allowed"] is False
    assert result["shared_daily_overlay_profile_fingerprint"] is None
    assert any(
        blocker["code"] == "atomic_shared_daily_overlay_profile_mismatch"
        for blocker in result["blockers"]
    )


def test_atomic_decision_rejects_incomplete_anomaly_subprofile() -> None:
    short = _lane("shortterm")
    long = _lane("longterm")
    for lane in (short, long):
        lane["profile_payload"]["anomaly_parameters"] = {}
        lane["profile_fingerprint"] = canonical_fingerprint(
            lane["profile_payload"]
        )

    result = build_atomic_promotion_decision(
        policy_key="policy-v1",
        generated_at="2026-07-31T08:20:00+09:00",
        config_fingerprint="a" * 64,
        shortterm=short,
        longterm=long,
    )

    assert result["live_apply_allowed"] is False
    assert any(
        blocker["code"] == "atomic_shared_anomaly_profile_missing"
        for blocker in result["blockers"]
    )


def test_atomic_decision_fails_closed_on_anomaly_numeric_overflow() -> None:
    short = _lane("shortterm")
    long = _lane("longterm")
    for lane in (short, long):
        lane["profile_payload"]["anomaly_parameters"][
            "short_ratio_risk_start_pct"
        ] = 10**400
        lane["profile_fingerprint"] = canonical_fingerprint(
            lane["profile_payload"]
        )

    result = build_atomic_promotion_decision(
        policy_key="policy-v1",
        generated_at="2026-07-31T08:20:00+09:00",
        config_fingerprint="a" * 64,
        shortterm=short,
        longterm=long,
    )

    assert result["live_apply_allowed"] is False
    assert any(
        blocker["code"] == "atomic_shared_anomaly_profile_missing"
        for blocker in result["blockers"]
    )


def test_atomic_json_write_replaces_complete_payload(tmp_path: Path) -> None:
    target = tmp_path / "promotion.json"
    write_json_atomic(target, {"version": 1})
    write_json_atomic(target, {"version": 2, "complete": True})

    assert json.loads(target.read_text(encoding="utf-8")) == {
        "version": 2,
        "complete": True,
    }
    assert list(tmp_path.glob("*.tmp")) == []
