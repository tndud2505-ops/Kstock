from __future__ import annotations

from copy import deepcopy

from domains.execution.execution_cost_learning import build_execution_cost_report
from domains.risk.premarket_parameter_policy import load_premarket_parameter_config
from domains.strategy_parameters.operator_canary import (
    build_operator_canary_promotion_report,
    load_internal_canary_policy,
)
from domains.strategy_parameters.profile_search import build_default_shortterm_profile
from domains.strategy_parameters.promotion_policy import canonical_fingerprint
from domains.strategy_parameters.runtime_profile import (
    build_runtime_profile_from_harness,
)


def _artifacts() -> tuple[dict, dict, dict, dict]:
    config = load_premarket_parameter_config()
    profile = build_default_shortterm_profile(config)
    profile["outer_weights"] = {"rs": 40.0, "pattern": 40.0, "quality": 20.0}
    profile["profile_id"] = "shadow-winner"
    fingerprint = canonical_fingerprint(
        {
            key: value
            for key, value in profile.items()
            if key not in {"profile_id", "mutation_paths", "search_kind"}
        }
    )
    base_identity = {
        "base_id": "a" * 64,
        "canonical_payload_sha256": "b" * 64,
        "universe_count": 946,
        "membership_fingerprint": "c" * 64,
    }
    lock = {
        "consensus_profile": profile,
        "consensus_profile_fingerprint": fingerprint,
        "consensus_fold_count": 2,
        "base_identity": base_identity,
        "source_base_file_fingerprint": "d" * 64,
    }
    lock["development_lock_fingerprint"] = canonical_fingerprint(lock)
    oos = {
        "sealed_oos_opened": True,
        "development_lock_fingerprint": lock["development_lock_fingerprint"],
        "base_identity": deepcopy(base_identity),
        "selected_profile_fingerprint": fingerprint,
        "selected_result": {
            "cumulative_return_pct": -11.0,
            "objective": -29.0,
            "max_drawdown_pct": -18.7,
            "trade_count": 8,
        },
        "baseline_result": {
            "cumulative_return_pct": -22.0,
            "objective": -48.0,
            "max_drawdown_pct": -19.5,
            "trade_count": 8,
        },
        "research_gate_passed": False,
        "research_gate_blockers": ["sealed_oos_net_return_not_positive"],
    }
    oos["artifact_fingerprint"] = canonical_fingerprint(oos)
    cost = build_execution_cost_report([], generated_at="2026-08-10T20:45:00+09:00")
    policy = load_internal_canary_policy("config/internal_parameter_canary_policy.json")
    return lock, oos, cost, policy


def test_operator_canary_applies_a_negative_strict_relative_winner_with_one_buy_limits() -> None:
    lock, oos, cost, policy = _artifacts()
    report = build_operator_canary_promotion_report(
        development_lock=lock,
        sealed_oos_report=oos,
        execution_cost_report=cost,
        policy=policy,
    )
    runtime = build_runtime_profile_from_harness(report, session_date="2026-08-11")

    assert runtime["status"] == "auto_validated_applied"
    shortterm = runtime["lanes"]["shortterm"]["profile"]
    assert shortterm["outer_weights"] == {"rs": 40.0, "pattern": 40.0, "quality": 20.0}
    assert shortterm["maximum_positions"] == 4
    assert shortterm["maximum_new_buys_per_day"] == 1
    assert shortterm["maximum_new_buys_per_cycle"] == 1
    assert report["orders_authorized"] is False
    assert runtime["automatic_validation"]["live_apply_allowed"] is True
    comparison = report["operator_canary"]["relative_baseline_comparison"]
    assert comparison["strictly_better"] is True
    assert comparison["selected_cumulative_return_pct"] == -11.0
    assert comparison["baseline_cumulative_return_pct"] == -22.0


def test_operator_canary_accepts_known_loss_but_not_excess_drawdown() -> None:
    lock, oos, cost, policy = _artifacts()
    oos["selected_result"]["max_drawdown_pct"] = -20.1
    oos["artifact_fingerprint"] = canonical_fingerprint(
        {key: value for key, value in oos.items() if key != "artifact_fingerprint"}
    )
    report = build_operator_canary_promotion_report(
        development_lock=lock,
        sealed_oos_report=oos,
        execution_cost_report=cost,
        policy=policy,
    )
    assert report["automatic_promotion"]["live_apply_allowed"] is False
    assert "operator_canary_drawdown_ceiling_exceeded" in report["automatic_promotion"]["blockers"]


def test_operator_canary_rejects_a_candidate_that_does_not_beat_the_baseline() -> None:
    lock, oos, cost, policy = _artifacts()
    oos["selected_result"]["cumulative_return_pct"] = -22.1
    oos["artifact_fingerprint"] = canonical_fingerprint(
        {key: value for key, value in oos.items() if key != "artifact_fingerprint"}
    )

    report = build_operator_canary_promotion_report(
        development_lock=lock,
        sealed_oos_report=oos,
        execution_cost_report=cost,
        policy=policy,
    )

    assert report["automatic_promotion"]["live_apply_allowed"] is False
    assert "operator_canary_net_return_not_better_than_baseline" in report[
        "automatic_promotion"
    ]["blockers"]


def test_operator_canary_rejects_worse_drawdown_even_when_return_improves() -> None:
    lock, oos, cost, policy = _artifacts()
    oos["selected_result"]["max_drawdown_pct"] = -19.6
    oos["artifact_fingerprint"] = canonical_fingerprint(
        {key: value for key, value in oos.items() if key != "artifact_fingerprint"}
    )

    report = build_operator_canary_promotion_report(
        development_lock=lock,
        sealed_oos_report=oos,
        execution_cost_report=cost,
        policy=policy,
    )

    assert report["automatic_promotion"]["live_apply_allowed"] is False
    assert "operator_canary_drawdown_worse_than_baseline" in report[
        "automatic_promotion"
    ]["blockers"]


def test_operator_canary_rejects_tampered_development_lock() -> None:
    lock, oos, cost, policy = _artifacts()
    tampered = deepcopy(lock)
    tampered["consensus_fold_count"] = 3
    report = build_operator_canary_promotion_report(
        development_lock=tampered,
        sealed_oos_report=oos,
        execution_cost_report=cost,
        policy=policy,
    )
    assert report["automatic_promotion"]["live_apply_allowed"] is False
    assert report["orders_authorized"] is False


def test_operator_canary_rejects_cross_base_or_unlinked_oos_evidence() -> None:
    lock, oos, cost, policy = _artifacts()
    oos["base_identity"]["base_id"] = "e" * 64
    oos["artifact_fingerprint"] = canonical_fingerprint(
        {key: value for key, value in oos.items() if key != "artifact_fingerprint"}
    )

    report = build_operator_canary_promotion_report(
        development_lock=lock,
        sealed_oos_report=oos,
        execution_cost_report=cost,
        policy=policy,
    )

    assert report["automatic_promotion"]["live_apply_allowed"] is False
    assert "operator_canary_base_identity_mismatch" in report[
        "automatic_promotion"
    ]["blockers"]

    lock, oos, cost, policy = _artifacts()
    oos["development_lock_fingerprint"] = "f" * 64
    oos["artifact_fingerprint"] = canonical_fingerprint(
        {key: value for key, value in oos.items() if key != "artifact_fingerprint"}
    )
    report = build_operator_canary_promotion_report(
        development_lock=lock,
        sealed_oos_report=oos,
        execution_cost_report=cost,
        policy=policy,
    )
    assert "operator_canary_development_lock_mismatch" in report[
        "automatic_promotion"
    ]["blockers"]


def test_operator_canary_rejects_disabled_or_expanded_approval() -> None:
    lock, oos, cost, policy = _artifacts()
    policy["enabled"] = False
    report = build_operator_canary_promotion_report(
        development_lock=lock,
        sealed_oos_report=oos,
        execution_cost_report=cost,
        policy=policy,
    )
    assert report["automatic_promotion"]["live_apply_allowed"] is False
    assert report["automatic_promotion"]["blockers"] == ["operator_canary_approval_invalid"]
