from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from domains.strategy_parameters.promotion_policy import (
    canonical_fingerprint,
    write_json_atomic,
)
from domains.strategy_parameters.weekly_search_catchup import (
    KST,
    WeeklySearchCatchupCoordinator,
    WeeklySearchCatchupPolicy,
    assess_weekly_parameter_artifact,
)


EVIDENCE_FINGERPRINT = "e" * 64


def _write_valid_weekly_artifact(
    root: Path,
    *,
    weekly_search_date: str = "2026-08-02",
    evidence_fingerprint: str = EVIDENCE_FINGERPRINT,
    simulation_status: str = "needs_evidence",
    orders_authorized: bool = False,
) -> tuple[Path, Path]:
    artifact_core = {
        "status": "rejected",
        "promotion_allowed": False,
        "live_apply_allowed": False,
        "blockers": [{"code": "evidence_not_mature"}],
        "auto_live_blockers": [{"code": "evidence_not_mature"}],
        "safety": {
            "orders_authorized": orders_authorized,
            "broker_gates_bypassed": False,
            "forced_buy_enabled": False,
            "anomaly_forced_sell_enabled": False,
        },
    }
    artifact = {
        **artifact_core,
        "artifact_fingerprint": canonical_fingerprint(artifact_core),
    }
    report = {
        "status": "needs_evidence",
        "scheduler_simulation_status": simulation_status,
        "scheduler_weekly_search_date": weekly_search_date,
        "scheduler_refresh_mode": "weekly_precomputed",
        "scheduler_inputs": {
            "evidence_fingerprint": evidence_fingerprint,
        },
        "scheduler_input_builder": {"status": "complete"},
        "promotion_artifact": artifact,
    }
    report_path = root / "trading_parameter_harness_latest.json"
    artifact_path = root / "trading_parameter_promotion_latest.json"
    write_json_atomic(report_path, report)
    write_json_atomic(artifact_path, artifact)
    return report_path, artifact_path


def _coordinator(
    root: Path,
    *,
    policy: WeeklySearchCatchupPolicy | None = None,
) -> WeeklySearchCatchupCoordinator:
    return WeeklySearchCatchupCoordinator(
        state_root=root / "catchup-state",
        policy=policy,
    )


def _claim(
    coordinator: WeeklySearchCatchupCoordinator,
    *,
    now: datetime,
    report_path: Path,
    artifact_path: Path,
    owner_id: str = "scheduler-a",
    trading_day: bool = True,
) -> dict:
    return coordinator.claim(
        now=now,
        trading_day=trading_day,
        expected_evidence_fingerprint=EVIDENCE_FINGERPRINT,
        report_path=report_path,
        promotion_artifact_path=artifact_path,
        owner_id=owner_id,
    )


def test_sunday_fresh_valid_result_skips_monday_catchup(tmp_path: Path) -> None:
    report_path, artifact_path = _write_valid_weekly_artifact(tmp_path)
    result = _claim(
        _coordinator(tmp_path),
        now=datetime(2026, 8, 3, 5, 40, tzinfo=KST),
        report_path=report_path,
        artifact_path=artifact_path,
    )

    assert result["launch"] is False
    assert result["status"] == "complete"
    assert result["state"]["completion_reason"] == "fresh_weekly_artifact_reused"
    assert result["fallback_available"] is True
    assert not any(result["authority"].values())


def test_missing_artifact_is_pending_before_window_then_claimed_once(
    tmp_path: Path,
) -> None:
    report_path = tmp_path / "missing-report.json"
    artifact_path = tmp_path / "missing-artifact.json"
    coordinator = _coordinator(tmp_path)

    pending = _claim(
        coordinator,
        now=datetime(2026, 8, 3, 5, 30, tzinfo=KST),
        report_path=report_path,
        artifact_path=artifact_path,
    )
    running = _claim(
        coordinator,
        now=datetime(2026, 8, 3, 5, 40, tzinfo=KST),
        report_path=report_path,
        artifact_path=artifact_path,
    )
    restarted = _claim(
        _coordinator(tmp_path),
        now=datetime(2026, 8, 3, 5, 41, tzinfo=KST),
        report_path=report_path,
        artifact_path=artifact_path,
        owner_id="scheduler-after-restart",
    )

    assert pending["status"] == "pending"
    assert pending["launch"] is False
    assert running["status"] == "running"
    assert running["launch"] is True
    assert running["state"]["attempt_count"] == 1
    assert restarted["status"] == "running"
    assert restarted["launch"] is False
    assert restarted["state"]["owner_id"] == "scheduler-a"
    assert restarted["session_key"] == running["session_key"]


def test_failed_search_is_terminal_and_keeps_fallback_available(tmp_path: Path) -> None:
    report_path = tmp_path / "missing-report.json"
    artifact_path = tmp_path / "missing-artifact.json"
    coordinator = _coordinator(tmp_path)
    _claim(
        coordinator,
        now=datetime(2026, 8, 3, 5, 40, tzinfo=KST),
        report_path=report_path,
        artifact_path=artifact_path,
    )

    failed = coordinator.finish(
        now=datetime(2026, 8, 3, 6, 0, tzinfo=KST),
        expected_evidence_fingerprint=EVIDENCE_FINGERPRINT,
        report_path=report_path,
        promotion_artifact_path=artifact_path,
        owner_id="scheduler-a",
        search_succeeded=False,
        failure_reason="harness exited 2",
    )
    repeated = _claim(
        coordinator,
        now=datetime(2026, 8, 3, 6, 5, tzinfo=KST),
        report_path=report_path,
        artifact_path=artifact_path,
    )

    assert failed["status"] == "failed"
    assert failed["launch"] is False
    assert failed["blockers"] == [
        "weekly_search_catchup_failed:harness exited 2"
    ]
    assert failed["fallback_available"] is True
    assert repeated["status"] == "failed"
    assert repeated["launch"] is False


def test_running_search_times_out_without_second_launch(tmp_path: Path) -> None:
    report_path = tmp_path / "missing-report.json"
    artifact_path = tmp_path / "missing-artifact.json"
    coordinator = _coordinator(
        tmp_path,
        policy=WeeklySearchCatchupPolicy(maximum_runtime_seconds=60),
    )
    _claim(
        coordinator,
        now=datetime(2026, 8, 3, 5, 40, tzinfo=KST),
        report_path=report_path,
        artifact_path=artifact_path,
    )

    result = _claim(
        coordinator,
        now=datetime(2026, 8, 3, 5, 42, tzinfo=KST),
        report_path=report_path,
        artifact_path=artifact_path,
        owner_id="scheduler-b",
    )

    assert result["status"] == "failed"
    assert result["launch"] is False
    assert result["blockers"] == ["weekly_search_catchup_timeout"]


def test_corrupt_running_deadline_fails_closed_without_relaunch(tmp_path: Path) -> None:
    report_path = tmp_path / "missing-report.json"
    artifact_path = tmp_path / "missing-artifact.json"
    coordinator = _coordinator(tmp_path)
    running = _claim(
        coordinator,
        now=datetime(2026, 8, 3, 5, 40, tzinfo=KST),
        report_path=report_path,
        artifact_path=artifact_path,
    )
    state_path = Path(running["state_path"])
    corrupt_state = dict(running["state"])
    corrupt_state["deadline_at"] = "not-a-timestamp"
    write_json_atomic(state_path, corrupt_state)

    result = _claim(
        _coordinator(tmp_path),
        now=datetime(2026, 8, 3, 5, 41, tzinfo=KST),
        report_path=report_path,
        artifact_path=artifact_path,
        owner_id="scheduler-after-restart",
    )

    assert result["status"] == "failed"
    assert result["launch"] is False
    assert result["blockers"] == [
        "weekly_search_catchup_state_deadline_invalid"
    ]


def test_hard_cutoff_expires_missing_or_running_catchup(tmp_path: Path) -> None:
    report_path = tmp_path / "missing-report.json"
    artifact_path = tmp_path / "missing-artifact.json"
    coordinator = _coordinator(tmp_path)
    _claim(
        coordinator,
        now=datetime(2026, 8, 3, 5, 40, tzinfo=KST),
        report_path=report_path,
        artifact_path=artifact_path,
    )

    result = _claim(
        coordinator,
        now=datetime(2026, 8, 3, 7, 20, tzinfo=KST),
        report_path=report_path,
        artifact_path=artifact_path,
    )

    assert result["status"] == "expired"
    assert result["launch"] is False
    assert result["blockers"] == ["weekly_search_catchup_cutoff_elapsed"]
    assert result["fallback_available"] is True


def test_success_requires_new_valid_artifact_before_deadline(tmp_path: Path) -> None:
    report_path = tmp_path / "trading_parameter_harness_latest.json"
    artifact_path = tmp_path / "trading_parameter_promotion_latest.json"
    coordinator = _coordinator(tmp_path)
    _claim(
        coordinator,
        now=datetime(2026, 8, 3, 5, 40, tzinfo=KST),
        report_path=report_path,
        artifact_path=artifact_path,
    )
    _write_valid_weekly_artifact(
        tmp_path,
        weekly_search_date="2026-08-03",
    )

    result = coordinator.finish(
        now=datetime(2026, 8, 3, 6, 0, tzinfo=KST),
        expected_evidence_fingerprint=EVIDENCE_FINGERPRINT,
        report_path=report_path,
        promotion_artifact_path=artifact_path,
        owner_id="scheduler-a",
        search_succeeded=True,
    )

    assert result["status"] == "complete"
    assert result["state"]["completion_reason"] == "catchup_search_completed"
    assert result["state"]["artifact_assessment"]["valid"] is True
    assert not any(result["state"]["authority"].values())


@pytest.mark.parametrize(
    ("weekly_date", "evidence", "simulation_status", "expected_blocker"),
    [
        (
            "2026-07-20",
            EVIDENCE_FINGERPRINT,
            "needs_evidence",
            "weekly_artifact_stale",
        ),
        (
            "2026-08-02",
            "f" * 64,
            "needs_evidence",
            "weekly_artifact_evidence_identity_mismatch",
        ),
        (
            "2026-08-02",
            EVIDENCE_FINGERPRINT,
            "failed",
            "weekly_search_did_not_complete_successfully",
        ),
    ],
)
def test_stale_changed_or_failed_weekly_result_is_not_reusable(
    tmp_path: Path,
    weekly_date: str,
    evidence: str,
    simulation_status: str,
    expected_blocker: str,
) -> None:
    report_path, artifact_path = _write_valid_weekly_artifact(
        tmp_path,
        weekly_search_date=weekly_date,
        evidence_fingerprint=evidence,
        simulation_status=simulation_status,
    )

    result = assess_weekly_parameter_artifact(
        report_path=report_path,
        promotion_artifact_path=artifact_path,
        expected_evidence_fingerprint=EVIDENCE_FINGERPRINT,
        now=datetime(2026, 8, 3, 5, 40, tzinfo=KST),
    )

    assert result["valid"] is False
    assert expected_blocker in result["blockers"]
    assert result["fallback_available"] is True


def test_artifact_that_claims_order_authority_is_never_reusable(tmp_path: Path) -> None:
    report_path, artifact_path = _write_valid_weekly_artifact(
        tmp_path,
        orders_authorized=True,
    )

    result = assess_weekly_parameter_artifact(
        report_path=report_path,
        promotion_artifact_path=artifact_path,
        expected_evidence_fingerprint=EVIDENCE_FINGERPRINT,
        now=datetime(2026, 8, 3, 5, 40, tzinfo=KST),
    )

    assert result["valid"] is False
    assert "weekly_artifact_read_only_safety_invalid" in result["blockers"]
    assert not any(result["authority"].values())


def test_non_trading_day_never_creates_or_launches_state(tmp_path: Path) -> None:
    coordinator = _coordinator(tmp_path)
    result = _claim(
        coordinator,
        now=datetime(2026, 8, 2, 5, 40, tzinfo=KST),
        report_path=tmp_path / "missing-report.json",
        artifact_path=tmp_path / "missing-artifact.json",
        trading_day=False,
    )

    assert result["status"] == "not_trading_day"
    assert result["launch"] is False
    assert not (tmp_path / "catchup-state").exists()


def test_policy_requires_cutoff_before_journal_and_premarket_apply() -> None:
    with pytest.raises(ValueError, match="start < cutoff < journal < apply"):
        WeeklySearchCatchupPolicy(hard_cutoff_at="08:10")
