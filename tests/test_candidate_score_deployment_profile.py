from __future__ import annotations

from datetime import datetime, timedelta
from functools import partial
import importlib.util
import json
from pathlib import Path

import pytest
from tests.chart_factor_fixtures import factor_fields

from domains.risk.premarket_parameter_policy import build_premarket_parameter_policy
from domains.strategy_parameters.deployment_profile import (
    build_deployment_runtime_profile,
    load_current_runtime_profile,
    seal_deployment_score_profile,
    validate_deployment_score_profile,
)


SOURCE_COMMIT = "a" * 40
GENERATED_AT = datetime.fromisoformat("2026-09-08T08:00:00+09:00")


def test_first_v2_deployment_rebuilds_old_scan_from_completed_bars(tmp_path, monkeypatch):
    import pandas as pd
    import scripts.generate_candidate_score_deployment_profile as generator
    from shared.analysis.chart_factors import compute_chart_factor_batch, has_chart_factors
    bars = [{"date": day.strftime("%Y%m%d"), "open": 100 + i, "high": 103 + i,
             "low": 98 + i, "close": 101 + i, "volume": 1000}
            for i, day in enumerate(pd.bdate_range(end="2026-09-07", periods=120))]
    monkeypatch.setattr(generator, "compute_chart_factor_batch", lambda sources, **kwargs:
                        compute_chart_factor_batch(sources, cache_root=tmp_path, **kwargs))
    old = json.dumps({"scanned_at": "2026-09-07T16:30:00+09:00", "items": [{
        "code": "000001", "score_model_version": "candidate-four-factor-v1", "chart_type_score": 90,
        "trend_structure_score": 99, "rs_scoring_version": "industry-lead-lag-daily-role-max-v1"}]}).encode()
    rebuilt = json.loads(generator.rebuild_decision_snapshot(old, {"000001": bars}, now=GENERATED_AT))
    row = rebuilt["items"][0]
    assert has_chart_factors(row, as_of="20260907")
    assert row["chart_type_score"] == 50 and row["trend_structure_score"] == 50
    assert not has_chart_factors(row, as_of="20260908")
    morning = json.loads(old)
    morning["snapshot"] = {"scanned_at": "2026-09-08T07:30:00+09:00"}
    rebuilt_morning = generator.rebuild_decision_snapshot(json.dumps(morning).encode(), {"000001": bars}, now=GENERATED_AT)
    context = generator.build_decision_context(rebuilt_morning, now=GENERATED_AT)
    assert context["reference_trading_date"] == "2026-09-07"
    assert context["data_status"]["scanned_at"] == "2026-09-08T07:30:00+09:00"
    assert "data_as_of_date" not in morning["snapshot"]  # source payload is not relabeled
    for stamp, explicit in [("2026-09-04T16:30:00+09:00", None),
                            ("2026-09-07T10:30:00+09:00", None),
                            ("2026-09-08T09:00:00+09:00", None),
                            ("2026-09-08T07:30:00+09:00", "2026-09-04")]:
        morning["snapshot"] = {"scanned_at": stamp, "data_as_of_date": explicit}
        with pytest.raises(ValueError, match="latest completed session"):
            generator.rebuild_decision_snapshot(json.dumps(morning).encode(), {"000001": bars}, now=GENERATED_AT)
    with pytest.raises(ValueError, match="membership"):
        generator.rebuild_decision_snapshot(old, {}, now=GENERATED_AT)


def _proposal(**weights: float) -> dict[str, object]:
    return {
        "schema_version": 1,
        "score_model_version": "candidate-four-factor-v2",
        "weights": weights
        or {
            "lead_lag": 45,
            "chart_type": 10,
            "trend_structure": 30,
            "quality": 15,
        },
        "rationale": ["Latest completed-session market and candidate evidence."],
        "uses_account_state": False,
        "orders_authorized": False,
    }


def _sealed() -> dict[str, object]:
    return seal_deployment_score_profile(
        _proposal(),
        source_commit=SOURCE_COMMIT,
        reference_trading_date="2026-09-07",
        decision_data=b'{"market":"completed-session"}',
        generated_at=GENERATED_AT,
    )


def test_deployment_profile_seals_four_factor_identity_and_applies_zero_live_penalty() -> None:
    sealed = _sealed()
    runtime = build_deployment_runtime_profile(
        sealed,
        session_date="2026-09-08",
        generated_at=datetime.fromisoformat("2026-09-08T08:20:00+09:00"),
    )
    policy = build_premarket_parameter_policy(
        runtime_profile=runtime,
        session_date="2026-09-08",
        readiness={
            "profile_fresh": True,
            "market_data_fresh": True,
            "account_equity_ready": True,
            "position_snapshot_ready": True,
        },
    )

    assert sealed["source_commit"] == SOURCE_COMMIT
    assert sealed["reference_trading_date"] == "2026-09-07"
    assert runtime["status"] == "deployment_gpt_profile_applied"
    assert policy["fallback_used"] is False
    assert policy["candidate_score_weights"] == {
        "lead_lag": 45.0,
        "chart_type": 10.0,
        "trend_structure": 30.0,
        "quality": 15.0,
    }
    assert policy["effective"]["anomaly_parameters"]["max_penalty"] == 0.0


def test_longterm_identity_is_independent_of_shortterm_deployment_evidence() -> None:
    first = build_deployment_runtime_profile(_sealed(), session_date="2026-09-08", generated_at=GENERATED_AT)
    changed = seal_deployment_score_profile(
        _proposal(lead_lag=45, chart_type=5, trend_structure=35, quality=15),
        source_commit="b" * 40, reference_trading_date="2026-09-07",
        decision_data=b'{"market":"different-completed-evidence"}', generated_at=GENERATED_AT,
    )
    second = build_deployment_runtime_profile(changed, session_date="2026-09-08", generated_at=GENERATED_AT)
    assert first["lanes"]["longterm"]["profile_id"] == second["lanes"]["longterm"]["profile_id"]
    assert first["lanes"]["shortterm"]["profile_id"] != second["lanes"]["shortterm"]["profile_id"]
    assert first["profile_fingerprint"] != second["profile_fingerprint"]


@pytest.mark.parametrize(
    "weights",
    [
        {"lead_lag": 46, "chart_type": 9, "trend_structure": 30, "quality": 15},
        {"lead_lag": 60, "chart_type": 5, "trend_structure": 25, "quality": 10},
        {"lead_lag": 45, "chart_type": 10, "trend_structure": 25, "quality": 15},
    ],
)
def test_deployment_profile_rejects_non_five_percent_out_of_range_or_non_total_weights(
    weights: dict[str, float],
) -> None:
    with pytest.raises(ValueError):
        seal_deployment_score_profile(
            _proposal(**weights),
            source_commit=SOURCE_COMMIT,
            reference_trading_date="2026-09-07",
            decision_data=b"{}",
            generated_at=GENERATED_AT,
        )


def test_deployment_profile_rejects_source_commit_mismatch() -> None:
    with pytest.raises(ValueError, match="source commit mismatch"):
        validate_deployment_score_profile(
            _sealed(),
            expected_source_commit="b" * 40,
        )


def test_reviewed_profile_follows_unchanged_scoring_across_source_commits(monkeypatch) -> None:
    from copy import deepcopy
    from domains.strategy_parameters.deployment_profile import _validate_deployment_score_profile
    from scripts import generate_candidate_score_deployment_profile as generator
    monkeypatch.setattr(generator, "request_local_gpt_proposal", lambda context:
                        {**_proposal(), "generator_model": "gpt-test"})
    reviewed = generator.generate_deployment_profile(_decision_scan(), source_commit=SOURCE_COMMIT, now=GENERATED_AT)
    # A later revision with the same scoring files keeps the reviewed weights.
    accepted = validate_deployment_score_profile(reviewed, expected_source_commit="b" * 40,
                                                 require_decision_context=True)
    assert accepted["source_commit"] == SOURCE_COMMIT
    # A revision whose scoring files differ must not inherit them.
    with pytest.raises(ValueError, match="source commit mismatch"):
        _validate_deployment_score_profile(reviewed, expected_source_commit="b" * 40,
                                           expected_calculation_id="c" * 64)
    stale = deepcopy(reviewed)
    stale["decision_context"]["data_status"]["calculation_id"] = "d" * 64
    stale["decision_data_fingerprint"] = generator._fingerprint(stale["decision_context"])
    stale["profile_fingerprint"] = generator._fingerprint({k: v for k, v in stale.items() if k != "profile_fingerprint"})
    with pytest.raises(ValueError, match="source commit mismatch"):
        validate_deployment_score_profile(stale, expected_source_commit="b" * 40)


def test_current_seal_unifies_longterm_board_after_stale_active_profile(tmp_path, monkeypatch) -> None:
    from domains.strategy_parameters.runtime_profile import load_runtime_profile

    target = Path(__file__).resolve().parents[1] / "platform/api/api_server.py"
    spec = importlib.util.spec_from_file_location("longterm_current_seal_api", target)
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    now = datetime.now(api._KST)
    yesterday = now - timedelta(days=1)
    sealed_path = tmp_path / "sealed.json"
    active_path = tmp_path / "active.json"
    sealed_path.write_text(json.dumps(_sealed()), encoding="utf-8")
    active_path.write_text(json.dumps(build_deployment_runtime_profile(
        _sealed(), session_date=yesterday.date(), generated_at=yesterday,
    )), encoding="utf-8")
    monkeypatch.setenv("KSTOCK_SOURCE_COMMIT", SOURCE_COMMIT)
    stale = load_runtime_profile(path=active_path, expected_session_date=now.date())
    assert stale["fallback_used"] is True

    current_loader = partial(load_current_runtime_profile,
        sealed_profile_path=sealed_path, active_profile_path=active_path)
    runtime = current_loader(now=now)
    lane = runtime["lanes"]["longterm"]
    assert runtime["fallback_used"] is False
    assert runtime["session_date"] == now.date().isoformat()
    assert lane["profile_id"] != stale["lanes"]["longterm"]["profile_id"]
    monkeypatch.setattr(api, "load_current_runtime_profile", current_loader)
    monkeypatch.setattr(api, "_research_only_api_mode", lambda: False)
    monkeypatch.setattr(api, "_longterm_engine_allocation_policy", lambda: {
        "policy_id": "current-daily-policy",
        "longterm_profile_id": lane["profile_id"],
        "runtime_profile_fingerprint": runtime["profile_fingerprint"],
        "daily_longterm_entry_parameters": {
            "minimum_score": 57.5, "watch_score": 57.5,
            "core_score": 71.5, "add_score": 67.5,
        },
    })
    service = api._build_longterm_service()
    assert service.runtime_profile_metadata["profile_id"] == lane["profile_id"]
    assert service.runtime_profile_metadata["profile_fingerprint"] == lane["profile_fingerprint"]
    assert service.runtime_profile_metadata["daily_entry_overlay"]["applied"] is True
    assert service.portfolio_profile.watch_score == 57.5
    assert service.portfolio_profile.hold_score == 55
    monkeypatch.setattr(api, "_research_only_api_mode", lambda: True)
    research = api._build_longterm_service()
    assert research.runtime_profile_metadata["profile_id"] == lane["profile_id"]
    assert research.runtime_profile_metadata["daily_entry_overlay"]["applied"] is False


@pytest.mark.parametrize("invalid", ["source", "fingerprint"])
def test_current_loader_rejects_invalid_deployment_seal(tmp_path, monkeypatch, invalid) -> None:
    sealed = _sealed()
    monkeypatch.setenv("KSTOCK_SOURCE_COMMIT", "b" * 40 if invalid == "source" else SOURCE_COMMIT)
    if invalid == "fingerprint":
        sealed["weights"] = {"lead_lag": 40, "chart_type": 15, "trend_structure": 30, "quality": 15}
    path = tmp_path / "sealed.json"
    path.write_text(json.dumps(sealed), encoding="utf-8")
    runtime = load_current_runtime_profile(now=GENERATED_AT,
        sealed_profile_path=path, active_profile_path=tmp_path / "missing-active.json")
    assert runtime["fallback_used"] is True
    assert runtime["lanes"]["longterm"]["source"] == "checked_in_default"


def test_deployment_profile_never_accepts_account_or_order_authority() -> None:
    proposal = _proposal()
    proposal["uses_account_state"] = True
    with pytest.raises(ValueError, match="safety boundary"):
        seal_deployment_score_profile(
            proposal,
            source_commit=SOURCE_COMMIT,
            reference_trading_date="2026-09-07",
            decision_data=b"{}",
            generated_at=GENERATED_AT,
        )


def _decision_scan() -> bytes:
    return json.dumps({"scanned_at": "2026-09-07T16:20:00+09:00", "items": [
        {**factor_fields(), "code": "000001", "group": "industry:A", "gap20": 2, "rs_score": 80,
         "market_risk_off_score": 20, "pattern_name": "TIGHT_BASE", "signal_state": "BULLISH_CANDIDATE"},
    ], "account_cash": 987654321, "positions": [{"code": "PRIVATE"}]}).encode()


def test_local_gpt_input_excludes_account_and_requires_completed_session() -> None:
    from scripts.generate_candidate_score_deployment_profile import build_decision_context
    context = build_decision_context(_decision_scan(), now=GENERATED_AT)
    assert context["reference_trading_date"] == "2026-09-07"
    assert context["market_strength"] == 80
    assert "987654321" not in json.dumps(context)
    assert "PRIVATE" not in json.dumps(context)
    with pytest.raises(ValueError, match="latest completed session"):
        build_decision_context(_decision_scan(), now=datetime.fromisoformat("2026-09-08T17:00:00+09:00"))
    mislabeled = json.loads(_decision_scan())
    mislabeled.update(scanned_at="2026-09-04T16:20:00+09:00", data_as_of_date="2026-09-07")
    with pytest.raises(ValueError, match="latest completed session"):
        build_decision_context(json.dumps(mislabeled).encode(), now=GENERATED_AT)


def test_gpt_failure_cannot_rebind_previous_selection_to_a_new_source(monkeypatch) -> None:
    from scripts import generate_candidate_score_deployment_profile as generator
    monkeypatch.setattr(generator, "request_local_gpt_proposal", lambda context: {**_proposal(), "generator_model": "gpt-test"})
    first = generator.generate_deployment_profile(_decision_scan(), source_commit=SOURCE_COMMIT, now=GENERATED_AT)
    def fail(context):
        raise RuntimeError("GPT unavailable")
    monkeypatch.setattr(generator, "request_local_gpt_proposal", fail)
    before = json.dumps(first, sort_keys=True)
    with pytest.raises(RuntimeError, match="successful AI weight selection"):
        generator.generate_deployment_profile(_decision_scan(), source_commit="b" * 40, now=GENERATED_AT)
    for retain in (False, True):
        with pytest.raises(RuntimeError, match="successful AI weight selection"):
            generator.generate_deployment_profile(_decision_scan(), source_commit="b" * 40,
                previous=first, now=GENERATED_AT, retain_previous_weights=retain)
    assert json.dumps(first, sort_keys=True) == before
    first["decision_context"]["market_strength"] = 50
    with pytest.raises(ValueError, match="decision data fingerprint"):
        validate_deployment_score_profile(first)


def test_scheduler_reuses_only_the_current_deployment_seal(tmp_path, monkeypatch) -> None:
    from scripts import generate_candidate_score_deployment_profile as generator
    from scripts.run_linux_trading_scheduler import LinuxTradingScheduler, parse_args
    from domains.strategy_parameters.deployment_profile import write_sealed_deployment_score_profile
    monkeypatch.setenv("KSTOCK_SOURCE_COMMIT", SOURCE_COMMIT)
    monkeypatch.setattr(generator, "request_local_gpt_proposal", lambda context: {**_proposal(), "generator_model": "gpt-test"})
    scheduler = LinuxTradingScheduler(parse_args(["--project-root", str(tmp_path)]))
    def reject_unused_weekly_inputs():
        raise AssertionError("deployment profile must not read weekly simulation files")
    monkeypatch.setattr(scheduler, "_current_scheduler_inputs", reject_unused_weekly_inputs)
    first_seal = generator.generate_deployment_profile(_decision_scan(), source_commit=SOURCE_COMMIT, now=GENERATED_AT)
    write_sealed_deployment_score_profile(first_seal, scheduler.deployment_score_profile_path)
    first = scheduler._prepare_premarket_runtime_profile(GENERATED_AT)
    before = scheduler.active_profile_path.stat().st_mtime_ns
    reused = scheduler._prepare_premarket_runtime_profile(GENERATED_AT)
    assert reused["reused"] is True
    catchup = scheduler._prepare_safe_same_session_catchup_profile(GENERATED_AT)
    assert catchup["profile_fingerprint"] == first["profile_fingerprint"]
    assert scheduler.active_profile_path.stat().st_mtime_ns == before
    fingerprint = first["profile_fingerprint"]
    response = {"consumer_profile_fingerprint": fingerprint, "runtime_parameter_profile_fingerprint": fingerprint,
                "selected_weights": first_seal["weights"]}
    scheduler.runtime_status["last_premarket_weights"] = {
        "ok": True, "status": "ready", "at": GENERATED_AT.isoformat(), "response": response,
        "profile_fingerprint": fingerprint, "consumer_profile_fingerprint": fingerprint,
        "runtime_parameter_profile_fingerprint": fingerprint,
    }
    assert scheduler._premarket_marker_matches_runtime(GENERATED_AT) is True
    monkeypatch.setattr(generator, "request_local_gpt_proposal", lambda context: {
        **_proposal(lead_lag=40, chart_type=15, trend_structure=30, quality=15), "generator_model": "gpt-test",
    })
    changed = generator.generate_deployment_profile(_decision_scan(), source_commit=SOURCE_COMMIT, now=GENERATED_AT)
    write_sealed_deployment_score_profile(changed, scheduler.deployment_score_profile_path)
    assert scheduler._premarket_marker_matches_runtime(GENERATED_AT) is False
    replacement = scheduler._prepare_premarket_runtime_profile(GENERATED_AT)
    assert replacement["profile_fingerprint"] != fingerprint
    scheduler.deployment_score_profile_path.unlink()
    assert scheduler._premarket_marker_matches_runtime(GENERATED_AT) is False
    with pytest.raises(OSError):
        scheduler._prepare_premarket_runtime_profile(GENERATED_AT)


def test_explicit_weight_retention_still_reviews_gpt_without_changing_selection(monkeypatch) -> None:
    from scripts import generate_candidate_score_deployment_profile as generator
    approved = {"lead_lag": 50, "chart_type": 10, "trend_structure": 25, "quality": 15}
    monkeypatch.setattr(generator, "request_local_gpt_proposal", lambda context: {**_proposal(**approved), "generator_model": "gpt-test"})
    previous = generator.generate_deployment_profile(_decision_scan(), source_commit=SOURCE_COMMIT, now=GENERATED_AT)
    calls = []
    def changed_proposal(context):
        calls.append(context)
        return {**_proposal(), "generator_model": "gpt-test"}
    monkeypatch.setattr(generator, "request_local_gpt_proposal", changed_proposal)
    selected = generator.generate_deployment_profile(
        _decision_scan(), source_commit="b" * 40, previous=previous, now=GENERATED_AT,
    )
    assert selected["selection_status"] == "gpt_selected"
    assert selected["weights"] == _proposal()["weights"]
    retained = generator.generate_deployment_profile(
        _decision_scan(), source_commit="b" * 40, previous=previous,
        now=GENERATED_AT, retain_previous_weights=True,
    )
    assert len(calls) == 2
    assert retained["weights"] == approved
    assert retained["decision_context"] == previous["decision_context"]
    assert retained["decision_data_fingerprint"] == previous["decision_data_fingerprint"]
    assert retained["selection_status"] == "operator_retained_after_gpt_review"
    assert retained["deployment_review"]["weights"] == _proposal()["weights"]
    validate_deployment_score_profile(retained, expected_source_commit="b" * 40, require_decision_context=True)
    with pytest.raises(ValueError, match="previous"):
        generator.generate_deployment_profile(_decision_scan(), source_commit="b" * 40, now=GENERATED_AT, retain_previous_weights=True)


def test_retained_weights_migrate_only_verified_history_to_current_calculation(monkeypatch) -> None:
    import hashlib
    from copy import deepcopy
    from types import SimpleNamespace
    from scripts import generate_candidate_score_deployment_profile as generator
    from shared.analysis.chart_factors import SOURCE_PATHS, scoring_identity
    monkeypatch.setattr(generator, "request_local_gpt_proposal", lambda context:
                        {**_proposal(), "generator_model": "gpt-test"})
    previous = generator.generate_deployment_profile(_decision_scan(), source_commit=SOURCE_COMMIT, now=GENERATED_AT)
    historical = hashlib.sha256()
    for name in SOURCE_PATHS:
        historical.update(name.encode())
        historical.update(b"old scorer\n")
    previous["decision_context"]["data_status"]["calculation_id"] = historical.hexdigest()
    previous["decision_data_fingerprint"] = generator._fingerprint(previous["decision_context"])
    previous["profile_fingerprint"] = generator._fingerprint({k: v for k, v in previous.items() if k != "profile_fingerprint"})
    before = deepcopy(previous)
    def read_git(argv, **kwargs):
        assert argv[:2] == ["git", "show"]
        assert argv[2].startswith(SOURCE_COMMIT + ":")
        return SimpleNamespace(returncode=0, stdout=b"old scorer\r\n")
    monkeypatch.setattr(generator.subprocess, "run", read_git)
    with pytest.raises(ValueError, match="calculation identity"):
        validate_deployment_score_profile(previous, require_decision_context=True)
    retained = generator.generate_deployment_profile(_decision_scan(), source_commit="b" * 40,
        previous=previous, now=GENERATED_AT, retain_previous_weights=True)
    assert previous == before
    assert retained["weights"] == previous["weights"]
    assert retained["decision_context"]["data_status"]["calculation_id"] == scoring_identity()
    assert retained["decision_data_fingerprint"] != previous["decision_data_fingerprint"]
    assert retained["selection_origin"]["profile_fingerprint"] == previous["profile_fingerprint"]
    assert retained["retained_from"]["profile_fingerprint"] == previous["profile_fingerprint"]
    assert retained["retained_from"]["decision_context"] == previous["decision_context"]
    assert retained["deployment_review"]["decision_context"] == retained["decision_context"]
    validate_deployment_score_profile(retained, expected_source_commit="b" * 40, require_decision_context=True)
    tampered = deepcopy(previous)
    tampered["weights"]["lead_lag"] = 50
    with pytest.raises(ValueError):
        generator._validate_previous_selection(tampered)
    monkeypatch.setattr(generator.subprocess, "run", lambda *args, **kwargs:
                        SimpleNamespace(returncode=0, stdout=b"different scorer\n"))
    with pytest.raises(ValueError, match="calculation identity"):
        generator._validate_previous_selection(previous)
    monkeypatch.setattr(generator.subprocess, "run", lambda *args, **kwargs:
                        SimpleNamespace(returncode=128, stdout=b""))
    with pytest.raises(ValueError, match="unavailable"):
        generator._validate_previous_selection(previous)
