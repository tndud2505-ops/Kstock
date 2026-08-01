from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
import scripts.run_trading_parameter_harness as harness_module
from domains.strategy_parameters.effectiveness_audit import (
    audit_profile_effects,
    build_consumer_trace,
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
    assert report["longterm"]["selected_profile_id"] is None
    assert report["safety"]["orders_sent"] is False
    assert report["parameter_consumer_trace"] == build_consumer_trace()
    automatic = report["automatic_promotion"]
    assert automatic["live_apply_allowed"] is False
    assert automatic["lanes"]["shortterm"]["eligible"] is False
    assert automatic["lanes"]["longterm"]["eligible"] is False
    assert len(automatic["config_fingerprint"]) == 64
    assert len(automatic["evidence_fingerprint"]) == 64
    assert automatic["lanes"]["shortterm"]["selected_profile"] is None
    blocker_codes = {
        str(row["code"])
        for row in report["promotion_blockers"]
    }
    assert "shortterm_no_observations" in blocker_codes
    assert "longterm_no_observations" in blocker_codes
    assert (
        report["evidence_input_coverage"]["shortterm"][
            "rs_raw_components"
        ]["complete_observations"]
        == 0
    )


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
    ]
    assert all(row["account"]["completeness"] is False for row in captured)
    assert all(
        "externally_supplied_account_completion_not_trusted"
        in row["account"]["blockers"]
        for row in captured
    )
    assert captured[0]["optimizer"]["independent_holdout_passed"] is False
    assert captured[1]["optimizer"]["independent_holdout_passed"] is False
    assert report["evidence_contract"]["shortterm"]["complete"] is False
    assert report["evidence_contract"]["longterm"]["complete"] is False
    assert report["automatic_promotion"]["lanes"]["shortterm"]["eligible"] is False
    assert report["automatic_promotion"]["lanes"]["longterm"]["eligible"] is False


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
