from __future__ import annotations

import os
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest
import scripts.run_trading_parameter_harness as harness_module
from domains.strategy_parameters.effectiveness_audit import (
    audit_profile_effects,
    build_consumer_trace,
)
from domains.strategy_parameters.profile_search import (
    build_default_allocation_profile,
    build_default_longterm_profile,
    build_default_shortterm_profile,
    build_recent_shortterm_outer_weight_profiles,
)
from domains.strategy_parameters.runtime_profile import (
    build_runtime_profile_from_harness,
    lane_profile,
    recent_window_profile_set_contract,
)
from scripts.run_trading_parameter_harness import run_harness


ROOT = Path(__file__).resolve().parents[1]


def _evaluator(
    observations: list[dict],
    profile: dict,
) -> dict:
    multiplier = float(profile.get("multiplier", 1))
    total = sum(float(row["value"]) for row in observations) * multiplier
    return {"objective": total, "trade_count": len(observations)}


def test_candidate_wide_audits_cannot_see_or_react_to_sealed_holdout() -> None:
    profiles = [
        {"profile_id": "baseline", "mutation_paths": [], "multiplier": 1},
        {
            "profile_id": "pace",
            "mutation_paths": ["allocation.curve.buy_pace_anchors"],
            "multiplier": 2,
        },
    ]
    walk_forward = {
        "final_holdout": {
            "sessions": ["2026-01-03"],
            "paired_objective_delta": 1.0,
        }
    }
    first = [
        {"session": "2026-01-01", "value": 1},
        {"session": "2026-01-02", "value": 2},
        {"session": "2026-01-03", "value": 10},
    ]
    changed_holdout = deepcopy(first)
    changed_holdout[-1]["value"] = -10_000

    first_development = harness_module._development_only_observations(
        first,
        walk_forward,
    )
    changed_development = harness_module._development_only_observations(
        changed_holdout,
        walk_forward,
    )
    assert first_development == changed_development == first[:2]

    first_effects = audit_profile_effects(
        observations=first_development,
        profiles=profiles,
        evaluator=_evaluator,
    )
    changed_effects = audit_profile_effects(
        observations=changed_development,
        profiles=profiles,
        evaluator=_evaluator,
    )
    assert first_effects == changed_effects

    def rolling_evaluator(observations: list[dict], profile: dict) -> dict:
        multiplier = float(profile.get("multiplier", 1))
        base = sum(float(row["value"]) for row in observations)
        return {
            "objective": base * multiplier,
            "rolling_cap_evidence": {
                "status": "candidate_specific_account_replay",
                "session_caps": [
                    {
                        "rolling_5_sessions": base * multiplier,
                        "rolling_20_sessions": base * multiplier * 2,
                    }
                ],
                "block_counts": {"pace": int(multiplier)},
            },
        }

    first_rolling = harness_module._shared_rolling_cap_effectiveness(
        observations=first_development,
        profiles=profiles,
        evaluator=rolling_evaluator,
    )
    changed_rolling = harness_module._shared_rolling_cap_effectiveness(
        observations=changed_development,
        profiles=profiles,
        evaluator=rolling_evaluator,
    )
    assert first_rolling == changed_rolling
    assert first_rolling["complete"] is True

    exact = {"fingerprint": "exact"}
    positive = harness_module._shared_exact_holdout_gate(
        shared_result={"final_holdout": {"paired_objective_delta": 1.0}},
        final_test={
            "objective": 1.0,
            "max_drawdown_pct": -1.0,
            "exact_deployment_profile_fingerprint": "exact",
            "exact_lane_profile_fingerprints": {},
            "shared_profile_fingerprint": None,
        },
        exact_deployment={
            **exact,
            "lane_fingerprints": {},
            "components": {"shared_profile_fingerprint": None},
        },
    )
    negative = harness_module._shared_exact_holdout_gate(
        shared_result={"final_holdout": {"paired_objective_delta": -1.0}},
        final_test={
            "objective": -1.0,
            "max_drawdown_pct": -1.0,
            "exact_deployment_profile_fingerprint": "exact",
            "exact_lane_profile_fingerprints": {},
            "shared_profile_fingerprint": None,
        },
        exact_deployment={
            **exact,
            "lane_fingerprints": {},
            "components": {"shared_profile_fingerprint": None},
        },
    )
    assert positive["performance_ready"] is True
    assert negative["performance_ready"] is False


def test_shared_base_selection_excludes_every_sealed_holdout_session() -> None:
    profiles = [
        {"profile_id": "safe"},
        {"profile_id": "leaked"},
    ]
    walk_forward = {
        "folds": [
            {
                "status": "evaluated",
                "selected_profile_id": "safe",
                "sessions": {
                    "training": ["2026-01-01"],
                    "validation": ["2026-01-02"],
                    "test": ["2026-01-03"],
                },
            },
            {
                "status": "evaluated",
                "selected_profile_id": "leaked",
                "sessions": {
                    "training": ["2026-01-04"],
                    "validation": ["2026-01-05"],
                    "test": ["2026-02-01"],
                },
            },
        ]
    }

    selected, evidence = harness_module._shared_base_profile_from_development_folds(
        walk_forward,
        profiles,
        sealed_sessions={"2026-02-01", "2026-02-02"},
    )

    assert selected == {"profile_id": "safe"}
    assert evidence["complete"] is True
    assert evidence["eligible_fold_count"] == 1
    assert evidence["sealed_sessions"] == ["2026-02-01", "2026-02-02"]


def test_shared_exact_holdout_requires_same_profile_and_positive_baseline_delta() -> None:
    shortterm = harness_module.build_default_shortterm_profile()
    longterm = harness_module.build_default_longterm_profile()
    shortterm["minimum_total_score"] = 53
    longterm["watch_score"] = 57
    shared = harness_module.build_allocation_search_profiles()[0]
    exact = harness_module._exact_shared_deployment_profiles(
        shortterm_base=shortterm,
        longterm_base=longterm,
        shared_profile=shared,
    )
    assert exact["lanes"]["shortterm"]["minimum_total_score"] == 53
    assert exact["lanes"]["longterm"]["watch_score"] == 57
    final_test = {
        "objective": 2.0,
        "max_drawdown_pct": -4.0,
        "exact_deployment_profile_fingerprint": exact["fingerprint"],
        "exact_lane_profile_fingerprints": exact["lane_fingerprints"],
        "shared_profile_fingerprint": exact["components"][
            "shared_profile_fingerprint"
        ],
    }
    positive = harness_module._shared_exact_holdout_gate(
        shared_result={
            "final_holdout": {"paired_objective_delta": 0.5}
        },
        final_test=final_test,
        exact_deployment=exact,
    )
    equal_baseline = harness_module._shared_exact_holdout_gate(
        shared_result={
            "final_holdout": {"paired_objective_delta": 0.0}
        },
        final_test=final_test,
        exact_deployment=exact,
    )
    mismatched = harness_module._shared_exact_holdout_gate(
        shared_result={
            "final_holdout": {"paired_objective_delta": 0.5}
        },
        final_test={
            **final_test,
            "exact_deployment_profile_fingerprint": "f" * 64,
        },
        exact_deployment=exact,
    )

    assert positive["ready"] is True
    assert equal_baseline["ready"] is False
    assert equal_baseline["performance_ready"] is False
    assert mismatched["ready"] is False
    assert mismatched["identity_ready"] is False


def test_effectiveness_audit_detects_changed_and_dead_paths() -> None:
    profiles = [
        {
            "profile_id": "base",
            "mutation_paths": [],
            "multiplier": 1,
        },
        {
            "profile_id": "changed",
            "mutation_paths": ["effective.path"],
            "multiplier": 2,
        },
        {
            "profile_id": "same",
            "mutation_paths": ["dead.path"],
            "multiplier": 1,
        },
    ]
    result = audit_profile_effects(
        observations=[{"value": 3}],
        profiles=profiles,
        evaluator=_evaluator,
    )

    assert result["status"] == "dead_parameters_detected"
    assert result["dead_parameter_paths"] == ["dead.path"]
    status_by_path = {
        row["parameter_path"]: row["status"]
        for row in result["paths"]
    }
    assert status_by_path["effective.path"] == "effective"
    assert status_by_path["dead.path"] == "no_observed_effect"


def test_label_only_change_is_reported_as_non_material() -> None:
    def evaluator(_observations: list[dict], profile: dict) -> dict:
        return {
            "objective": 1.0,
            "candidate_count": 1,
            "selected_codes": ["A"],
            "selected_total_scores": [70.0],
            "action_counts": {str(profile.get("label") or "WATCH"): 1},
        }

    result = audit_profile_effects(
        observations=[{"value": 1}],
        profiles=[
            {"profile_id": "base", "mutation_paths": [], "label": "WATCH"},
            {
                "profile_id": "label",
                "mutation_paths": ["longterm.portfolio.core_score"],
                "label": "CORE",
            },
        ],
        evaluator=evaluator,
    )

    assert result["status"] == "non_material_parameters_detected"
    assert result["dead_parameter_paths"] == []
    assert result["non_material_parameter_paths"] == [
        "longterm.portfolio.core_score"
    ]
    assert result["paths"][0]["effect_level"] == "label_only"


def test_empty_evidence_is_unverified_not_a_false_dead_parameter() -> None:
    result = audit_profile_effects(
        observations=[],
        profiles=[
            {"profile_id": "base", "mutation_paths": []},
            {
                "profile_id": "mutation",
                "mutation_paths": ["candidate.path"],
            },
        ],
        evaluator=_evaluator,
    )

    assert result["status"] == "needs_runtime_observations"
    assert result["dead_parameter_paths"] == []
    assert result["untested_parameter_paths"] == ["candidate.path"]


def test_harness_fails_closed_without_observations() -> None:
    report = run_harness(
        {
            "shortterm_observations": [],
            "longterm_observations": [],
        }
    )

    assert report["status"] == "needs_evidence"
    assert report["promotion_allowed"] is False
    assert report["shortterm"]["selected_profile_id"] is None
    assert report["longterm"]["status"] == "checked_in_default_retained"
    assert report["safety"]["orders_sent"] is False
    assert report["parameter_consumer_trace"] == build_consumer_trace()
    automatic = report["automatic_promotion"]
    assert automatic["live_apply_allowed"] is False
    assert automatic["lanes"]["shortterm"]["eligible"] is False
    assert automatic["lanes"]["longterm"]["eligible"] is False
    assert len(automatic["config_fingerprint"]) == 64
    assert len(automatic["evidence_fingerprint"]) == 64
    assert automatic["lanes"]["shortterm"]["eligible"] is False
    exact_profiles = recent_window_profile_set_contract()
    assert report["selection_contract"] == {
        "mode": "latest_63_session_best",
        "window_sessions": 63,
        "profile_scope": "shortterm_outer_weights_only",
        "evaluation_contract": "bounded_observation_trade_v1",
        "objective": "recent_window_net_return_with_drawdown_and_activity_penalties",
        "post_selection_validation": False,
        "validation_sessions": 0,
        "test_sessions": 0,
        "consensus_required": False,
        "promotion_baseline": "checked_in_shortterm_default",
        "promotion_baseline_profile_fingerprint": (
            harness_module.canonical_fingerprint(
                build_default_shortterm_profile(
                    harness_module.load_premarket_parameter_config()
                )
            )
        ),
        "strict_objective_improvement_required": True,
        "minimum_objective_improvement": 0.0,
        "longterm_policy": "checked_in_default_retained",
        "exact_profile_set_required": True,
        "expected_profile_count": 37,
        "evaluated_profile_count": 0,
        "expected_profile_set_fingerprint": exact_profiles[
            "expected_profile_set_fingerprint"
        ],
        "evaluated_profile_set_fingerprint": (
            harness_module.canonical_fingerprint(
                {"profile_fingerprints": []}
            )
        ),
        "evaluation_ledger_fingerprint": (
            harness_module.canonical_fingerprint(
                {"evaluated_results": []}
            )
        ),
    }
    blocker_codes = {
        str(row["code"])
        for row in report["promotion_blockers"]
    }
    assert "recent_window_sessions_incomplete" in blocker_codes
    assert report["evidence_input_coverage"]["shortterm"]["session_count"] == 0


def test_recent_63_day_weight_winner_applies_even_when_absolute_result_is_negative(
    monkeypatch,
) -> None:
    config = deepcopy(harness_module.load_premarket_parameter_config())
    winner_weights = {
        "rs": 60.0,
        "pattern": 20.0,
        "quality": 20.0,
    }

    def evaluate_recent(rows, profile, **_kwargs):
        is_winner = profile["outer_weights"] == winner_weights
        return {
            "profile_id": profile["profile_id"],
            "objective": -5.0 if is_winner else -10.0,
            "cumulative_return_pct": -2.0 if is_winner else -7.0,
            "max_drawdown_pct": -4.0 if is_winner else -2.0,
            "trade_count": len(rows),
        }

    monkeypatch.setattr(
        harness_module,
        "evaluate_shortterm_profile",
        evaluate_recent,
    )
    monkeypatch.setattr(
        harness_module,
        "evaluate_shortterm_buy_activity_profile",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("buy-activity research must not run in authority harness")
        ),
    )
    observations = [
        {"session": f"2026-session-{index:03d}"}
        for index in range(1, 64)
    ]

    report = run_harness({"shortterm_observations": observations})
    runtime = build_runtime_profile_from_harness(
        report,
        config=config,
        session_date="2026-08-03",
        generated_at="2026-08-03T08:20:00+09:00",
    )

    assert report["status"] == "selected"
    assert report["live_apply_allowed"] is True
    assert report["selected_weights"] == winner_weights
    assert report["shortterm"]["post_selection_validation_performed"] is False
    assert report["shortterm"]["promotion_eligible"] is True
    assert report["shortterm"]["objective_improvement"] == 5.0
    assert report["profile_counts"]["shortterm"] == 37
    assert report["profile_counts"]["buy_activity"] == 0
    assert report["search_strategy"]["buy_activity"] == {
        "profile_count": 0,
        "contract": "research_only_not_run_in_authority_harness",
    }
    assert report["buy_activity"]["status"] == "research_only_not_run"
    assert report["buy_activity"]["evaluated_candidate_count"] == 0
    assert report["shortterm"]["evaluated_candidate_count"] == 37
    assert len(report["shortterm"]["evaluated_results"]) == 37
    assert report["shortterm"]["evaluated_results"][0][
        "profile_fingerprint"
    ] == report["shortterm"]["selected_profile_fingerprint"]
    assert report["selection_contract"][
        "evaluation_ledger_fingerprint"
    ] == report["shortterm"]["evaluation_ledger_fingerprint"]
    assert report["selection_contract"]["exact_profile_set_required"] is True
    assert report["selection_contract"]["expected_profile_count"] == 37
    assert report["selection_contract"]["evaluated_profile_count"] == 37
    assert report["selection_contract"][
        "evaluated_profile_set_fingerprint"
    ] == report["selection_contract"]["expected_profile_set_fingerprint"]
    assert runtime["status"] == "recent_window_best_applied"
    assert runtime["fallback_used"] is False
    runtime_shortterm = lane_profile(runtime, "shortterm")
    checked_in_shortterm = build_default_shortterm_profile(config)
    assert runtime_shortterm["outer_weights"] == winner_weights
    assert runtime_shortterm["minimum_total_score"] == checked_in_shortterm[
        "minimum_total_score"
    ]
    assert runtime_shortterm["minimum_risk_reward"] == checked_in_shortterm[
        "minimum_risk_reward"
    ]
    assert runtime_shortterm["daily_overlay_parameters"] == checked_in_shortterm[
        "daily_overlay_parameters"
    ]
    assert report["automatic_promotion"]["blockers"] == []


def test_recent_63_day_weight_candidate_must_beat_fallback_objective(
    monkeypatch,
) -> None:
    config = deepcopy(harness_module.load_premarket_parameter_config())
    baseline = build_default_shortterm_profile(config)
    candidate_weights = {
        "rs": 60.0,
        "pattern": 20.0,
        "quality": 20.0,
    }

    def evaluate_tie(rows, profile, **_kwargs):
        is_candidate = profile["outer_weights"] == candidate_weights
        return {
            "profile_id": profile["profile_id"],
            "objective": 1.0,
            "cumulative_return_pct": 2.0 if is_candidate else 1.0,
            "max_drawdown_pct": -2.0,
            "trade_count": len(rows),
        }

    monkeypatch.setattr(
        harness_module,
        "evaluate_shortterm_profile",
        evaluate_tie,
    )
    observations = [
        {"session": f"2026-session-{index:03d}"}
        for index in range(1, 64)
    ]

    report = run_harness({"shortterm_observations": observations})
    runtime = build_runtime_profile_from_harness(
        report,
        config=config,
        session_date="2026-08-07",
        generated_at="2026-08-07T08:20:00+09:00",
    )

    assert report["status"] == "needs_evidence"
    assert report["live_apply_allowed"] is False
    assert report["shortterm"]["selected_profile_payload"][
        "outer_weights"
    ] == candidate_weights
    assert report["shortterm"]["promotion_eligible"] is False
    assert {
        row["code"] for row in report["promotion_blockers"]
    } >= {"recent_window_selected_not_better_than_fallback"}
    assert runtime["status"] == "fallback_applied"
    assert lane_profile(runtime, "shortterm")["outer_weights"] == baseline[
        "outer_weights"
    ]


def test_recent_63_day_weight_search_requires_exact_checked_in_fallback(
    monkeypatch,
) -> None:
    config = deepcopy(harness_module.load_premarket_parameter_config())
    baseline = build_default_shortterm_profile(config)
    candidates = []
    for profile_id, weights in (
        ("55-30-15", {"rs": 55.0, "pattern": 30.0, "quality": 15.0}),
        ("60-25-15", {"rs": 60.0, "pattern": 25.0, "quality": 15.0}),
    ):
        candidate = deepcopy(baseline)
        candidate["profile_id"] = profile_id
        candidate["mutation_paths"] = [
            "shortterm.scoring.final.outer_weights"
        ]
        candidate["outer_weights"] = weights
        candidates.append(candidate)
    monkeypatch.setattr(
        harness_module,
        "build_shortterm_search_profiles",
        lambda _config: deepcopy(candidates),
    )
    monkeypatch.setattr(
        harness_module,
        "evaluate_shortterm_profile",
        lambda rows, profile, **_kwargs: {
            "profile_id": profile["profile_id"],
            "objective": 2.0 if profile["profile_id"] == "60-25-15" else 1.0,
            "cumulative_return_pct": 1.0,
            "max_drawdown_pct": -1.0,
            "trade_count": len(rows),
        },
    )
    observations = [
        {"session": f"2026-session-{index:03d}"}
        for index in range(1, 64)
    ]

    report = run_harness({"shortterm_observations": observations})
    runtime = build_runtime_profile_from_harness(
        report,
        config=config,
        session_date="2026-08-08",
        generated_at="2026-08-08T08:20:00+09:00",
    )

    assert report["status"] == "needs_evidence"
    assert report["live_apply_allowed"] is False
    assert {
        row["code"] for row in report["promotion_blockers"]
    } >= {"recent_window_fallback_profile_missing"}
    assert runtime["status"] == "fallback_applied"
    assert lane_profile(runtime, "shortterm")["outer_weights"] == baseline[
        "outer_weights"
    ]


@pytest.mark.parametrize(
    "variant,expected_supplied_count",
    [
        ("fallback_and_candidate_only", 2),
        ("missing_profile", 36),
        ("duplicate_profile", 38),
        ("unconfigured_substitution", 37),
    ],
)
def test_recent_weight_harness_rejects_any_non_exact_profile_set(
    monkeypatch,
    variant: str,
    expected_supplied_count: int,
) -> None:
    config = deepcopy(harness_module.load_premarket_parameter_config())
    expected = build_recent_shortterm_outer_weight_profiles(config)
    if variant == "fallback_and_candidate_only":
        supplied = [deepcopy(expected[0]), deepcopy(expected[1])]
    elif variant == "missing_profile":
        supplied = deepcopy(expected[:-1])
    elif variant == "duplicate_profile":
        supplied = [*deepcopy(expected), deepcopy(expected[-1])]
    else:
        supplied = deepcopy(expected)
        supplied[-1]["profile_id"] = "unconfigured-profile-substitution"

    monkeypatch.setattr(
        harness_module,
        "build_shortterm_search_profiles",
        lambda _config: deepcopy(supplied),
    )

    def evaluator_must_not_run(*_args, **_kwargs):
        raise AssertionError("profile-set mismatch must block before evaluation")

    monkeypatch.setattr(
        harness_module,
        "evaluate_shortterm_profile",
        evaluator_must_not_run,
    )
    observations = [
        {"session": f"2026-session-{index:03d}"}
        for index in range(1, 64)
    ]

    report = run_harness({"shortterm_observations": observations})

    assert report["status"] == "needs_evidence"
    assert report["live_apply_allowed"] is False
    assert report["shortterm"]["evaluated_candidate_count"] == 0
    assert report["shortterm"]["expected_profile_count"] == 37
    assert report["shortterm"]["supplied_profile_count"] == (
        expected_supplied_count
    )
    assert {
        row["code"] for row in report["promotion_blockers"]
    } >= {"recent_window_profile_set_mismatch"}


def test_harness_cli_bootstraps_repository_imports_without_pythonpath() -> None:
    environment = dict(os.environ)
    environment.pop("PYTHONPATH", None)
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "run_trading_parameter_harness.py"),
            "--help",
        ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "--shortterm-base" in result.stdout


def test_harness_rejects_duplicate_shortterm_observation_sources(tmp_path) -> None:
    base = tmp_path / "base.json"
    base.write_text("{}", encoding="utf-8")

    with pytest.raises(ValueError, match="either the harness input"):
        run_harness(
            {"shortterm_observations": [{"session": "2026-01-02"}]},
            shortterm_base_path=base,
        )


def test_recent_window_harness_limits_base_adapter_to_selection_window(
    tmp_path,
    monkeypatch,
) -> None:
    base = tmp_path / "base.json"
    base.write_text("{}", encoding="utf-8")
    captured: dict[str, object] = {}
    config = {
        "evaluation": {
            "walk_forward": {},
            "selection": {
                "mode": "latest_63_session_best",
                "window_sessions": 17,
            },
        },
        "shortterm": {
            "trade": {
                "research_contract": {"maximum_holding_sessions": 3},
            },
        },
    }

    def fake_adapter(path, **kwargs):
        captured["path"] = path
        captured.update(kwargs)
        return []

    monkeypatch.setattr(
        harness_module,
        "load_shortterm_public_base_payload",
        lambda path: {"replays": []},
    )
    monkeypatch.setattr(
        harness_module,
        "validate_shortterm_simulation_base_identity",
        lambda _payload: {"base_id": "a" * 64},
    )

    monkeypatch.setattr(harness_module, "load_premarket_parameter_config", lambda: config)
    monkeypatch.setattr(
        harness_module,
        "load_shortterm_public_base_observations",
        fake_adapter,
    )
    monkeypatch.setattr(harness_module, "build_shortterm_search_profiles", lambda _config: [])
    monkeypatch.setattr(harness_module, "build_longterm_search_profiles", lambda _config: [])
    monkeypatch.setattr(harness_module, "build_allocation_search_profiles", lambda _config: [])
    monkeypatch.setattr(
        harness_module,
        "_run_recent_window_weight_harness",
        lambda **_kwargs: {"status": "fixture"},
    )

    assert run_harness({}, shortterm_base_path=base) == {"status": "fixture"}
    assert captured == {
        "path": base,
        "maximum_holding_sessions": 3,
        "window_sessions": 17,
        "base_payload": {"replays": []},
    }


def test_recent_window_base_path_uses_canonical_public_lifecycle(monkeypatch) -> None:
    config = deepcopy(harness_module.load_premarket_parameter_config())
    profiles = build_recent_shortterm_outer_weight_profiles(config)
    base_payload = {"replays": [{"code": "000001", "rows": []}]}
    observations = [
        {"session": f"2026-session-{index:03d}"}
        for index in range(1, 64)
    ]
    calls: list[tuple[dict | None, dict, int, dict]] = []

    monkeypatch.setattr(
        harness_module,
        "load_shortterm_public_base_payload",
        lambda _path: base_payload,
    )
    monkeypatch.setattr(
        harness_module,
        "validate_shortterm_simulation_base_identity",
        lambda _payload: {"base_id": "a" * 64},
    )
    monkeypatch.setattr(
        harness_module,
        "load_shortterm_public_base_observations",
        lambda _path, **_kwargs: observations,
    )
    monkeypatch.setattr(
        harness_module,
        "build_shortterm_search_profiles",
        lambda _config: deepcopy(profiles),
    )

    def canonical_evaluator(base, profile, *, window_sessions, prepared_base):
        calls.append((base, profile, window_sessions, prepared_base))
        return {
            "profile_id": profile["profile_id"],
            "objective": 1.0,
            "cumulative_return_pct": 1.0,
            "max_drawdown_pct": -0.5,
            "trade_count": 1,
        }

    monkeypatch.setattr(
        harness_module,
        "evaluate_shortterm_public_base_profile",
        canonical_evaluator,
    )

    report = run_harness({}, shortterm_base_path="sealed-base.json")

    assert len(calls) == 37
    assert calls[0][0] is None
    assert calls[0][2] == 63
    assert calls[0][3]["window"] == "3m"
    assert report["selection_contract"]["evaluation_contract"] == (
        "public_recommendation_lifecycle_equal_weight_v1"
    )
    assert report["live_apply_allowed"] is False


def _complete_account_ledger() -> dict:
    return {
        "completeness": True,
        "blockers": [],
        "initial_cash": 1_000,
        "ending_equity": 1_010,
        "processed_session_count": 1,
        "equity_curve": [1_010],
    }


def _complete_optimizer_evidence(profile_id: str) -> dict:
    return {
        "search_space_bounded": True,
        "bounded_candidate_count": 1,
        "evaluated_candidate_count": 1,
        "best_observed_objective": 1.0,
        "selected_objective": 1.0,
        "maximum_allowed_regret": 0.0,
        "holdout_is_independent": True,
        "independent_holdout_passed": True,
        "independent_holdout_observation_count": 1,
        "holdout_selected_objective": 1.0,
        "holdout_baseline_objective": 0.0,
        "minimum_holdout_delta": 0.0,
        "selected_profile_fingerprint": profile_id,
        "holdout_profile_fingerprint": profile_id,
    }


def _stub_harness_search_and_promotion(monkeypatch, captured: list[dict]) -> None:
    config = deepcopy(harness_module.load_premarket_parameter_config())
    config["evaluation"]["selection"]["mode"] = "walk_forward_oos"
    monkeypatch.setattr(
        harness_module,
        "load_premarket_parameter_config",
        lambda: deepcopy(config),
    )
    monkeypatch.setattr(
        harness_module,
        "build_shortterm_search_profiles",
        lambda _config: [{"profile_id": "short-profile", "mutation_paths": []}],
    )
    monkeypatch.setattr(
        harness_module,
        "build_longterm_search_profiles",
        lambda _config: [{"profile_id": "long-profile", "mutation_paths": []}],
    )

    def fake_search(**kwargs):
        profile = kwargs["profiles"][0]
        fingerprint = harness_module.canonical_fingerprint(profile)
        evaluated = kwargs["evaluator"]([], profile)
        optimizer = kwargs.get("optimizer_coverage_evidence")
        captured.append(
            {
                "profile_id": profile["profile_id"],
                "account": evaluated["account_replay_evidence"],
                "optimizer": optimizer,
            }
        )
        evidence_complete = (
            evaluated["account_replay_evidence"].get("completeness") is True
            and isinstance(optimizer, dict)
            and optimizer.get("independent_holdout_passed") is True
            and optimizer.get("holdout_is_independent") is True
        )
        return {
            "status": "validated",
            "selected_profile_id": profile["profile_id"],
            "selected_profile_payload": profile,
            "selected_profile_fingerprint": fingerprint,
            "consensus_profile_id": profile["profile_id"],
            "consensus_profile_payload": profile,
            "consensus_profile_fingerprint": fingerprint,
            "baseline_profile_id": profile["profile_id"],
            "baseline_profile_fingerprint": fingerprint,
            "folds": [],
            "account_replay_evidence": {
                "status": "complete" if evidence_complete else "incomplete",
                "complete_result_count": 1 if evidence_complete else 0,
                "evaluated_result_count": 1,
                "blockers": [] if evidence_complete else ["ledger_incomplete"],
            },
            "near_maximum_profit_claim": {
                "eligible": evidence_complete,
                "blockers": [] if evidence_complete else ["evidence_incomplete"],
            },
        }

    monkeypatch.setattr(harness_module, "run_walk_forward_search", fake_search)
    monkeypatch.setattr(
        harness_module,
        "audit_profile_effects",
        lambda **_kwargs: {
            "status": "effective",
            "dead_parameter_paths": [],
            "non_material_parameter_paths": [],
            "untested_parameter_paths": [],
        },
    )

    def fake_lane(*, scope, walk_forward, **_kwargs):
        profile = walk_forward["consensus_profile_payload"]
        fingerprint = harness_module.canonical_fingerprint(profile)
        return {
            "scope": scope,
            "status": "auto_live_eligible",
            "shadow_eligible": True,
            "auto_live_allowed": True,
            "blockers": [],
            "auto_live_blockers": [],
            "profile_id": profile["profile_id"],
            "profile_payload": profile,
            "profile_fingerprint": fingerprint,
            "baseline_profile_id": profile["profile_id"],
            "baseline_profile_fingerprint": fingerprint,
            "metrics": {},
            "provenance": {},
        }

    monkeypatch.setattr(harness_module, "evaluate_lane_promotion", fake_lane)


def test_weekly_harness_rejects_self_declared_complete_ledgers_and_holdouts(
    monkeypatch,
) -> None:
    captured: list[dict] = []
    _stub_harness_search_and_promotion(monkeypatch, captured)
    short_optimizer = _complete_optimizer_evidence("short-profile")
    long_optimizer = _complete_optimizer_evidence("long-profile")

    report = run_harness(
        {
            "account_replay_evidence": {
                "shortterm": _complete_account_ledger(),
                "longterm": _complete_account_ledger(),
            },
            "optimizer_coverage_evidence": {
                "shortterm": short_optimizer,
                "longterm": long_optimizer,
            },
        }
    )

    assert [row["profile_id"] for row in captured] == [
        "short-profile",
        "long-profile",
        "weekly-validated-daily-selected-parameters-v3:allocation:default",
    ]
    assert all(row["account"]["completeness"] is False for row in captured)
    assert all(
        "externally_supplied_account_completion_not_trusted"
        in row["account"]["blockers"]
        for row in captured[:2]
    )
    assert "shared_candidate_account_replay_unavailable" in captured[2]["account"][
        "blockers"
    ]
    assert captured[0]["optimizer"] == {
        "bounded_candidate_count": 1,
        "selected_profile_fingerprint": "short-profile",
        "holdout_profile_fingerprint": "short-profile",
        "blockers": [],
    }
    assert captured[1]["optimizer"] == {
        "bounded_candidate_count": 1,
        "selected_profile_fingerprint": "long-profile",
        "holdout_profile_fingerprint": "long-profile",
        "blockers": [],
    }
    assert captured[2]["optimizer"] is None
    assert report["evidence_contract"]["shortterm"]["complete"] is False
    assert report["evidence_contract"]["longterm"]["complete"] is False
    assert report["automatic_promotion"]["lanes"]["shortterm"]["eligible"] is False
    assert report["automatic_promotion"]["lanes"]["longterm"]["eligible"] is False
    assert report["shared_allocation"]["promotion_ready"] is False
    assert any(
        row["code"]
        == "shared_allocation_account_or_holdout_evidence_incomplete"
        for row in report["shared_allocation"]["promotion_blockers"]
    )
    assert any(
        row["code"]
        == "shared_market_strength_weights_not_evaluated_from_raw_components"
        for row in report["shared_allocation"]["promotion_blockers"]
    )
    assert any(
        row["code"]
        == "shared_candidate_specific_account_objective_incomplete"
        for row in report["shared_allocation"]["promotion_blockers"]
    )
    assert any(
        row["code"] == "shared_rolling_5_20_cap_effect_not_materially_verified"
        for row in report["shared_allocation"]["promotion_blockers"]
    )


def test_weekly_harness_blocks_promotion_without_both_complete_evidence_lanes(
    monkeypatch,
) -> None:
    captured: list[dict] = []
    _stub_harness_search_and_promotion(monkeypatch, captured)

    report = run_harness(
        {
            "account_replay_evidence": {
                "shortterm": _complete_account_ledger(),
            },
            "optimizer_coverage_evidence": {
                "shortterm": _complete_optimizer_evidence("short-profile"),
            },
        }
    )

    assert report["status"] == "needs_evidence"
    assert report["promotion_allowed"] is False
    assert report["live_apply_allowed"] is False
    assert report["evidence_contract"]["shortterm"]["complete"] is False
    assert report["evidence_contract"]["longterm"]["complete"] is False
    long_codes = {
        row["code"]
        for row in report["automatic_promotion"]["lanes"]["longterm"]["blockers"]
    }
    assert "longterm_account_ledger_replay_incomplete" in long_codes
    assert "longterm_near_maximum_profit_evidence_incomplete" in long_codes


def test_internal_optimizer_can_reach_atomic_live_apply_without_external_success_claim(
    monkeypatch,
) -> None:
    config = deepcopy(harness_module.load_premarket_parameter_config())
    config["evaluation"]["selection"]["mode"] = "walk_forward_oos"
    for lane in ("shortterm", "longterm"):
        config["evaluation"]["walk_forward"][lane] = {
            "training_sessions": 1,
            "validation_sessions": 1,
            "test_sessions": 1,
            "minimum_folds": 1,
        }
    config["evaluation"]["shortterm"]["minimum_trade_count"] = 1
    config["evaluation"]["longterm"]["minimum_candidate_count"] = 1
    monkeypatch.setattr(
        harness_module,
        "load_premarket_parameter_config",
        lambda: deepcopy(config),
    )
    short_profile = build_default_shortterm_profile(config)
    long_profile = build_default_longterm_profile(config)
    baseline = build_default_allocation_profile(config)
    candidate = deepcopy(baseline)
    candidate["profile_id"] = "shared-profitable"
    candidate["mutation_paths"] = ["allocation.curve.buy_pace_anchors"]
    monkeypatch.setattr(
        harness_module,
        "build_shortterm_search_profiles",
        lambda _config: [deepcopy(short_profile)],
    )
    monkeypatch.setattr(
        harness_module,
        "build_longterm_search_profiles",
        lambda _config: [deepcopy(long_profile)],
    )
    monkeypatch.setattr(
        harness_module,
        "build_allocation_search_profiles",
        lambda _config: [deepcopy(baseline), deepcopy(candidate)],
    )
    complete_account = {
        "status": "complete",
        "completeness": True,
        "blockers": [],
        "initial_equity": 1_000,
        "ending_equity": 1_020,
        "net_return_pct": 2.0,
        "max_drawdown_pct": -1.0,
        "account_pnl_evaluable": True,
        "candidate_specific": True,
        "session_cap_overrides_applied": True,
        "session_cap_ratio_overrides_applied": True,
    }

    def lane_result(rows, profile, **_kwargs):
        return {
            "profile_id": profile["profile_id"],
            "objective": 1.0,
            "trade_count": max(1, len(rows)),
            "candidate_count": max(1, len(rows)),
            "minimum_horizon_evidence_count": max(1, len(rows)),
            "account_replay_evidence": deepcopy(complete_account),
        }

    monkeypatch.setattr(harness_module, "evaluate_shortterm_profile", lane_result)
    monkeypatch.setattr(harness_module, "evaluate_longterm_profile", lane_result)

    def shared_result(rows, profile, *, shortterm_profile, longterm_profile, **_kwargs):
        exact = harness_module._exact_shared_deployment_profiles(
            shortterm_base=shortterm_profile,
            longterm_base=longterm_profile,
            shared_profile=profile,
        )
        profitable = profile["profile_id"] == "shared-profitable"
        return {
            "profile_id": profile["profile_id"],
            "objective": 3.0 if profitable else 1.0,
            "trade_count": max(1, len(rows)),
            "minimum_horizon_evidence_count": max(1, len(rows)),
            "max_drawdown_pct": -1.0,
            "account_objective": {"status": "applied", "value": 3.0},
            "account_replay_evidence": deepcopy(complete_account),
            "market_strength_weight_evidence": {
                "status": "candidate_weights_evaluated",
                "complete": True,
                "evaluated_session_count": max(1, len(rows)),
            },
            "rolling_cap_evidence": {
                "status": "candidate_specific_account_replay",
                "session_caps": [],
                "block_counts": {},
            },
            "overlay_state_replay": {"status": "sequential_runtime_equivalent"},
            "exact_deployment_profile_fingerprint": exact["fingerprint"],
            "exact_lane_profile_fingerprints": exact["lane_fingerprints"],
            "shared_profile_fingerprint": exact["components"][
                "shared_profile_fingerprint"
            ],
            "shortterm": {"trade_count": 1},
            "longterm": {"minimum_horizon_evidence_count": 1},
        }

    monkeypatch.setattr(
        harness_module,
        "evaluate_shared_deployment_profile",
        shared_result,
    )
    audited_sessions: list[list[str]] = []

    def effective_audit(**kwargs):
        audited_sessions.append(
            [
                str(row.get("session") or row.get("date") or "")
                for row in kwargs["observations"]
            ]
        )
        return {
            "status": "effective",
            "dead_parameter_paths": [],
            "non_material_parameter_paths": [],
            "untested_parameter_paths": [],
        }

    monkeypatch.setattr(
        harness_module,
        "audit_profile_effects",
        effective_audit,
    )
    rolling_sessions: list[str] = []

    def effective_rolling(**kwargs):
        rolling_sessions.extend(
            str(row.get("session") or row.get("date") or "")
            for row in kwargs["observations"]
        )
        return {
            "status": "effective",
            "complete": True,
            "parameter_path": "allocation.curve.buy_pace_anchors",
        }

    monkeypatch.setattr(
        harness_module,
        "_shared_rolling_cap_effectiveness",
        effective_rolling,
    )
    monkeypatch.setattr(
        harness_module,
        "_apply_shortterm_replay_gate",
        lambda promotion, _limitations: promotion,
    )

    def eligible_lane(*, scope, walk_forward, **_kwargs):
        profile = deepcopy(walk_forward["consensus_profile_payload"])
        return {
            "scope": scope,
            "status": "auto_live_eligible",
            "shadow_eligible": True,
            "auto_live_allowed": True,
            "blockers": [],
            "auto_live_blockers": [],
            "profile_id": profile["profile_id"],
            "profile_payload": profile,
            "profile_fingerprint": harness_module.canonical_fingerprint(profile),
            "baseline_profile_id": profile["profile_id"],
            "baseline_profile_fingerprint": harness_module.canonical_fingerprint(profile),
            "metrics": {},
            "provenance": {},
        }

    monkeypatch.setattr(harness_module, "evaluate_lane_promotion", eligible_lane)
    observations = [{"session": f"2026-01-0{index}"} for index in range(1, 5)]

    report = run_harness(
        {
            "shortterm_observations": observations,
            "longterm_observations": observations,
            "optimizer_coverage_evidence": {
                "shortterm": {"bounded_candidate_count": 1},
                "longterm": {"bounded_candidate_count": 1},
                "shared_allocation": {"bounded_candidate_count": 2},
            },
        }
    )

    assert report["shared_allocation"]["optimizer_coverage_evidence"][
        "evidence_source"
    ] == "walk_forward_internal_bounded_search"
    assert report["shared_allocation"]["optimizer_coverage_evidence"][
        "holdout_objective_delta"
    ] == 2.0
    assert report["shared_allocation"]["promotion_ready"] is True
    assert report["automatic_promotion"]["live_apply_allowed"] is True
    assert report["live_apply_allowed"] is True
    assert len(audited_sessions) == 3
    assert all("2026-01-04" not in sessions for sessions in audited_sessions)
    assert "2026-01-04" not in rolling_sessions
