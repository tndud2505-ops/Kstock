from __future__ import annotations

import hashlib
import importlib.util
import json
from datetime import datetime
from pathlib import Path

import pytest

from domains.strategy_parameters.runtime_profile import (
    build_checked_in_runtime_profile,
)


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "live_deploy_control.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("live_deploy_control_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_scheduler_status(
    path: Path,
    *,
    now: datetime,
    next_premarket: datetime,
    last_premarket: dict | None = None,
) -> None:
    path.write_text(
        json.dumps(
            {
                "scheduler": "linux_trading_scheduler",
                "status": "running",
                "ok": True,
                "heartbeat_at": now.isoformat(),
                "autotrade_enabled": True,
                "next_events": {
                    "premarket_weights": next_premarket.isoformat(),
                },
                "last_premarket_weights": last_premarket,
            }
        ),
        encoding="utf-8",
    )


def _write_fallback_profile(path: Path, *, now: datetime) -> dict:
    profile = build_checked_in_runtime_profile(
        session_date=now.date(),
        generated_at=now,
        fallback_reasons=["automatic_validation_not_passed"],
    )
    path.write_text(json.dumps(profile), encoding="utf-8")
    return profile


def test_pause_control_requires_confirmed_state() -> None:
    module = _load_module()
    module._request_json = lambda *_args, **_kwargs: {
        "new_buys_paused": True,
        "new_buys_paused_reason": "deploy",
        "new_buys_paused_updated_at": "2026-07-31T11:00:00+09:00",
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


def test_current_session_requires_and_verifies_atomic_profile(tmp_path: Path) -> None:
    module = _load_module()
    now = datetime.fromisoformat("2026-07-31T10:00:00+09:00")
    status_path = tmp_path / "scheduler.json"
    profile_path = tmp_path / "active-profile.json"
    profile = _write_fallback_profile(profile_path, now=now)
    _write_scheduler_status(
        status_path,
        now=now,
        next_premarket=datetime.fromisoformat("2026-08-03T08:20:00+09:00"),
        last_premarket={
            "ok": True,
            "at": "2026-07-31T08:20:00+09:00",
            "status": "ready",
            "profile_fingerprint": profile["profile_fingerprint"],
            "fallback_used": True,
        },
    )

    result = module.verify_automatic_premarket(
        scheduler_status_path=status_path,
        active_profile_path=profile_path,
        premarket_at="08:20",
        market_close_at="15:30",
        wait_seconds=0,
        poll_seconds=0.2,
        heartbeat_max_age_seconds=180,
        now=now,
    )

    assert result["ok"] is True
    assert result["mode"] == "current_profile_verified"
    assert result["profile_status"] == "fallback_applied"
    assert result["simulation_invoked"] is False


def test_current_session_rejects_partial_lane_metadata(tmp_path: Path) -> None:
    module = _load_module()
    now = datetime.fromisoformat("2026-07-31T10:00:00+09:00")
    status_path = tmp_path / "scheduler.json"
    profile_path = tmp_path / "active-profile.json"
    profile = _write_fallback_profile(profile_path, now=now)
    profile["fallback_lanes"] = ["shortterm"]
    profile_path.write_text(json.dumps(profile), encoding="utf-8")
    _write_scheduler_status(
        status_path,
        now=now,
        next_premarket=datetime.fromisoformat("2026-08-03T08:20:00+09:00"),
        last_premarket={
            "ok": True,
            "at": "2026-07-31T08:20:00+09:00",
            "status": "ready",
            "profile_fingerprint": profile["profile_fingerprint"],
            "fallback_used": True,
        },
    )

    with pytest.raises(RuntimeError, match="profile validation failed"):
        module.verify_automatic_premarket(
            scheduler_status_path=status_path,
            active_profile_path=profile_path,
            premarket_at="08:20",
            market_close_at="15:30",
            wait_seconds=0,
            poll_seconds=0.2,
            heartbeat_max_age_seconds=180,
            now=now,
        )


def test_current_session_rejects_scheduler_profile_mismatch(tmp_path: Path) -> None:
    module = _load_module()
    now = datetime.fromisoformat("2026-07-31T10:00:00+09:00")
    status_path = tmp_path / "scheduler.json"
    profile_path = tmp_path / "active-profile.json"
    _write_fallback_profile(profile_path, now=now)
    _write_scheduler_status(
        status_path,
        now=now,
        next_premarket=datetime.fromisoformat("2026-08-03T08:20:00+09:00"),
        last_premarket={
            "ok": True,
            "at": "2026-07-31T08:20:00+09:00",
            "status": "ready",
            "profile_fingerprint": "f" * 64,
            "fallback_used": True,
        },
    )

    with pytest.raises(RuntimeError, match="does not match"):
        module.verify_automatic_premarket(
            scheduler_status_path=status_path,
            active_profile_path=profile_path,
            premarket_at="08:20",
            market_close_at="15:30",
            wait_seconds=0,
            poll_seconds=0.2,
            heartbeat_max_age_seconds=180,
            now=now,
        )


@pytest.mark.parametrize(
    ("now_text", "next_text"),
    [
        ("2026-07-31T07:00:00+09:00", "2026-07-31T08:20:00+09:00"),
        ("2026-07-31T16:00:00+09:00", "2026-08-03T08:20:00+09:00"),
        ("2026-08-01T10:00:00+09:00", "2026-08-03T08:20:00+09:00"),
    ],
)
def test_outside_session_verifies_next_premarket_without_running_simulation(
    tmp_path: Path,
    now_text: str,
    next_text: str,
) -> None:
    module = _load_module()
    now = datetime.fromisoformat(now_text)
    status_path = tmp_path / "scheduler.json"
    _write_scheduler_status(
        status_path,
        now=now,
        next_premarket=datetime.fromisoformat(next_text),
    )

    result = module.verify_automatic_premarket(
        scheduler_status_path=status_path,
        active_profile_path=tmp_path / "not-required.json",
        premarket_at="08:20",
        market_close_at="15:30",
        wait_seconds=0,
        poll_seconds=0.2,
        heartbeat_max_age_seconds=180,
        now=now,
    )

    assert result["mode"] == "next_premarket_scheduled"
    assert result["simulation_invoked"] is False


def test_automatic_premarket_rejects_stale_scheduler(tmp_path: Path) -> None:
    module = _load_module()
    now = datetime.fromisoformat("2026-07-31T07:00:00+09:00")
    status_path = tmp_path / "scheduler.json"
    _write_scheduler_status(
        status_path,
        now=datetime.fromisoformat("2026-07-31T06:50:00+09:00"),
        next_premarket=datetime.fromisoformat("2026-07-31T08:20:00+09:00"),
    )

    with pytest.raises(RuntimeError, match="heartbeat is stale"):
        module.verify_automatic_premarket(
            scheduler_status_path=status_path,
            active_profile_path=tmp_path / "not-required.json",
            premarket_at="08:20",
            market_close_at="15:30",
            wait_seconds=0,
            poll_seconds=0.2,
            heartbeat_max_age_seconds=180,
            now=now,
        )


def test_freeze_execution_authority_writes_allowlist_and_commit_only(
    tmp_path: Path,
) -> None:
    module = _load_module()
    codes = [f"{index:06d}" for index in range(1, 901)]
    snapshot_path = tmp_path / "scan-snapshot.json"
    snapshot_path.write_text(
        json.dumps({"rows": [{"code": code} for code in reversed(codes)]}),
        encoding="utf-8",
    )
    output_path = tmp_path / "kiwoom.rest.execution.allowlist.env"

    result = module.freeze_execution_authority(
        snapshot_path=snapshot_path,
        output_env_path=output_path,
        commit="f" * 40,
    )

    artifact = output_path.read_text(encoding="utf-8")
    fingerprint = hashlib.sha256("\n".join(codes).encode("ascii")).hexdigest()
    assert result["allowlist_count"] == 900
    assert result["allowlist_fingerprint"] == fingerprint
    assert f"KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST={','.join(codes)}" in artifact
    assert "KIWOOM_REST_TRADING_ALLOWLIST_SOURCE_COMMIT=" + "f" * 40 in artifact
    assert "CANDIDATE_WEIGHT" not in artifact
    assert "POLICY" not in artifact
    assert len(artifact.strip().splitlines()) == 5
