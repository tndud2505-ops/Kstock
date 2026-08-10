from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from domains.risk.premarket_parameter_policy import load_premarket_parameter_config
from domains.strategy_parameters.profile_search import build_default_shortterm_profile
from scripts import run_partitioned_internal_parameter_shadow as subject


def _profiles(count: int) -> list[dict]:
    baseline = build_default_shortterm_profile(load_premarket_parameter_config())
    result: list[dict] = []
    for index in range(count):
        profile = deepcopy(baseline)
        profile["profile_id"] = f"profile-{index:02d}"
        result.append(profile)
    return result


def test_partitioned_shadow_stage_batches_exact_profiles_without_adding_results(
    monkeypatch,
) -> None:
    profiles = _profiles(13)
    calls: list[list[str]] = []

    def fake_evaluate(_manifest, *, baseline_profile, candidate_profiles, **_kwargs):
        batch = [baseline_profile, *candidate_profiles]
        calls.append([profile["profile_id"] for profile in batch])
        return {
            "research_only": True,
            "orders_authorized": False,
            "instrumentation": {"partition_summaries_combined": False},
            "results": [
                {
                    "profile_id": profile["profile_id"],
                    "objective": float(profile["profile_id"].split("-")[-1]),
                    "cumulative_return_pct": 1.0,
                    "max_drawdown_pct": -1.0,
                    "trade_count": 1,
                    "total_sessions": 63,
                    "traded_sessions": 1,
                    "no_trade_sessions": 62,
                    "win_rate_pct": 100.0,
                    "average_trade_return_pct": 1.0,
                    "cost_bps": 40.0,
                    "portfolio_contract": "public_recommendation_lifecycle_equal_weight_v1",
                }
                for profile in batch
            ],
        }

    monkeypatch.setattr(
        subject,
        "evaluate_partitioned_shortterm_profile_batch",
        fake_evaluate,
    )
    winner, top, report = subject._evaluate_stage(
        name="test",
        manifest_path=Path("manifest.json"),
        expected_set_id="a" * 64,
        profiles=profiles,
        window_sessions=63,
    )

    assert report["candidate_count"] == 13
    assert report["batch_count"] == 2
    assert winner["profile_id"] == "profile-12"
    assert [profile["profile_id"] for profile in top] == [
        "profile-12",
        "profile-11",
        "profile-10",
        "profile-09",
        "profile-08",
    ]
    assert calls == [
        ["profile-00", "profile-01", "profile-02", "profile-03", "profile-04", "profile-05", "profile-06"],
        ["profile-00", "profile-07", "profile-08", "profile-09", "profile-10", "profile-11", "profile-12"],
    ]


def test_partitioned_shadow_report_never_authorizes_runtime_or_pattern_learning(
    monkeypatch,
) -> None:
    profiles = _profiles(4)
    monkeypatch.setattr(
        subject,
        "read_feature_tape_set_manifest",
        lambda *_args, **_kwargs: {
            "set_id": "a" * 64,
            "universe_count": 1_985,
            "partitions": [{}, {}, {}],
        },
    )
    monkeypatch.setattr(subject, "_outer_profiles", lambda *_args: profiles)
    monkeypatch.setattr(subject, "_rs_profiles", lambda *_args: profiles)
    monkeypatch.setattr(subject, "_quality_profiles", lambda *_args: profiles)
    monkeypatch.setattr(
        subject,
        "_legacy_final_cross_profiles",
        lambda **_kwargs: profiles,
    )

    def fake_stage(*, name, profiles, **_kwargs):
        winner = deepcopy(profiles[-1])
        return winner, [deepcopy(value) for value in profiles[:3]], {
            "stage": name,
            "candidate_count": len(profiles),
            "winner_profile_id": winner["profile_id"],
            "winner_result": {"cumulative_return_pct": -1.0},
        }

    monkeypatch.setattr(subject, "_evaluate_stage", fake_stage)
    report = subject.run_partitioned_internal_shadow(
        Path("manifest.json"),
        expected_set_id="a" * 64,
    )

    assert report["universe_count"] == 1_985
    assert report["live_apply_allowed"] is False
    assert report["promotion_allowed"] is False
    assert report["orders_authorized"] is False
    assert report["runtime_connected"] is False
    assert report["pattern_components_learned"] is False
    assert "pattern_component_raw_features_required" in report["promotion_blockers"]
    assert len(report["report_id"]) == 64
