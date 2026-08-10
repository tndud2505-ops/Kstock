from __future__ import annotations

import json
from copy import deepcopy
from datetime import date, timedelta

import pytest

from domains.risk.premarket_parameter_policy import (
    load_premarket_parameter_config,
)
from domains.strategy_parameters.profile_search import (
    build_default_shortterm_profile,
)
from domains.strategy_parameters.promotion_policy import canonical_fingerprint
from scripts import run_shortterm_internal_walkforward_shadow as walkforward


def _sessions() -> list[str]:
    sessions: list[str] = []
    current = date(2026, 1, 5)
    while len(sessions) < 63:
        if current.weekday() < 5:
            sessions.append(current.strftime("%Y%m%d"))
        current += timedelta(days=1)
    return sessions


def _identity() -> dict:
    return {
        "base_id": "a" * 64,
        "canonical_payload_sha256": "b" * 64,
        "membership_fingerprint": "c" * 64,
        "universe_count": 946,
        "snapshot_scanned_at": (
            f"{_sessions()[-1][0:4]}-{_sessions()[-1][4:6]}-"
            f"{_sessions()[-1][6:8]}T16:00:00+09:00"
        ),
    }


def _prepared() -> dict:
    return {
        "window": "1y",
        "row_maps": {"000001": {session: object() for session in _sessions()}},
    }


def _candidate_profile() -> dict:
    profile = build_default_shortterm_profile(load_premarket_parameter_config())
    profile["profile_id"] = "candidate"
    profile["outer_weights"] = {"rs": 60.0, "pattern": 25.0, "quality": 15.0}
    profile["mutation_paths"] = ["shortterm.scoring.final.outer_weights"]
    return profile


def _metrics(
    *,
    cumulative_return_pct: float = 2.0,
    objective: float = 2.0,
    max_drawdown_pct: float = -2.0,
    trade_count: int = 8,
    traded_sessions: int = 4,
    total_sessions: int = 10,
) -> dict:
    return {
        "objective": objective,
        "cumulative_return_pct": cumulative_return_pct,
        "max_drawdown_pct": max_drawdown_pct,
        "trade_count": trade_count,
        "total_sessions": total_sessions,
        "traded_sessions": traded_sessions,
        "no_trade_sessions": total_sessions - traded_sessions,
        "win_rate_pct": 60.0,
        "average_trade_return_pct": 0.5,
        "cost_bps": 40,
        "portfolio_contract": "public_recommendation_lifecycle_equal_weight_v1",
    }


def _patch_base(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        walkforward,
        "validate_shortterm_simulation_base_identity",
        lambda _payload: _identity(),
    )
    monkeypatch.setattr(
        walkforward,
        "prepare_shortterm_simulation_base",
        lambda *_args, **_kwargs: _prepared(),
    )


def _development_lock(
    monkeypatch: pytest.MonkeyPatch,
    *,
    candidate_return: float = 2.0,
    baseline_return: float = 0.5,
    candidate_drawdown: float = -2.0,
    baseline_drawdown: float = -2.0,
    learn_pattern_components: bool = False,
) -> tuple[dict, list[list[str]]]:
    _patch_base(monkeypatch)
    calls: list[list[str]] = []
    candidate = _candidate_profile()

    def fake_search(**kwargs):
        calls.append(list(kwargs["session_dates"]))
        assert kwargs["learn_pattern_components"] is learn_pattern_components
        fingerprint = walkforward._profile_fingerprint(candidate)
        stages = [
            {"stage": "outer_weights", "candidate_count": 37},
            {"stage": "rs_gap_similarity", "candidate_count": 10},
            {"stage": "quality_components", "candidate_count": 231},
        ]
        if learn_pattern_components:
            stages.extend(
                [
                    {"stage": "pattern_components_coarse", "candidate_count": 16},
                    {"stage": "pattern_components_pairwise", "candidate_count": 57},
                ]
            )
        stages.append(
            {
                "stage": "exact_cross_replay",
                "candidate_count": 17 if learn_pattern_components else 28,
                "winner_profile_fingerprint": fingerprint,
            }
        )
        return deepcopy(candidate), stages

    def fake_evaluate(*, profile, sessions, **_kwargs):
        calls.append(list(sessions))
        if profile.get("profile_id") == "candidate":
            return _metrics(
                cumulative_return_pct=candidate_return,
                max_drawdown_pct=candidate_drawdown,
                total_sessions=len(sessions),
            )
        return _metrics(
            cumulative_return_pct=baseline_return,
            objective=0.5,
            max_drawdown_pct=baseline_drawdown,
            total_sessions=len(sessions),
        )

    monkeypatch.setattr(walkforward, "run_staged_exact_search", fake_search)
    monkeypatch.setattr(walkforward, "_evaluate_profile", fake_evaluate)
    return walkforward.prepare_development_lock(
        {},
        learn_pattern_components=learn_pattern_components,
    ), calls


def test_walk_forward_geometry_is_exact_and_seals_the_last_twelve() -> None:
    geometry = walkforward.build_walk_forward_geometry(_sessions())

    assert [len(row["training"]) for row in geometry["folds"]] == [21, 31, 41]
    assert [len(row["test"]) for row in geometry["folds"]] == [10, 10, 10]
    assert len(geometry["sealed_oos"]) == 12
    assert geometry["folds"][2]["test"][-1] < geometry["sealed_oos"][0]


def test_development_lock_never_evaluates_the_sealed_oos(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lock, calls = _development_lock(monkeypatch)
    sealed = set(lock["geometry"]["sealed_oos"])

    assert lock["sealed_oos_evaluated"] is False
    assert lock["selection_completed_before_oos"] is True
    assert lock["consensus_fold_count"] == 3
    assert lock["search_contract_version"] == walkforward.SEARCH_CONTRACT_VERSION
    assert all(len(fold["training_stages"]) == 4 for fold in lock["folds"])
    assert all(not (set(call) & sealed) for call in calls)
    assert [len(call) for call in calls] == [21, 10, 10, 31, 10, 10, 41, 10, 10]
    assert lock["development_lock_fingerprint"] == canonical_fingerprint(
        {
            key: deepcopy(value)
            for key, value in lock.items()
            if key != "development_lock_fingerprint"
        }
    )


def test_pattern_walk_forward_requires_explicit_opt_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lock, _calls = _development_lock(
        monkeypatch,
        learn_pattern_components=True,
    )

    assert lock["search_contract_version"] == (
        walkforward.PATTERN_SEARCH_CONTRACT_VERSION
    )
    assert all(len(fold["training_stages"]) == 6 for fold in lock["folds"])
    assert all(
        fold["training_stages"][3]["stage"] == "pattern_components_coarse"
        for fold in lock["folds"]
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("slope20_cap", 0.3),
        ("pattern_adjustments", {"EARLY_TURN": 99}),
    ],
)
def test_pattern_opt_in_cannot_change_ranges_or_adjustments(
    field: str,
    value: object,
) -> None:
    config = load_premarket_parameter_config()
    baseline = build_default_shortterm_profile(config)
    candidate = deepcopy(baseline)
    candidate["pattern_parameters"][field] = value

    with pytest.raises(ValueError, match="blocked pattern parameter"):
        walkforward._validate_candidate_scope(
            candidate,
            baseline=baseline,
            config=config,
            learn_pattern_components=True,
        )


def test_sealed_oos_runs_only_locked_candidate_and_baseline_once(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    lock, _calls = _development_lock(monkeypatch)
    calls: list[tuple[str, list[str]]] = []

    def fake_evaluate(*, profile, sessions, **_kwargs):
        calls.append((str(profile.get("profile_id")), list(sessions)))
        if profile.get("profile_id") == "candidate":
            return _metrics(total_sessions=len(sessions))
        return _metrics(
            cumulative_return_pct=0.5,
            objective=0.5,
            total_sessions=len(sessions),
        )

    monkeypatch.setattr(walkforward, "_evaluate_profile", fake_evaluate)
    report = walkforward.evaluate_sealed_oos(
        {},
        lock,
        receipt_store=tmp_path / "receipts",
    )

    assert [name for name, _dates in calls[-2:]] == [
        "candidate",
        str(lock["baseline_profile"]["profile_id"]),
    ]
    assert all(len(dates) == 10 for _name, dates in calls[:6])
    assert all(len(dates) == 12 for _name, dates in calls[-2:])
    assert report["research_gate_passed"] is True
    assert report["live_apply_allowed"] is False
    assert report["promotion_allowed"] is False


def test_sealed_oos_rejects_a_better_but_still_negative_candidate(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    lock, _calls = _development_lock(monkeypatch)

    def fake_evaluate(*, profile, sessions, **_kwargs):
        if profile.get("profile_id") == "candidate":
            return _metrics(
                cumulative_return_pct=(-0.5 if len(sessions) == 12 else 2.0),
                objective=1.0 if len(sessions) == 12 else 2.0,
                total_sessions=len(sessions),
            )
        return _metrics(
            cumulative_return_pct=(-1.0 if len(sessions) == 12 else 0.5),
            objective=0.5,
            total_sessions=len(sessions),
        )

    monkeypatch.setattr(walkforward, "_evaluate_profile", fake_evaluate)
    report = walkforward.evaluate_sealed_oos(
        {},
        lock,
        receipt_store=tmp_path / "receipts",
    )

    assert report["research_gate_passed"] is False
    assert "sealed_oos_net_return_not_positive" in report[
        "research_gate_blockers"
    ]


def test_sealed_oos_rejects_drawdown_worse_than_baseline(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    lock, _calls = _development_lock(monkeypatch)

    def fake_evaluate(*, profile, sessions, **_kwargs):
        if profile.get("profile_id") == "candidate":
            return _metrics(
                max_drawdown_pct=(-5.0 if len(sessions) == 12 else -2.0),
                total_sessions=len(sessions),
            )
        return _metrics(
            cumulative_return_pct=0.5,
            objective=0.5,
            max_drawdown_pct=-2.0,
            total_sessions=len(sessions),
        )

    monkeypatch.setattr(walkforward, "_evaluate_profile", fake_evaluate)
    report = walkforward.evaluate_sealed_oos(
        {},
        lock,
        receipt_store=tmp_path / "receipts",
    )

    assert report["research_gate_passed"] is False
    assert "sealed_oos_drawdown_worse_than_baseline" in report[
        "research_gate_blockers"
    ]


def test_sealed_oos_fails_closed_when_the_lock_is_tampered(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    lock, _calls = _development_lock(monkeypatch)
    lock["consensus_fold_count"] = 2

    with pytest.raises(ValueError, match="lock fingerprint mismatch"):
        walkforward.evaluate_sealed_oos(
            {},
            lock,
            receipt_store=tmp_path / "receipts",
        )


def test_failed_development_gate_never_opens_the_oos(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    lock, _calls = _development_lock(
        monkeypatch,
        candidate_return=-0.5,
        baseline_return=-1.0,
    )
    calls: list[list[str]] = []

    def fake_evaluate(*, profile, sessions, **_kwargs):
        calls.append(list(sessions))
        if profile.get("profile_id") == "candidate":
            return _metrics(
                cumulative_return_pct=-0.5,
                total_sessions=len(sessions),
            )
        return _metrics(
            cumulative_return_pct=-1.0,
            objective=0.5,
            total_sessions=len(sessions),
        )

    monkeypatch.setattr(walkforward, "_evaluate_profile", fake_evaluate)
    report = walkforward.evaluate_sealed_oos(
        {},
        lock,
        receipt_store=tmp_path / "receipts",
    )

    assert report["status"] == "research_rejected_oos_unopened"
    assert report["sealed_oos_opened"] is False
    assert report["selected_result"] is None
    assert all(len(sessions) == 10 for sessions in calls)
    assert not (tmp_path / "receipts").exists()


def test_operator_approval_opens_oos_without_granting_order_authority(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    lock, _calls = _development_lock(
        monkeypatch,
        candidate_return=-0.5,
        baseline_return=-1.0,
    )

    def fake_evaluate(*, profile, sessions, **_kwargs):
        if profile.get("profile_id") == "candidate":
            return _metrics(
                cumulative_return_pct=-0.5,
                total_sessions=len(sessions),
            )
        return _metrics(
            cumulative_return_pct=-1.0,
            objective=0.5,
            total_sessions=len(sessions),
        )

    monkeypatch.setattr(walkforward, "_evaluate_profile", fake_evaluate)
    report = walkforward.evaluate_sealed_oos(
        {},
        lock,
        receipt_store=tmp_path / "receipts",
        development_gate_override_id="user-approved-2026-08-10-test",
    )

    assert report["sealed_oos_opened"] is True
    assert report["live_apply_allowed"] is False
    assert report["promotion_allowed"] is False
    assert report["development_gate_override"] == {
        "approval_id": "user-approved-2026-08-10-test",
        "original_blockers": ["fewer_than_two_positive_fold_tests"],
        "orders_authorized": False,
    }


def test_sealed_oos_receipt_is_idempotent_and_rejects_a_different_lock(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    lock, _calls = _development_lock(monkeypatch)
    calls: list[list[str]] = []

    def fake_evaluate(*, profile, sessions, **_kwargs):
        calls.append(list(sessions))
        if profile.get("profile_id") == "candidate":
            return _metrics(total_sessions=len(sessions))
        return _metrics(
            cumulative_return_pct=0.5,
            objective=0.5,
            total_sessions=len(sessions),
        )

    monkeypatch.setattr(walkforward, "_evaluate_profile", fake_evaluate)
    receipt_store = tmp_path / "receipts"
    first = walkforward.evaluate_sealed_oos(
        {},
        lock,
        receipt_store=receipt_store,
    )
    oos_calls_after_first = sum(len(sessions) == 12 for sessions in calls)
    second = walkforward.evaluate_sealed_oos(
        {},
        lock,
        receipt_store=receipt_store,
    )

    assert second == first
    assert sum(len(sessions) == 12 for sessions in calls) == oos_calls_after_first

    different_lock = deepcopy(lock)
    different_lock["generated_at"] = "2026-08-10T00:00:01+00:00"
    different_lock["development_lock_fingerprint"] = canonical_fingerprint(
        {
            key: deepcopy(value)
            for key, value in different_lock.items()
            if key != "development_lock_fingerprint"
        }
    )
    with pytest.raises(ValueError, match="claimed by a different lock"):
        walkforward.evaluate_sealed_oos(
            {},
            different_lock,
            receipt_store=receipt_store,
        )


def test_rehashed_lock_cannot_replace_the_checked_in_baseline(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    lock, _calls = _development_lock(monkeypatch)
    lock["baseline_profile"] = deepcopy(lock["consensus_profile"])
    lock["baseline_profile_fingerprint"] = lock[
        "consensus_profile_fingerprint"
    ]
    lock["development_lock_fingerprint"] = canonical_fingerprint(
        {
            key: deepcopy(value)
            for key, value in lock.items()
            if key != "development_lock_fingerprint"
        }
    )

    with pytest.raises(ValueError, match="baseline fingerprint mismatch"):
        walkforward.evaluate_sealed_oos(
            {},
            lock,
            receipt_store=tmp_path / "receipts",
        )


def test_fold_drawdown_worse_than_baseline_keeps_oos_unopened(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    lock, _calls = _development_lock(
        monkeypatch,
        candidate_drawdown=-5.0,
        baseline_drawdown=-2.0,
    )
    calls: list[list[str]] = []

    def fake_evaluate(*, profile, sessions, **_kwargs):
        calls.append(list(sessions))
        if profile.get("profile_id") == "candidate":
            return _metrics(
                max_drawdown_pct=-5.0,
                total_sessions=len(sessions),
            )
        return _metrics(
            cumulative_return_pct=0.5,
            objective=0.5,
            max_drawdown_pct=-2.0,
            total_sessions=len(sessions),
        )

    monkeypatch.setattr(walkforward, "_evaluate_profile", fake_evaluate)
    report = walkforward.evaluate_sealed_oos(
        {},
        lock,
        receipt_store=tmp_path / "receipts",
    )

    assert report["sealed_oos_opened"] is False
    assert "fold_1_drawdown_worse_than_baseline" in report[
        "research_gate_blockers"
    ]
    assert all(len(sessions) == 10 for sessions in calls)


def test_consensus_profile_must_pass_every_fold_test(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    _patch_base(monkeypatch)
    candidate_a = _candidate_profile()
    candidate_b = _candidate_profile()
    candidate_b["profile_id"] = "candidate-b"
    candidate_b["outer_weights"] = {"rs": 55.0, "pattern": 30.0, "quality": 15.0}
    search_calls = 0

    def fake_search(**_kwargs):
        nonlocal search_calls
        profile = candidate_a if search_calls % 3 < 2 else candidate_b
        search_calls += 1
        fingerprint = walkforward._profile_fingerprint(profile)
        return deepcopy(profile), [
            {"stage": "outer_weights", "candidate_count": 37},
            {"stage": "rs_gap_similarity", "candidate_count": 10},
            {"stage": "quality_components", "candidate_count": 231},
            {
                "stage": "exact_cross_replay",
                "candidate_count": 28,
                "winner_profile_fingerprint": fingerprint,
            },
        ]

    third_test = set(walkforward.build_walk_forward_geometry(_sessions())["folds"][2]["test"])

    def fake_evaluate(*, profile, sessions, **_kwargs):
        is_third_test = set(sessions) == third_test
        if profile.get("profile_id") == "candidate" and is_third_test:
            return _metrics(
                cumulative_return_pct=-1.0,
                objective=-1.0,
                total_sessions=len(sessions),
            )
        if profile.get("profile_id") in {"candidate", "candidate-b"}:
            return _metrics(total_sessions=len(sessions))
        return _metrics(
            cumulative_return_pct=0.5,
            objective=0.5,
            total_sessions=len(sessions),
        )

    monkeypatch.setattr(walkforward, "run_staged_exact_search", fake_search)
    monkeypatch.setattr(walkforward, "_evaluate_profile", fake_evaluate)
    lock = walkforward.prepare_development_lock({})

    assert lock["consensus_profile"]["profile_id"] == "candidate"
    assert lock["folds"][2]["winner_profile"]["profile_id"] == "candidate-b"
    assert lock["folds"][2]["consensus_test"]["cumulative_return_pct"] == -1.0
    report = walkforward.evaluate_sealed_oos(
        {},
        lock,
        receipt_store=tmp_path / "receipts",
    )

    assert report["sealed_oos_opened"] is False
    assert "fold_3_net_return_did_not_beat_baseline" in report[
        "research_gate_blockers"
    ]


def test_rehashed_grid_outside_candidate_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    lock, _calls = _development_lock(monkeypatch)
    for profile in [
        lock["consensus_profile"],
        *(fold["winner_profile"] for fold in lock["folds"]),
    ]:
        profile["outer_weights"] = {"rs": 61.0, "pattern": 24.0, "quality": 15.0}
    fingerprint = walkforward._profile_fingerprint(lock["consensus_profile"])
    lock["consensus_profile_fingerprint"] = fingerprint
    for fold in lock["folds"]:
        fold["winner_profile_fingerprint"] = fingerprint
        fold["training_stages"][-1]["winner_profile_fingerprint"] = fingerprint
    lock["development_lock_fingerprint"] = canonical_fingerprint(
        {
            key: deepcopy(value)
            for key, value in lock.items()
            if key != "development_lock_fingerprint"
        }
    )

    with pytest.raises(ValueError, match="outside the exact grid"):
        walkforward.evaluate_sealed_oos(
            {},
            lock,
            receipt_store=tmp_path / "receipts",
        )


def test_rehashed_pattern_outside_bounded_grid_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    lock, _calls = _development_lock(
        monkeypatch,
        learn_pattern_components=True,
    )
    for profile in [
        lock["consensus_profile"],
        *(fold["winner_profile"] for fold in lock["folds"]),
    ]:
        profile["pattern_parameters"]["slope20_weight"] = 99.0
    fingerprint = walkforward._profile_fingerprint(lock["consensus_profile"])
    lock["consensus_profile_fingerprint"] = fingerprint
    for fold in lock["folds"]:
        fold["winner_profile_fingerprint"] = fingerprint
        fold["training_stages"][-1]["winner_profile_fingerprint"] = fingerprint
    lock["development_lock_fingerprint"] = canonical_fingerprint(
        {
            key: deepcopy(value)
            for key, value in lock.items()
            if key != "development_lock_fingerprint"
        }
    )

    with pytest.raises(ValueError, match="pattern weights are"):
        walkforward.evaluate_sealed_oos(
            {},
            lock,
            receipt_store=tmp_path / "receipts",
        )


def test_rehashed_search_stage_evidence_is_recomputed_before_oos(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    lock, _calls = _development_lock(monkeypatch)
    lock["folds"][0]["training_stages"][0]["top_results"] = [
        {"profile_id": "forged"}
    ]
    lock["development_lock_fingerprint"] = canonical_fingerprint(
        {
            key: deepcopy(value)
            for key, value in lock.items()
            if key != "development_lock_fingerprint"
        }
    )

    with pytest.raises(ValueError, match="exact search evidence mismatch"):
        walkforward.evaluate_sealed_oos(
            {},
            lock,
            receipt_store=tmp_path / "receipts",
        )


def test_completed_receipt_cannot_rehash_live_authority_true(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    lock, _calls = _development_lock(monkeypatch)

    def fake_evaluate(*, profile, sessions, **_kwargs):
        if profile.get("profile_id") == "candidate":
            return _metrics(total_sessions=len(sessions))
        return _metrics(
            cumulative_return_pct=0.5,
            objective=0.5,
            total_sessions=len(sessions),
        )

    monkeypatch.setattr(walkforward, "_evaluate_profile", fake_evaluate)
    receipt_store = tmp_path / "receipts"
    walkforward.evaluate_sealed_oos({}, lock, receipt_store=receipt_store)
    receipt_path = next(receipt_store.glob("*.json"))
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    receipt["report"]["live_apply_allowed"] = True
    receipt["report"]["promotion_allowed"] = True
    receipt["report"]["artifact_fingerprint"] = canonical_fingerprint(
        {
            key: deepcopy(value)
            for key, value in receipt["report"].items()
            if key != "artifact_fingerprint"
        }
    )
    receipt["receipt_fingerprint"] = walkforward._receipt_fingerprint(receipt)
    receipt_path.write_text(json.dumps(receipt), encoding="utf-8")

    with pytest.raises(ValueError, match="completed report"):
        walkforward.evaluate_sealed_oos({}, lock, receipt_store=receipt_store)


def test_pending_oos_receipt_requires_audited_recovery(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    lock, _calls = _development_lock(monkeypatch)
    identity = _identity()
    geometry = lock["geometry"]
    receipt_key = walkforward._oos_receipt_key(
        identity=identity,
        geometry=geometry,
    )
    receipt_store = tmp_path / "receipts"
    walkforward._claim_oos_receipt(
        receipt_store=receipt_store,
        receipt_key=receipt_key,
        lock_fingerprint=lock["development_lock_fingerprint"],
    )

    with pytest.raises(ValueError, match="requires audited recovery"):
        walkforward.evaluate_sealed_oos({}, lock, receipt_store=receipt_store)


def test_oos_receipt_identity_includes_the_learned_cost() -> None:
    identity = _identity()
    geometry = {
        "sealed_oos_fingerprint": "f" * 64,
    }

    assert walkforward._oos_receipt_key(
        identity=identity,
        geometry=geometry,
        cost_bps=40.0,
    ) != walkforward._oos_receipt_key(
        identity=identity,
        geometry=geometry,
        cost_bps=75.0,
    )
