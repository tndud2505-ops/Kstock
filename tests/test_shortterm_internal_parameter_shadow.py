from __future__ import annotations

import gzip
import json
from copy import deepcopy

import pytest

from domains.risk.premarket_parameter_policy import (
    load_premarket_parameter_config,
)
from domains.strategy_parameters.profile_search import (
    build_default_shortterm_profile,
)
from domains.strategy_parameters.promotion_policy import canonical_fingerprint
from scripts import run_shortterm_internal_parameter_shadow as shadow


def _fake_result(profile: dict) -> dict:
    outer = profile["outer_weights"]
    quality = profile["quality_parameters"]
    objective = (
        float(outer["rs"]) * 0.1
        + float(quality["atr_weight"]) * 0.001
    )
    return {
        "objective": objective,
        "cumulative_return_pct": objective + 1.0,
        "max_drawdown_pct": -1.0,
        "trade_count": 3,
        "total_sessions": 63,
        "traded_sessions": 3,
        "no_trade_sessions": 60,
        "win_rate_pct": 66.6667,
        "average_trade_return_pct": 1.0,
        "cost_bps": 40,
        "portfolio_contract": "public_recommendation_lifecycle_equal_weight_v1",
        "gross_portfolio": {"large": "must not be retained"},
        "net_portfolio": {"equity_curve": list(range(63))},
    }


def test_internal_shadow_candidate_geometry_is_bounded_and_exact() -> None:
    config = load_premarket_parameter_config()
    default = build_default_shortterm_profile(config)
    outer = shadow._outer_profiles(config)
    rs = shadow._rs_profiles(config, outer[0])
    quality = shadow._quality_profiles(config, rs[0])
    pattern_coarse = shadow._pattern_coarse_profiles(config, quality[0])
    pattern_pairwise = shadow._pattern_pairwise_profiles(config, pattern_coarse[0])
    final = shadow._final_cross_profiles(
        default_profile=default,
        outer_top=outer[:3],
        rs_top=rs[:3],
        quality_top=quality[:3],
        pattern_top=pattern_pairwise[:2],
    )

    assert len(outer) == 37
    assert len(rs) == 1
    assert len(quality) == 231
    assert len(pattern_coarse) <= 16
    assert 1 <= len(pattern_pairwise) <= 57
    assert len(final) <= 17
    assert all(
        sum(
            profile["quality_parameters"][field]
            for field in (
                "atr_weight",
                "gap20_weight",
                "gap60_weight",
                "volume_weight",
            )
        )
        == 100
        for profile in quality
    )


def test_outer_grid_inherits_the_learned_evaluation_cost() -> None:
    config = load_premarket_parameter_config()
    default = build_default_shortterm_profile(config)
    default["round_trip_cost_bps"] = 75.0

    outer = shadow._outer_profiles(config, default)

    assert len(outer) == 37
    assert {profile["round_trip_cost_bps"] for profile in outer} == {75.0}


def test_internal_shadow_report_cannot_be_promoted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        shadow,
        "validate_shortterm_simulation_base_identity",
        lambda _payload: {
            "base_id": "a" * 64,
            "universe_count": 946,
            "canonical_payload_sha256": "b" * 64,
        },
    )
    monkeypatch.setattr(
        shadow,
        "prepare_shortterm_simulation_base",
        lambda *_args, **_kwargs: {"prepared": True},
    )
    monkeypatch.setattr(
        shadow,
        "evaluate_shortterm_public_base_profile",
        lambda _base, profile, **_kwargs: _fake_result(profile),
    )

    report = shadow.run_internal_shadow(
        {},
        window_sessions=63,
        learn_pattern_components=True,
    )

    assert report["status"] == "shadow_selected"
    assert report["live_apply_allowed"] is False
    assert report["promotion_allowed"] is False
    assert report["search_contract"]["return_interpolation_used"] is False
    assert report["search_contract"]["anomaly_parameters_learned"] is False
    assert report["search_contract"]["rs_grid"] == (
        "daily_lead_lag_fixed_internals_outer_weight_only"
    )
    assert [stage["candidate_count"] for stage in report["stages"][:2]] == [
        37,
        231,
    ]
    assert report["stages"][2]["stage"] == "pattern_components_coarse"
    assert report["stages"][2]["candidate_count"] <= 16
    assert report["stages"][3]["stage"] == "pattern_components_pairwise"
    assert report["stages"][3]["candidate_count"] <= 57
    assert report["stages"][4]["candidate_count"] <= 17
    assert report["stages"][4]["stage"] == "exact_cross_replay"
    assert report["search_contract"]["pattern_component_weights_learned"] is True
    assert report["search_contract"]["pattern_component_axes"] == [
        "slope20",
        "slope60",
        "gap20",
        "gap60",
        "pullback",
        "rebound",
        "atr",
        "volume",
    ]
    assert report["search_contract"]["pattern_adjustments_learned"] is False
    assert report["search_contract"]["pattern_ranges_learned"] is False
    assert report["selected_net_positive"] is True
    assert "gross_portfolio" not in report["stages"][0]["winner_result"]
    assert report["artifact_fingerprint"] == canonical_fingerprint(
        {
            key: deepcopy(value)
            for key, value in report.items()
            if key != "artifact_fingerprint"
        }
    )


def test_internal_shadow_rejects_two_thousand_symbols(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        shadow,
        "validate_shortterm_simulation_base_identity",
        lambda _payload: {"base_id": "a" * 64, "universe_count": 2_000},
    )

    with pytest.raises(ValueError, match="not approved above 1,000 symbols"):
        shadow.run_internal_shadow({}, window_sessions=63)


def test_load_base_rejects_decompressed_gzip_over_cap(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "oversized.json.gz"
    source.write_bytes(gzip.compress(json.dumps({"padding": "x" * 512}).encode()))
    monkeypatch.setattr(shadow, "MAX_DECOMPRESSED_INPUT_BYTES", 128)

    with pytest.raises(ValueError, match="decompressed byte cap"):
        shadow._load_base(source)


def test_internal_shadow_marks_a_selected_net_loss(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        shadow,
        "validate_shortterm_simulation_base_identity",
        lambda _payload: {
            "base_id": "a" * 64,
            "universe_count": 946,
            "canonical_payload_sha256": "b" * 64,
        },
    )
    monkeypatch.setattr(
        shadow,
        "prepare_shortterm_simulation_base",
        lambda *_args, **_kwargs: {"prepared": True},
    )

    def negative_result(profile: dict) -> dict:
        result = _fake_result(profile)
        result["cumulative_return_pct"] = -0.5
        return result

    monkeypatch.setattr(
        shadow,
        "evaluate_shortterm_public_base_profile",
        lambda _base, profile, **_kwargs: negative_result(profile),
    )

    report = shadow.run_internal_shadow({}, window_sessions=63)

    assert report["selected_net_positive"] is False
    assert "selected_net_return_not_positive" in report["blockers"]
