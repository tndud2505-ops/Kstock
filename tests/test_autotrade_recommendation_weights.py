from __future__ import annotations

import hashlib
import json
import threading
import sys
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "platform"))

from api import web_shell_service
from domains.risk.premarket_parameter_policy import (
    load_premarket_parameter_config,
)
from domains.strategy_parameters.runtime_profile import (
    build_checked_in_runtime_profile,
    build_runtime_profile_from_harness,
    build_shared_promotion_metadata,
    config_fingerprint,
    lane_profile,
    profile_fingerprint,
    write_runtime_profile_atomic,
)
from shared.models.recommendation import RecommendationRowData, RecommendationSnapshot, RecommendationWeights, TradePlan
from storage.snapshot_store import save_snapshot_json


class _MemoryStateStore:
    def __init__(self, payload: dict | None = None) -> None:
        self.payload = deepcopy(payload or {})

    def load(self) -> dict:
        return deepcopy(self.payload)

    def save(self, payload: dict) -> None:
        self.payload = deepcopy(payload)


class _RuntimeConsumer:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def apply_runtime_parameters(
        self,
        *,
        shortterm_profile: dict,
        active_allocation_parameters: dict,
    ) -> dict:
        self.calls.append(
            {
                "shortterm_profile": deepcopy(shortterm_profile),
                "active_allocation_parameters": deepcopy(
                    active_allocation_parameters
                ),
            }
        )
        return {
            "applied": True,
            "orders_authorized": False,
            "orders_submitted": 0,
            "execution": {
                "maximum_new_buys_per_cycle": int(
                    shortterm_profile["maximum_new_buys_per_cycle"]
                )
            },
            "risk": {
                "minimum_risk_reward": float(
                    shortterm_profile["minimum_risk_reward"]
                )
            },
        }


def _ready_market_state(**overrides) -> dict:
    payload = {
        "engine_state": "STOPPED",
        "mode": "paper",
        "paper_cash_balance": 20_000_000,
        "last_cycle_at": web_shell_service._now_iso(),
        "last_cycle_summary": {
            "market_regime": {
                "name": "neutral",
                "market_risk_off_score": 45.0,
                "group_breadth_weakness_score": 45.0,
                "context_weakening_score": 45.0,
            }
        },
    }
    payload.update(overrides)
    return payload


def _service(state: dict | None = None):
    service = object.__new__(web_shell_service.WebShellService)
    service.state_store = _MemoryStateStore(_ready_market_state(**(state or {})))
    service._runtime_profile_lock = threading.RLock()
    service._save_state_patch = lambda **updates: service.state_store.save(
        {**service.state_store.load(), **updates}
    )
    service.get_autotrade_state = lambda: service.state_store.load()
    service.position_service = SimpleNamespace(list_positions=lambda: [])
    service._cached_account_payload = lambda: None
    service.risk_service = SimpleNamespace(
        config=SimpleNamespace(snapshot_refresh_minutes=15)
    )
    service.execution_service = _RuntimeConsumer()
    return service


def _runtime_profile(
    *,
    shortterm_updates: dict | None = None,
    session_date: str | None = None,
) -> dict:
    config = load_premarket_parameter_config()
    effective_session = (
        session_date
        or web_shell_service._now_kst().date().isoformat()
    )
    fallback = build_checked_in_runtime_profile(
        config=config,
        session_date=effective_session,
        generated_at=web_shell_service._now_iso(),
    )
    shortterm = lane_profile(fallback, "shortterm")
    longterm = lane_profile(fallback, "longterm")
    shortterm["profile_id"] = "test:auto:shortterm"
    longterm["profile_id"] = "test:auto:longterm"
    for key, value in dict(shortterm_updates or {}).items():
        shortterm[key] = deepcopy(value)
    longterm["max_penalty"] = shortterm["max_penalty"]
    longterm["anomaly_parameters"] = deepcopy(
        shortterm["anomaly_parameters"]
    )
    promotion = {
        "automatic_promotion": {
            "status": "auto_live_ready",
            "live_apply_allowed": True,
            "config_fingerprint": config_fingerprint(config),
            "evidence_fingerprint": "a" * 64,
            **build_shared_promotion_metadata(shortterm, longterm),
            "blockers": [],
            "lanes": {
                "shortterm": {
                    "eligible": True,
                    "selected_profile": shortterm,
                    "selected_profile_fingerprint": profile_fingerprint(
                        shortterm
                    ),
                    "blockers": [],
                },
                "longterm": {
                    "eligible": True,
                    "selected_profile": longterm,
                    "selected_profile_fingerprint": profile_fingerprint(
                        longterm
                    ),
                    "blockers": [],
                },
            },
        }
    }
    return build_runtime_profile_from_harness(
        promotion,
        config=config,
        session_date=effective_session,
        generated_at=web_shell_service._now_iso(),
    )


def _candidate(
    *,
    code: str,
    rs_score: float,
    pattern_score: float,
) -> RecommendationRowData:
    from tests.chart_factor_fixtures import factor_fields
    from scripts.market_data_lifecycle import latest_completed_session_date
    return RecommendationRowData(
        **factor_fields(pattern_score, pattern_score, latest_completed_session_date(web_shell_service._now_kst())),
        rank=0,
        total_score=0.0,
        signal_state="BULLISH_CANDIDATE",
        code=code,
        name=code,
        group_key="TEST",
        pattern_name="PULLBACK",
        pattern_score=pattern_score,
        rs_score=rs_score,
        rs_scoring_version=web_shell_service.DAILY_LEAD_LAG_SCORE_VERSION,
        quality_score=0.0,
        reason="test",
        atr=3.0,
        gap20=2.0,
        gap60=5.0,
        vol_ratio=1.5,
        anomaly_risk_score=0.0,
        trade_plan=TradePlan(
            trade_side="long",
            trade_setup="pullback",
            entry_min=99.0,
            entry_max=100.0,
            stop_loss=95.0,
            target_1=108.0,
            risk_reward_1=2.0,
            execution_status="wait",
        ),
    )


def _deployed_profile(tmp_path: Path, monkeypatch) -> dict:
    from tests.chart_factor_fixtures import factor_fields
    from scripts import generate_candidate_score_deployment_profile as generator
    from domains.strategy_parameters.deployment_profile import (
        build_deployment_runtime_profile, write_sealed_deployment_score_profile,
    )
    from scripts.market_data_lifecycle import latest_completed_session_date

    now = web_shell_service._now_kst()
    monkeypatch.setenv("KSTOCK_SOURCE_COMMIT", "a" * 40)
    monkeypatch.setattr(generator, "request_local_gpt_proposal", lambda context: {
        "schema_version": 1, "score_model_version": "candidate-four-factor-v2",
        "weights": {"lead_lag": 45, "chart_type": 10, "trend_structure": 30, "quality": 15},
        "rationale": ["Fixture selection"], "uses_account_state": False, "orders_authorized": False,
        "generator_model": "gpt-test",
    })
    scan = json.dumps({"scanned_at": now.isoformat(), "as_of_date": latest_completed_session_date(now),
                       "items": [{**factor_fields(as_of=latest_completed_session_date(now)), "code": "000001", "gap20": 2}]}).encode()
    seal = generator.generate_deployment_profile(scan, source_commit="a" * 40, now=now)
    seal_path = tmp_path / "deployment.json"
    write_sealed_deployment_score_profile(seal, seal_path)
    monkeypatch.setattr(web_shell_service, "_DEPLOYMENT_SCORE_PROFILE_PATH", seal_path)
    return build_deployment_runtime_profile(seal, session_date=now.date(), generated_at=now)


def test_partial_runtime_candidate_metadata_tracks_current_full_generation(tmp_path, monkeypatch):
    service = _service()
    profile_path = tmp_path / "active.json"
    write_runtime_profile_atomic(_runtime_profile(), path=profile_path)
    monkeypatch.setattr(web_shell_service, "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH", profile_path)
    full_path = tmp_path / "latest_scan.json"
    partial_path = tmp_path / "latest_scan_partial.json"
    monkeypatch.setattr(web_shell_service, "DEFAULT_SNAPSHOT_PATH", full_path)
    monkeypatch.setattr(web_shell_service, "_RUNTIME_PARTIAL_SNAPSHOT_PATH", partial_path)
    monkeypatch.setattr(web_shell_service, "load_tradable_core_codes", lambda: ["000001", "000002"])
    service._active_runtime_snapshot_path = lambda: partial_path
    now = web_shell_service._now_kst()
    old = (now - timedelta(hours=2)).isoformat()
    fresh = (now - timedelta(minutes=1)).isoformat()
    def write(path, stamp, codes):
        rows = [_candidate(code=code, rs_score=70, pattern_score=70) for code in codes]
        save_snapshot_json(RecommendationSnapshot(scanned_at=stamp, weights=RecommendationWeights(), items=rows), path)
    write(full_path, old, ["000001", "000002"])
    write(partial_path, fresh, ["000001"])
    service.optimize_candidate_weights_before_market()
    first = service._load_candidate_snapshot(force=True)
    assert first["scanned_at"] == fresh
    assert first["source_universe_count"] == 2
    assert first["source_signal_counts"] == {"BULLISH_CANDIDATE": 2}
    assert len(first["source_scan_fingerprint"]) == 64
    assert first["source_scan_complete"] is False
    assert first["source_kind"] == "runtime_partial"
    assert Path(first["source_path"]) == partial_path
    assert {row["code"]: row["snapshot_scanned_at"] for row in first["candidates"]} == {"000001": fresh, "000002": old}
    # Same partial timestamp, new full publication: the cache must rebase.
    newer_base = (now - timedelta(seconds=90)).isoformat()
    write(full_path, newer_base, ["000001", "000002"])
    second = service._load_candidate_snapshot(force=False)
    assert second["scanned_at"] == fresh
    assert second["source_scan_fingerprint"] != first["source_scan_fingerprint"]
    assert {row["code"]: row["snapshot_scanned_at"] for row in second["candidates"]} == {"000001": fresh, "000002": newer_base}
    assert second["source_scan_complete"] is False


@pytest.mark.parametrize("legacy_kind", ["missing_version", "legacy_components"])
def test_incompatible_candidate_scan_remains_readable_but_cannot_supply_buys(tmp_path, legacy_kind):
    service = _service()
    profile_path = tmp_path / "active.json"
    write_runtime_profile_atomic(_runtime_profile(), path=profile_path)
    service._active_runtime_snapshot_path = lambda: Path("test.json")
    service._snapshot_source_kind = lambda _path: "default"
    row = _candidate(code="000001", rs_score=99.0, pattern_score=99.0)
    if legacy_kind == "missing_version":
        row.rs_scoring_version = None
    else:
        row.rs_gap, row.similarity = 2.0, 0.8
    with (
        patch.object(web_shell_service, "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH", profile_path),
        patch.object(web_shell_service, "get_snapshot_meta", return_value={
            "scanned_at": web_shell_service._now_iso(),
            "signal_counts": {"BULLISH_CANDIDATE": 1},
        }),
        patch.object(web_shell_service, "get_top_recommendations", return_value=[row]),
    ):
        service.optimize_candidate_weights_before_market()
        result = service._load_candidate_snapshot(force=True)
    assert result["candidates"] == []
    assert result["source_scan_complete"] is False
    assert result["scoring_model_mismatch"] is True
    assert service.state_store.load()["engine_state"] == "STOPPED"


def test_missing_current_profile_applies_full_checked_in_fallback(
    tmp_path: Path,
) -> None:
    service = _service()
    missing = tmp_path / "missing-active-profile.json"

    with patch.object(
        web_shell_service,
        "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH",
        missing,
    ):
        result = service.optimize_candidate_weights_before_market()

    state = service.state_store.load()
    assert result["ok"] is True
    assert result["runtime_parameter_profile_fallback_used"] is True
    assert state["runtime_parameter_profile_status"] == "fallback_applied"
    assert state["candidate_score_source"] == (
        "runtime_profile:checked_in_default"
    )
    assert state["active_shortterm_parameter_profile"]
    assert state["last_candidate_weight_optimization_result"]["rs_scoring_version"] == (
        web_shell_service.DAILY_LEAD_LAG_SCORE_VERSION
    )
    assert state["active_longterm_parameter_profile"]
    assert state["active_anomaly_parameters"]["short_window_weights"]
    assert state["candidate_score_weights"] == (
        state["active_shortterm_parameter_profile"]["outer_weights"]
    )


def test_persisted_current_profile_reapplies_consumers_after_restart(
    tmp_path: Path,
    monkeypatch,
) -> None:
    service = _service()
    profile_path = tmp_path / "active.json"
    write_runtime_profile_atomic(_deployed_profile(tmp_path, monkeypatch), path=profile_path)

    with patch.object(
        web_shell_service,
        "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH",
        profile_path,
    ):
        first = service.optimize_candidate_weights_before_market()
        assert first["ok"] is True
        assert service._runtime_parameter_consumers_current() is True
        calls_before_restart = len(service.execution_service.calls)

        # The state store survives a process restart, but RiskService and
        # ExecutionService settings do not. An empty in-memory marker models that
        # new process and must force a parameter-only restore before trading.
        service._runtime_parameter_consumer_policy_id = None
        assert service._runtime_parameter_consumers_current() is False

        state, result = service._sanitize_candidate_weight_state()

        assert result["remediated"] is True
        assert result["reason"] == "runtime_consumers_restored"
        assert len(service.execution_service.calls) == calls_before_restart + 1
        assert service._runtime_parameter_consumers_current(state) is True


def test_expected_profile_fingerprint_is_sealed_into_applied_consumer(
    tmp_path: Path,
    monkeypatch,
) -> None:
    service = _service()
    profile = _deployed_profile(tmp_path, monkeypatch)
    profile_path = tmp_path / "active.json"
    write_runtime_profile_atomic(profile, path=profile_path)

    with patch.object(
        web_shell_service,
        "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH",
        profile_path,
    ):
        result = service.optimize_candidate_weights_before_market(
            expected_profile_fingerprint=profile["profile_fingerprint"],
        )

    state = service.state_store.load()
    assert result["ok"] is True
    assert result["consumer_profile_fingerprint"] == profile["profile_fingerprint"]
    assert state["premarket_expected_runtime_profile_fingerprint"] == (
        profile["profile_fingerprint"]
    )
    assert state["runtime_parameter_consumer_profile_fingerprint"] == (
        profile["profile_fingerprint"]
    )
    with patch.object(
        web_shell_service,
        "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH",
        profile_path,
    ):
        assert service._runtime_parameter_consumers_current(state) is True


def test_missing_deployment_seal_zeroes_real_buy_consumers(tmp_path: Path, monkeypatch) -> None:
    profile = _deployed_profile(tmp_path, monkeypatch)
    service = _service({"mode": "real"})
    service.order_store = SimpleNamespace(list_pending=lambda _limit: [])
    service._available_cash_from_account = lambda _payload: 20_000_000
    service._cached_account_payload = lambda: {
        "financial_snapshot_ready": True, "updated_at": web_shell_service._now_iso(),
    }
    service._account_equity = lambda *_args, **_kwargs: 20_000_000
    service._activate_runtime_parameter_profile(profile)
    monkeypatch.setattr(web_shell_service, "_DEPLOYMENT_SCORE_PROFILE_PATH", tmp_path / "missing.json")
    result = service._finalize_premarket_parameter_policy({"ok": True, "status": "ready"}, runtime_profile=profile)
    state = service.state_store.load()
    assert result["ok"] is False
    assert "profile_fresh" in state["premarket_parameter_policy_readiness_blockers"]
    assert state["premarket_parameter_policy"] is None
    assert state["runtime_parameter_consumer_profile_fingerprint"] is None
    allocation = service.execution_service.calls[-1]["active_allocation_parameters"]
    assert allocation["orders_ready"] is False
    assert allocation["daily_new_buy_hard_krw"] == 0
    assert service.execution_service.calls[-1]["shortterm_profile"]["maximum_new_buys_per_cycle"] == 0


def test_runtime_consumer_match_does_not_override_expected_active_mismatch() -> None:
    expected_fingerprint = "a" * 64
    other_fingerprint = "b" * 64
    service = _service(
        {
            "premarket_parameter_policy": {
                "policy_id": "sealed-policy",
                "session_date": web_shell_service._now_kst().date().isoformat(),
            },
            "premarket_parameter_policy_status": "ready",
            "premarket_expected_runtime_profile_fingerprint": expected_fingerprint,
            "premarket_expected_runtime_profile_session_date": (
                web_shell_service._now_kst().date().isoformat()
            ),
            "runtime_parameter_profile_fingerprint": other_fingerprint,
            "runtime_parameter_consumer_profile_fingerprint": other_fingerprint,
        }
    )
    service._runtime_parameter_consumer_policy_id = "sealed-policy"

    assert service._runtime_parameter_consumers_current() is False


def test_runtime_consumer_requires_current_session_disk_seal_without_expected(
    tmp_path: Path,
) -> None:
    sealed_profile = _runtime_profile()
    sealed_path = tmp_path / "active.json"
    write_runtime_profile_atomic(sealed_profile, path=sealed_path)
    other_fingerprint = "b" * 64
    service = _service(
        {
            "premarket_parameter_policy": {
                "policy_id": "sealed-policy",
                "session_date": web_shell_service._now_kst().date().isoformat(),
            },
            "premarket_parameter_policy_status": "ready",
            "runtime_parameter_profile_fingerprint": other_fingerprint,
            "runtime_parameter_consumer_profile_fingerprint": other_fingerprint,
        }
    )
    service._runtime_parameter_consumer_policy_id = "sealed-policy"

    with patch.object(
        web_shell_service,
        "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH",
        sealed_path,
    ):
        current = service._runtime_parameter_consumers_current()

    assert sealed_profile["profile_fingerprint"] != other_fingerprint
    assert current is False


@pytest.mark.parametrize("case", ("missing", "invalid", "wrong_session"))
def test_runtime_consumer_fails_closed_without_valid_current_session_disk_seal(
    tmp_path: Path,
    case: str,
) -> None:
    profile = _runtime_profile()
    profile_path = tmp_path / f"{case}.json"
    if case == "invalid":
        profile_path.write_text("{invalid-json", encoding="utf-8")
    elif case == "wrong_session":
        write_runtime_profile_atomic(
            _runtime_profile(
                session_date=(
                    web_shell_service._now_kst().date() - timedelta(days=1)
                ).isoformat()
            ),
            path=profile_path,
        )
    service = _service(
        {
            "premarket_parameter_policy": {
                "policy_id": "sealed-policy",
                "session_date": web_shell_service._now_kst().date().isoformat(),
            },
            "premarket_parameter_policy_status": "ready",
            "runtime_parameter_profile_fingerprint": profile[
                "profile_fingerprint"
            ],
            "runtime_parameter_consumer_profile_fingerprint": profile[
                "profile_fingerprint"
            ],
        }
    )
    service._runtime_parameter_consumer_policy_id = "sealed-policy"

    with patch.object(
        web_shell_service,
        "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH",
        profile_path,
    ):
        current = service._runtime_parameter_consumers_current()

    assert current is False


def test_expected_profile_fingerprint_mismatch_stays_fail_closed_on_cycle_restore(
    tmp_path: Path,
) -> None:
    service = _service()
    profile = _runtime_profile()
    profile_path = tmp_path / "active.json"
    write_runtime_profile_atomic(profile, path=profile_path)
    expected_fingerprint = "f" * 64

    with patch.object(
        web_shell_service,
        "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH",
        profile_path,
    ):
        result = service.optimize_candidate_weights_before_market(
            expected_profile_fingerprint=expected_fingerprint,
        )
        state_after_block = service.state_store.load()
        restored_state, remediation = service._sanitize_candidate_weight_state(
            state_after_block
        )

    assert result["ok"] is False
    assert result["status"] == "blocked"
    assert result["apply_status"] == "profile_fingerprint_mismatch"
    assert result["expected_profile_fingerprint"] == expected_fingerprint
    assert result["runtime_parameter_profile_fingerprint"] == (
        profile["profile_fingerprint"]
    )
    assert result["consumer_profile_fingerprint"] is None
    assert state_after_block["premarket_parameter_policy"] is None
    assert state_after_block["premarket_parameter_policy_status"] == (
        "profile_fingerprint_mismatch"
    )
    assert state_after_block["runtime_parameter_consumer_profile_fingerprint"] is None
    assert service._runtime_parameter_consumers_current(state_after_block) is False
    assert remediation["remediated"] is False
    assert remediation["reason"] == "runtime_profile_fingerprint_contract_mismatch"
    assert restored_state["runtime_parameter_consumer_profile_fingerprint"] is None
    assert service.execution_service.calls == []


@pytest.mark.parametrize("case", ("stale", "corrupt"))
def test_stale_or_corrupt_current_profile_uses_full_fallback(
    tmp_path: Path,
    case: str,
) -> None:
    service = _service()
    profile_path = tmp_path / f"{case}.json"
    if case == "stale":
        stale_session = (
            web_shell_service._now_kst().date() - timedelta(days=1)
        )
        write_runtime_profile_atomic(
            _runtime_profile(session_date=stale_session.isoformat()),
            path=profile_path,
        )
    else:
        profile_path.write_text("{invalid-json", encoding="utf-8")

    with patch.object(
        web_shell_service,
        "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH",
        profile_path,
    ):
        result = service.optimize_candidate_weights_before_market()

    state = service.state_store.load()
    assert result["runtime_parameter_profile_fallback_used"] is True
    assert state["runtime_parameter_profile_status"] == "fallback_applied"
    assert state["active_shortterm_parameter_profile"]
    assert state["active_longterm_parameter_profile"]


def test_real_mode_readiness_failure_blocks_policy_and_retry_marker_contract(
    tmp_path: Path,
) -> None:
    service = _service(
        {
            "mode": "real",
            "paper_cash_balance": 0,
            "last_cycle_at": None,
            "last_cycle_summary": {},
        }
    )
    profile_path = tmp_path / "active.json"
    write_runtime_profile_atomic(_runtime_profile(), path=profile_path)

    with patch.object(
        web_shell_service,
        "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH",
        profile_path,
    ):
        result = service.optimize_candidate_weights_before_market()

    state = service.state_store.load()
    assert result["ok"] is False
    assert result["status"] == "blocked"
    assert result["apply_status"] == "readiness_blocked"
    assert result["premarket_parameter_policy_readiness_blockers"]
    assert state["premarket_parameter_policy"] is None
    assert state["premarket_parameter_policy_status"] == "blocked_readiness"
    consumer_call = service.execution_service.calls[-1]
    allocation = consumer_call["active_allocation_parameters"]
    assert allocation["orders_ready"] is False
    assert allocation["daily_new_buy_hard_krw"] == 0.0
    assert allocation["daily_turnover_buy_cap_krw"] == 0.0
    assert allocation["rolling_5_session_buy_cap_krw"] == 0.0
    assert allocation["rolling_20_session_buy_cap_krw"] == 0.0


def test_premarket_market_context_bootstraps_from_fresh_candidate_snapshot() -> None:
    context = web_shell_service._premarket_market_context(
        {
            "last_cycle_at": web_shell_service._now_iso(),
            "last_cycle_summary": {
                "market_regime": {"name": "neutral"}
            },
            "candidate_snapshot": {
                "scanned_at": web_shell_service._now_iso(),
                "candidates": [
                    {
                        "market_risk_off_score": 18.0,
                        "group_breadth_weakness_score": 31.0,
                        "context_weakening_score": 22.0,
                    },
                    {
                        "market_risk_off_score": 44.0,
                        "group_breadth_weakness_score": 27.0,
                        "context_weakening_score": 15.0,
                        "effective_context_weakening_score": 38.0,
                    },
                ],
            },
        }
    )

    assert context == {
        "ready": True,
        "source": "candidate_snapshot_conservative_max",
        "age_days": 0,
        "regime": {
            "name": "neutral",
            "market_risk_off_score": 44.0,
            "group_breadth_weakness_score": 31.0,
            "context_weakening_score": 38.0,
        },
    }


def test_premarket_market_context_keeps_incomplete_snapshot_fail_closed() -> None:
    context = web_shell_service._premarket_market_context(
        {
            "candidate_snapshot": {
                "scanned_at": web_shell_service._now_iso(),
                "candidates": [
                    {
                        "market_risk_off_score": 18.0,
                        "group_breadth_weakness_score": 31.0,
                    }
                ],
            }
        }
    )

    assert context["ready"] is False
    assert context["source"] == "unavailable"


def test_premarket_policy_rebuilds_missing_candidate_snapshot_before_apply(
    tmp_path: Path,
) -> None:
    service = _service(
        {
            "last_cycle_at": web_shell_service._now_iso(),
            "last_cycle_summary": {
                "market_regime": {"name": "defensive"}
            },
            "candidate_snapshot": None,
        }
    )
    service._load_candidate_snapshot = lambda force=False: {
        "scanned_at": web_shell_service._now_iso(),
        "candidates": [
            {
                "market_risk_off_score": 42.0,
                "group_breadth_weakness_score": 37.0,
                "context_weakening_score": 29.0,
            }
        ],
    }
    profile_path = tmp_path / "active.json"
    write_runtime_profile_atomic(_runtime_profile(), path=profile_path)

    with patch.object(
        web_shell_service,
        "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH",
        profile_path,
    ):
        result = service.optimize_candidate_weights_before_market()

    state = service.state_store.load()
    assert result["ok"] is True
    assert state["premarket_parameter_policy_status"] == "ready"
    assert state["premarket_market_data_source"] == (
        "candidate_snapshot_conservative_max"
    )


def test_running_engine_stages_then_applies_both_lanes_at_cycle_boundary(
    tmp_path: Path,
) -> None:
    service = _service({"engine_state": "RUNNING"})
    profile = _runtime_profile(
        shortterm_updates={
            "outer_weights": {
                "lead_lag": 30.0,
                "chart_type": 15.0,
                "trend_structure": 35.0,
                "quality": 20.0,
            },
            "minimum_total_score": 55.0,
        }
    )
    profile_path = tmp_path / "active.json"
    write_runtime_profile_atomic(profile, path=profile_path)

    with patch.object(
        web_shell_service,
        "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH",
        profile_path,
    ):
        staged = service.optimize_candidate_weights_before_market()
        staged_state = service.state_store.load()
        calls_after_stage = list(service.execution_service.calls)
        applied_state, applied = (
            service._apply_pending_candidate_weights_at_cycle_boundary()
        )

    assert staged["status"] == "staged"
    assert staged["apply_status"] == "pending_cycle_boundary"
    assert service.state_store.load()["last_candidate_weight_optimization_result"]["rs_scoring_version"] == (
        web_shell_service.DAILY_LEAD_LAG_SCORE_VERSION
    )
    assert "candidate_score_weights" not in staged_state
    assert "premarket_parameter_policy" not in staged_state
    assert staged_state["pending_runtime_parameter_profile"] == profile
    assert calls_after_stage == []
    assert applied["applied"] is True
    assert applied_state["pending_runtime_parameter_profile"] is None
    assert applied_state["active_shortterm_parameter_profile"] == (
        lane_profile(profile, "shortterm")
    )
    assert applied_state["active_longterm_parameter_profile"] == (
        lane_profile(profile, "longterm")
    )
    assert applied_state["runtime_parameter_profile_fingerprint"] == (
        profile["profile_fingerprint"]
    )
    consumer_call = service.execution_service.calls[-1]
    policy = applied_state["premarket_parameter_policy"]
    assert (
        applied_state["active_shortterm_parameter_profile"][
            "minimum_total_score"
        ]
        == 55.0
    )
    assert consumer_call["shortterm_profile"] == (
        policy["shortterm"]["effective_profile"]
    )
    assert consumer_call["shortterm_profile"]["minimum_total_score"] == 55.0
    assert (
        consumer_call["active_allocation_parameters"]["orders_ready"]
        is True
    )


def test_current_session_daily_policy_overlays_consumers_but_keeps_weekly_anchor(
    tmp_path: Path,
) -> None:
    service = _service()
    profile = _runtime_profile(
        shortterm_updates={"minimum_total_score": 55.0}
    )
    profile_path = tmp_path / "active.json"
    write_runtime_profile_atomic(profile, path=profile_path)

    with patch.object(
        web_shell_service,
        "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH",
        profile_path,
    ):
        result = service.optimize_candidate_weights_before_market()

    state = service.state_store.load()
    policy = state["premarket_parameter_policy"]
    context = service._runtime_context_for_consumers(state)

    assert result["ok"] is True
    assert context["runtime_profile"] == profile
    assert context["profile_fingerprint"] == profile["profile_fingerprint"]
    assert context["candidate_score_source"] == (
        web_shell_service._runtime_parameter_context(profile)[
            "candidate_score_source"
        ]
    )
    assert context["weekly_shortterm_profile"] == lane_profile(
        profile,
        "shortterm",
    )
    assert context["weekly_longterm_profile"] == lane_profile(
        profile,
        "longterm",
    )
    assert context["shortterm_profile"] == (
        policy["shortterm"]["effective_profile"]
    )
    assert context["longterm_profile"] == (
        policy["longterm"]["effective_profile"]
    )
    assert context["premarket_parameter_policy_id"] == policy["policy_id"]
    assert context["daily_overlay_fingerprint"] == (
        policy["daily_overlay"]["overlay_fingerprint"]
    )
    assert context["daily_overlay_provenance"] == (
        policy["daily_overlay"]["provenance"]
    )

    stale_state = deepcopy(state)
    stale_state["premarket_parameter_policy"]["session_date"] = (
        web_shell_service._now_kst().date() - timedelta(days=1)
    ).isoformat()
    stale_context = service._runtime_context_for_consumers(stale_state)
    assert "premarket_parameter_policy_id" not in stale_context
    assert stale_context["shortterm_profile"] == lane_profile(
        profile,
        "shortterm",
    )


def test_premarket_finalization_uses_positions_and_working_buy_notional(
    tmp_path: Path,
) -> None:
    service = _service()
    service.position_service = SimpleNamespace(
        list_positions=lambda: [
            {
                "code": "005930",
                "qty": 10,
                "avg_price": 90_000,
                "current_price": 100_000,
            }
        ]
    )
    service.order_store = SimpleNamespace(
        list_pending=lambda _limit: [
            {
                "action": "BUY",
                "status": "SUBMITTED",
                "remaining_qty": 2,
                "submitted_price": 110_000,
            },
            {
                "action": "SELL",
                "status": "SUBMITTED",
                "remaining_qty": 3,
                "submitted_price": 120_000,
            },
        ]
    )
    profile_path = tmp_path / "active.json"
    write_runtime_profile_atomic(_runtime_profile(), path=profile_path)

    with patch.object(
        web_shell_service,
        "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH",
        profile_path,
    ):
        result = service.optimize_candidate_weights_before_market()

    assert result["ok"] is True
    allocation = service.execution_service.calls[-1][
        "active_allocation_parameters"
    ]
    assert allocation["current_invested_notional_krw"] == 1_000_000.0
    assert allocation["pending_buy_notional_krw"] == 220_000.0
    assert allocation["committed_exposure_krw"] == 1_220_000.0
    assert allocation["target_gap_krw"] >= 0.0
    assert allocation["orders_ready"] is True


def test_unknown_working_buy_notional_fails_conservatively_to_equity() -> None:
    value = web_shell_service._conservative_pending_buy_notional_krw(
        [
            {
                "action": "BUY",
                "status": "SUBMITTED",
                "remaining_qty": 1,
            }
        ],
        unknown_order_fallback_krw=20_000_000,
    )

    assert value == 20_000_000.0


def test_failed_pending_lookup_and_unvalued_position_fail_conservatively() -> None:
    assert web_shell_service._conservative_pending_buy_notional_krw(
        None,
        unknown_order_fallback_krw=20_000_000,
    ) == 20_000_000.0
    assert web_shell_service._conservative_invested_notional_krw(
        [{"code": "005930", "qty": 10}],
        unknown_position_fallback_krw=20_000_000,
    ) == 20_000_000.0
    assert web_shell_service._conservative_invested_notional_krw(
        ["malformed"],
        unknown_position_fallback_krw=20_000_000,
    ) == 20_000_000.0
    assert web_shell_service._conservative_pending_buy_notional_krw(
        [{"status": "SUBMITTED", "remaining_qty": 1}, "malformed"],
        unknown_order_fallback_krw=20_000_000,
    ) == 20_000_000.0


def test_runtime_shortterm_profile_preserves_zero_buy_count_brakes() -> None:
    bounded = web_shell_service._bounded_runtime_shortterm_profile(
        {
            "maximum_positions": 0,
            "maximum_new_buys_per_day": 0,
            "maximum_new_buys_per_cycle": 0,
        }
    )

    assert bounded["maximum_positions"] == 1
    assert bounded["maximum_new_buys_per_day"] == 0
    assert bounded["maximum_new_buys_per_cycle"] == 0


def test_premarket_finalization_treats_none_pending_snapshot_as_unknown(
    tmp_path: Path,
) -> None:
    service = _service()
    service.order_store = SimpleNamespace(list_pending=lambda _limit: None)
    profile_path = tmp_path / "active.json"
    write_runtime_profile_atomic(_runtime_profile(), path=profile_path)

    with patch.object(
        web_shell_service,
        "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH",
        profile_path,
    ):
        result = service.optimize_candidate_weights_before_market()

    assert result["ok"] is True
    allocation = service.execution_service.calls[-1][
        "active_allocation_parameters"
    ]
    assert allocation["pending_buy_notional_krw"] == 20_000_000.0
    assert allocation["target_gap_krw"] == 0.0
    assert allocation["daily_new_buy_soft_krw"] == 0.0
    assert allocation["daily_new_buy_hard_krw"] == 0.0


def test_stored_preview_allocation_is_recapped_for_current_committed_exposure() -> None:
    refreshed = web_shell_service._overlay_conservative_allocation_gap(
        {
            "target_exposure_krw": 3_000_000,
            "exposure_ceiling_krw": 4_000_000,
            "ramp_sessions": 60,
            "daily_new_buy_soft_krw": 50_000,
            "daily_new_buy_hard_krw": 800_000,
        },
        account_equity_krw=20_000_000,
        current_invested_notional_krw=2_900_000,
        pending_buy_notional_krw=80_000,
    )

    assert refreshed["committed_exposure_krw"] == 2_980_000.0
    assert refreshed["target_gap_krw"] == 20_000.0
    assert refreshed["daily_new_buy_soft_krw"] == pytest.approx(333.3333)
    assert refreshed["daily_new_buy_hard_krw"] == 20_000.0
    assert refreshed["daily_turnover_buy_cap_krw"] == 20_000.0


def test_candidate_cache_refreshes_when_daily_policy_identity_changes(
    tmp_path: Path,
) -> None:
    service = _service()
    profile = _runtime_profile(
        shortterm_updates={"minimum_total_score": 55.0}
    )
    profile_path = tmp_path / "active.json"
    write_runtime_profile_atomic(profile, path=profile_path)
    service._active_runtime_snapshot_path = lambda: Path("test.json")
    service._snapshot_source_kind = lambda _path: "default"
    calls = 0

    def _rows(**_kwargs):
        nonlocal calls
        calls += 1
        return [_candidate(code="000001", rs_score=70.0, pattern_score=70.0)]

    with (
        patch.object(
            web_shell_service,
            "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH",
            profile_path,
        ),
        patch.object(
            web_shell_service,
            "get_snapshot_meta",
            return_value={
                "scanned_at": web_shell_service._now_iso(),
                "signal_counts": {"BULLISH_CANDIDATE": 1},
            },
        ),
        patch.object(
            web_shell_service,
            "get_top_recommendations",
            side_effect=_rows,
        ),
    ):
        service.optimize_candidate_weights_before_market()
        first = service._load_candidate_snapshot(force=True)
        state = service.state_store.load()
        second_policy = deepcopy(state["premarket_parameter_policy"])
        second_policy["policy_id"] = hashlib.sha256(
            b"second-daily-policy"
        ).hexdigest()
        second_policy["shortterm"]["effective_profile"][
            "minimum_total_score"
        ] += 0.5
        second_policy["effective"]["shortterm_profile"] = deepcopy(
            second_policy["shortterm"]["effective_profile"]
        )
        overlay_without_fingerprint = {
            key: deepcopy(value)
            for key, value in second_policy["daily_overlay"].items()
            if key != "overlay_fingerprint"
        }
        overlay_without_fingerprint["status"] = "ready_recalculated"
        second_policy["daily_overlay"] = overlay_without_fingerprint
        second_policy["daily_overlay"]["overlay_fingerprint"] = (
            hashlib.sha256(
                json.dumps(
                    overlay_without_fingerprint,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8")
            ).hexdigest()
        )
        state["premarket_parameter_policy"] = second_policy
        service.state_store.save(state)

        second = service._load_candidate_snapshot(force=False)

    assert calls == 2
    assert first["premarket_parameter_policy_id"] != (
        second["premarket_parameter_policy_id"]
    )
    assert first["daily_overlay_fingerprint"] != (
        second["daily_overlay_fingerprint"]
    )
    assert second["candidates"][0]["minimum_total_score"] == (
        first["candidates"][0]["minimum_total_score"] + 0.5
    )


def test_manual_outer_weights_are_rejected_and_user_max_penalty_stays_shadowed(
    tmp_path: Path,
) -> None:
    service = _service()
    profile = _runtime_profile()
    profile_path = tmp_path / "active.json"
    write_runtime_profile_atomic(profile, path=profile_path)

    with patch.object(
        web_shell_service,
        "_ACTIVE_RUNTIME_PARAMETER_PROFILE_PATH",
        profile_path,
    ):
        with pytest.raises(
            ValueError,
            match="Manual recommendation score weights are disabled",
        ):
            service.refresh_candidate_scan(
                score_weights={
                    "rs": 30.0,
                    "pattern": 60.0,
                    "quality": 10.0,
                }
            )

        service._refresh_scan_before_real_start_if_needed = (
            lambda **_kwargs: {"ok": True, "reason": "test"}
        )
        service._load_candidate_snapshot = lambda **_kwargs: {
            "scanned_at": web_shell_service._now_iso(),
            "candidate_count": 0,
        }
        result = service.refresh_candidate_scan(
            anomaly_risk_weights={"max_penalty": 7.0}
        )

    state = service.state_store.load()
    profile_anomaly = lane_profile(profile, "shortterm")[
        "anomaly_parameters"
    ]
    assert result["ok"] is True
    assert state["anomaly_risk_weights"] == {"max_penalty": 0.0}
    assert {
        key: value
        for key, value in state["active_anomaly_parameters"].items()
        if key != "max_penalty"
    } == profile_anomaly


def test_runtime_profile_parameters_reach_actual_scan_service_constructors() -> None:
    shortterm = lane_profile(_runtime_profile(), "shortterm")
    # Daily lead/lag internals are fixed; legacy RS parameters are not a
    # runtime constructor override. Legacy setup context stays fixed; quality is configurable.
    shortterm["quality_parameters"] = {
        **shortterm["quality_parameters"],
        "atr_weight": 30.0,
    }
    profile = _runtime_profile(shortterm_updates=shortterm)
    service = _service()
    service._activate_runtime_parameter_profile(profile)
    service.client = SimpleNamespace(is_connected=lambda: True)
    captured: dict = {}

    class _Collector:
        def __init__(self, _client) -> None:
            pass

        def build_default_universe(self):
            return [SimpleNamespace(code="000001")]

    def _rs_service(*args):
        captured["rs"] = args
        return SimpleNamespace()

    def _recommendation_service(**kwargs):
        captured["quality"] = kwargs["quality_scoring_parameters"]
        return SimpleNamespace()

    def _scan_service(*_args, **kwargs):
        captured["pattern"] = kwargs["pattern_scoring_parameters"]
        raise RuntimeError("constructor-capture-complete")

    with (
        patch.object(web_shell_service, "MarketDataCollector", _Collector),
        patch.object(web_shell_service, "RSService", _rs_service),
        patch.object(
            web_shell_service,
            "RecommendationService",
            _recommendation_service,
        ),
        patch.object(web_shell_service, "ScanService", _scan_service),
        patch.object(
            web_shell_service,
            "load_anomaly_risk_by_code",
            return_value={},
        ),
        pytest.raises(RuntimeError, match="constructor-capture-complete"),
    ):
        service._run_real_scan_with_existing_session()

    assert captured["rs"] == ()
    assert captured["pattern"] == shortterm["pattern_parameters"]
    assert captured["quality"]["atr_weight"] == 30.0


def test_outer_and_quality_profile_mutation_changes_candidate_ranking() -> None:
    service = _service()
    default_profile = build_checked_in_runtime_profile(
        session_date=web_shell_service._now_kst().date(),
        generated_at=web_shell_service._now_iso(),
    )
    pattern_heavy = _runtime_profile(
        shortterm_updates={
            "outer_weights": {
                "lead_lag": 30.0,
                "chart_type": 15.0,
                "trend_structure": 35.0,
                "quality": 20.0,
            },
            "quality_parameters": {
                **lane_profile(default_profile, "shortterm")[
                    "quality_parameters"
                ],
                "score_max": 80.0,
            },
        }
    )
    service._active_runtime_snapshot_path = lambda: Path("test.json")
    service._snapshot_source_kind = lambda _path: "default"

    def _rows(**_kwargs):
        lead = _candidate(code="RS", rs_score=100.0, pattern_score=20.0)
        trend = _candidate(code="PATTERN", rs_score=10.0, pattern_score=90.0)
        lead.pattern_name = "NONE"
        lead.slope20, lead.slope60, lead.gap20, lead.gap60 = 0.0, 0.0, -20.0, -20.0
        lead.ma20_slope, lead.ma60_slope = 0.0, 0.0
        lead.pullback20, lead.rebound20 = 0.0, 0.0
        trend.pattern_name = "TIGHT_BASE"
        trend.slope20, trend.slope60, trend.gap20, trend.gap60 = 0.20, 0.12, 1.5, 2.0
        trend.ma20_slope, trend.ma60_slope = 0.20, 0.12
        trend.pullback20, trend.rebound20 = 8.0, 15.0
        return [lead, trend]

    with (
        patch.object(
            web_shell_service,
            "get_snapshot_meta",
            return_value={
                "scanned_at": web_shell_service._now_iso(),
                "signal_counts": {"BULLISH_CANDIDATE": 2},
            },
        ),
        patch.object(
            web_shell_service,
            "get_top_recommendations",
            side_effect=_rows,
        ),
    ):
        service._activate_runtime_parameter_profile(default_profile)
        default_snapshot = service._load_candidate_snapshot(force=True)
        service._activate_runtime_parameter_profile(pattern_heavy)
        mutated_snapshot = service._load_candidate_snapshot(force=True)

    assert default_snapshot["candidates"][0]["code"] == "RS"
    assert mutated_snapshot["candidates"][0]["code"] == "PATTERN"
    assert (
        mutated_snapshot["runtime_parameter_profile_fingerprint"]
        == pattern_heavy["profile_fingerprint"]
    )


def test_runtime_anomaly_internals_and_trade_thresholds_are_effective() -> None:
    base_profile = _runtime_profile()
    base_short = lane_profile(base_profile, "shortterm")
    mutated_parameters = deepcopy(base_short["anomaly_parameters"])
    mutated_parameters["short_window_weights"] = {
        "short_today": 100.0,
        "short_5d": 0.0,
        "short_20d": 0.0,
    }
    profile = _runtime_profile(
        shortterm_updates={
            "anomaly_parameters": mutated_parameters,
            "minimum_total_score": 54.0,
            "minimum_risk_reward": 1.5,
            "wait_now_tolerance_pct": 2.0,
        }
    )
    context = web_shell_service._runtime_parameter_context(profile)
    rows = {
        "000001": {
            "short_trade_ratio": 35.0,
            "short_trade_ratio_5d": 0.0,
            "short_trade_ratio_20d": 0.0,
            "loan_change_5d_pct": 0.0,
        }
    }
    base = web_shell_service._apply_runtime_anomaly_parameters(
        rows,
        anomaly_parameters=base_short["anomaly_parameters"],
        anomaly_risk_weights={"max_penalty": base_short["max_penalty"]},
    )
    mutated = web_shell_service._apply_runtime_anomaly_parameters(
        rows,
        anomaly_parameters=context["anomaly_parameters"],
        anomaly_risk_weights=context["anomaly_risk_weights"],
    )

    row = _candidate(code="000001", rs_score=60.0, pattern_score=60.0)
    row.total_score = 54.5
    candidate = web_shell_service._autotrade_candidate_to_dict(
        row,
        minimum_total_score=54.0,
        minimum_risk_reward=1.5,
        wait_now_tolerance_pct=2.0,
    )
    runtime_payload = {
        **candidate,
        "effective_current_price": 101.5,
        "entry_min": 99.0,
        "entry_max": 100.0,
        "execution_status": "wait",
    }

    assert mutated["000001"]["anomaly_risk_score"] > (
        base["000001"]["anomaly_risk_score"]
    )
    assert candidate["block_reason"] is None
    assert candidate["minimum_total_score"] == 54.0
    assert candidate["minimum_risk_reward"] == 1.5
    assert candidate["wait_now_tolerance_pct"] == 2.0
    assert (
        web_shell_service.WebShellService._runtime_execution_status(
            _service(),
            runtime_payload,
        )
        == "now"
    )


def test_runtime_profile_trade_values_are_bounded_before_all_consumers() -> None:
    profile = _runtime_profile(
        shortterm_updates={
            "minimum_total_score": 1.0,
            "minimum_risk_reward": 0.1,
            "wait_now_tolerance_pct": 99.0,
            "maximum_positions": 99,
            "maximum_new_buys_per_day": 99,
            "maximum_new_buys_per_cycle": 99,
        }
    )

    context = web_shell_service._runtime_parameter_context(profile)

    assert context["shortterm_profile"]["minimum_total_score"] == 50.0
    assert context["shortterm_profile"]["minimum_risk_reward"] == 1.5
    assert context["shortterm_profile"]["wait_now_tolerance_pct"] == 1.0
    assert context["shortterm_profile"]["maximum_positions"] == 24
    assert context["shortterm_profile"]["maximum_new_buys_per_day"] == 8
    assert context["shortterm_profile"]["maximum_new_buys_per_cycle"] == 4


def test_active_paths_contain_no_manual_or_public_policy_authority() -> None:
    source = Path(web_shell_service.__file__).read_text(encoding="utf-8")
    forbidden = (
        "KIWOM_OPERATOR_APPROVED_3M_WEIGHT_OVERRIDE",
        "operator_approved_auto_3m",
        "operator_manual_override",
        "_candidate_weight_public_policy_for_result",
        "_candidate_weight_result_is_operator_approved_3m_override",
    )

    assert all(token not in source for token in forbidden)
