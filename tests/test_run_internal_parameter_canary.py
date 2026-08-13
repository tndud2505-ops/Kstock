from __future__ import annotations

import scripts.run_internal_parameter_canary as runner


def test_weekly_internal_canary_builds_all_artifacts_without_orders(monkeypatch, tmp_path) -> None:
    lock = {"development_lock_fingerprint": "a" * 64}
    oos = {"artifact_fingerprint": "b" * 64}
    cost = {"report_fingerprint": "c" * 64, "effective_round_trip_cost_bps": 75.0}
    promotion = {
        "mode": "relative-winner-internal-weights-canary-v2",
        "orders_authorized": False,
        "automatic_promotion": {"status": "auto_live_ready", "live_apply_allowed": True},
    }
    observed: dict[str, object] = {}

    def prepare(payload, *, round_trip_cost_bps, source_base_file_fingerprint):
        observed["cost"] = round_trip_cost_bps
        observed["source_base_file_fingerprint"] = source_base_file_fingerprint
        return lock

    monkeypatch.setattr(runner, "prepare_development_lock", prepare)
    monkeypatch.setattr(
        runner,
        "evaluate_sealed_oos",
        lambda payload, development_lock, receipt_store, development_gate_override_id: oos,
    )
    monkeypatch.setattr(
        runner,
        "build_execution_cost_report",
        lambda orders, generated_at: cost,
    )
    monkeypatch.setattr(
        runner,
        "build_operator_canary_promotion_report",
        lambda **kwargs: promotion,
    )

    report = runner.run_weekly_internal_canary(
        base_payload={"base": True},
        orders=[],
        policy={"enabled": True},
        receipt_store=tmp_path,
        generated_at="2026-08-10T21:00:00+09:00",
        source_base_file_fingerprint="d" * 64,
    )

    assert report["development_lock"] == lock
    assert report["sealed_oos_report"] == oos
    assert report["execution_cost_report"] == cost
    assert report["orders_authorized"] is False
    assert report["automatic_promotion"]["live_apply_allowed"] is True
    assert observed["cost"] == 75.0
    assert observed["source_base_file_fingerprint"] == "d" * 64
