from __future__ import annotations

import hashlib
import importlib.util
import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "live_deploy_control.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("live_deploy_control_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_policy(module, path: Path, *, weights: dict[str, float], codes: list[str]) -> dict:
    observed = datetime.now(module.KST)
    session_date = observed.date().isoformat()
    fingerprint = hashlib.sha256("\n".join(sorted(codes)).encode("ascii")).hexdigest()
    identity = {
        "window": "3m",
        "base_id": "a" * 64,
        "membership_fingerprint": fingerprint,
        "selected_weights": weights,
    }
    payload = {
        "schema_version": 1,
        "policy_id": hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest(),
        "window": "3m",
        "generated_at": observed.astimezone(timezone.utc).isoformat(),
        "session_date": session_date,
        "automatic_daily_apply": True,
        "selected_weights": weights,
        "operator_override_required": True,
        "risk_acceptance": module.EXPECTED_RISK_ACCEPTANCE,
        "meta": {
            "universe_id": module.TRADABLE_CORE_ID,
            "universe_count": len(codes),
            "membership_mode": "current_core_replayed",
            "selection_mode": "date_local_full_universe",
            "signal_price_cutoff": "close",
            "simulation_logic_version": "shortterm-pit-next-open-v1",
            "rs_scoring_version": "group-laggard-follow-pit-v1",
            "anomaly_history_mode": "unavailable_not_scored",
            "price_basis": "next_session_open",
            "fees_slippage_included": False,
            "base_id": "a" * 64,
            "membership_fingerprint": fingerprint,
            "snapshot_scanned_at": observed.isoformat(),
        },
    }
    path.write_text(json.dumps(payload, separators=(",", ":")) + "\n", encoding="utf-8")
    return payload


def test_policy_identity_is_stable_across_generation_times(tmp_path: Path) -> None:
    module = _load_module()
    codes = [f"{index:06d}" for index in range(1, 901)]
    policy_path = tmp_path / "candidate-weight-policy.json"
    policy = _write_policy(
        module,
        policy_path,
        weights={"rs": 50.0, "pattern": 35.0, "quality": 15.0},
        codes=codes,
    )

    regenerated = {
        **policy,
        "generated_at": "2026-07-29T00:10:00+00:00",
        "session_date": "2026-07-29",
    }

    assert module._policy_identity(policy) == module._policy_identity(regenerated)
    assert hashlib.sha256(
        json.dumps(
            module._policy_identity(regenerated),
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest() == policy["policy_id"]


def test_policy_rejects_non_current_kst_generation(tmp_path: Path) -> None:
    module = _load_module()
    codes = [f"{index:06d}" for index in range(1, 901)]
    policy_path = tmp_path / "candidate-weight-policy.json"
    policy = _write_policy(
        module,
        policy_path,
        weights={"rs": 50.0, "pattern": 35.0, "quality": 15.0},
        codes=codes,
    )
    policy["generated_at"] = "2026-07-27T23:20:00+00:00"
    policy["session_date"] = "2026-07-28"
    policy_path.write_text(json.dumps(policy, separators=(",", ":")) + "\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="session date differs"):
        module._load_policy(
            policy_path,
            expected_sha256=None,
            expected_policy_id=policy["policy_id"],
            session_date=date(2026, 7, 29),
            now=datetime.fromisoformat("2026-07-29T08:30:00+09:00"),
        )


def test_pause_control_requires_confirmed_state() -> None:
    module = _load_module()
    module._request_json = lambda *_args, **_kwargs: {
        "new_buys_paused": True,
        "new_buys_paused_reason": "deploy",
        "new_buys_paused_updated_at": "2026-07-29T11:00:00+09:00",
    }

    result = module.set_new_buys_pause(
        base_url="http://trading-api:8200",
        enabled=True,
        reason="deploy",
        timeout=30,
    )

    assert result["ok"] is True
    assert result["enabled"] is True


def test_pause_control_fails_closed_on_unconfirmed_state() -> None:
    module = _load_module()
    module._request_json = lambda *_args, **_kwargs: {"new_buys_paused": False}

    with pytest.raises(RuntimeError, match="did not confirm"):
        module.set_new_buys_pause(
            base_url="http://trading-api:8200",
            enabled=True,
            reason="deploy",
            timeout=30,
        )


def test_apply_3m_weights_validates_policy_and_cycle_boundary(tmp_path: Path) -> None:
    module = _load_module()
    weights = {"rs": 30.0, "pattern": 55.0, "quality": 15.0}
    codes = [f"{index:06d}" for index in range(1, 901)]
    policy_path = tmp_path / "candidate-weight-policy.json"
    policy = _write_policy(module, policy_path, weights=weights, codes=codes)
    policy_sha256 = hashlib.sha256(policy_path.read_bytes()).hexdigest()
    base_id = policy["meta"]["base_id"]
    fingerprint = policy["meta"]["membership_fingerprint"]
    optimization = {
        "ok": True,
        "window": "3m",
        "candidate_score_source": module.EXPECTED_SOURCE,
        "risk_acceptance": module.EXPECTED_RISK_ACCEPTANCE,
        "selected_weights": weights,
        "base_id": base_id,
        "membership_fingerprint": fingerprint,
        "universe_count": len(codes),
    }
    state = {
        "candidate_score_source": module.EXPECTED_SOURCE,
        "last_candidate_weight_optimization_status": "ok",
        "candidate_score_weights": weights,
        "pending_candidate_score_weights": None,
        "candidate_score_weights_applied_at": f"{policy['session_date']}T08:20:00+09:00",
        "engine_state": "RUNNING",
        "last_candidate_weight_optimization_result": {
            "base_id": base_id,
            "membership_fingerprint": fingerprint,
            "universe_count": len(codes),
            "risk_acceptance": module.EXPECTED_RISK_ACCEPTANCE,
        },
    }
    calls: list[str] = []

    def fake_request(_base_url: str, path: str, **_kwargs):
        calls.append(path)
        return optimization if path.endswith("premarket/weights") else state

    module._request_json = fake_request
    result = module.apply_3m_weights(
        base_url="http://trading-api:8200",
        request_timeout=1900,
        wait_seconds=1,
        poll_seconds=1,
        policy_path=policy_path,
        expected_policy_sha256=policy_sha256,
        expected_policy_id=policy["policy_id"],
        session_date=date.fromisoformat(policy["session_date"]),
    )

    assert result["ok"] is True
    assert result["selected_weights"] == weights
    assert calls == ["/api/autotrade/premarket/weights", "/api/autotrade/state"]


def test_apply_3m_weights_rejects_wrong_source(tmp_path: Path) -> None:
    module = _load_module()
    codes = [f"{index:06d}" for index in range(1, 901)]
    policy_path = tmp_path / "candidate-weight-policy.json"
    policy = _write_policy(module, policy_path, weights={"rs": 30.0, "pattern": 55.0, "quality": 15.0}, codes=codes)
    policy_sha256 = hashlib.sha256(policy_path.read_bytes()).hexdigest()
    module._request_json = lambda *_args, **_kwargs: {
        "ok": True,
        "window": "3m",
        "candidate_score_source": "operator_manual_override",
        "risk_acceptance": module.EXPECTED_RISK_ACCEPTANCE,
        "selected_weights": {"rs": 30.0, "pattern": 55.0, "quality": 15.0},
    }

    with pytest.raises(RuntimeError, match="recurring source"):
        module.apply_3m_weights(
            base_url="http://trading-api:8200",
            request_timeout=1,
            wait_seconds=0,
            poll_seconds=1,
            policy_path=policy_path,
            expected_policy_sha256=policy_sha256,
            expected_policy_id=policy["policy_id"],
            session_date=date.fromisoformat(policy["session_date"]),
        )


def test_freeze_execution_authority_writes_exact_private_env_artifact(tmp_path: Path) -> None:
    module = _load_module()
    codes = [f"{index:06d}" for index in range(1, 901)]
    snapshot_path = tmp_path / "scan-snapshot.json"
    snapshot_path.write_text(json.dumps({"rows": [{"code": code} for code in reversed(codes)]}), encoding="utf-8")
    policy_path = tmp_path / "candidate-weight-policy.json"
    policy = _write_policy(module, policy_path, weights={"rs": 50.0, "pattern": 35.0, "quality": 15.0}, codes=codes)
    output_path = tmp_path / "kiwoom.rest.execution.allowlist.env"

    result = module.freeze_execution_authority(
        snapshot_path=snapshot_path,
        policy_path=policy_path,
        output_env_path=output_path,
        commit="f" * 40,
        session_date=date.fromisoformat(policy["session_date"]),
    )

    artifact = output_path.read_text(encoding="utf-8")
    assert result["allowlist_count"] == 900
    assert result["allowlist_fingerprint"] == policy["meta"]["membership_fingerprint"]
    assert f"KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST={','.join(codes)}" in artifact
    assert f"KSTOCK_CANDIDATE_WEIGHT_POLICY_ID={policy['policy_id']}" in artifact
    assert "KIWOM_CANDIDATE_WEIGHT_WINDOW=3m" in artifact
