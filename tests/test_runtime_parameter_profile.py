from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest
import scripts.run_trading_parameter_harness as harness_module

from domains.risk.premarket_parameter_policy import (
    load_premarket_parameter_config,
)
from domains.strategy_parameters.runtime_profile import (
    build_checked_in_runtime_profile,
    build_runtime_profile_from_harness,
    build_shared_promotion_metadata,
    config_fingerprint,
    lane_profile,
    load_runtime_profile,
    profile_fingerprint,
    validate_runtime_profile,
    write_runtime_profile_atomic,
)
from domains.strategy_parameters.profile_search import (
    build_longterm_search_profiles,
    build_recent_shortterm_outer_weight_profiles,
    build_longterm_coordinate_profiles,
)


KST = timezone(timedelta(hours=9))


def _promotion_report(*, short_eligible: bool, long_eligible: bool) -> dict:
    config = load_premarket_parameter_config()
    fallback = build_checked_in_runtime_profile(
        config=config,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )
    short_profile = lane_profile(fallback, "shortterm")
    long_profile = lane_profile(fallback, "longterm")
    short_profile["profile_id"] = "short-auto"
    short_profile["minimum_total_score"] = 54
    long_profile["profile_id"] = "long-auto"
    long_profile["watch_score"] = 56
    shared_metadata = build_shared_promotion_metadata(
        short_profile,
        long_profile,
    )
    return {
        "automatic_promotion": {
            "status": (
                "auto_live_ready"
                if short_eligible and long_eligible
                else "rejected"
            ),
            "live_apply_allowed": short_eligible and long_eligible,
            "config_fingerprint": config_fingerprint(config),
            "evidence_fingerprint": "a" * 64,
            **shared_metadata,
            "blockers": [],
            "lanes": {
                "shortterm": {
                    "eligible": short_eligible,
                    "selected_profile": short_profile,
                    "selected_profile_fingerprint": profile_fingerprint(
                        short_profile
                    ),
                    "blockers": [] if short_eligible else ["short_oos_failed"],
                },
                "longterm": {
                    "eligible": long_eligible,
                    "selected_profile": long_profile,
                    "selected_profile_fingerprint": profile_fingerprint(
                        long_profile
                    ),
                    "blockers": [] if long_eligible else ["long_oos_failed"],
                },
            },
        }
    }


def _refresh_report_shared_metadata(report: dict) -> None:
    promotion = report["automatic_promotion"]
    shortterm = promotion["lanes"]["shortterm"]["selected_profile"]
    longterm = promotion["lanes"]["longterm"]["selected_profile"]
    promotion.update(
        build_shared_promotion_metadata(shortterm, longterm)
    )


def _recent_harness_report(monkeypatch) -> dict:
    target_weights = {"rs": 40.0, "pattern": 45.0, "quality": 15.0}

    def evaluate(rows, profile, **_kwargs):
        selected = profile["outer_weights"] == target_weights
        return {
            "profile_id": profile["profile_id"],
            "objective": 10.0 if selected else 1.0,
            "cumulative_return_pct": 3.0 if selected else 1.0,
            "max_drawdown_pct": -2.0,
            "trade_count": len(rows),
        }

    monkeypatch.setattr(
        harness_module,
        "evaluate_shortterm_profile",
        evaluate,
    )
    report = harness_module.run_harness(
        {
            "shortterm_observations": [
                {"session": f"2026-session-{index:03d}"}
                for index in range(1, 64)
            ]
        }
    )
    assert report["status"] == "selected"
    return report


def test_checked_in_runtime_profile_is_complete_atomic_fallback() -> None:
    payload = build_checked_in_runtime_profile(
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
        fallback_reasons=["not_enough_folds"],
    )

    assert payload["status"] == "fallback_applied"
    assert payload["fallback_used"] is True
    assert payload["automatic_validation"]["live_apply_allowed"] is False
    assert payload["lanes"]["shortterm"]["profile"]["minimum_total_score"] == 55
    assert payload["lanes"]["longterm"]["profile"]["watch_score"] == 58
    assert payload["atomic_application"]["all_runtime_parameters_present"] is True
    assert payload["applied_lanes"] == []
    assert payload["fallback_lanes"] == ["shortterm", "longterm"]
    assert payload["atomic_application"]["partial_lane_profile_allowed"] is False
    assert "manual_live_approval_required" not in payload
    validate_runtime_profile(
        payload,
        expected_session_date="2026-07-31",
    )


def test_single_validated_lane_falls_back_both_lanes_atomically() -> None:
    payload = build_runtime_profile_from_harness(
        _promotion_report(short_eligible=True, long_eligible=False),
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert payload["status"] == "fallback_applied"
    assert payload["automatic_validation"]["live_apply_allowed"] is False
    assert payload["lanes"]["shortterm"]["source"] == "checked_in_default"
    assert payload["lanes"]["longterm"]["source"] == "checked_in_default"
    assert payload["lanes"]["shortterm"]["profile"]["minimum_total_score"] == 55
    assert payload["fallback_used"] is True
    assert "atomic_automatic_promotion_not_eligible" in payload[
        "fallback_reasons"
    ]


def test_profile_fingerprint_mismatch_falls_back_both_lanes() -> None:
    report = _promotion_report(short_eligible=True, long_eligible=True)
    report["automatic_promotion"]["lanes"]["shortterm"][
        "selected_profile_fingerprint"
    ] = "0" * 64

    payload = build_runtime_profile_from_harness(
        report,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert payload["status"] == "fallback_applied"
    assert payload["lanes"]["shortterm"]["source"] == "checked_in_default"
    assert payload["lanes"]["longterm"]["source"] == "checked_in_default"
    assert "shortterm_selected_profile_fingerprint_mismatch" in payload[
        "fallback_reasons"
    ]


def test_both_validated_lanes_apply_atomically() -> None:
    payload = build_runtime_profile_from_harness(
        _promotion_report(short_eligible=True, long_eligible=True),
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert payload["status"] == "auto_validated_applied"
    assert payload["automatic_validation"]["live_apply_allowed"] is True
    assert payload["fallback_used"] is False
    assert payload["applied_lanes"] == ["shortterm", "longterm"]
    assert payload["fallback_lanes"] == []
    assert payload["lanes"]["shortterm"]["source"] == (
        "auto_validated_walk_forward"
    )
    assert payload["lanes"]["longterm"]["source"] == (
        "auto_validated_walk_forward"
    )


def test_recent_63_session_selection_applies_with_truthful_runtime_source(
    monkeypatch,
) -> None:
    report = _recent_harness_report(monkeypatch)

    payload = build_runtime_profile_from_harness(
        report,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert payload["status"] == "recent_window_best_applied"
    assert payload["selection_contract"] == report["automatic_promotion"][
        "selection_contract"
    ]
    assert payload["lanes"]["shortterm"]["source"] == (
        "automatic_recent_63_session_best"
    )
    assert payload["lanes"]["longterm"]["source"] == (
        "automatic_recent_63_session_best"
    )
    validate_runtime_profile(
        payload,
        expected_session_date="2026-07-31",
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("expected_profile_count", 35),
        ("evaluated_profile_count", 35),
        ("expected_profile_set_fingerprint", "b" * 64),
        ("evaluated_profile_set_fingerprint", "b" * 64),
        ("evaluation_ledger_fingerprint", "b" * 64),
        ("exact_profile_set_required", False),
    ],
)
def test_recent_window_selection_with_inexact_profile_set_falls_back(
    monkeypatch,
    field: str,
    value: object,
) -> None:
    report = _recent_harness_report(monkeypatch)
    report["automatic_promotion"]["selection_contract"][field] = value

    payload = build_runtime_profile_from_harness(
        report,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert payload["status"] == "fallback_applied"
    expected_reason = (
        "recent_window_report_evidence_invalid"
        if field == "evaluation_ledger_fingerprint"
        else "recent_window_selection_contract_invalid"
    )
    assert expected_reason in payload["fallback_reasons"]


@pytest.mark.parametrize(
    "tamper",
    [
        "profile_count",
        "evaluated_count",
        "evaluated_fingerprint_ledger",
        "evaluated_result_ledger",
    ],
)
def test_recent_window_selection_with_tampered_report_evidence_falls_back(
    monkeypatch,
    tamper: str,
) -> None:
    report = _recent_harness_report(monkeypatch)
    if tamper == "profile_count":
        report["profile_counts"]["shortterm"] = 2
    elif tamper == "evaluated_count":
        report["shortterm"]["evaluated_candidate_count"] = 2
    elif tamper == "evaluated_fingerprint_ledger":
        report["shortterm"]["evaluated_profile_fingerprints"] = report[
            "shortterm"
        ]["evaluated_profile_fingerprints"][:-1]
    else:
        report["shortterm"]["evaluated_results"][0]["objective"] = -999.0

    payload = build_runtime_profile_from_harness(
        report,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert payload["status"] == "fallback_applied"
    assert payload["fallback_reasons"] == [
        "recent_window_report_evidence_invalid"
    ]


def test_recent_window_selection_outside_exact_profile_set_falls_back(
    monkeypatch,
) -> None:
    report = _recent_harness_report(monkeypatch)
    selected = deepcopy(report["shortterm"]["selected_profile_payload"])
    selected["profile_id"] = "not-in-the-configured-37-profile-set"
    selected_fingerprint = profile_fingerprint(selected)
    report["shortterm"]["selected_profile_payload"] = deepcopy(selected)
    report["shortterm"]["selected_profile_fingerprint"] = selected_fingerprint
    report["automatic_promotion"]["lanes"]["shortterm"][
        "selected_profile"
    ] = deepcopy(selected)
    report["automatic_promotion"]["lanes"]["shortterm"][
        "selected_profile_fingerprint"
    ] = selected_fingerprint
    artifact = report["promotion_artifact"]
    artifact["lanes"]["shortterm"]["profile_payload"] = deepcopy(selected)
    artifact["lanes"]["shortterm"][
        "profile_fingerprint"
    ] = selected_fingerprint
    artifact.pop("artifact_fingerprint")
    artifact["artifact_fingerprint"] = profile_fingerprint(artifact)

    payload = build_runtime_profile_from_harness(
        report,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert payload["status"] == "fallback_applied"
    assert payload["fallback_reasons"] == [
        "recent_window_report_evidence_invalid"
    ]


def test_recent_window_selection_cannot_substitute_another_configured_member(
    monkeypatch,
) -> None:
    report = _recent_harness_report(monkeypatch)
    config = load_premarket_parameter_config()
    original_fingerprint = report["shortterm"][
        "selected_profile_fingerprint"
    ]
    substitute = next(
        profile
        for profile in build_recent_shortterm_outer_weight_profiles(config)
        if profile_fingerprint(profile) != original_fingerprint
    )
    substitute_fingerprint = profile_fingerprint(substitute)
    report["selected_weights"] = deepcopy(substitute["outer_weights"])
    report["shortterm"]["selected_profile_id"] = substitute["profile_id"]
    report["shortterm"]["selected_profile_payload"] = deepcopy(substitute)
    report["shortterm"][
        "selected_profile_fingerprint"
    ] = substitute_fingerprint
    report["automatic_promotion"]["lanes"]["shortterm"][
        "selected_profile"
    ] = deepcopy(substitute)
    report["automatic_promotion"]["lanes"]["shortterm"][
        "selected_profile_fingerprint"
    ] = substitute_fingerprint
    artifact = report["promotion_artifact"]
    artifact["lanes"]["shortterm"]["profile_payload"] = deepcopy(substitute)
    artifact["lanes"]["shortterm"][
        "profile_fingerprint"
    ] = substitute_fingerprint
    artifact.pop("artifact_fingerprint")
    artifact["artifact_fingerprint"] = profile_fingerprint(artifact)

    payload = build_runtime_profile_from_harness(
        report,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert report["shortterm"]["evaluated_results"][0][
        "profile_fingerprint"
    ] != substitute_fingerprint
    assert payload["status"] == "fallback_applied"
    assert payload["fallback_reasons"] == [
        "recent_window_report_evidence_invalid"
    ]


def test_recent_window_selection_cannot_replace_retained_longterm_default(
    monkeypatch,
) -> None:
    report = _recent_harness_report(monkeypatch)
    config = load_premarket_parameter_config()
    expected_longterm = report["longterm"]["selected_profile_payload"]
    substitute = next(
        profile
        for profile in build_longterm_search_profiles(config)
        if profile_fingerprint(profile)
        != profile_fingerprint(expected_longterm)
    )
    substitute_fingerprint = profile_fingerprint(substitute)
    report["longterm"]["selected_profile_id"] = substitute["profile_id"]
    report["longterm"]["selected_profile_payload"] = deepcopy(substitute)
    report["automatic_promotion"]["lanes"]["longterm"][
        "selected_profile"
    ] = deepcopy(substitute)
    report["automatic_promotion"]["lanes"]["longterm"][
        "selected_profile_fingerprint"
    ] = substitute_fingerprint
    artifact = report["promotion_artifact"]
    artifact["lanes"]["longterm"]["profile_payload"] = deepcopy(substitute)
    artifact["lanes"]["longterm"][
        "profile_fingerprint"
    ] = substitute_fingerprint
    artifact.pop("artifact_fingerprint")
    artifact["artifact_fingerprint"] = profile_fingerprint(artifact)

    payload = build_runtime_profile_from_harness(
        report,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert payload["status"] == "fallback_applied"
    assert payload["fallback_reasons"] == [
        "recent_window_report_evidence_invalid"
    ]


def test_persisted_recent_profile_rejects_nondefault_longterm_lane(
    monkeypatch,
) -> None:
    report = _recent_harness_report(monkeypatch)
    runtime = build_runtime_profile_from_harness(
        report,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )
    config = load_premarket_parameter_config()
    current_longterm = runtime["lanes"]["longterm"]["profile"]
    substitute = next(
        profile
        for profile in build_longterm_search_profiles(config)
        if profile_fingerprint(profile)
        != profile_fingerprint(current_longterm)
    )
    runtime["lanes"]["longterm"]["profile"] = deepcopy(substitute)
    runtime["lanes"]["longterm"]["profile_fingerprint"] = (
        profile_fingerprint(substitute)
    )
    shared = build_shared_promotion_metadata(
        runtime["lanes"]["shortterm"]["profile"],
        substitute,
    )
    runtime.update(shared)
    for key in (
        "shared_anomaly_profile_required",
        "shared_anomaly_profile_fingerprint",
        "shared_allocation_profile_required",
        "shared_allocation_profile_fingerprint",
        "shared_daily_overlay_profile_required",
        "shared_daily_overlay_profile_fingerprint",
        "shared_deployment_profile_required",
        "shared_deployment_profile_fingerprint",
    ):
        runtime["atomic_application"][key] = shared[key]

    with pytest.raises(ValueError, match="exact checked-in default"):
        validate_runtime_profile(
            runtime,
            expected_session_date="2026-07-31",
        )


def test_recent_window_selection_without_fallback_improvement_gate_falls_back(
    monkeypatch,
) -> None:
    report = _recent_harness_report(monkeypatch)
    report["automatic_promotion"]["selection_contract"] = {
        "mode": "latest_63_session_best",
        "window_sessions": 63,
        "post_selection_validation": False,
    }

    payload = build_runtime_profile_from_harness(
        report,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert payload["status"] == "fallback_applied"
    assert "recent_window_selection_contract_invalid" in payload[
        "fallback_reasons"
    ]


def test_recent_window_selection_with_wrong_fallback_fingerprint_falls_back(
    monkeypatch,
) -> None:
    report = _recent_harness_report(monkeypatch)
    report["automatic_promotion"]["selection_contract"][
        "promotion_baseline_profile_fingerprint"
    ] = "f" * 64

    payload = build_runtime_profile_from_harness(
        report,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert payload["status"] == "fallback_applied"
    assert "recent_window_selection_contract_invalid" in payload[
        "fallback_reasons"
    ]


def test_missing_top_level_shared_required_metadata_falls_back() -> None:
    report = _promotion_report(short_eligible=True, long_eligible=True)
    report["automatic_promotion"].pop(
        "shared_deployment_profile_required"
    )

    payload = build_runtime_profile_from_harness(
        report,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert payload["status"] == "fallback_applied"
    assert "atomic_shared_profile_metadata_missing_or_mismatch" in payload[
        "fallback_reasons"
    ]


def test_persisted_runtime_missing_shared_required_metadata_is_rejected() -> None:
    payload = build_checked_in_runtime_profile(
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )
    payload.pop("shared_allocation_profile_required")

    with pytest.raises(ValueError, match="shared allocation"):
        validate_runtime_profile(
            payload,
            expected_session_date="2026-07-31",
        )


def test_mismatched_promoted_anomaly_profiles_fall_back_both_lanes() -> None:
    report = _promotion_report(short_eligible=True, long_eligible=True)
    promoted_long = report["automatic_promotion"]["lanes"]["longterm"]
    promoted_long["selected_profile"]["max_penalty"] = 9
    promoted_long["selected_profile_fingerprint"] = profile_fingerprint(
        promoted_long["selected_profile"]
    )

    payload = build_runtime_profile_from_harness(
        report,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert payload["status"] == "fallback_applied"
    assert payload["fallback_used"] is True
    assert payload["lanes"]["shortterm"]["source"] == "checked_in_default"
    assert payload["lanes"]["longterm"]["source"] == "checked_in_default"
    assert "atomic_shared_anomaly_profile_mismatch" in payload[
        "fallback_reasons"
    ]


def test_incomplete_promoted_anomaly_profiles_fall_back_both_lanes() -> None:
    report = _promotion_report(short_eligible=True, long_eligible=True)
    for lane in ("shortterm", "longterm"):
        promoted = report["automatic_promotion"]["lanes"][lane]
        promoted["selected_profile"]["anomaly_parameters"] = {}
        promoted["selected_profile_fingerprint"] = profile_fingerprint(
            promoted["selected_profile"]
        )

    payload = build_runtime_profile_from_harness(
        report,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert payload["status"] == "fallback_applied"
    assert payload["fallback_used"] is True
    assert "atomic_shared_anomaly_profile_mismatch" in payload[
        "fallback_reasons"
    ]
    validate_runtime_profile(
        payload,
        expected_session_date="2026-07-31",
    )


def test_promoted_anomaly_numeric_overflow_falls_back_both_lanes() -> None:
    report = _promotion_report(short_eligible=True, long_eligible=True)
    for lane in ("shortterm", "longterm"):
        promoted = report["automatic_promotion"]["lanes"][lane]
        promoted["selected_profile"]["anomaly_parameters"][
            "short_ratio_risk_start_pct"
        ] = 10**400
        promoted["selected_profile_fingerprint"] = profile_fingerprint(
            promoted["selected_profile"]
        )

    payload = build_runtime_profile_from_harness(
        report,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert payload["status"] == "fallback_applied"
    assert payload["fallback_used"] is True
    validate_runtime_profile(
        payload,
        expected_session_date="2026-07-31",
    )


def test_complete_legacy_anomaly_window_aliases_remain_compatible() -> None:
    report = _promotion_report(short_eligible=True, long_eligible=True)
    for lane in ("shortterm", "longterm"):
        promoted = report["automatic_promotion"]["lanes"][lane]
        promoted["selected_profile"]["anomaly_parameters"][
            "short_window_weights"
        ] = {
            "short_today": 50,
            "short_5d": 30,
            "short_20d": 20,
        }
        promoted["selected_profile_fingerprint"] = profile_fingerprint(
            promoted["selected_profile"]
        )
    _refresh_report_shared_metadata(report)

    payload = build_runtime_profile_from_harness(
        report,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert payload["status"] == "auto_validated_applied"
    validate_runtime_profile(
        payload,
        expected_session_date="2026-07-31",
    )


def test_persisted_anomaly_numeric_overflow_loads_checked_in_fallback(
    tmp_path,
) -> None:
    path = tmp_path / "active.json"
    payload = build_runtime_profile_from_harness(
        _promotion_report(short_eligible=True, long_eligible=True),
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )
    for lane in ("shortterm", "longterm"):
        payload["lanes"][lane]["profile"]["anomaly_parameters"][
            "short_ratio_risk_start_pct"
        ] = 10**400
        payload["lanes"][lane]["profile_fingerprint"] = profile_fingerprint(
            payload["lanes"][lane]["profile"]
        )
    payload["profile_fingerprint"] = profile_fingerprint(
        {
            "session_date": payload["session_date"],
            "config_fingerprint": payload["config_fingerprint"],
            "evidence_fingerprint": payload["evidence_fingerprint"],
            "lanes": {
                lane: payload["lanes"][lane]["profile_fingerprint"]
                for lane in ("shortterm", "longterm")
            },
        }
    )
    path.write_text(json.dumps(payload), encoding="utf-8")

    loaded = load_runtime_profile(
        path=path,
        expected_session_date="2026-07-31",
    )

    assert loaded["status"] == "fallback_applied"
    assert loaded["fallback_used"] is True
    assert "active_runtime_profile_unavailable:ValueError" in loaded[
        "fallback_reasons"
    ]


def test_invalid_evidence_fingerprint_falls_back_both_lanes() -> None:
    report = _promotion_report(short_eligible=True, long_eligible=True)
    report["automatic_promotion"]["evidence_fingerprint"] = "invalid"

    payload = build_runtime_profile_from_harness(
        report,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert payload["status"] == "fallback_applied"
    assert payload["lanes"]["shortterm"]["source"] == "checked_in_default"
    assert payload["lanes"]["longterm"]["source"] == "checked_in_default"
    assert payload["fallback_reasons"] == ["evidence_fingerprint_invalid"]


def test_config_fingerprint_mismatch_falls_back_all_lanes() -> None:
    report = _promotion_report(short_eligible=True, long_eligible=True)
    report["automatic_promotion"]["config_fingerprint"] = "f" * 64

    payload = build_runtime_profile_from_harness(
        report,
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )

    assert payload["status"] == "fallback_applied"
    assert payload["automatic_validation"]["live_apply_allowed"] is False
    assert payload["fallback_reasons"] == [
        "parameter_config_fingerprint_mismatch"
    ]


def test_atomic_round_trip_and_stale_session_fallback(tmp_path) -> None:
    path = tmp_path / "active.json"
    payload = build_runtime_profile_from_harness(
        _promotion_report(short_eligible=True, long_eligible=True),
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )
    write_runtime_profile_atomic(payload, path=path)

    loaded = load_runtime_profile(
        path=path,
        expected_session_date="2026-07-31",
    )
    assert loaded["profile_fingerprint"] == payload["profile_fingerprint"]
    assert not path.with_suffix(".json.tmp").exists()

    stale = load_runtime_profile(
        path=path,
        expected_session_date="2026-08-03",
    )
    assert stale["status"] == "fallback_applied"
    assert stale["automatic_validation"]["live_apply_allowed"] is False
    assert stale["session_date"] == "2026-08-03"


def test_tampered_profile_is_rejected() -> None:
    payload = build_runtime_profile_from_harness(
        _promotion_report(short_eligible=True, long_eligible=True),
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )
    tampered = deepcopy(payload)
    tampered["lanes"]["shortterm"]["profile"]["minimum_total_score"] = 40

    try:
        validate_runtime_profile(
            tampered,
            expected_session_date="2026-07-31",
        )
    except ValueError as exc:
        assert "shortterm profile fingerprint" in str(exc)
    else:
        raise AssertionError("tampered runtime profile must be rejected")


def test_recomputed_fingerprints_do_not_allow_out_of_domain_values() -> None:
    payload = build_runtime_profile_from_harness(
        _promotion_report(short_eligible=True, long_eligible=True),
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )
    tampered = deepcopy(payload)
    tampered["lanes"]["longterm"]["profile"]["maximum_positions"] = 999
    for lane in ("shortterm", "longterm"):
        tampered["lanes"][lane]["profile_fingerprint"] = profile_fingerprint(
            tampered["lanes"][lane]["profile"]
        )
    tampered["profile_fingerprint"] = profile_fingerprint(
        {
            "session_date": tampered["session_date"],
            "config_fingerprint": tampered["config_fingerprint"],
            "evidence_fingerprint": tampered["evidence_fingerprint"],
            "lanes": {
                lane: tampered["lanes"][lane]["profile_fingerprint"]
                for lane in ("shortterm", "longterm")
            },
        }
    )

    with pytest.raises(ValueError, match="outside the configured search domain"):
        validate_runtime_profile(
            tampered,
            expected_session_date="2026-07-31",
        )


def test_recomputed_fingerprints_do_not_allow_invalid_cross_field_limits() -> None:
    payload = build_runtime_profile_from_harness(
        _promotion_report(short_eligible=True, long_eligible=True),
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )
    tampered = deepcopy(payload)
    short = tampered["lanes"]["shortterm"]["profile"]
    short["maximum_positions"] = 4
    short["maximum_new_buys_per_day"] = 3
    short["maximum_new_buys_per_cycle"] = 4
    for lane in ("shortterm", "longterm"):
        tampered["lanes"][lane]["profile_fingerprint"] = profile_fingerprint(
            tampered["lanes"][lane]["profile"]
        )
    tampered["profile_fingerprint"] = profile_fingerprint(
        {
            "session_date": tampered["session_date"],
            "config_fingerprint": tampered["config_fingerprint"],
            "evidence_fingerprint": tampered["evidence_fingerprint"],
            "lanes": {
                lane: tampered["lanes"][lane]["profile_fingerprint"]
                for lane in ("shortterm", "longterm")
            },
        }
    )

    with pytest.raises(ValueError, match="cross-field constraints"):
        validate_runtime_profile(
            tampered,
            expected_session_date="2026-07-31",
        )


def test_recomputed_fingerprints_do_not_allow_unnormalized_longterm_fallback_weights() -> None:
    payload = build_runtime_profile_from_harness(
        _promotion_report(short_eligible=True, long_eligible=True),
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )
    coordinate_profiles = build_longterm_coordinate_profiles()
    rs_variant = next(
        profile
        for profile in coordinate_profiles
        if profile.get("mutation_paths")
        == ["longterm.scoring.industry.fallback_rs_weight"]
    )
    breadth_variant = next(
        profile
        for profile in coordinate_profiles
        if profile.get("mutation_paths")
        == ["longterm.scoring.industry.fallback_breadth_weight"]
    )
    tampered = deepcopy(payload)
    industry = tampered["lanes"]["longterm"]["profile"][
        "longterm_scoring_parameters"
    ]["industry"]
    industry["fallback_rs_weight"] = rs_variant[
        "longterm_scoring_parameters"
    ]["industry"]["fallback_rs_weight"]
    industry["fallback_breadth_weight"] = breadth_variant[
        "longterm_scoring_parameters"
    ]["industry"]["fallback_breadth_weight"]
    for lane in ("shortterm", "longterm"):
        tampered["lanes"][lane]["profile_fingerprint"] = profile_fingerprint(
            tampered["lanes"][lane]["profile"]
        )
    tampered["profile_fingerprint"] = profile_fingerprint(
        {
            "session_date": tampered["session_date"],
            "config_fingerprint": tampered["config_fingerprint"],
            "evidence_fingerprint": tampered["evidence_fingerprint"],
            "lanes": {
                lane: tampered["lanes"][lane]["profile_fingerprint"]
                for lane in ("shortterm", "longterm")
            },
        }
    )

    with pytest.raises(ValueError, match="cross-field constraints"):
        validate_runtime_profile(
            tampered,
            expected_session_date="2026-07-31",
        )


def test_recomputed_fingerprints_do_not_allow_cross_lane_anomaly_mismatch() -> None:
    payload = build_runtime_profile_from_harness(
        _promotion_report(short_eligible=True, long_eligible=True),
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )
    tampered = deepcopy(payload)
    tampered["lanes"]["longterm"]["profile"]["max_penalty"] = 9
    for lane in ("shortterm", "longterm"):
        tampered["lanes"][lane]["profile_fingerprint"] = profile_fingerprint(
            tampered["lanes"][lane]["profile"]
        )
    tampered["profile_fingerprint"] = profile_fingerprint(
        {
            "session_date": tampered["session_date"],
            "config_fingerprint": tampered["config_fingerprint"],
            "evidence_fingerprint": tampered["evidence_fingerprint"],
            "lanes": {
                lane: tampered["lanes"][lane]["profile_fingerprint"]
                for lane in ("shortterm", "longterm")
            },
        }
    )

    with pytest.raises(ValueError, match="shared anomaly profile"):
        validate_runtime_profile(
            tampered,
            expected_session_date="2026-07-31",
        )


@pytest.mark.parametrize(
    "case",
    (
        "top_level_lanes",
        "automatic_validation_lanes",
        "atomic_application_lanes",
        "partial_lane_source",
    ),
)
def test_lane_application_metadata_tamper_is_rejected(case: str) -> None:
    payload = build_runtime_profile_from_harness(
        _promotion_report(short_eligible=True, long_eligible=True),
        session_date="2026-07-31",
        generated_at="2026-07-31T08:20:00+09:00",
    )
    tampered = deepcopy(payload)
    if case == "top_level_lanes":
        tampered["applied_lanes"] = ["shortterm"]
    elif case == "automatic_validation_lanes":
        tampered["automatic_validation"]["fallback_lanes"] = [
            "longterm"
        ]
    elif case == "atomic_application_lanes":
        tampered["atomic_application"][
            "partial_lane_profile_allowed"
        ] = True
    else:
        tampered["lanes"]["longterm"]["source"] = (
            "checked_in_default"
        )

    with pytest.raises(ValueError, match="all-lane|metadata"):
        validate_runtime_profile(
            tampered,
            expected_session_date="2026-07-31",
        )


def test_invalid_json_loads_checked_in_fallback(tmp_path) -> None:
    path = tmp_path / "active.json"
    path.write_text("{not-json", encoding="utf-8")

    payload = load_runtime_profile(
        path=path,
        expected_session_date=datetime.now(KST).date(),
    )

    assert payload["status"] == "fallback_applied"
    assert payload["lanes"]["shortterm"]["source"] == "checked_in_default"
