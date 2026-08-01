from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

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
